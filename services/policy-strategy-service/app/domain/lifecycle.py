"""Policy-version lifecycle and the maker-checker rule. Pure functions: no I/O.

    DRAFT -> SUBMITTED -> APPROVED -> ACTIVE -> RETIRED
                      \\-> REJECTED (terminal; a rejected version can only be copied into a new draft)

Rollback: a previously APPROVED (hence RETIRED) version may be activated again (RETIRED -> ACTIVE); it keeps its original approval
record and content hash, and the activation is recorded as kind=ROLLBACK. Nothing ever rewrites history.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable

from app.domain.enums import PolicyStatus as S

TRANSITIONS: dict[S, frozenset[S]] = {
    S.DRAFT: frozenset({S.SUBMITTED}),
    S.SUBMITTED: frozenset({S.APPROVED, S.REJECTED}),
    S.APPROVED: frozenset({S.ACTIVE}),
    S.REJECTED: frozenset(),
    S.ACTIVE: frozenset({S.RETIRED}),
    S.RETIRED: frozenset({S.ACTIVE}),  # rollback; the service additionally requires a recorded approval
}

EDITABLE = frozenset({S.DRAFT})
CONTENT_IMMUTABLE = frozenset({S.SUBMITTED, S.APPROVED, S.REJECTED, S.ACTIVE, S.RETIRED})


class InvalidTransition(Exception):
    pass


class MakerCheckerViolation(Exception):
    pass


def ensure_transition(current: S | str, target: S | str) -> None:
    cur, tgt = S(current), S(target)
    if tgt not in TRANSITIONS[cur]:
        raise InvalidTransition(f"A {cur.value} policy version cannot become {tgt.value}")


def ensure_editable(status: S | str) -> None:
    if S(status) not in EDITABLE:
        raise InvalidTransition(f"Only a DRAFT version can be modified (this one is {S(status).value}); create a new version instead")


def ensure_independent(actor: uuid.UUID, makers: Iterable[uuid.UUID | None], action: str) -> None:
    """The reviewer/activator must differ from everyone who created, edited or submitted the version."""
    if any(m is not None and m == actor for m in makers):
        raise MakerCheckerViolation(f"Maker-checker: you cannot {action} a policy version you created, edited or submitted")
