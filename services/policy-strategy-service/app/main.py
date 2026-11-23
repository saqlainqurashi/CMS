from __future__ import annotations

import logging
import re
import time
import uuid
from collections import Counter

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import internal
from app.api.v1 import health, policies, reference, simulations, strategies
from app.application.common import AppContext
from app.core.clock import BusinessClock, Clock
from app.core.config import Settings, get_settings
from app.core.exceptions import install_handlers
from app.core.logging import configure_logging
from app.core.security import TokenService, build_token_service
from app.infrastructure.iam.client import IamClient

_RID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
log = logging.getLogger("policy.http")

TAGS = [
    {"name": "Policies", "description": "Governed policy lifecycle: DRAFT -> SUBMITTED -> APPROVED -> ACTIVE -> RETIRED (maker-checker)."},
    {"name": "Strategies", "description": "Deterministic, explainable strategy evaluation against the active policy."},
    {"name": "Simulations", "description": "Dry-run a stored policy version against synthetic cases; compare versions."},
    {"name": "Internal", "description": "Service-to-service evaluation/resolution. Not exposed through the gateway."},
    {"name": "Health", "description": "Probes."},
]


class Metrics:
    """Tiny in-process counters (exposed to allow-listed service callers only)."""

    def __init__(self) -> None:
        self.requests: Counter[str] = Counter()
        self.started = time.time()


def build_context(settings: Settings, *, clock: Clock | None = None, iam: IamClient | None = None, tokens: TokenService | None = None) -> AppContext:
    clock = clock or BusinessClock(settings.business_timezone, settings.business_date_mode, settings.business_as_of_date)
    if iam is None:
        iam = IamClient(settings.iam_base_url, tokens or build_token_service(settings), settings.iam_timeout_seconds)
    return AppContext(settings=settings, clock=clock, iam=iam)


def create_app(settings: Settings | None = None, *, ctx: AppContext | None = None, tokens: TokenService | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging()
    app = FastAPI(
        title="Policy & Strategy Service", version="0.1.0",
        description="Governed collection policies and a deterministic strategy engine. Authentication: IAM access token. IAM decides who may "
                    "act; maker-checker is enforced here. Decisions are advisory unless an integration contract says otherwise.",
        openapi_tags=TAGS, docs_url="/docs" if settings.docs_enabled else None, redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None)
    app.state.tokens = tokens or build_token_service(settings)
    app.state.ctx = ctx or build_context(settings, tokens=app.state.tokens)
    app.state.metrics = Metrics()
    install_handlers(app)

    if settings.cors_allowed_origins:
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_allowed_origins, allow_credentials=False,
                           allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type", "X-Request-ID"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        incoming = request.headers.get("x-request-id", "")
        request.state.request_id = incoming if _RID.match(incoming) else uuid.uuid4().hex
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > settings.max_request_bytes:
            return JSONResponse({"error": {"code": "payload_too_large", "message": "Request body is too large",
                                           "request_id": request.state.request_id}}, status_code=413)
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        app.state.metrics.requests[f"{request.method} {response.status_code // 100}xx"] += 1
        log.info("request_id=%s method=%s path=%s status=%s duration_ms=%.1f", request.state.request_id, request.method, request.url.path,
                 response.status_code, (time.perf_counter() - started) * 1000)  # path only: never query strings, headers or bodies
        return response

    app.include_router(health.router, prefix="/api/v1")
    for r in (policies.router, strategies.router, simulations.router, reference.router):
        app.include_router(r, prefix="/api/v1")
    if settings.internal_service_subjects:  # the internal API only exists when at least one service identity is allow-listed
        app.include_router(internal.router, prefix="/api")
    return app


def factory() -> FastAPI:
    """uvicorn app.main:factory --factory"""
    return create_app()
