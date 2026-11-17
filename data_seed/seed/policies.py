"""Run policy fixtures through the owning service, using data_seed as the entry point."""
from __future__ import annotations

import os
import re
import subprocess

from seed.config import PROJECT_ROOT, ConfigError

SERVICE_DIR = PROJECT_ROOT.parent / "services" / "policy-strategy-service"
COMPOSE_FILE = PROJECT_ROOT.parent / "compose.yml"


def seed_policies(*, docker: bool = False) -> str:
    """Reuse the service's idempotent loader and production guard without duplicating models or fixtures."""
    # A clean environment: the seeder's own variables (e.g. BUSINESS_DATE_MODE meant for Collections) must not leak into the
    # policy service, whose settings validate them differently.
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "LC_ALL", "APP_ENV", "DOCKER_HOST") if k in os.environ}
    if docker:
        command = ["docker", "compose", "-f", str(COMPOSE_FILE), "exec", "-T", "-e",
                   "ALLOW_SYNTHETIC_FIXTURES=true", "policy-strategy-service",
                   "python", "-m", "app.cli", "fixtures", "load"]
    else:
        python = SERVICE_DIR / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if not python.exists():
            raise ConfigError("Policy service virtualenv not found. Install its requirements into "
                              "services/policy-strategy-service/.venv, or use `policies seed --docker`.")
        command = [str(python), "-m", "app.cli", "fixtures", "load"]
        # Banking seed credentials belong to a different role. Use the policy service's own .env instead.
        policy_url = os.environ.get("POLICY_STRATEGY_DATABASE_URL")
        if policy_url:
            env["DATABASE_URL"] = policy_url
        env["ALLOW_SYNTHETIC_FIXTURES"] = "true"
    try:
        result = subprocess.run(command, cwd=SERVICE_DIR, env=env, capture_output=True, text=True, check=False)
    except OSError:
        raise ConfigError("Could not start the policy seeder. Check Docker or the policy service virtualenv.") from None
    if result.returncode:
        # Configuration/database exceptions can include credentials; do not relay child tracebacks.
        raise ConfigError("Policy seed failed. Check the policy service database configuration and migrations; "
                          "synthetic fixtures require a non-production APP_ENV. "
                          "With --docker, the policy-strategy-service container must be running."
                          + _reason(result.stderr))
    return result.stdout.strip()


def _reason(stderr: str) -> str:
    """The child's last meaningful line, with any credentials in URLs masked (so the cause is visible without leaking secrets)."""
    lines = [ln.strip(" │╭╮╰╯─") for ln in (stderr or "").splitlines()]
    lines = [ln for ln in lines if ln]
    if not lines:
        return ""
    return " Cause: " + re.sub(r"(://[^:/@\s]+:)[^@\s]+@", r"\1***@", lines[-1])[:300]
