import re
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from sqlalchemy import text

from app.api import router, service_subject
from app.core.config import get_settings
from app.core.exceptions import UpstreamUnavailable, install_handlers
from app.infrastructure.context import build_context
from app.webhooks import router as webhooks


def create_app(settings=None, ctx=None):
    settings = settings or get_settings()
    ctx = ctx or build_context(settings)

    @asynccontextmanager
    async def lifespan(app):
        yield
        if hasattr(ctx.iam, "close"):
            ctx.iam.close()
        if hasattr(ctx.collections, "http"):
            ctx.collections.http.close()
        ctx.sessions.kw["bind"].dispose()

    app = FastAPI(
        title="Communications Service",
        version="1.0.0",
        lifespan=lifespan,
        description="IAM-scoped communications. Sandbox acceptance and delivery are simulated. No live gateway configured.",
        docs_url="/docs" if settings.app_env != "production" else None,
    )
    app.state.ctx = ctx
    install_handlers(app)

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        incoming = request.headers.get("x-request-id", "")
        request.state.request_id = incoming if re.fullmatch(r"[A-Za-z0-9._-]{8,64}", incoming) else uuid.uuid4().hex
        # Body size bound applies before JSON parsing, including chunked requests.
        body = await request.body()
        if len(body) > 65536:
            from fastapi.responses import JSONResponse

            return JSONResponse(
                {"error": {"code": "payload_too_large", "message": "Request too large", "request_id": request.state.request_id}}, status_code=413
            )
        response = await call_next(request)
        if response.status_code >= 400:
            from app.service import audit

            try:
                with ctx.sessions.begin() as db:
                    audit(
                        db,
                        getattr(request.state, "actor", "unauthenticated"),
                        "request.denied",
                        "http-request",
                        request.state.request_id,
                        "api",
                        "DENIED",
                    )
            except Exception:
                # Error logging never includes customer data or credentials.
                import logging

                logging.getLogger("communication.audit").error("denial audit persistence unavailable")
        response.headers.update({"X-Request-ID": request.state.request_id, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
        return response

    @app.get("/api/v1/health/live", tags=["Health"])
    def live():
        return {"status": "ok", "provider_mode": settings.provider_mode}

    @app.get("/api/v1/health/ready", tags=["Health"])
    def ready():
        try:
            with ctx.sessions() as db:
                version = db.scalar(text("SELECT version_num FROM communication.alembic_version_communication"))
                if not version:
                    raise ValueError()
        except Exception:
            raise UpstreamUnavailable("Communications schema is not ready") from None
        return {"status": "ready", "provider_mode": settings.provider_mode}

    @app.post("/api/v1/internal/messages/dispatch", tags=["Internal"])
    def dispatch(source=Depends(service_subject)):
        from app.worker import process_pending

        return {"processed": process_pending(ctx, limit=10), "simulated": True}

    app.include_router(router, prefix="/api/v1")
    app.include_router(webhooks, prefix="/api/v1")
    return app


def factory():
    return create_app()
