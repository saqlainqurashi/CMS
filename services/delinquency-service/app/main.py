import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.api.routes import router
from app.application.reconciliation import Reconciler
from app.core.config import Settings, get_settings
from app.core.exceptions import install_handlers
from app.core.security import TokenService
from app.infrastructure.banking.postgres import PostgresBankingAdapter
from app.infrastructure.iam.client import IamClient

log = logging.getLogger("delinquency.http")


def create_app(settings: Settings, *, factory=None, banking=None, iam=None):
    engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=10, max_overflow=10)
    upstream = create_engine(settings.banking_database_url, pool_pre_ping=True)
    sessions = factory or sessionmaker(engine)
    adapter = banking or PostgresBankingAdapter(upstream, settings)
    tokens = TokenService(
        settings.jwt_secret_key, settings.token_leeway_seconds, settings.service_subject, settings.service_token_ttl_seconds
    )
    iam_client = iam or IamClient(settings.iam_base_url, tokens)

    @asynccontextmanager
    async def lifespan(app):
        yield
        engine.dispose()
        upstream.dispose()
        iam_client.close()

    app = FastAPI(
        title="Delinquency Management",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.app_env != "production" else None,
        redoc_url=None,
    )
    for key, value in dict(
        settings=settings,
        factory=sessions,
        banking=adapter,
        tokens=tokens,
        iam=iam_client,
        reconciler=Reconciler(sessions, adapter, settings),
    ).items():
        setattr(app.state, key, value)
    install_handlers(app)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        # Generated internally: untrusted correlation headers never reach audit/log fields.
        request.state.request_id = str(uuid4())
        started = time.monotonic()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"
        log.info(
            '{"request_id":"%s","method":"%s","status":%d,"duration_ms":%.2f}',
            request.state.request_id,
            request.method,
            response.status_code,
            (time.monotonic() - started) * 1000,
        )
        return response

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        try:
            with sessions() as db:
                db.execute(text("SELECT 1 FROM delinquency.account_delinquency_state LIMIT 1"))
            adapter.ping()
            # IAM identity check availability (does not grant business-data access).
            response = iam_client._call("GET", "/api/v1/health/ready", token=tokens.service_token())
            if response.status_code != 200:
                raise RuntimeError("IAM unavailable")
        except Exception:
            return JSONResponse({"status": "not_ready"}, status_code=503)
        return {"status": "ready", "mode": settings.mode, "source_context": settings.context}

    app.include_router(router)
    return app


def factory():
    logging.basicConfig(level=logging.INFO)
    return create_app(get_settings())
