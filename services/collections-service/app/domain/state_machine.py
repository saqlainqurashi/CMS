"""Case lifecycle.

    OPEN ──► IN_PROGRESS ──► ESCALATED ──► IN_PROGRESS (accepted / de-escalated)
      │          │               │
      │          └──► OPEN       └──► OPEN (returned to the queue)
      └──────────┴───────────────┴──► CLOSED ──(reopen policy only)──► OPEN

Rules
* Every status change goes through `ensure_transition`; there is no "set arbitrary status" path.
* CLOSED is entered only by the close operation (cure / account closed / ...), never by PATCH.
* CLOSED → OPEN is only possible through the reopen operation, which has its own policy and permission.
"""
from __future__ import annotations

from app.domain.enums import CaseStatus

S = CaseStatus
TRANSITIONS: dict[CaseStatus, frozenset[CaseStatus]] = {
    S.OPEN: frozenset({S.IN_PROGRESS, S.ESCALATED, S.CLOSED}),
    S.IN_PROGRESS: frozenset({S.OPEN, S.ESCALATED, S.CLOSED}),
    S.ESCALATED: frozenset({S.IN_PROGRESS, S.OPEN, S.CLOSED}),
    S.CLOSED: frozenset({S.OPEN}),
}
# Transitions an agent/supervisor may request directly through PATCH (the others need their own operation).
PATCHABLE = frozenset({(S.OPEN, S.IN_PROGRESS), (S.IN_PROGRESS, S.OPEN), (S.ESCALATED, S.IN_PROGRESS)})


class InvalidTransition(Exception):
    def __init__(self, current: CaseStatus, target: CaseStatus):
        super().__init__(f"Cannot move a case from {current} to {target}")
        self.current, self.target = current, target


def ensure_transition(current: CaseStatus, target: CaseStatus) -> None:
    if target not in TRANSITIONS[current]:
        raise InvalidTransition(current, target)
