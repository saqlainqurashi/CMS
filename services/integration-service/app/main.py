"""Monitor API (read-mostly): where is each banking event in the journey? Authenticated + permission checked via IAM (fail closed)."""
from __future__ import annotations

import logging

import httpx
import jwt
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import create_engine, text

from app.config import Settings, get_settings
from app.kafka_io import broker_reachable
from app.store import Store

log = logging.getLogger("integration.api")
bearer = HTTPBearer(auto_error=False)
STAGES = ["COMMITTED", "PUBLISHED", "DELINQUENCY_PROCESSED", "COLLECTIONS_PROCESSED"]


def caller(request: Request, credential: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
    if credential is None:
        raise HTTPException(401, "Authentication required")
    s: Settings = request.app.state.settings
    try:
        claims = jwt.decode(credential.credentials, s.jwt_secret_key, algorithms=["HS256"], audience="bank-cms-iam", issuer="bank-cms-iam", leeway=30,
                            options={"require": ["exp", "iss", "aud", "sub"]})
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token") from None
    try:
        resp = request.app.state.iam.get(f"{s.iam_base_url.rstrip('/')}/api/v1/me/permissions", headers={"Authorization": f"Bearer {credential.credentials}"})
    except httpx.HTTPError:
        raise HTTPException(503, "Authorization service is unavailable") from None
    if resp.status_code in (401, 403):
        raise HTTPException(resp.status_code, "Access denied")
    if resp.status_code != 200:
        raise HTTPException(503, "Authorization service is unavailable")
    try:
        codes = {p["code"] for p in resp.json()["permissions"]}
    except (KeyError, TypeError, ValueError):
        raise HTTPException(503, "Authorization service returned an invalid response") from None
    if s.permission not in codes:
        raise HTTPException(403, "Insufficient permissions")
    return str(claims["sub"])


def create_app(settings: Settings | None = None, *, store: Store | None = None, banking=None, iam_client=None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="Integration Service", version="0.1.0", docs_url="/docs" if settings.app_env == "development" else None, redoc_url=None,
                  openapi_url="/openapi.json" if settings.app_env == "development" else None)
    app.state.settings = settings
    app.state.store = store or Store(create_engine(settings.database_url, pool_pre_ping=True))
    app.state.banking = banking or create_engine(settings.banking_database_url, pool_pre_ping=True)
    app.state.iam = iam_client or httpx.Client(timeout=3.0, follow_redirects=False)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        log.exception("unhandled error")
        return JSONResponse({"message": "Internal error"}, status_code=500)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        with app.state.store.engine.connect() as c:
            c.execute(text("SELECT 1"))
        return {"status": "ready", "kafka": broker_reachable(settings.kafka_bootstrap)}

    @app.get("/api/v1/integration/status")
    def status(_: str = Depends(caller)):
        st: Store = app.state.store
        cursor_ts, cursor_id = st.relay_cursor()
        with app.state.banking.connect() as c:
            awaiting = c.scalar(text(f"""SELECT count(*) FROM {settings.banking_schema}.banking_events e JOIN {settings.banking_schema}.accounts a ON a.account_id=e.account_id
                                        WHERE a.run_id=:r AND e.source_system=:s AND (e.recorded_at, e.event_id) > (:t,:i)"""),  # noqa: S608
                                dict(r=settings.run_id, s=settings.source_system, t=cursor_ts, i=cursor_id))
        return {**st.summary(), "awaiting_publish": awaiting, "kafka_reachable": broker_reachable(settings.kafka_bootstrap),
                "topics": {"banking": settings.topic_banking, "delinquency": settings.topic_delinquency, "dead_letter": settings.topic_dlq},
                "stages": STAGES}

    @app.get("/api/v1/integration/flow")
    def flows(_: str = Depends(caller), status: str | None = Query(None, pattern="^[A-Z_]{3,24}$"), account_id: str | None = Query(None, max_length=40),
              limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
        if account_id:
            import uuid

            try:
                uuid.UUID(account_id)
            except ValueError:
                raise HTTPException(422, "account_id must be a UUID") from None
        return app.state.store.flows(status=status, account_id=account_id, limit=limit, offset=offset)

    @app.get("/api/v1/integration/flow/{event_id}")
    def flow(event_id: str, _: str = Depends(caller)):
        row = app.state.store.flow(event_id)
        if not row:
            raise HTTPException(404, "Event not found")
        return row

    @app.post("/api/v1/integration/flow/{event_id}/retry")
    def retry(event_id: str, _: str = Depends(caller)):
        """Re-publish a FAILED / DEAD_LETTERED event from the committed banking record. Consumers deduplicate, so this is always safe."""
        if not app.state.store.retryable(event_id):
            raise HTTPException(409, "Only FAILED or DEAD_LETTERED events can be retried")
        with app.state.banking.connect() as c:
            row = c.execute(text(f"SELECT * FROM {settings.banking_schema}.banking_events WHERE event_id=:e"), dict(e=event_id)).mappings().first()  # noqa: S608
        if not row:
            raise HTTPException(404, "Banking event not found")
        from app.contracts import InvalidEvent, encode, normalise
        from app.kafka_io import KafkaPublishError, Publisher

        try:
            env = normalise(dict(row))
        except InvalidEvent as exc:
            raise HTTPException(422, f"Event is invalid and cannot be published: {exc}") from None
        try:
            result = Publisher(settings.kafka_bootstrap).publish(settings.topic_banking, str(env.account_id), encode(env), {"event_type": env.event_type})
        except KafkaPublishError:
            raise HTTPException(503, "Kafka is unavailable") from None
        app.state.store.mark_published(env, result.partition, result.offset, row["account_number"])
        return {"status": "re-published"}

    @app.get("/api/v1/integration/accounts/{account_id}/delinquency")
    def account_delinquency(account_id: str, _: str = Depends(caller)):
        """Delinquency's CURRENT derived state for one account (read through its internal API; the integration service stores none of it)."""
        import uuid

        from app.http import Permanent, ServiceClient, Transient

        try:
            uuid.UUID(account_id)
        except ValueError:
            raise HTTPException(422, "account_id must be a UUID") from None
        client = ServiceClient(settings.delinquency_base_url, settings.jwt_secret_key, settings.service_subject, settings.http_timeout_seconds)
        try:
            return {"state": client.request("GET", f"/api/v1/internal/delinquency/accounts/{account_id}").json()}
        except Permanent as exc:
            if "404" in str(exc):
                return {"state": None}  # not evaluated yet
            raise HTTPException(502, "Delinquency Service rejected the request") from None
        except Transient:
            raise HTTPException(503, "Delinquency Service is unavailable") from None

    @app.get("/api/v1/integration/accounts/{account_id}/cms-activity")
    def account_cms_activity(account_id: str, _: str = Depends(caller)):
        """What the CMS (Collections) did for one account: case, assignment, contacts, promises to pay and balance refreshes. Read through
        Collections' internal API; the integration service stores none of it."""
        import uuid

        from app.http import Permanent, ServiceClient, Transient

        try:
            uuid.UUID(account_id)
        except ValueError:
            raise HTTPException(422, "account_id must be a UUID") from None
        client = ServiceClient(settings.collections_base_url, settings.jwt_secret_key, settings.service_subject, settings.http_timeout_seconds)
        try:
            return client.request("GET", f"/api/v1/internal/accounts/{account_id}/activity").json()
        except Permanent:
            raise HTTPException(502, "Collections Service rejected the request") from None
        except Transient:
            raise HTTPException(503, "Collections Service is unavailable") from None

    @app.get("/api/v1/integration/delinquency-events")
    def delinquency_events(_: str = Depends(caller), limit: int = Query(25, ge=1, le=100)):
        return {"items": app.state.store.delinquency_events(limit)}

    return app


def factory() -> FastAPI:
    logging.basicConfig(level=logging.INFO)
    return create_app()
