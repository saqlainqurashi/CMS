"""Collection interactions: an operational log of contacts the agent made. No outbound SMS / e-mail / telephony is performed here;
actual delivery belongs to the future Communication Service (see README, "integration boundary")."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.application import audit, case_service, task_service
from app.application.common import AppContext, RequestCtx
from app.core.exceptions import Conflict, Unprocessable
from app.domain.enums import ACTIVE_STATUSES, CaseStatus, Channel, ContactOutcome, TaskType
from app.infrastructure.models import CollectionCase, CollectionInteraction


def record_interaction(db: Session, app: AppContext, case: CollectionCase, ctx: RequestCtx, *, channel: Channel, outcome: ContactOutcome,
                       notes: str | None, contacted_at: datetime | None, follow_up_action: str | None,
                       next_follow_up_at: datetime | None) -> CollectionInteraction:
    if CaseStatus(case.status) not in ACTIVE_STATUSES:
        raise Conflict("Interactions can only be recorded on an active case", code="case_closed")
    now = app.clock.now()
    when = contacted_at or now
    if when > now + timedelta(minutes=5):
        raise Unprocessable("The contact time cannot be in the future", code="invalid_contact_time")
    if next_follow_up_at is not None and next_follow_up_at <= when:
        raise Unprocessable("The next follow-up must be after the contact", code="invalid_follow_up")
    item = CollectionInteraction(case_id=case.case_id, agent_user_id=ctx.actor_id, channel=channel.value, outcome=outcome.value,
                                 notes=notes or None, contacted_at=when, follow_up_action=follow_up_action or None,
                                 next_follow_up_at=next_follow_up_at)
    db.add(item)
    db.flush()
    audit.record(db, ctx, "interaction.created", case_id=case.case_id,
                 after={"interaction_id": item.interaction_id, "channel": channel.value, "outcome": outcome.value,
                        "next_follow_up_at": next_follow_up_at})  # notes deliberately not copied into the audit trail
    if CaseStatus(case.status) is CaseStatus.OPEN:
        case_service.change_status(db, case, CaseStatus.IN_PROGRESS, ctx, reason="First contact recorded")
    if next_follow_up_at is not None:
        task_service.create_task(db, app, case, ctx, task_type=TaskType.FOLLOW_UP, title=follow_up_action or "Follow up with customer",
                                 notes=None, due_at=next_follow_up_at, assigned_user_id=case.assigned_user_id or ctx.actor_id,
                                 validate_assignee_fn=None)
    case.last_activity_at = now
    return item
