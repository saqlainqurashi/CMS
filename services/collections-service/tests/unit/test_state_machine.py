import pytest

from app.domain.enums import CaseStatus as S
from app.domain.state_machine import PATCHABLE, TRANSITIONS, InvalidTransition, ensure_transition


@pytest.mark.parametrize("a,b", [(S.OPEN, S.IN_PROGRESS), (S.IN_PROGRESS, S.ESCALATED), (S.ESCALATED, S.IN_PROGRESS),
                                 (S.OPEN, S.CLOSED), (S.IN_PROGRESS, S.CLOSED), (S.ESCALATED, S.CLOSED), (S.CLOSED, S.OPEN),
                                 (S.IN_PROGRESS, S.OPEN), (S.ESCALATED, S.OPEN)])
def test_valid_transitions(a, b):
    ensure_transition(a, b)


@pytest.mark.parametrize("a,b", [(S.CLOSED, S.IN_PROGRESS), (S.CLOSED, S.ESCALATED), (S.CLOSED, S.CLOSED), (S.OPEN, S.OPEN),
                                 (S.ESCALATED, S.ESCALATED), (S.OPEN, S.OPEN)])
def test_invalid_transitions_are_rejected(a, b):
    with pytest.raises(InvalidTransition):
        ensure_transition(a, b)


def test_every_status_is_modelled_and_closed_only_reopens():
    assert set(TRANSITIONS) == set(S)
    assert TRANSITIONS[S.CLOSED] == {S.OPEN}


def test_patch_can_never_close_or_reopen():
    assert all(b is not S.CLOSED and a is not S.CLOSED for a, b in PATCHABLE)
    assert all(b in TRANSITIONS[a] for a, b in PATCHABLE)
