"""Real banking/IAM fixture verifies the read-only service integration contract."""

from app.core.security import TokenService
from tests.conftest import SECRET


def test_case_context_is_service_only_and_current(client, app_ctx, make_case, users, upstream):
    cid, snapshot = make_case("TEAM-001")
    path = f"/api/v1/internal/communication-context/{cid}"
    assert client.get(path).status_code == 401
    assert client.get(path, headers=users.h("agent001")).status_code == 403
    tokens = TokenService(SECRET, service_subject="svc-communication-service")
    headers = {"Authorization": "Bearer " + tokens.service_token()}
    assert client.get(path, headers=headers).status_code == 403  # fail closed by default
    app_ctx.settings.communication_service_subjects = ["svc-communication-service"]
    response = client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["schema_version"] == 1 and body["business_date"] == "2026-11-06"
    assert body["account"]["account_id"] == str(snapshot.account_id)
    assert body["ownership"]["assigned_team_id"] == "TEAM-001"
    assert body["financial"]["dpd"] == snapshot.dpd
    assert body["ptps"] == []
    # A new authoritative cure is visible without mutating case status.
    from datetime import date

    app_ctx.clock.d = date(2026, 11, 7)
    upstream.cure(snapshot.account_id, date(2026, 11, 7))
    cured = client.get(path, headers=headers).json()
    assert cured["financial"]["dpd"] == 0
    assert cured["status"] == "OPEN"


def test_real_iam_collections_communications_workflow(client, users, make_case, iam_url, settings, tmp_path):
    """Starts a real Collections HTTP server and exercises Communications with real scoped IAM decisions."""
    import os
    import socket
    import subprocess
    import time
    from pathlib import Path

    import httpx
    import pytest
    from cryptography.fernet import Fernet

    from tests.conftest import DEMO_PASSWORD, SECRET

    root = Path(__file__).resolve().parents[4]
    service = root / "services/communication-service"
    python = service / ".venv/bin/python"
    if not python.exists():
        pytest.skip("Communications virtualenv required for cross-service scenario")
    cid, _ = make_case("TEAM-001")
    assert (
        client.post(
            f"/api/v1/cases/{cid}/assign",
            headers=users.h("supervisor001"),
            json={"assigned_user_id": str(users.uid("agent001")), "reason": "integration scenario"},
        ).status_code
        == 200
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    # Use the registered Collections service identity for IAM checks; the context endpoint explicitly trusts it for this test.
    env = {
        **os.environ,
        "DATABASE_URL": settings.database_url,
        "MIGRATION_DATABASE_URL": settings.database_url,
        "BANKING_DATABASE_URL": settings.database_url,
        "BANKING_RUN_ID": settings.banking_run_id,
        "BUSINESS_DATE_MODE": "fixed",
        "BUSINESS_AS_OF_DATE": "2026-11-06",
        "JWT_SECRET_KEY": SECRET,
        "IAM_BASE_URL": iam_url,
        "COMMUNICATION_SERVICE_SUBJECTS": "svc-collections-service",
        "INGESTION_POLL_INTERVAL_SECONDS": "0",
    }
    log = (tmp_path / "collections.log").open("w")
    proc = subprocess.Popen(
        [
            str(Path(__file__).resolve().parents[2] / ".venv/bin/python"),
            "-m",
            "uvicorn",
            "app.main:factory",
            "--factory",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=root / "services/collections-service",
        env=env,
        stdout=log,
        stderr=log,
    )
    try:
        for _ in range(100):
            try:
                if httpx.get(f"http://127.0.0.1:{port}/api/v1/health/ready", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        else:
            pytest.fail("Collections scenario server failed to start")
        env.update(
            COLLECTIONS_BASE_URL=f"http://127.0.0.1:{port}",
            SERVICE_SUBJECT="svc-collections-service",
            APP_ENV="test",
            CONTENT_ENCRYPTION_KEY=Fernet.generate_key().decode(),
            WEBHOOK_SECRET="scenario-webhook-secret-at-least-32-characters",
            CONTACT_START_HOUR="0",
            CONTACT_END_HOUR="24",
            CONTACT_DAYS="[0,1,2,3,4,5,6]",
            MAX_CONTACTS_PER_DAY="100",
            MIN_CONTACT_INTERVAL_SECONDS="0",
            SCENARIO_CASE_ID=str(cid),
            SCENARIO_PASSWORD=DEMO_PASSWORD,
        )
        response = subprocess.run([str(python), "scripts/integration_scenario.py"], cwd=service, env=env, capture_output=True, text=True, timeout=120)
        assert response.returncode == 0, response.stdout[-2000:] + response.stderr[-2000:]
        assert '"confirmed_deliveries": 2' in response.stdout
        if os.environ.get("RUN_COMMUNICATION_BROWSER") == "1":
            frontend = root / "frontend"
            import shutil

            node = Path(os.environ.get("NODE_BINARY") or shutil.which("node"))
            ports = []
            for _ in range(2):
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1", 0))
                    ports.append(sock.getsockname()[1])
            comm_port, web_port = ports
            env.update(
                IAM_ADAPTER="live",
                IAM_API_BASE_URL=iam_url,
                COLLECTIONS_API_BASE_URL=f"http://127.0.0.1:{port}",
                COMMUNICATION_API_BASE_URL=f"http://127.0.0.1:{comm_port}",
                GATEWAY_BASE_URL="",
                E2E_BASE_URL=f"http://localhost:{web_port}",
                E2E_IAM_URL=iam_url,
                E2E_CASE_ID=str(cid),
                E2E_PASSWORD=DEMO_PASSWORD,
                E2E_SCREENSHOT=os.environ.get("COMMUNICATION_E2E_SCREENSHOT", str(tmp_path / "communications.png")),
                NODE_OPTIONS="--experimental-require-module",
                PATH=str(node.parent) + os.pathsep + os.environ["PATH"],
            )
            comm_log = (tmp_path / "communication.log").open("w")
            web_log = (tmp_path / "frontend.log").open("w")
            comm = subprocess.Popen(
                [str(python), "-m", "uvicorn", "app.main:factory", "--factory", "--host", "127.0.0.1", "--port", str(comm_port)],
                cwd=service,
                env=env,
                stdout=comm_log,
                stderr=comm_log,
            )
            web = subprocess.Popen(
                [str(node), "node_modules/next/dist/bin/next", "start", "--port", str(web_port)],
                cwd=frontend,
                env=env,
                stdout=web_log,
                stderr=web_log,
            )
            try:
                for _ in range(120):
                    try:
                        if httpx.get(f"http://localhost:{web_port}/login", timeout=2).status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.25)
                browser = subprocess.run(
                    [str(node), "tests/e2e/communications-live.mjs"], cwd=frontend, env=env, capture_output=True, text=True, timeout=180
                )
                assert browser.returncode == 0, browser.stdout[-1500:] + browser.stderr[-2500:]
            finally:
                web.terminate()
                comm.terminate()
                web.wait(timeout=15)
                comm.wait(timeout=15)
                web_log.close()
                comm_log.close()

    finally:
        proc.terminate()
        proc.wait(timeout=10)
        log.close()
