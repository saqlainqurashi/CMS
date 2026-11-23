from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_app_ctx
from app.application.common import AppContext
from app.core.database import get_db, get_sessionmaker
from app.infrastructure.events import ingestor

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("/live", summary="Liveness probe")
def live():
    return {"status": "ok"}


@router.get("/ready", summary="Readiness: own schema migrated, banking source readable, IAM reachable")
def ready(response: Response, request: Request, db: Session = Depends(get_db), app: AppContext = Depends(get_app_ctx)):
    checks = {}
    try:
        db.execute(text("SELECT 1 FROM alembic_version_collections LIMIT 1")).first()
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "unavailable"
    checks["banking_source"] = "ok" if app.banking.ping() else "unavailable"
    try:
        checks["iam"] = "ok" if app.iam is not None and app.iam._http.get("/api/v1/health/live").status_code == 200 else "unavailable"
    except Exception:
        checks["iam"] = "unavailable"
    ok = all(v == "ok" for v in checks.values())
    if not ok:
        response.status_code = 503
    return {"status": "ready" if ok else "unavailable", "checks": checks}


@router.get("/ingestion", summary="Event-ingestion counters (aggregate numbers only)")
def ingestion(app: AppContext = Depends(get_app_ctx)):
    return ingestor.stats(get_sessionmaker(), app)


@router.get("/policy", summary="Policy integration mode and legacy-fallback counters (observability)")
def policy_integration(app: AppContext = Depends(get_app_ctx)):
    from app.application import policy_gateway

    return {"mode": policy_gateway.mode(app), "legacy_fallback_enabled": app.settings.policy_legacy_fallback,
            "legacy_fallback_uses": dict(policy_gateway.FALLBACK_USES)}
