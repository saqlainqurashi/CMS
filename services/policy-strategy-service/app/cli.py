"""Operational CLI.   python -m app.cli --help"""
from __future__ import annotations

import typer

from app.core.config import get_settings
from app.core.database import get_sessionmaker

app = typer.Typer(help="Policy & Strategy service operations", no_args_is_help=True)
fixtures = typer.Typer(help="SYNTHETIC development fixtures (never for production)")
app.add_typer(fixtures, name="fixtures")


@fixtures.command("load")
def fixtures_load() -> None:
    """Create synthetic strategy definitions and DRAFT demo policies (refused in production)."""
    from app import fixtures as fx

    s = get_settings()
    try:
        with get_sessionmaker()() as db:
            made = fx.load(db, s)
            db.commit()
    except PermissionError as exc:
        typer.echo(f"refused: {exc}", err=True)
        raise typer.Exit(2) from None
    typer.echo(f"loaded synthetic fixtures: {made}. They are DRAFTs flagged synthetic; submit/approve/activate them via the normal workflow.")


@app.command("check-config")
def check_config() -> None:
    """Validate configuration and fail on anything unsafe for the current APP_ENV."""
    s = get_settings()  # validators raise on unsafe production settings
    typer.echo(f"configuration OK (env={s.app_env}, schema={s.database_schema}, internal callers={len(s.internal_service_subjects)})")


@app.command("sweep")
def sweep() -> None:
    """Retire ACTIVE versions that a later-starting ACTIVE version of the same policy has already superseded (housekeeping; evaluation never needs it)."""
    from sqlalchemy import select

    from app.application.common import utcnow
    from app.core.clock import BusinessClock
    from app.infrastructure.models import PolicyVersion

    s = get_settings()
    today = BusinessClock(s.business_timezone, s.business_date_mode, s.business_as_of_date).business_date()
    n = 0
    with get_sessionmaker()() as db:
        by_policy: dict = {}
        for v in db.scalars(select(PolicyVersion).where(PolicyVersion.status == "ACTIVE").order_by(PolicyVersion.effective_from)):
            by_policy.setdefault(v.policy_id, []).append(v)
        for versions in by_policy.values():
            started = [v for v in versions if v.effective_from <= today]
            for old in started[:-1]:
                old.status, old.retired_at = "RETIRED", utcnow()
                n += 1
        db.commit()
    typer.echo(f"retired {n} superseded version(s)")


if __name__ == "__main__":
    app()
