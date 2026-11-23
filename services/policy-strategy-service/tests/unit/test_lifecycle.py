import uuid

import pytest

from app.domain import lifecycle
from app.domain.enums import PolicyStatus as S


@pytest.mark.parametrize("a,b", [(S.DRAFT, S.SUBMITTED), (S.SUBMITTED, S.APPROVED), (S.SUBMITTED, S.REJECTED), (S.APPROVED, S.ACTIVE),
                                 (S.ACTIVE, S.RETIRED), (S.RETIRED, S.ACTIVE)])
def test_allowed(a, b):
    lifecycle.ensure_transition(a, b)


@pytest.mark.parametrize("a,b", [(S.DRAFT, S.APPROVED), (S.DRAFT, S.ACTIVE), (S.SUBMITTED, S.ACTIVE), (S.REJECTED, S.APPROVED),
                                 (S.REJECTED, S.DRAFT), (S.APPROVED, S.DRAFT), (S.ACTIVE, S.DRAFT), (S.ACTIVE, S.APPROVED)])
def test_forbidden(a, b):
    with pytest.raises(lifecycle.InvalidTransition):
        lifecycle.ensure_transition(a, b)


def test_only_draft_is_editable():
    lifecycle.ensure_editable(S.DRAFT)
    for s in (S.SUBMITTED, S.APPROVED, S.REJECTED, S.ACTIVE, S.RETIRED):
        with pytest.raises(lifecycle.InvalidTransition):
            lifecycle.ensure_editable(s)


def test_maker_checker():
    maker, other = uuid.uuid4(), uuid.uuid4()
    lifecycle.ensure_independent(other, (maker, maker, None), "approve")
    with pytest.raises(lifecycle.MakerCheckerViolation):
        lifecycle.ensure_independent(maker, (other, maker, None), "approve")
