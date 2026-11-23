"""Operational commands use the configured, controlled service identity. No user-token persistence."""

import time
import uuid

import typer
from sqlalchemy import func, select

from app.core.config import get_settings
from app.infrastructure.context import build_context
from app.infrastructure.models import Message, Template, Version
from app.service import audit
from app.worker import process_pending

cli = typer.Typer()


@cli.command()
def worker(once: bool = False, batch_size: int = typer.Option(100, min=1, max=1000)):
    ctx = build_context(get_settings())
    while True:
        typer.echo({"processed": process_pending(ctx, batch_size)})
        if once:
            break
        time.sleep(2)


@cli.command()
def health():
    ctx = build_context(get_settings())
    with ctx.sessions() as db:
        typer.echo(dict(db.execute(select(Message.status, func.count()).group_by(Message.status)).all()))


@cli.command()
def retry(message_id: uuid.UUID, approving_user_id: uuid.UUID):
    from app.service import authorized_message
    from app.service import retry as retry_message

    ctx = build_context(get_settings())
    with ctx.sessions.begin() as db:
        m = authorized_message(db, ctx, approving_user_id, message_id, "communication.retry", lock=True)
        retry_message(db, ctx, approving_user_id, m)
        typer.echo({"id": str(m.id), "status": m.status})


@cli.command()
def replay(event_id: str, source: str):
    # A local operator still has to authenticate through the internal API and configured source identity.
    import httpx

    ctx = build_context(get_settings())
    if source != ctx.settings.service_subject:
        raise typer.BadParameter("Source must match configured service identity")
    response = httpx.post(
        "http://127.0.0.1:8003/api/v1/internal/events/replay",
        json={"source": source, "event_id": event_id},
        headers={"Authorization": "Bearer " + ctx.tokens.service_token()},
        timeout=10,
    )
    typer.echo({"status_code": response.status_code, "result": response.json()})


@cli.command()
def seed_templates():
    ctx = build_context(get_settings())
    if ctx.settings.app_env == "production":
        raise typer.BadParameter("Development templates cannot be seeded in production")
    purposes = [
        "OVERDUE_REMINDER",
        "PAYMENT_DUE_FOLLOWUP",
        "PTP_CONFIRMATION",
        "PTP_REMINDER",
        "PTP_BROKEN",
        "PAYMENT_ACKNOWLEDGMENT",
        "DELINQUENCY_STATUS_UPDATE",
        "CASE_RESOLUTION",
        "CALLBACK_CONFIRMATION",
    ]
    with ctx.sessions.begin() as db:
        for purpose in purposes:
            for channel in ["SMS", "EMAIL"]:
                code = f"{purpose}_{channel}"
                if db.scalar(select(Template).where(Template.code == code)):
                    continue
                t = Template(
                    id=uuid.uuid4(),
                    code=code,
                    name="Development " + purpose.lower().replace("_", " "),
                    purpose=purpose,
                    channel=channel,
                    language="en",
                )
                db.add(t)
                db.flush()
                # Drafts require the actual IAM maker-checker workflow; seed never pretends bank approval.
                db.add(
                    Version(
                        template_id=t.id,
                        version=1,
                        created_by="development-seeder",
                        status="DRAFT",
                        subject="Development account notice" if channel == "EMAIL" else "",
                        body="Development sandbox notice for account {account_masked}. {help_reference}.",
                        html_body="",
                        allowed_variables=["account_masked", "help_reference"],
                    )
                )
                audit(db, "development-seeder", "template.seed", t.id, "development-seed", "cli")
    typer.echo("Development DRAFT templates seeded; submit, approve and activate through IAM-authorized APIs.")


if __name__ == "__main__":
    cli()
