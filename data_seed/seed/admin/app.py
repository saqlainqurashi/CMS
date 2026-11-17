"""Seed-admin API: lets an authorised super administrator run the data seeder from the web UI.

    uvicorn seed.admin.app:app --port 8005        (from data_seed, with `pip install -e ".[admin]"`)

Security model: the IAM access token (HS256, issuer/audience bank-cms-iam) is verified here, then IAM itself is asked
what the user may do; `platform.seed.manage` is required for every route except /health. The service refuses to
start jobs unless APP_ENV is development or test. Callers pick an allow-listed action; they never supply a command.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

import jwt
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from seed.admin.jobs import ACTIONS, Busy, JobError, JobManager, expected_run_id
from seed.config import PROJECT_ROOT, _read_env_file

PERMISSION = "platform.seed.manage"
STACK_ENV = _read_env_file(PROJECT_ROOT.parent / ".env")
ENVS = {"development", "test"}


def _setting(name: str, default: str = "") -> str:
    return os.environ.get(name) or STACK_ENV.get(name, default)


def _iam_url() -> str:
    return (_setting("SEED_ADMIN_IAM_BASE_URL") or f"http://localhost:{_setting('IAM_PORT', '8000')}").rstrip("/")


app = FastAPI(title="Seed admin", docs_url=None, redoc_url=None, openapi_url=None)
manager = JobManager()
bearer = HTTPBearer(auto_error=False)


def caller(credential: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
    secret = _setting("JWT_SECRET_KEY")
    if not secret:
        raise HTTPException(503, "JWT_SECRET_KEY is not configured")
    if credential is None:
        raise HTTPException(401, "Authentication required")
    try:
        claims = jwt.decode(credential.credentials, secret, algorithms=["HS256"], audience="bank-cms-iam",
                            issuer="bank-cms-iam", leeway=30, options={"require": ["exp", "iss", "aud", "sub"]})
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token") from None
    req = urllib.request.Request(f"{_iam_url()}/api/v1/me/permissions",
                                 headers={"Authorization": f"Bearer {credential.credentials}"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 - fixed, configured base URL
            body = json.load(resp)
    except urllib.error.HTTPError as exc:
        raise HTTPException(401 if exc.code == 401 else 403, "Access denied") from None
    except Exception:  # noqa: BLE001
        raise HTTPException(503, "Authorization service is unavailable") from None
    if PERMISSION not in {p.get("code") for p in body.get("permissions", [])}:
        raise HTTPException(403, "Insufficient permissions")
    return str(claims["sub"])


class JobRequest(BaseModel):
    action: str = Field(max_length=32)
    params: dict = Field(default_factory=dict)


@app.exception_handler(HTTPException)
async def _http(_: Request, exc: HTTPException):
    return JSONResponse({"message": exc.detail}, status_code=exc.status_code)


@app.get("/health")
def health():
    return {"status": "ok", "app_env": _setting("APP_ENV", "unknown")}


@app.get("/api/v1/seed/config")
def config(_: str = Depends(caller)):
    """What the running services are configured to serve, so the UI can pre-select matching data and warn about mismatches."""
    return {"expected_run_id": expected_run_id() or None}


@app.get("/api/v1/seed/jobs")
def list_jobs(_: str = Depends(caller)):
    return {"items": [j.public(with_log=False) for j in manager.list()]}


@app.get("/api/v1/seed/jobs/{job_id}")
def get_job(job_id: str, _: str = Depends(caller)):
    job = manager.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job.public()


@app.post("/api/v1/seed/jobs", status_code=202)
def start_job(body: JobRequest, subject: str = Depends(caller)):
    if _setting("APP_ENV").lower() not in ENVS:
        raise HTTPException(403, f"Seeding is only allowed when APP_ENV is one of {sorted(ENVS)}")
    if body.action not in ACTIONS:
        raise HTTPException(422, f"Unknown action {body.action!r}")
    try:
        params = {**body.params, "keep_subject": subject} if body.action == "clear_database" else body.params  # the caller is always the user kept
        return manager.start(body.action, params, subject).public()
    except JobError as exc:
        raise HTTPException(422, str(exc)) from None
    except Busy as exc:
        raise HTTPException(409, str(exc)) from None


@app.get("/api/v1/seed/runs")
def list_runs(_: str = Depends(caller)):
    from seed.ingestion import loader  # local import: keeps /health usable without DB configuration
    from seed.database import get_engine

    try:
        eng = get_engine()
        with loader.connect(eng.url) as conn:
            rows = conn.execute("SELECT run_id, status, seed, as_of_date, created_at FROM seed_runs ORDER BY created_at DESC").fetchall()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(503, f"Seed database is unavailable ({type(exc).__name__})") from None
    return {"items": [{"run_id": r[0], "status": r[1], "seed": r[2], "as_of_date": str(r[3]), "created_at": r[4].isoformat()} for r in rows]}
