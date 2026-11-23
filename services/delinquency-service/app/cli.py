"""Trusted host-operator commands. Network operations remain behind restricted service identities."""

import json
import time
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

import typer
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import sessionmaker

from app.application.reconciliation import Reconciler, now
from app.core.config import get_settings
from app.core.security import TokenService
from app.infrastructure import models as m
from app.infrastructure.banking.postgres import PostgresBankingAdapter
from app.schemas.contracts import Evaluation

cli = typer.Typer(no_args_is_help=True)


def context():
    cfg = get_settings()
    engine = create_engine(cfg.database_url, pool_pre_ping=True)
    upstream = create_engine(cfg.banking_database_url, pool_pre_ping=True)
    factory = sessionmaker(engine)
    return cfg, engine, upstream, factory, Reconciler(factory, PostgresBankingAdapter(upstream, cfg), cfg)


@cli.command()
def sync(business_date: str, batch_size: int = typer.Option(200, min=1, max=1000)):
    """Snapshot/backfill all accounts on one EXPLICIT synthetic business date, keyset-paged."""
    cfg, engine, upstream, factory, worker = context()
    evaluation = Evaluation(business_date=date.fromisoformat(business_date))
    after = None
    succeeded = failed = 0
    try:
        while True:
            ids = worker.banking.accounts(evaluation, after, batch_size)
            for account in ids:
                try:
                    worker.reconcile(account, evaluation, str(uuid4()))
                    succeeded += 1
                except Exception as exc:
                    failed += 1
                    typer.echo(json.dumps({"account_id": str(account), "error_code": type(exc).__name__}))
            if len(ids) < batch_size:
                break
            after = ids[-1]
        typer.echo(json.dumps({"completed": succeeded, "failed": failed, "business_date": business_date}))
        if failed:
            raise typer.Exit(1)
    finally:
        engine.dispose()
        upstream.dispose()


@cli.command()
def poll(business_date: str, follow: bool = False, interval: int = typer.Option(5, min=1, max=60)):
    """Durable delivery-order polling with inbox retries and a checkpoint; never advances the business date implicitly."""
    cfg, engine, upstream, factory, worker = context()
    evaluation = Evaluation(business_date=date.fromisoformat(business_date))
    try:
        while True:
            result = worker.ingest(evaluation, 500, str(uuid4()))
            typer.echo(json.dumps(result))
            if not result["has_more"]:
                if not follow:
                    break
                time.sleep(interval)
    finally:
        engine.dispose()
        upstream.dispose()


@cli.command()
def service_token(subject: str, purpose: str):
    """Mint a short-lived local service token for a configured identity/purpose (prints a credential)."""
    cfg = get_settings()
    if purpose not in cfg.internal_identities.get(subject, []):
        raise typer.BadParameter("Subject/purpose is not configured")
    typer.echo(TokenService(cfg.jwt_secret_key, service_subject=subject).service_token())


@cli.command()
def archive(output: Path, before: str = typer.Option(..., "--before")):
    """Export immutable history before a retention cutoff, streaming JSONL. Retains originals and deduplication keys."""
    cfg, engine, upstream, factory, worker = context()
    try:
        if date.fromisoformat(before) > now().date() - timedelta(days=cfg.retention_days):
            raise typer.BadParameter("Cutoff violates configured minimum retention")
        count = 0
        with output.open("x") as f, factory() as db:
            rows = db.execute(
                select(m.history)
                .where(m.history.c.source_context == cfg.context, m.history.c.effective_date < date.fromisoformat(before))
                .order_by(m.history.c.effective_date, m.history.c.id)
                .execution_options(yield_per=500)
            ).mappings()
            for row in rows:
                f.write(json.dumps(dict(row), default=str) + "\n")
                count += 1
        typer.echo(json.dumps({"exported": count, "originals_retained": True}))
    finally:
        engine.dispose()
        upstream.dispose()


@cli.command()
def prune_runs(before: str):
    """Delete only expired operational run telemetry. Financial history, audit, outbox and inbox keys are retained."""
    cfg, engine, upstream, factory, worker = context()
    try:
        if date.fromisoformat(before) > now().date() - timedelta(days=cfg.retention_days):
            raise typer.BadParameter("Cutoff violates configured minimum retention")
        with factory.begin() as db:
            count = db.execute(
                delete(m.runs).where(m.runs.c.source_context == cfg.context, m.runs.c.finished_at < date.fromisoformat(before))
            ).rowcount
        typer.echo(json.dumps({"removed_runs": count}))
    finally:
        engine.dispose()
        upstream.dispose()


if __name__ == "__main__":
    cli()
