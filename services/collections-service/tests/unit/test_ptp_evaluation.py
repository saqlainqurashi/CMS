from datetime import date
from decimal import Decimal as D

from app.domain.enums import PtpStatus
from app.domain.ptp import PaymentFact, evaluate_ptp

CREATED, DUE = date(2026, 11, 2), date(2026, 11, 6)


def pay(amount, eff, posted=None, status="POSTED", reversed_=False, tid="t1"):
    return PaymentFact(tid, D(str(amount)), status, eff, posted or eff, reversed_)


def ev(payments, as_of, promised="1000.00", grace=0, **kw):
    return evaluate_ptp(promised_amount=D(promised), promise_date=DUE, created_date=CREATED, payments=payments, as_of=as_of,
                        grace_days=grace, **kw)


def test_kept_when_a_qualifying_payment_covers_the_promise():
    r = ev([pay("1000.00", date(2026, 11, 5))], date(2026, 11, 6))
    assert r.status is PtpStatus.KEPT and r.fulfilled_amount == D("1000.00") and r.fulfillment_date == date(2026, 11, 5)
    assert r.payment_refs == ["t1"]


def test_multiple_payments_add_up_and_fulfilment_date_is_when_the_total_was_reached():
    r = ev([pay("400", date(2026, 11, 3), tid="a"), pay("600", date(2026, 11, 5), tid="b")], date(2026, 11, 6))
    assert r.status is PtpStatus.KEPT and r.fulfillment_date == date(2026, 11, 5) and r.payment_refs == ["a", "b"]


def test_tolerance_absorbs_a_tiny_shortfall():
    assert ev([pay("999.50", date(2026, 11, 5))], date(2026, 11, 6)).status is PtpStatus.KEPT
    assert ev([pay("990.00", date(2026, 11, 5))], date(2026, 11, 6)).status is not PtpStatus.KEPT


def test_percentage_tolerance_is_configurable():
    assert ev([pay("960", date(2026, 11, 5))], date(2026, 11, 6), tolerance_pct=D("5")).status is PtpStatus.KEPT


def test_active_until_the_deadline_has_passed():
    r = ev([], date(2026, 11, 6))
    assert r.status is PtpStatus.ACTIVE  # the due date itself is still "on time"
    assert ev([pay("300", date(2026, 11, 5))], date(2026, 11, 6)).fulfilled_amount == D("300.00")


def test_broken_the_day_after_the_deadline_without_payment():
    r = ev([], date(2026, 11, 7))
    assert r.status is PtpStatus.BROKEN and r.reason == "NO_QUALIFYING_PAYMENT_BY_DEADLINE"


def test_partially_kept_after_the_deadline():
    r = ev([pay("300", date(2026, 11, 5))], date(2026, 11, 7))
    assert r.status is PtpStatus.PARTIALLY_KEPT and r.fulfilled_amount == D("300.00")


def test_grace_days_extend_the_deadline():
    assert ev([], date(2026, 11, 7), grace=1).status is PtpStatus.ACTIVE
    assert ev([], date(2026, 11, 8), grace=1).status is PtpStatus.BROKEN
    assert ev([pay("1000", date(2026, 11, 7))], date(2026, 11, 8), grace=1).status is PtpStatus.KEPT


def test_pending_and_failed_payments_never_count():
    pending = PaymentFact("p", D("1000"), "PENDING", None, None)
    failed = PaymentFact("f", D("1000"), "FAILED", None, None)
    r = ev([pending, failed], date(2026, 11, 7))
    assert r.status is PtpStatus.BROKEN and r.fulfilled_amount == D("0.00")


def test_reversed_payment_does_not_count():
    assert ev([pay("1000", date(2026, 11, 5), reversed_=True)], date(2026, 11, 7)).status is PtpStatus.BROKEN


def test_payment_before_the_promise_was_made_or_after_the_deadline_does_not_count():
    assert ev([pay("1000", date(2026, 11, 1))], date(2026, 11, 7)).status is PtpStatus.BROKEN
    assert ev([pay("1000", date(2026, 11, 8))], date(2026, 11, 9)).status is PtpStatus.BROKEN


def test_late_posted_payment_counts_only_once_it_is_posted():
    late = pay("1000", date(2026, 11, 6), posted=date(2026, 11, 9))  # effective on the due date, posted three days later
    assert ev([late], date(2026, 11, 7)).status is PtpStatus.BROKEN  # not yet known on the 7th
    assert ev([late], date(2026, 11, 9)).status is PtpStatus.KEPT  # once posted, back-valued to the deadline


def test_evaluation_is_deterministic_and_order_independent():
    a, b = pay("400", date(2026, 11, 3), tid="a"), pay("600", date(2026, 11, 5), tid="b")
    assert ev([a, b], date(2026, 11, 6)) == ev([b, a], date(2026, 11, 6))
