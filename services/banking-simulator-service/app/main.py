from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text

from app.api import router
from app.config import Settings, get_settings
from app.service import SimError, Simulator

log = logging.getLogger("simulator")


def create_app(settings: Settings | None = None, *, engine=None, iam_client: httpx.Client | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = engine or create_engine(settings.database_url, pool_pre_ping=True)
    sim = Simulator(engine, settings.run_id, min_dpd=settings.collection_min_dpd, min_overdue=settings.collection_min_overdue,
                    auto_assign_min_dpd=settings.auto_assign_min_dpd, auto_assign_enabled=settings.auto_assign_enabled)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = None
        try:  # make sure the product catalogue exists (idempotent; never blocks start-up)
            added = await asyncio.to_thread(sim.ensure_default_products)
            if added:
                log.info("added %d catalogue product(s): %s", len(added), ", ".join(added))
        except Exception as exc:
            log.warning("catalogue products not ensured: %s", type(exc).__name__)
        if settings.auto_advance_seconds > 0:  # scheduled mode: one simulated day per interval

            async def loop():
                while True:
                    await asyncio.sleep(settings.auto_advance_seconds)
                    try:
                        await asyncio.to_thread(sim.advance, days=1, to_date=None, actor="scheduler", action="date.scheduled_advance")
                    except Exception as exc:  # never die silently, never take the API down
                        log.warning("scheduled advance failed: %s", type(exc).__name__)

            task = asyncio.create_task(loop())
        yield
        if task:
            task.cancel()

    app = FastAPI(title="Banking Simulator (development/demo only)", version="0.1.0", lifespan=lifespan,
                  docs_url=None if settings.app_env != "development" else "/docs", redoc_url=None, openapi_url=None if settings.app_env != "development" else "/openapi.json")
    app.state.settings, app.state.sim = settings, sim
    app.state.iam = iam_client or httpx.Client(timeout=3.0, follow_redirects=False)

    @app.exception_handler(SimError)
    async def _sim_error(_: Request, exc: SimError):
        return JSONResponse({"message": str(exc)}, status_code=exc.status)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        log.exception("unhandled error")
        return JSONResponse({"message": "Internal error"}, status_code=500)

    @app.get("/health")
    def health():
        return {"status": "ok", "app_env": settings.app_env}

    @app.get("/ready")
    def ready():
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ready"}

    app.include_router(router)
    return app


def factory() -> FastAPI:
    logging.basicConfig(level=logging.INFO)
    return create_app()
