from decimal import Decimal as D
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select, text

from app.infrastructure import models as m
from app.schemas.contracts import DelinquencyEvent, Evaluation

pytestmark = pytest.mark.db
BASE = "/api/v1/delinquency"
INTERNAL = "/api/v1/internal/delinquency"


class BankSandbox:
    """An upstream bank simulator used only inside the UUID-named disposable test database."""

    def __init__(self, engine):
        self.engine = engine
        self.account_id = uuid4()
        self.ids = [uuid4() for _ in range(3)]
        with engine.begin() as c:
            original = (
                c.execute(
                    text(
                        "SELECT a.* FROM public.accounts a JOIN public.products p USING(product_id) WHERE p.category='PERSONAL_LOAN' LIMIT 1"
                    )
                )
                .mappings()
                .one()
            )
            self.customer_id = original["customer_id"]
            c.execute(
                text("""INSERT INTO public.accounts(account_id,run_id,account_number,customer_id,product_id,branch_id,currency,status,opened_date,is_restructured)
                VALUES (:id,:run,:number,:customer,:product,:branch,'PKR','ACTIVE','2026-07-05',false)"""),
                dict(
                    id=self.account_id,
                    run=original["run_id"],
                    number="TEST-" + uuid4().hex[:20],
                    customer=self.customer_id,
                    product=original["product_id"],
                    branch=original["branch_id"],
                ),
            )
            for index, (oid, due) in enumerate(zip(self.ids, ["2026-08-05", "2026-09-07", "2026-10-05"], strict=True), 1):
                c.execute(
                    text("""INSERT INTO public.repayment_schedules(schedule_id,account_id,schedule_version,installment_no,due_date,effective_due_date,
                    opening_principal,principal_due,interest_due,total_due,status) VALUES (:oid,:id,1,:no,:due,:due,45000,15000,0,15000,'OVERDUE')"""),
                    dict(oid=oid, id=self.account_id, no=index, due=due),
                )

    def payment(self, amount, hour, allocations, status="POSTED", original=None):
        transaction = uuid4()
        posted = f"2026-11-06T{hour:02}:00:00+05:00"
        with self.engine.begin() as c:
            c.execute(
                text("""INSERT INTO public.payment_transactions(transaction_id,account_id,txn_type,status,amount,currency,channel,
                initiated_at,posted_at,effective_date,reverses_transaction_id,reversal_reason,failure_reason,payment_context,idempotency_key)
                VALUES (:id,:account,:typ,:status,:amount,'PKR','RAAST',:posted,:actual,:eff,:original,:reason,:failure,'REGULAR',:key)"""),
                dict(
                    id=transaction,
                    account=self.account_id,
                    typ="REVERSAL" if original else "PAYMENT",
                    status=status,
                    amount=amount,
                    posted=posted,
                    actual=posted if status == "POSTED" else None,
                    eff="2026-08-05" if status == "POSTED" else None,
                    original=original,
                    reason="CHEQUE_RETURNED" if original else None,
                    failure="TEST_FAILURE" if status == "FAILED" else None,
                    key=str(transaction),
                ),
            )
            for index, allocated in allocations:
                c.execute(
                    text("""INSERT INTO public.payment_allocations(allocation_id,transaction_id,account_id,allocation_type,component,amount,schedule_id)
                    VALUES (:id,:tid,:account,:typ,'PRINCIPAL',:amount,:oid)"""),
                    dict(
                        id=uuid4(),
                        tid=transaction,
                        account=self.account_id,
                        typ="REVERSAL" if original else "APPLY",
                        amount=allocated,
                        oid=self.ids[index],
                    ),
                )
        return transaction

    def close(self):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM public.accounts WHERE account_id=:id"), dict(id=self.account_id))


@pytest.fixture
def sandbox(database):
    bank = BankSandbox(database[0])
    try:
        yield bank
    finally:
        bank.close()


def evaluation(hour):
    return {"business_date": "2026-11-06", "posting_cutoff": f"2026-11-06T{hour:02}:30:00+05:00"}


def test_actual_api_partial_cure_reversal_replay_and_outbox(client, headers, sandbox, factory):
    worker = headers("svc-delinquency-worker")
    executive = headers("exec001")
    account = str(sandbox.account_id)

    def reconcile(hour):
        r = client.post(INTERNAL + "/reconcile/" + account, json=evaluation(hour), headers=worker)
        assert r.status_code == 200, r.text
        r = client.get(BASE + "/accounts/" + account, headers=executive)
        assert r.status_code == 200, r.text
        return r.json()["snapshot"]

    initial = reconcile(8)
    assert initial["dpd"] == 93 and D(initial["overdue_amount"]) == D("45000")
    sandbox.payment("45000", 8, [(0, "15000"), (1, "15000"), (2, "15000")], status="PENDING")
    sandbox.payment("45000", 8, [(0, "15000"), (1, "15000"), (2, "15000")], status="FAILED")
    assert D(reconcile(8)["overdue_amount"]) == D("45000")
    sandbox.payment("10000", 9, [(0, "10000")])
    partial = reconcile(9)
    assert (partial["dpd"], D(partial["overdue_amount"])) == (93, D("35000"))
    second = sandbox.payment("35000", 10, [(0, "5000"), (1, "15000"), (2, "15000")])
    cured = reconcile(10)
    assert cured["dpd"] == 0 and cured["bucket"] == "CURRENT"
    reconcile(10)
    sandbox.payment("35000", 11, [(0, "5000"), (1, "15000"), (2, "15000")], original=second)
    reversed_state = reconcile(11)
    assert reversed_state["dpd"] == 93 and D(reversed_state["overdue_amount"]) == D("35000")
    # Late-posted/back-valued payment never rewrites what was known before posting.
    prior = client.post(
        INTERNAL + "/reconcile/" + account,
        json={"business_date": "2026-11-06", "posting_cutoff": "2026-11-06T08:15:00+05:00"},
        headers=worker,
    )
    assert prior.status_code == 200
    assert D(client.get(BASE + "/accounts/" + account, headers=executive).json()["snapshot"]["overdue_amount"]) == D("35000")
    timeline = client.get(BASE + "/accounts/" + account + "/history", headers=executive).json()
    assert any(not h["applied_to_current"] for h in timeline["items"])
    with factory() as db:
        cures = db.scalars(select(m.outbox.c.payload).where(m.outbox.c.payload["event_type"].astext == "DELINQUENCY_CURED")).all()
        assert len(cures) == 1
        assert cures[0]["previous_dpd"] == 93 and cures[0]["previous_bucket"] == "DPD_90_PLUS"
        assert db.scalar(text("SELECT status FROM public.accounts WHERE account_id=:id"), dict(id=sandbox.account_id)) == "ACTIVE"
    consumer = headers("svc-collections-service")
    current = client.get(INTERNAL + f"/accounts/{sandbox.account_id}", headers=consumer)
    assert current.status_code == 200 and current.json()["snapshot"]["account_id"] == str(sandbox.account_id)
    assert client.get(INTERNAL + "/accounts/00000000-0000-0000-0000-000000000001", headers=consumer).status_code == 404
    assert client.get(INTERNAL + f"/accounts/{sandbox.account_id}").status_code == 401
    outgoing = client.get(INTERNAL + "/outbox", headers=consumer)
    assert outgoing.status_code == 200, outgoing.text
    items = outgoing.json()["items"]
    assert [i["payload"]["event_type"] for i in items] == [
        "ACCOUNT_DELINQUENT",
        "DELINQUENCY_UPDATED",
        "DELINQUENCY_CURED",
        "ACCOUNT_DELINQUENT",
    ]
    for item in items:
        DelinquencyEvent.model_validate(item["payload"])
        assert client.post(INTERNAL + f"/outbox/{item['id']}/ack", headers=consumer).status_code == 204
        assert client.post(INTERNAL + f"/outbox/{item['id']}/ack", headers=consumer).status_code == 204
    assert not client.get(INTERNAL + "/outbox", headers=consumer).json()["items"]
    assert client.get(BASE + "/cures?from_date=2026-11-01&to_date=2026-11-06", headers=executive).json()["total"] == 1
    dashboard = client.get(BASE + "/dashboard?from_date=2026-11-01&to_date=2026-11-06", headers=executive)
    assert dashboard.status_code == 200, dashboard.text
    assert D(dashboard.json()["overdue_exposure"]) == D("35000")
    assert dashboard.json()["cured_accounts"] == 1
    # Historical 45k observation must not override later intraday 35k in aggregate trend.
    assert D(dashboard.json()["observed_exposure_trend"][0]["overdue_amount"]) == D("35000")


def test_api_auth_scope_and_filters(client, headers, banking, reconciler):
    for aid in banking.accounts(Evaluation(business_date="2026-11-06"), None, 200):
        reconciler.reconcile(aid, Evaluation(business_date="2026-11-06"), "api-seed")
    assert client.get(BASE + "/accounts").status_code == 401
    assert client.get(BASE + "/accounts", headers=headers("sysadmin001")).status_code == 403
    assert (
        client.post(INTERNAL + "/reconcile/batch", json={"business_date": "2026-11-06"}, headers=headers("exec001")).status_code == 403
    )
    assert (
        client.post(
            INTERNAL + "/reconcile/batch", json={"business_date": "2026-11-06"}, headers=headers("svc-collections-service")
        ).status_code
        == 403
    )
    assert client.get(INTERNAL + "/outbox", headers=headers("svc-delinquency-worker")).status_code == 403
    result = client.get(BASE + "/accounts?delinquent=false&limit=200", headers=headers("manager001"))
    assert result.status_code == 200, result.text
    assert all(i["snapshot"]["product"] != "ASSET_FINANCING" for i in result.json()["items"])
    all_accounts = client.get(BASE + "/accounts?delinquent=false&limit=200", headers=headers("exec001")).json()
    asset = next(i for i in all_accounts["items"] if i["snapshot"]["product"] == "ASSET_FINANCING")
    assert client.get(BASE + "/accounts/" + asset["account_id"], headers=headers("manager001")).status_code == 403
    for suffix in (
        "?bucket=DPD_31_60",
        "?product=CREDIT_CARD",
        "?risk_band=HIGH",
        "?eligible=true",
        "?worsening=true",
        "?sort=overdue_amount&direction=asc",
        "?offset=1&limit=2",
    ):
        r = client.get(BASE + "/accounts" + suffix, headers=headers("exec001"))
        assert r.status_code == 200, r.text
    assert client.get(BASE + "/accounts?limit=1000", headers=headers("exec001")).status_code == 422
    assert client.get(BASE + "/buckets/summary", headers=headers("exec001")).status_code == 200
    assert client.get(INTERNAL + "/audit", headers=headers("exec001")).status_code == 403
    assert client.get(INTERNAL + "/audit", headers=headers("auditor001")).status_code == 200
    assert client.get("/ready").status_code == 200
    assert client.get("/health").status_code == 200


def test_iam_failure_and_malformed_responses_fail_closed(client, headers):
    from app.infrastructure.iam.client import IamClient

    original = client.app.state.iam
    token = headers("exec001")
    try:
        for handler in [
            lambda _: httpx.Response(503),
            lambda _: httpx.Response(200, json={"bad": "response"}),
            lambda _: httpx.Response(200, text="not-json"),
        ]:
            client.app.state.iam = IamClient("http://iam.invalid", client.app.state.tokens, transport=httpx.MockTransport(handler))
            assert client.get(BASE + "/accounts", headers=token).status_code == 503
            client.app.state.iam.close()
    finally:
        client.app.state.iam = original


def test_forged_token_and_validation(client, headers):
    import jwt

    forged = jwt.encode({"sub": "svc-delinquency-worker"}, "wrong-key", algorithm="HS256")
    assert (
        client.post(
            INTERNAL + "/events/ingest", headers={"Authorization": "Bearer " + forged}, json={"business_date": "2026-11-06"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            INTERNAL + "/events/replay",
            headers=headers("svc-delinquency-worker"),
            json={"business_date": "2026-11-06", "event_ids": [], "dpd": 0},
        ).status_code
        == 422
    )


def test_live_browser_disposable_stack(client, headers, sandbox, settings, iam_url, tmp_path):
    """Opt-in real browser, Next.js, API and IAM; copies frontend to protect any running developer server."""
    import os
    import shutil
    import socket
    import subprocess
    import time
    from pathlib import Path

    if os.environ.get("RUN_FRONTEND_E2E") != "1":
        pytest.skip("Set RUN_FRONTEND_E2E=1 for isolated live Next.js/Chromium verification")
    from conftest import PASSWORD, ROOT

    node = shutil.which("node")
    assert node, "Node >=22 required"
    front = ROOT / "frontend"
    copied = tmp_path / "frontend"
    shutil.copytree(
        front,
        copied,
        ignore=shutil.ignore_patterns("node_modules", ".next", ".git", "tsconfig.tsbuildinfo", "test-results", "playwright-report"),
    )
    (copied / "node_modules").symlink_to(front / "node_modules", target_is_directory=True)

    def port():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]

    api_port, front_port = port(), port()
    env = {
        **os.environ,
        **{k.upper(): str(v) for k, v in settings.model_dump().items() if isinstance(v, (str, int))},
        "IAM_BASE_URL": iam_url,
        "IAM_ADAPTER": "live",
        "IAM_API_BASE_URL": iam_url,
        "DELINQUENCY_API_BASE_URL": f"http://127.0.0.1:{api_port}",
        "NEXT_TELEMETRY_DISABLED": "1",
    }
    # Generate a true partial → cure → reversal timeline through the public internal API before opening the UI.
    worker = headers("svc-delinquency-worker")
    aid = str(sandbox.account_id)

    def reconcile(hour):
        r = client.post(INTERNAL + "/reconcile/" + aid, json=evaluation(hour), headers=worker)
        assert r.status_code == 200, r.text

    reconcile(8)
    sandbox.payment("10000", 9, [(0, "10000")])
    reconcile(9)
    transaction = sandbox.payment("35000", 10, [(0, "5000"), (1, "15000"), (2, "15000")])
    reconcile(10)
    sandbox.payment("35000", 11, [(0, "5000"), (1, "15000"), (2, "15000")], original=transaction)
    reconcile(11)
    processes = []
    log_path = tmp_path / "live-stack.log"
    with log_path.open("w") as log:
        try:
            processes.append(
                subprocess.Popen(
                    [
                        str(Path(__import__("sys").executable)),
                        "-m",
                        "uvicorn",
                        "app.main:factory",
                        "--factory",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(api_port),
                    ],
                    cwd=ROOT / "services/delinquency-service",
                    env=env,
                    stdout=log,
                    stderr=log,
                )
            )
            processes.append(
                subprocess.Popen(
                    [
                        node,
                        str(front / "node_modules/next/dist/bin/next"),
                        "dev",
                        "--webpack",
                        "--hostname",
                        "127.0.0.1",
                        "--port",
                        str(front_port),
                    ],
                    cwd=copied,
                    env=env,
                    stdout=log,
                    stderr=log,
                )
            )
            for _ in range(180):
                try:
                    if httpx.get(f"http://127.0.0.1:{front_port}/api/v1/delinquency/accounts", timeout=2).status_code == 401:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.25)
            else:
                pytest.fail(log_path.read_text()[-6000:])
            result = subprocess.run(
                [node, str(front / "tests/e2e/delinquency-live.mjs")],
                cwd=front,
                env={
                    **env,
                    "E2E_BASE_URL": f"http://127.0.0.1:{front_port}",
                    "E2E_IAM_URL": iam_url,
                    "E2E_ACCOUNT_ID": aid,
                    "E2E_PASSWORD": PASSWORD,
                },
                capture_output=True,
                text=True,
                timeout=240,
            )
            assert result.returncode == 0, result.stdout + result.stderr + log_path.read_text()[-6000:]
        finally:
            for process in processes:
                process.terminate()
            for process in processes:
                process.wait(timeout=15)


def test_authoritative_official_dpd_is_preserved_despite_obligations(database, settings, sandbox, factory):
    from app.application.reconciliation import Reconciler
    from app.infrastructure.banking.postgres import PostgresBankingAdapter

    with database[0].begin() as c:
        c.execute(
            text("""INSERT INTO public.delinquency_snapshots(snapshot_id,account_id,snapshot_date,snapshot_reason,
            dpd,bucket,overdue_amount,overdue_obligation_count,oldest_unpaid_due_date,delinquency_start_date,is_collection_eligible,policy_version)
            VALUES (:id,:account,'2026-11-06','AS_OF',7,'DPD_1_30',777,1,'2026-10-30','2026-10-31',true,'OFFICIAL-FEED-v3')"""),
            dict(id=uuid4(), account=sandbox.account_id),
        )
    official = settings.model_copy(update={"mode": "authoritative"})
    adapter = PostgresBankingAdapter(database[0], official)
    Reconciler(factory, adapter, official).reconcile(sandbox.account_id, Evaluation(business_date="2026-11-06"), "official")
    with factory() as db:
        snapshot = db.scalar(select(m.state.c.snapshot))
        assert snapshot["dpd"] == 7 and snapshot["bucket"] == "DPD_1_30"
        assert snapshot["policy_version"] == "OFFICIAL-FEED-v3" and D(snapshot["overdue_amount"]) == D("777")
    # Same obligations independently calculate to 93 DPD, proving no silent mixing of the official state.
    calculated = PostgresBankingAdapter(database[0], settings).snapshot(sandbox.account_id, Evaluation(business_date="2026-11-06"))
    assert calculated.dpd == 93 and calculated.overdue_amount == D("45000")


def test_bucket_transition_event(client, headers, sandbox, factory):
    worker = headers("svc-delinquency-worker")
    for day in ("2026-08-06", "2026-09-05"):
        r = client.post(INTERNAL + "/reconcile/" + str(sandbox.account_id), json={"business_date": day}, headers=worker)
        assert r.status_code == 200, r.text
    with factory() as db:
        events = db.scalars(select(m.outbox.c.payload).order_by(m.outbox.c.position)).all()
        assert [event["event_type"] for event in events] == ["ACCOUNT_DELINQUENT", "DELINQUENCY_BUCKET_CHANGED"]
        assert events[-1]["previous_dpd"] == 1 and events[-1]["current"]["dpd"] == 31
        assert events[-1]["previous_bucket"] == "DPD_1_30" and events[-1]["current"]["bucket"] == "DPD_31_60"


def test_transaction_rolls_back_state_if_outbox_cannot_commit(database, reconciler, sandbox, factory):
    from sqlalchemy.exc import DBAPIError

    with database[0].begin() as c:
        c.execute(
            text(
                "CREATE FUNCTION delinquency.test_outbox_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'test transport persistence failure'; END $$"
            )
        )
        c.execute(
            text(
                "CREATE TRIGGER test_outbox_failure BEFORE INSERT ON delinquency.event_outbox FOR EACH ROW EXECUTE FUNCTION delinquency.test_outbox_failure()"
            )
        )
    try:
        with pytest.raises(DBAPIError):
            reconciler.reconcile(sandbox.account_id, Evaluation(business_date="2026-11-06"), "atomic")
        with factory() as db:
            assert db.scalar(select(func.count()).select_from(m.state)) == 0
            assert db.scalar(select(func.count()).select_from(m.history)) == 0
            assert db.scalar(select(func.count()).select_from(m.outbox)) == 0
            assert db.scalar(select(m.runs.c.status)) == "FAILED"
    finally:
        with database[0].begin() as c:
            c.execute(text("DROP TRIGGER test_outbox_failure ON delinquency.event_outbox"))
            c.execute(text("DROP FUNCTION delinquency.test_outbox_failure()"))
    reconciler.reconcile(sandbox.account_id, Evaluation(business_date="2026-11-06"), "recovered")
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(m.outbox)) == 1


def test_cli_commands_against_disposable_database(database, settings, monkeypatch, tmp_path):
    from typer.testing import CliRunner

    import app.cli as module

    monkeypatch.setattr(module, "get_settings", lambda: settings)
    runner = CliRunner()
    result = runner.invoke(module.cli, ["sync", "2026-11-06", "--batch-size", "50"])
    assert result.exit_code == 0, result.output
    assert '"failed": 0' in result.output
    # Exercise bounded polling/checkpoint recovery through the executable operator interface.
    result = runner.invoke(module.cli, ["poll", "2026-11-06"])
    assert result.exit_code == 0, result.output
    # Retention export refuses recent cutoffs; old empty exports are still valid/reviewable artifacts.
    result = runner.invoke(module.cli, ["archive", str(tmp_path / "archive.jsonl"), "--before", "2000-01-01"])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "archive.jsonl").exists()
    result = runner.invoke(module.cli, ["prune-runs", "2000-01-01"])
    assert result.exit_code == 0, result.output
