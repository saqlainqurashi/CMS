from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import cases, communication_context, health, items, integration
from app.application.common import AppContext
from app.core.clock import BusinessClock, Clock
from app.core.config import Settings, get_settings
from app.core.database import get_banking_engine, get_sessionmaker
from app.core.exceptions import install_handlers
from app.core.logging import configure_logging
from app.core.security import TokenService, build_token_service
from app.domain.policy import CollectionPolicy
from app.infrastructure.banking.base import BankingDataAdapter
from app.infrastructure.banking.postgres import PostgresBankingAdapter
from app.infrastructure.iam.client import IamClient
from app.infrastructure.policy.client import PolicyStrategyClient

_RID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
log = logging.getLogger("collections.http")

TAGS = [
    {"name": "Cases", "description": "Collection cases: work queues, details, assignment, lifecycle."},
    {"name": "Promises to Pay", "description": "PTP maintenance. Outcomes are derived from authoritative posted payments."},
    {"name": "Tasks", "description": "Follow-up tasks."},
    {"name": "Dashboard", "description": "Operational summary scoped to what the caller may read."},
    {"name": "Health", "description": "Probes and ingestion counters."},
]


def build_context(settings: Settings, *, banking: BankingDataAdapter | None = None, clock: Clock | None = None, iam: IamClient | None = None,
                  tokens: TokenService | None = None) -> AppContext:
    injected = banking is not None
    postgres_banking = banking if hasattr(banking, "product_catalog") else None
    banking = banking or PostgresBankingAdapter(get_banking_engine(), schema=settings.banking_schema, run_id=settings.banking_run_id,
                                               timezone=settings.business_timezone)
    postgres_banking = postgres_banking or (banking if hasattr(banking, "product_catalog") else None)
    if postgres_banking is not None:
        from app.schemas.cases import set_product_catalog

        set_product_catalog(postgres_banking.product_catalog)
    if settings.delinquency_service_base_url and not injected:
        from app.infrastructure.banking.overlay import DelinquencyOverlayAdapter

        banking = DelinquencyOverlayAdapter(banking, settings.delinquency_service_base_url, tokens or build_token_service(settings),
                                            prefix=settings.delinquency_service_account_prefix,
                                            timeout=settings.delinquency_service_timeout_seconds)
    clock = clock or BusinessClock(settings.business_timezone, settings.business_date_mode, settings.business_as_of_date,
                                   latest_seed_date=banking.latest_as_of_date)
    if iam is None:
        iam = IamClient(settings.iam_base_url, tokens or build_token_service(settings), settings.iam_timeout_seconds)
    policy_client = None
    if settings.policy_service_mode != "off":
        policy_client = PolicyStrategyClient(settings.policy_service_base_url, tokens or build_token_service(settings),
                                             timeout=settings.policy_service_timeout_seconds, retries=settings.policy_service_retries)
    bank_client = None
    if settings.demo_payments_available and settings.simulator_service_base_url:
        from app.infrastructure.bank.simulator import SimulatorBankClient

        bank_client = SimulatorBankClient(settings.simulator_service_base_url, tokens or build_token_service(settings),
                                          settings.simulator_service_timeout_seconds)
    return AppContext(settings=settings, policy=CollectionPolicy.from_settings(settings), clock=clock, banking=banking, iam=iam,
                      policy_client=policy_client, bank_client=bank_client)


def create_app(settings: Settings | None = None, *, ctx: AppContext | None = None, tokens: TokenService | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = None
        if settings.ingestion_poll_interval_seconds > 0:
            from app.infrastructure.events import ingestor

            async def loop():
                while True:
                    try:
                        await asyncio.to_thread(ingestor.poll, get_sessionmaker(), app.state.ctx)
                    except Exception as exc:  # the poller must never die silently, nor take the API down
                        logging.getLogger("collections.ingestion").warning("poll cycle failed: %s", type(exc).__name__)
                    await asyncio.sleep(settings.ingestion_poll_interval_seconds)

            task = asyncio.create_task(loop())
        yield
        if task:
            task.cancel()

    app = FastAPI(
        title="Collections Service", version="0.1.0",
        description="Collection cases for the Bank Collection Management System. Authentication: IAM access token. IAM decides who may "
                    "act; the banking system is authoritative for balances, payments and DPD; this service owns the case lifecycle.",
        openapi_tags=TAGS, docs_url="/docs" if settings.docs_enabled else None, redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None, lifespan=lifespan)
    app.state.tokens = tokens or build_token_service(settings)
    app.state.ctx = ctx or build_context(settings, tokens=app.state.tokens)
    install_handlers(app)

    if settings.cors_allowed_origins:
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_allowed_origins, allow_credentials=False,
                           allow_methods=["GET", "POST", "PATCH"], allow_headers=["Authorization", "Content-Type", "X-Request-ID"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        incoming = request.headers.get("x-request-id", "")
        request.state.request_id = incoming if _RID.match(incoming) else uuid.uuid4().hex
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        log.info("request_id=%s method=%s path=%s status=%s duration_ms=%.1f", request.state.request_id, request.method, request.url.path,
                 response.status_code, (time.perf_counter() - started) * 1000)  # path only: never query strings or headers
        return response

    for r in (communication_context.router, integration.router, cases.router, items.ptps, items.tasks, items.dashboard, health.router):
        app.include_router(r, prefix="/api/v1")
    return app


def factory() -> FastAPI:
    """uvicorn app.main:factory --factory"""
    return create_app()
