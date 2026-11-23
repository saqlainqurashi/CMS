"""Operations CLI:  python -m app.cli --help

    migrate                    apply Alembic migrations to the `collections` schema
    routing seed-dev           install the DEVELOPMENT team-routing rules (maps banking branches to the seeded IAM teams)
    events poll                consume new banking-event deliveries up to the business as-of date
    events replay              rewind the consumer and re-process everything (duplicates are deduplicated)
    events retry-failed        retry events whose processing failed
    events status              show consumer counters
    scan                       open cases for every currently-eligible account that has none (snapshot discovery)
    assign-unassigned          give every active, team-routed case that has no owner to its team's least-loaded agent
    reconcile                  refresh every active case from the authoritative banking state (also re-evaluates PTPs)
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import typer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_engine, get_sessionmaker

cli = typer.Typer(no_args_is_help=True, help="Collections service operations")
events_cli = typer.Typer(no_args_is_help=True, help="Banking-event ingestion")
routing_cli = typer.Typer(no_args_is_help=True, help="Team routing rules")
cli.add_typer(events_cli, name="events")
cli.add_typer(routing_cli, name="routing")

# DEVELOPMENT routing: banking branches are synthetic (SYN-001..), IAM teams are the seeded demo teams (see data_seed/seed/identity/teams.py).
DEV_ROUTES = [  # (priority, city, product_category, team, branch, region, description)
    (10, "Karachi", None, "TEAM-001", "BR-001", "REG-SOUTH", "Karachi accounts -> Karachi early bucket"),
    (20, "Hyderabad", None, "TEAM-001", "BR-001", "REG-SOUTH", "Sindh accounts -> Karachi early bucket"),
    (30, "Sukkur", None, "TEAM-001", "BR-001", "REG-SOUTH", "Sindh accounts -> Karachi early bucket"),
    (40, "Islamabad", "CREDIT_CARD", "TEAM-003", "BR-003", "REG-NORTH", "Islamabad cards -> cards collections"),
    (50, "Lahore", None, "TEAM-002", "BR-002", "REG-NORTH", "Lahore accounts -> Lahore early bucket"),
    (60, "Rawalpindi", None, "TEAM-002", "BR-002", "REG-NORTH", "Punjab accounts -> Lahore early bucket"),
    (70, "Faisalabad", None, "TEAM-002", "BR-002", "REG-NORTH", "Punjab accounts -> Lahore early bucket"),
    (80, "Multan", None, "TEAM-002", "BR-002", "REG-NORTH", "Punjab accounts -> Lahore early bucket"),
    (90, None, "CREDIT_CARD", "TEAM-003", "BR-003", "REG-NORTH", "All other cards -> cards collections"),
    (1000, None, None, "TEAM-002", "BR-002", "REG-NORTH", "Default route (development)"),
]


def _ctx():
    from app.main import build_context

    return build_context(get_settings())


@cli.command()
def migrate(revision: str = "head") -> None:
    """Apply migrations (uses MIGRATION_DATABASE_URL when set)."""
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(cfg, revision)
    typer.echo("migrated")


@routing_cli.command("seed-dev")
def routing_seed_dev() -> None:
    """Idempotent: (re)creates the development routing rules."""
    from app.infrastructure.models import TeamRoutingRule

    with Session(get_engine()) as db:
        existing = {r.priority: r for r in db.scalars(select(TeamRoutingRule))}
        for prio, city, cat, team, branch, region, desc in DEV_ROUTES:
            row = existing.get(prio) or TeamRoutingRule(priority=prio)
            row.city, row.product_category, row.team_id, row.branch_id, row.region_id, row.description = city, cat, team, branch, region, desc
            row.is_active = True
            db.add(row)
        db.commit()
    typer.echo(f"{len(DEV_ROUTES)} routing rules installed (development assumptions)")


def _asof(as_of: str | None) -> date | None:
    return date.fromisoformat(as_of) if as_of else None


@events_cli.command("poll")
def events_poll(as_of: str | None = typer.Option(None, help="Business date YYYY-MM-DD (default: configured business date)"),
                max_batches: int | None = None) -> None:
    from app.infrastructure.events import ingestor

    res = ingestor.poll(get_sessionmaker(), _ctx(), as_of=_asof(as_of), max_batches=max_batches)
    typer.echo(json.dumps(res.as_dict()))


@events_cli.command("replay")
def events_replay(as_of: str | None = None) -> None:
    from app.infrastructure.events import ingestor

    ctx = _ctx()
    ingestor.reset_cursor(get_sessionmaker(), ctx)
    typer.echo(json.dumps(ingestor.poll(get_sessionmaker(), ctx, as_of=_asof(as_of)).as_dict()))


@events_cli.command("retry-failed")
def events_retry(as_of: str | None = None) -> None:
    from app.infrastructure.events import ingestor

    typer.echo(json.dumps(ingestor.retry_failed(get_sessionmaker(), _ctx(), as_of=_asof(as_of)).as_dict()))


@events_cli.command("status")
def events_status() -> None:
    from app.infrastructure.events import ingestor

    typer.echo(json.dumps(ingestor.stats(get_sessionmaker(), _ctx()), indent=2))


@cli.command()
def scan(as_of: str | None = None) -> None:
    from app.infrastructure.events import ingestor

    typer.echo(json.dumps(ingestor.scan_eligible(get_sessionmaker(), _ctx(), as_of=_asof(as_of)).as_dict()))


@cli.command("assign-unassigned")
def assign_unassigned() -> None:
    """Backfill: auto-assign cases that were routed to a team but have no owner (created before auto-assignment, or while IAM was down)."""
    from app.application import assignment_service
    from app.application.common import RequestCtx
    from app.domain.enums import ACTIVE_STATUSES, ActorType
    from app.infrastructure.models import CollectionCase

    app, factory = _ctx(), get_sessionmaker()
    ctx = RequestCtx(ActorType.SYSTEM, None, "auto-assign-backfill", None)
    with factory() as db:
        ids = db.scalars(select(CollectionCase.case_id).where(CollectionCase.assigned_user_id.is_(None), CollectionCase.assigned_team_id.is_not(None),
                                                             CollectionCase.status.in_([s.value for s in ACTIVE_STATUSES]))
                         .order_by(CollectionCase.opened_at)).all()
    done = skipped = 0
    for cid in ids:
        with factory() as db:
            case = db.get(CollectionCase, cid, with_for_update=True)
            if case is not None and assignment_service.auto_assign_case(db, app, case, ctx):
                db.commit()
                done += 1
            else:
                db.rollback()
                skipped += 1
    typer.echo(json.dumps({"unassigned": len(ids), "assigned": done, "left_for_supervisor": skipped}))


@cli.command()
def reconcile(as_of: str | None = None) -> None:
    """Refresh all ACTIVE cases from upstream (financials, PTP outcomes, cure detection)."""
    from app.application import case_service
    from app.infrastructure.events.ingestor import SYSTEM_CTX
    from app.infrastructure.models import CollectionCase

    ctx, n, closed = _ctx(), 0, 0
    with get_sessionmaker()() as db:
        ids = list(db.scalars(select(CollectionCase.case_id).where(CollectionCase.status != "CLOSED")))
    for cid in ids:
        with get_sessionmaker()() as db:
            case = case_service.get_case(db, cid, lock=True)
            r = case_service.reconcile_case(db, ctx, case, SYSTEM_CTX, as_of=_asof(as_of))
            db.commit()
            n += 1
            closed += bool(r["closed"])
    typer.echo(json.dumps({"reconciled": n, "closed": closed}))


if __name__ == "__main__":
    cli()
