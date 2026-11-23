"""END-TO-END: simulator -> outbox -> Kafka -> Delinquency -> Kafka -> Collections -> supervisor queue, with the five business scenarios.

Everything is real: IAM, Delinquency, Collections, Banking Simulator, Integration API + workers (separate OS processes), a real Kafka-compatible
broker and a disposable PostgreSQL. Only the (out of scope) e-mail/SMS providers are absent. Nothing inserts cases or writes Collections tables.

    export TEST_DATABASE_URL=postgresql+psycopg://pgtest@127.0.0.1:55432/postgres      # role allowed to CREATE DATABASE
    export KAFKA_TEST_BOOTSTRAP=127.0.0.1:19092                                         # e.g. the compose `redpanda` service
    pytest tests/e2e -q

Needs the sibling virtualenvs (identity-access-service, delinquency-service, collections-service, data_seed). Skips loudly otherwise.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[4]
SVC = ROOT / "services"
SEED = ROOT / "data_seed"
SECRET = "e2e-test-secret-key-0123456789-abcdefghijkl"
PASSWORD = "12345678"
RUN_ID = "small-n100-seed42-20261106"
START = date(2026, 11, 6)
pytestmark = [pytest.mark.db, pytest.mark.kafka, pytest.mark.e2e]


def venv(service: str) -> Path:
    return SVC / service / ".venv" / "bin" / "python" if service != "seed" else SEED / ".venv" / "bin" / "python"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def plain(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://")


def run(cmd, cwd, env):
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, f"{cmd}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}"


def wait_ready(url, proc, label, path="/health"):
    for _ in range(120):
        if proc.poll() is not None:
            pytest.fail(f"{label} exited early (code {proc.returncode})")
        try:
            if httpx.get(url + path, timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    pytest.fail(f"{label} did not become ready")


def eventually(fn, timeout=60, interval=0.5, what="condition"):
    end, last = time.time() + timeout, None
    while time.time() < end:
        last = fn()
        if last:
            return last
        time.sleep(interval)
    pytest.fail(f"timed out waiting for {what}; last value: {last!r}")


class Stack:
    def __init__(self):
        self.procs: list[subprocess.Popen] = []

    def spawn(self, cmd, cwd, env, label):
        p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=open(f"/private/tmp/claude-501/e2e-{label}.log", "w"), stderr=subprocess.STDOUT)
        self.procs.append(p)
        return p

    def stop(self):
        for p in reversed(self.procs):
            p.terminate()
        for p in self.procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()


@pytest.fixture(scope="module")
def stack():
    admin_url, bootstrap = os.environ.get("TEST_DATABASE_URL"), os.environ.get("KAFKA_TEST_BOOTSTRAP")
    if not admin_url or not bootstrap:
        pytest.skip("TEST_DATABASE_URL and KAFKA_TEST_BOOTSTRAP are required for the end-to-end test")
    for name in ("identity-access-service", "delinquency-service", "collections-service"):
        if not venv(name).exists():
            pytest.skip(f"{name} virtualenv missing")
    if not venv("seed").exists():
        pytest.skip("data_seed virtualenv missing")
    sfx = uuid.uuid4().hex[:8]
    main_db, iam_db = f"e2e_main_{sfx}", f"e2e_iam_{sfx}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{main_db}"'))
        c.execute(text(f'CREATE DATABASE "{iam_db}"'))
    main = make_url(admin_url).set(database=main_db).render_as_string(hide_password=False)
    iam = make_url(admin_url).set(database=iam_db).render_as_string(hide_password=False)
    s = Stack()
    base = {**os.environ, "APP_ENV": "development", "JWT_SECRET_KEY": SECRET, "PYTHONUNBUFFERED": "1"}
    try:
        run([str(venv("seed")), "-m", "seed.cli", "run", "--profile", "small", "--seed", "42", "--as-of-date", START.isoformat(), "--skip-validate"], SEED,
            {**base, "DATABASE_URL": plain(main)})
        # ---- IAM (real) + super administrator + demo users
        iam_env = {**base, "DATABASE_URL": iam, "MIGRATION_DATABASE_URL": iam, "DATABASE_SCHEMA": "iam", "IAM_DATABASE_URL": iam, "DEMO_USER_PASSWORD": PASSWORD,
                   "SERVICE_SUBJECTS": "svc-collections-service,svc-delinquency-service,svc-integration-service", "AUTHZ_CACHE_TTL_SECONDS": "0"}
        run([str(venv("identity-access-service")), "-m", "alembic", "upgrade", "head"], SVC / "identity-access-service", iam_env)
        run([str(venv("seed")), "-m", "seed.cli", "identity", "seed", "--demo-users"], SEED, iam_env)
        run([str(venv("seed")), "-c", "from sqlalchemy import create_engine; from seed.identity import superadmin as s; "
             f"s.create_superadmin(create_engine('{plain(iam).replace('postgresql://', 'postgresql+psycopg://')}'), email='root@example.invalid', login_url='http://x', password='{PASSWORD}')"],
            SEED, iam_env)
        iam_port = free_port()
        p = s.spawn([str(venv("identity-access-service")), "-m", "uvicorn", "app.main:factory", "--factory", "--host", "127.0.0.1", "--port", str(iam_port)],
                    SVC / "identity-access-service", iam_env, "iam")
        iam_url = f"http://127.0.0.1:{iam_port}"
        wait_ready(iam_url, p, "IAM", "/api/v1/health/ready")
        # ---- Delinquency
        d_env = {**base, "DATABASE_URL": main, "MIGRATION_DATABASE_URL": main, "BANKING_DATABASE_URL": main, "BANKING_RUN_ID": RUN_ID, "IAM_BASE_URL": iam_url,
                 "INTERNAL_IDENTITIES": json.dumps({"svc-collections-service": ["consume"], "svc-integration-service": ["reconcile", "replay", "consume"]})}
        run([str(venv("delinquency-service")), "-m", "alembic", "upgrade", "head"], SVC / "delinquency-service", d_env)
        d_port = free_port()
        p = s.spawn([str(venv("delinquency-service")), "-m", "uvicorn", "app.main:factory", "--factory", "--host", "127.0.0.1", "--port", str(d_port)],
                    SVC / "delinquency-service", d_env, "delinquency")
        wait_ready(f"http://127.0.0.1:{d_port}", p, "Delinquency")
        # ---- Collections (clock follows the simulated date; SIM- accounts take delinquency state from the Delinquency Service)
        d_url = f"http://127.0.0.1:{d_port}"
        c_env = {**base, "DATABASE_URL": main, "MIGRATION_DATABASE_URL": main, "DATABASE_SCHEMA": "collections", "BANKING_DATABASE_URL": main,
                 "BANKING_RUN_ID": RUN_ID, "IAM_BASE_URL": iam_url, "BUSINESS_DATE_MODE": "seed_run", "INGESTION_POLL_INTERVAL_SECONDS": "0",
                 "INTEGRATION_SERVICE_SUBJECTS": "svc-integration-service", "DELINQUENCY_SERVICE_BASE_URL": d_url}
        run([str(venv("collections-service")), "-m", "app.cli", "migrate"], SVC / "collections-service", c_env)
        run([str(venv("collections-service")), "-m", "app.cli", "routing", "seed-dev"], SVC / "collections-service", c_env)
        c_port = free_port()
        p = s.spawn([str(venv("collections-service")), "-m", "uvicorn", "app.main:factory", "--factory", "--host", "127.0.0.1", "--port", str(c_port)],
                    SVC / "collections-service", c_env, "collections")
        c_url = f"http://127.0.0.1:{c_port}"
        wait_ready(c_url, p, "Collections", "/api/v1/health/ready")
        py = sys.executable
        # ---- Simulator
        sim_env = {**base, "SIMULATOR_DATABASE_URL": main, "SIMULATOR_MIGRATION_DATABASE_URL": main, "BANKING_RUN_ID": RUN_ID, "IAM_BASE_URL": iam_url}
        run([py, "-m", "alembic", "upgrade", "head"], SVC / "banking-simulator-service", sim_env)
        sim_port = free_port()
        p = s.spawn([py, "-m", "uvicorn", "app.main:factory", "--factory", "--host", "127.0.0.1", "--port", str(sim_port)], SVC / "banking-simulator-service", sim_env, "simulator")
        sim_url = f"http://127.0.0.1:{sim_port}"
        wait_ready(sim_url, p, "Simulator")
        # ---- Integration API + workers
        i_env = {**base, "INTEGRATION_DATABASE_URL": main, "INTEGRATION_MIGRATION_DATABASE_URL": main, "INTEGRATION_BANKING_DATABASE_URL": main,
                 "BANKING_RUN_ID": RUN_ID, "IAM_BASE_URL": iam_url, "KAFKA_BOOTSTRAP_SERVERS": bootstrap, "DELINQUENCY_BASE_URL": d_url, "COLLECTIONS_BASE_URL": c_url,
                 "TOPIC_BANKING": f"e2e.banking.{sfx}", "TOPIC_DELINQUENCY": f"e2e.delinq.{sfx}", "TOPIC_DLQ": f"e2e.dlq.{sfx}",
                 "GROUP_DELINQUENCY": f"e2e-d-{sfx}", "GROUP_COLLECTIONS": f"e2e-c-{sfx}", "POLL_INTERVAL_SECONDS": "0.3", "TOPIC_PARTITIONS": "2"}
        run([py, "-m", "alembic", "upgrade", "head"], ROOT / "services/integration-service", i_env)
        i_port = free_port()
        p = s.spawn([py, "-m", "uvicorn", "app.main:factory", "--factory", "--host", "127.0.0.1", "--port", str(i_port)], ROOT / "services/integration-service", i_env, "integration-api")
        i_url = f"http://127.0.0.1:{i_port}"
        wait_ready(i_url, p, "Integration API")
        worker = s.spawn([py, "-m", "app.worker"], ROOT / "services/integration-service", i_env, "worker")
        yield dict(iam=iam_url, sim=sim_url, integ=i_url, coll=c_url, delinq=d_url, db=create_engine(main), worker_env=i_env, stack=s, worker=worker)
    finally:
        s.stop()
        with admin.connect() as c:
            for name in (main_db, iam_db):
                c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


class Api:
    def __init__(self, base: str, token: str):
        self.base, self.h = base, {"Authorization": f"Bearer {token}"}

    def get(self, path, **kw):
        r = httpx.get(self.base + path, headers=self.h, timeout=30, **kw)
        assert r.status_code == 200, f"GET {path}: {r.status_code} {r.text[:300]}"
        return r.json()

    def post(self, path, body=None, ok=(200, 201)):
        r = httpx.post(self.base + path, headers=self.h, json=body or {}, timeout=60)
        assert r.status_code in ok, f"POST {path}: {r.status_code} {r.text[:400]}"
        return r.json()


def login(iam, username, password=PASSWORD):
    r = httpx.post(f"{iam}/api/v1/auth/login", json={"username": username, "password": password}, timeout=10)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_banking_to_cms_journey(stack):
    iam = stack["iam"]
    root = login(iam, "cbs")  # the Core Banking operator holds platform.simulator.manage (super admin does not)
    sim, integ = Api(stack["sim"], root), Api(stack["integ"], root)
    # Lahore customers route to TEAM-002 (Collections routing rules): its supervisor/agent are supervisor002/agent003; TEAM-001 must NOT see the case
    sup, agent = Api(stack["coll"] + "/api/v1", login(iam, "supervisor002")), Api(stack["coll"] + "/api/v1", login(iam, "agent003"))
    other_team = Api(stack["coll"] + "/api/v1", login(iam, "supervisor001"))
    agent_id = httpx.get(f"{iam}/api/v1/me", headers=agent.h).json()["user_id"]

    # access control: an ordinary supervisor cannot operate the simulator
    assert httpx.get(stack["sim"] + "/api/v1/simulator/state", headers=sup.h).status_code == 403
    assert httpx.get(stack["sim"] + "/api/v1/simulator/state").status_code == 401

    ref = sim.get("/api/v1/simulator/reference")
    product = next(p["product_code"] for p in ref["products"] if p["category"] == "PERSONAL_LOAN")
    branch = ref["branches"][0]["branch_code"]
    start_date = date.fromisoformat(sim.get("/api/v1/simulator/state")["business_date"])
    assert start_date == START

    # ---- 1. customer -> loan -> schedule
    customer = sim.post("/api/v1/simulator/customers", dict(full_name="Demo Customer A", city="Lahore", branch_code=branch))
    account = sim.post("/api/v1/simulator/accounts", dict(customer_id=customer["customer_id"], product_code=product, principal="120000", term_months=6,
                                                           annual_rate_pct="12", first_due_in_days=4))
    aid, installment = account["account_id"], Decimal(account["schedule"][0]["amount"])
    assert len(account["schedule"]) == 6 and Decimal(account["overdue_amount"]) == 0

    def flows(event_type=None):
        items = integ.get(f"/api/v1/integration/flow?account_id={aid}&limit=100")["items"]
        return [f for f in items if event_type is None or f["event_type"] == event_type]

    created = eventually(lambda: next((f for f in flows("ACCOUNT_CREATED") if f["status"] == "DELINQUENCY_PROCESSED"), None), what="ACCOUNT_CREATED to reach Delinquency")
    assert created["kafka_offset"] is not None and created["delinquency_result"] == "PROCESSED"
    assert sup.get(f"/cases?q={account['account_number']}")["total"] == 0  # a current account is not a case

    # ---- Scenario 1: missed installment -> case appears with NO manual case creation
    sim.post("/api/v1/simulator/business-date/simulate-missed-installment", dict(account_id=aid, days_past_due=1))
    due = eventually(lambda: next((f for f in flows("INSTALLMENT_DUE") if f["status"] == "COLLECTIONS_PROCESSED"), None), what="INSTALLMENT_DUE through the whole pipeline")
    assert due["case_id"] and due["delinquency_event_ids"] and due["collections_outcome"] == "APPLIED"
    queue = sup.get("/cases?view=unassigned&limit=200")["items"]
    case = next((c for c in queue if c["account"]["account_number"] == account["account_number"]), None)
    assert case is not None, "new case must be in the supervisor's unassigned queue"
    assert case["case_id"] == due["case_id"] and case["status"] == "OPEN" and case["opening_source"] == "EVENT" and case["opening_event_id"]
    assert case["financial"]["dpd"] == 1 and Decimal(case["financial"]["overdue_amount"]) == installment and case["financial"]["bucket"] == "DPD_1_30"
    assert case["ownership"]["assigned_user_id"] is None and case["ownership"]["assigned_team_id"]
    assert other_team.get(f"/cases?q={account['account_number']}")["total"] == 0  # team visibility rules hold
    assert agent.get(f"/cases?q={account['account_number']}")["total"] == 0  # agents see nothing until the supervisor assigns
    cid = case["case_id"]
    sup.post(f"/cases/{cid}/assign", dict(assigned_user_id=agent_id, reason="e2e: supervisor assigns to agent"))
    assert agent.get(f"/cases?q={account['account_number']}")["total"] == 1

    # no duplicate active case, even if the same facts are re-delivered
    stack["db"].dispose()
    rr = httpx.post(f"{stack['integ']}/api/v1/integration/flow/{due['event_id']}/retry", headers=integ.h)
    assert rr.status_code == 409  # healthy events cannot be "retried"

    # ---- Scenario 2: partial payment -> state refreshed, case stays open
    part = sim.post(f"/api/v1/simulator/accounts/{aid}/payments", dict(kind="PARTIAL", amount="1000", idempotency_key=f"e2e-partial-{uuid.uuid4().hex[:8]}"))
    eventually(lambda: next((f for f in flows("PAYMENT_POSTED") if f["event_id"] == part["event_id"] and f["status"] == "COLLECTIONS_PROCESSED"), None), what="partial payment processed")
    refreshed = agent.get(f"/cases/{cid}")
    assert refreshed["status"] != "CLOSED" and Decimal(refreshed["financial"]["overdue_amount"]) == installment - Decimal("1000")
    assert sim.post(f"/api/v1/simulator/accounts/{aid}/payments", dict(kind="PARTIAL", amount="1", idempotency_key="e2e-dup-key-0001"))["duplicate"] is False
    again = sim.post(f"/api/v1/simulator/accounts/{aid}/payments", dict(kind="PARTIAL", amount="1", idempotency_key="e2e-dup-key-0001"))
    assert again["duplicate"] is True  # double submission does not double-post

    # ---- Scenario 4: broken promise to pay (existing Collections PTP evaluation; no simulator shortcut)
    sim.post("/api/v1/simulator/business-date/advance", dict(days=1))  # payments made before the promise date must not count towards it
    today = date.fromisoformat(sim.get("/api/v1/simulator/state")["business_date"])
    remaining = installment - Decimal("1001")
    ptp = agent.post(f"/cases/{cid}/ptps", dict(promised_amount=str(remaining), promise_date=(today + timedelta(days=2)).isoformat(), notes="e2e"))
    assert ptp["status"] == "ACTIVE"
    sim.post("/api/v1/simulator/business-date/advance", dict(days=5))
    ptps = eventually(lambda: [p for p in agent.get(f"/cases/{cid}/ptps") if p["status"] == "BROKEN"], what="PTP evaluated as BROKEN")
    assert ptps[0]["ptp_id"] == ptp["ptp_id"]
    assert agent.get(f"/cases/{cid}")["status"] != "CLOSED"

    # ---- Scenario 3: full overdue settlement -> cure -> policy-governed auto-close
    settle = sim.post(f"/api/v1/simulator/accounts/{aid}/payments", dict(kind="OVERDUE_SETTLEMENT", idempotency_key=f"e2e-settle-{uuid.uuid4().hex[:8]}"))
    eventually(lambda: next((f for f in flows("PAYMENT_POSTED") if f["event_id"] == settle["event_id"] and f["status"] == "COLLECTIONS_PROCESSED"), None), what="settlement processed")
    closed = eventually(lambda: (lambda c: c if c["status"] == "CLOSED" else None)(agent.get(f"/cases/{cid}")), what="case auto-closed after the bank reports a cure")
    assert closed["closure_reason"] == "CURED" or closed.get("closure", {}).get("reason") == "CURED" or "CURED" in json.dumps(closed)
    detail = sim.get(f"/api/v1/simulator/accounts/{aid}")
    assert Decimal(detail["overdue_amount"]) == 0 and detail["status"] == "ACTIVE"  # cured, but the loan itself is still open

    # ---- Scenario 5: repeat delinquency -> existing reopen policy, never two active cases
    nxt = next(r for r in detail["schedule"] if r["status"] in ("SCHEDULED", "DUE", "PARTIALLY_PAID"))
    target = date.fromisoformat(nxt["effective_due_date"]) + timedelta(days=1)
    sim.post("/api/v1/simulator/business-date/advance", dict(to_date=target.isoformat()))

    def reopened():
        active = [c for c in sup.get(f"/cases?q={account['account_number']}&limit=50")["items"] if c["status"] != "CLOSED"]
        return active if active else None

    active = eventually(reopened, what="a case to be active again after the repeat missed installment")
    assert len(active) == 1  # reopened (within the window) or newly opened: never duplicated
    assert active[0]["financial"]["dpd"] >= 1

    # ---- monitor honesty: every stage is backend-reported; nothing is "processed" merely because Kafka accepted it
    summary = integ.get("/api/v1/integration/status")
    assert summary["kafka_reachable"] is True and summary["by_status"].get("COLLECTIONS_PROCESSED", 0) >= 3


def test_pipeline_survives_worker_restart(stack):
    """Kill the workers, commit new banking facts, restart: the backlog is published and processed exactly once downstream."""
    iam = stack["iam"]
    root = login(iam, "cbs")  # the Core Banking operator holds platform.simulator.manage (super admin does not)
    sim, integ = Api(stack["sim"], root), Api(stack["integ"], root)
    sup = Api(stack["coll"] + "/api/v1", login(iam, "supervisor002"))
    stack["worker"].terminate()
    stack["worker"].wait(timeout=15)
    ref = sim.get("/api/v1/simulator/reference")
    customer = sim.post("/api/v1/simulator/customers", dict(full_name="Demo Customer B", city="Lahore", branch_code=ref["branches"][0]["branch_code"]))
    product = next(p["product_code"] for p in ref["products"] if p["category"] == "PERSONAL_LOAN")
    account = sim.post("/api/v1/simulator/accounts", dict(customer_id=customer["customer_id"], product_code=product, principal="60000", term_months=3,
                                                           annual_rate_pct="10", first_due_in_days=2))
    sim.post("/api/v1/simulator/business-date/simulate-missed-installment", dict(account_id=account["account_id"], days_past_due=1))
    time.sleep(2)
    assert integ.get(f"/api/v1/integration/flow?account_id={account['account_id']}")["total"] == 0  # committed in banking, NOT yet published
    assert integ.get("/api/v1/integration/status")["awaiting_publish"] >= 2
    env = stack["worker_env"]
    stack["worker"] = stack["stack"].spawn([sys.executable, "-m", "app.worker"], ROOT / "services/integration-service", env, "worker2")
    eventually(lambda: sup.get(f"/cases?q={account['account_number']}")["total"] == 1 or None, timeout=90, what="backlog to reach Collections after restart")
    flows = integ.get(f"/api/v1/integration/flow?account_id={account['account_id']}&limit=50")["items"]
    assert [f["account_sequence"] for f in sorted(flows, key=lambda f: f["account_sequence"])] == [1, 2]
