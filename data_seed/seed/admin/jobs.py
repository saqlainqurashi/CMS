"""Allow-listed seed jobs. Every job is the existing CLI (`python -m seed.cli ...`) run as a subprocess, so the web
service adds no seeding logic of its own. Callers choose an action and validated parameters; they never supply argv."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from datetime import date, datetime, timezone

from seed.config import PROJECT_ROOT

RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,99}$")
PROFILES = {"small", "medium", "large"}
MAX_LOG = 200_000
TIMEOUT_SECONDS = {"banking_run": 3600, "full_setup": 3600}
DEFAULT_TIMEOUT = 900
ACTIONS = {"banking_run", "validate_run", "delete_run", "identity_seed", "policies_seed", "products_seed", "delinquency_sync", "collections_bootstrap", "clear_database", "full_setup"}
SERVICES = PROJECT_ROOT.parent / "services"
CLEAR_CONFIRM = "CLEAR"
USER_ID = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
RUN_PARTS = re.compile(r"^(small|medium|large)-n\d+-seed(\d+)-(\d{4})(\d{2})(\d{2})$")
RUN_DATE = re.compile(r"^[a-z]+-n\d+-seed\d+-(\d{4})(\d{2})(\d{2})$")


class JobError(ValueError):
    """Invalid job request (maps to HTTP 422)."""


class Busy(RuntimeError):
    """Another job is already running (maps to HTTP 409)."""


def build_argv(action: str, params: dict) -> tuple[list[str], str]:
    """Returns (cli arguments, human summary). Raises JobError on anything unexpected."""
    p = params or {}
    if action == "banking_run":
        profile = p.get("profile", "small")
        if profile not in PROFILES:
            raise JobError(f"profile must be one of {sorted(PROFILES)}")
        seed = p.get("seed", 42)
        if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**31 - 1:
            raise JobError("seed must be an integer between 0 and 2147483647")
        argv = ["run", "--profile", profile, "--seed", str(seed)]
        as_of = p.get("as_of_date")
        if as_of:
            try:
                date.fromisoformat(str(as_of))
            except ValueError:
                raise JobError("as_of_date must be YYYY-MM-DD") from None
            argv += ["--as-of-date", str(as_of)]
        return argv, f"Generate and load banking run (profile={profile}, seed={seed}{', as of ' + str(as_of) if as_of else ''})"
    if action in ("validate_run", "delete_run"):
        run_id = p.get("run_id")
        if not isinstance(run_id, str) or not RUN_ID.match(run_id):
            raise JobError("run_id is missing or malformed")
        if action == "validate_run":
            return ["validate", "--run-id", run_id], f"Validate run {run_id}"
        if p.get("confirm") != run_id:
            raise JobError("Type the exact run id in `confirm` to delete a run")
        return ["reset-run", "--run-id", run_id, "--yes-delete-run", "--confirm", run_id], f"Delete run {run_id}"
    if action == "identity_seed":
        demo = p.get("demo_users", False)
        if not isinstance(demo, bool):
            raise JobError("demo_users must be a boolean")
        return ["identity", "seed"] + (["--demo-users"] if demo else []), (
            "Seed IAM catalog" + (" and demo users" if demo else ""))
    if action == "policies_seed":
        return ["policies", "seed"], "Seed draft policies"
    if action == "products_seed":
        return ["seed-products"], "Load product catalogue"
    raise JobError(f"Unknown action {action!r}")


@dataclass
class Step:
    cmd: list[str]
    cwd: Path
    env: dict[str, str] | None = None  # None = inherit; services get a CLEAN, explicit environment (see _service_env)
    stage: int | None = None  # which user-visible stage this belongs to (see _full_setup)


def _service_python(name: str) -> str:
    python = SERVICES / name / ".venv" / "bin" / "python"
    if not python.exists():
        raise JobError(f"The {name} tools are not installed in this environment (expected {python}).")
    return str(python)


def _need(*names: str) -> dict[str, str]:
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        raise JobError("The seed service is missing settings: " + ", ".join(missing) + ". Add them to .env and restart it.")
    return {n: os.environ[n] for n in names}


def expected_run_id() -> str:
    """The banking run the services are configured to serve (BANKING_RUN_ID)."""
    return os.environ.get("BANKING_RUN_ID", "").strip()


def _run_context(params: dict) -> tuple[str, str]:
    """Returns (run_id, business date) for a service job. The date comes from the run id itself, never from free text, and
    the run must be the one the services are configured for, otherwise their APIs would not show the result."""
    run_id = (params or {}).get("run_id")
    if not isinstance(run_id, str) or not RUN_ID.match(run_id):
        raise JobError("run_id is missing or malformed")
    m = RUN_DATE.match(run_id)
    if not m:
        raise JobError("This run id does not carry a data date, so it cannot be synced from here")
    configured = expected_run_id()
    if configured and configured != run_id:
        raise JobError(f"The services are configured for run '{configured}', but '{run_id}' was selected. "
                       f"Load/select '{configured}', or change BANKING_RUN_ID in .env and restart the services.")
    return run_id, f"{m.group(1)}-{m.group(2)}-{m.group(3)}"


def _clean_env(extra: dict[str, str]) -> dict[str, str]:
    base = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
    return {**base, "PYTHONUNBUFFERED": "1", **extra}


def _service_job(action: str, params: dict) -> tuple[list[Step], str]:
    run_id, day = _run_context(params)
    common = _need("JWT_SECRET_KEY")
    common = {**common, "APP_ENV": os.environ.get("APP_ENV", "development"), "IAM_BASE_URL": os.environ.get("SEED_ADMIN_IAM_BASE_URL", "http://identity-access-service:8000"),
              "BANKING_SCHEMA": os.environ.get("BANKING_SCHEMA", "public"), "BANKING_RUN_ID": run_id}
    if action == "delinquency_sync":
        src = _need("DELINQUENCY_DATABASE_URL", "DELINQUENCY_BANKING_DATABASE_URL", "DELINQUENCY_INTERNAL_IDENTITIES")
        env = _clean_env({**common, "DATABASE_URL": src["DELINQUENCY_DATABASE_URL"], "BANKING_DATABASE_URL": src["DELINQUENCY_BANKING_DATABASE_URL"],
                          "INTERNAL_IDENTITIES": src["DELINQUENCY_INTERNAL_IDENTITIES"], "SERVICE_SUBJECT": "svc-delinquency-service",
                          "MODE": os.environ.get("DELINQUENCY_MODE", "calculated"),
                          "SOURCE_SYSTEM": os.environ.get("DELINQUENCY_SOURCE_SYSTEM", "SYNTHETIC_BANKING"),
                          "POLICY_VERSION": os.environ.get("DELINQUENCY_POLICY_VERSION", "SYN-POLICY-v1")})
        cwd = SERVICES / "delinquency-service"
        return [Step([_service_python("delinquency-service"), "-m", "app.cli", "sync", day], cwd, env)], f"Sync delinquency for {day}"
    src = _need("COLLECTIONS_DATABASE_URL")
    env = _clean_env({**common, "DATABASE_URL": src["COLLECTIONS_DATABASE_URL"], "DATABASE_SCHEMA": "collections",
                      "BANKING_DATABASE_URL": os.environ.get("COLLECTIONS_BANKING_DATABASE_URL") or src["COLLECTIONS_DATABASE_URL"],
                      "SERVICE_SUBJECT": "svc-collections-service",
                      "BUSINESS_DATE_MODE": os.environ.get("BUSINESS_DATE_MODE", "seed_run"),
                      "BUSINESS_TIMEZONE": os.environ.get("BUSINESS_TIMEZONE", "Asia/Karachi"),
                      "POLICY_SERVICE_MODE": os.environ.get("COLLECTIONS_POLICY_SERVICE_MODE", "off")})
    cwd, py = SERVICES / "collections-service", _service_python("collections-service")
    return [Step([py, "-m", "app.cli", "routing", "seed-dev"], cwd, env),
            Step([py, "-m", "app.cli", "events", "poll", "--as-of", day], cwd, env)], f"Create collection cases from run {run_id}"


def _full_setup(params: dict) -> tuple[list[Step], str]:
    """Everything in one go: demo users, the configured banking run (unless already loaded), product catalogue, delinquency sync, cases and the policy.
    The run is always the one the services are configured for (BANKING_RUN_ID), so the three stages cannot disagree."""
    run_id = expected_run_id()
    if not run_id:
        raise JobError("BANKING_RUN_ID is not set, so the seed service does not know which data set to set up. Add it to .env and restart.")
    m = RUN_PARTS.match(run_id)
    if not m:
        raise JobError(f"BANKING_RUN_ID '{run_id}' is not a standard run id (small|medium|large-n<customers>-seed<n>-<YYYYMMDD>).")
    profile, seed, y, mo, d = m.groups()
    if (params or {}).get("skip_load") not in (None, True, False):
        raise JobError("skip_load must be a boolean")
    cli = [sys.executable, "-m", "seed.cli"]
    # Stages: 0 demo users, 1 load data, 2 product catalogue, 3 sync delinquency, 4 create cases, 5 policy.
    steps: list[Step] = [Step([*cli, "identity", "seed", "--demo-users"], PROJECT_ROOT, stage=0)]
    if not (params or {}).get("skip_load"):
        steps.append(Step([*cli, "run", "--profile", profile, "--seed", seed, "--as-of-date", f"{y}-{mo}-{d}"], PROJECT_ROOT, stage=1))
    steps.append(Step([*cli, "seed-products"], PROJECT_ROOT, stage=2))
    for action, stage in (("delinquency_sync", 3), ("collections_bootstrap", 4)):
        service_steps, _ = _service_job(action, {"run_id": run_id})
        for st in service_steps:
            st.stage = stage
        steps += service_steps
    steps.append(Step([*cli, "policies", "seed"], PROJECT_ROOT, stage=5))
    return steps, f"Set up all sample data ({run_id})"


def build_job(action: str, params: dict) -> tuple[list[Step], str]:
    """One or more commands (run in order, stopping at the first failure) plus a human summary."""
    if action == "full_setup":
        return _full_setup(params)
    if action in ("delinquency_sync", "collections_bootstrap"):
        return _service_job(action, params)
    if action == "clear_database":
        keep = (params or {}).get("keep_subject")
        if (params or {}).get("confirm") != CLEAR_CONFIRM:
            raise JobError(f"Type {CLEAR_CONFIRM} in `confirm` to clear the database")
        if not isinstance(keep, str) or not USER_ID.match(keep):
            raise JobError("The signed-in user could not be identified")
        return [Step([sys.executable, "-m", "seed.cli", "clear-database", "--keep-subject", keep, "--yes-clear-database"], PROJECT_ROOT)], \
            "Clear the database (keeping the superadmin)"
    argv, summary = build_argv(action, params)
    return [Step([sys.executable, "-m", "seed.cli", *argv], PROJECT_ROOT)], summary


@dataclass
class Job:
    id: str
    action: str
    summary: str
    requested_by: str
    status: str = "running"  # running | succeeded | failed | timeout
    started_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    finished_at: str | None = None
    exit_code: int | None = None
    log: str = ""
    stage: int | None = None  # current user-visible stage of a multi-stage job

    def public(self, with_log: bool = True) -> dict:
        d = {k: getattr(self, k) for k in ("id", "action", "summary", "requested_by", "status", "started_at", "finished_at", "exit_code", "stage")}
        if with_log:
            d["log"] = self.log
        return d


class JobManager:
    """One job at a time (the seeder is not designed for concurrent writers). History is kept in memory only."""

    def __init__(self, history: int = 50):
        self._jobs: dict[str, Job] = {}
        self._order: list[str] = []
        self._lock = threading.Lock()
        self._history = history

    def start(self, action: str, params: dict, requested_by: str) -> Job:
        steps, summary = build_job(action, params)
        with self._lock:
            if any(j.status == "running" for j in self._jobs.values()):
                raise Busy("Another seed job is already running")
            job = Job(uuid.uuid4().hex, action, summary, requested_by)
            self._jobs[job.id] = job
            self._order.append(job.id)
            for old in self._order[: -self._history]:
                self._jobs.pop(old, None)
            self._order = self._order[-self._history:]
        threading.Thread(target=self._run, args=(job, steps), daemon=True).start()
        return job

    def _run(self, job: Job, steps: list[Step]) -> None:
        timeout = TIMEOUT_SECONDS.get(job.action, DEFAULT_TIMEOUT)
        timer = None
        try:
            code = 0
            for i, step in enumerate(steps):
                job.stage = step.stage
                if len(steps) > 1:
                    job.log += f"\n--- step {i + 1} of {len(steps)} ---\n"
                proc = subprocess.Popen(step.cmd, cwd=step.cwd, env=step.env, text=True,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                timer = threading.Timer(timeout, proc.kill)
                timer.start()
                assert proc.stdout is not None
                for line in proc.stdout:
                    job.log = (job.log + line)[-MAX_LOG:]
                code = proc.wait()
                timer.cancel()
                if code != 0:
                    break
            job.exit_code = code
            job.status = "succeeded" if code == 0 else ("timeout" if code < 0 else "failed")
        except Exception as exc:  # noqa: BLE001
            job.log += f"\nCould not run job: {type(exc).__name__}\n"
            job.status = "failed"
        finally:
            if timer:
                timer.cancel()
            job.finished_at = datetime.now(timezone.utc).isoformat()

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def list(self) -> list[Job]:
        return [self._jobs[i] for i in reversed(self._order) if i in self._jobs]
