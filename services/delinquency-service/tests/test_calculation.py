from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from app.domain.calculation import Obligation, bucket_for, calculate
from app.schemas.contracts import Evaluation


@pytest.mark.parametrize(
    "days,bucket",
    [
        (0, "CURRENT"),
        (1, "DPD_1_30"),
        (30, "DPD_1_30"),
        (31, "DPD_31_60"),
        (60, "DPD_31_60"),
        (61, "DPD_61_90"),
        (90, "DPD_61_90"),
        (91, "DPD_90_PLUS"),
    ],
)
def test_boundaries(days, bucket):
    assert bucket_for(days) == bucket
    due = date(2026, 8, 5)
    result = calculate([Obligation("a", due, D("10000"))], due + timedelta(days=days))
    assert result["dpd"] == days and result["bucket"] == bucket


def test_partial_full_tolerance_grace_and_unsorted_obligations():
    obs = [Obligation("b", date(2026, 9, 7), D("10000")), Obligation("a", date(2026, 8, 5), D("10000"), D("6000"))]
    result = calculate(obs, date(2026, 9, 8))
    assert (result["dpd"], result["overdue_amount"], result["overdue_obligation_count"]) == (34, D("14000"), 2)
    result = calculate([Obligation("a", date(2026, 8, 5), D("10000"), D("9999"))], date(2026, 9, 8))
    assert result["dpd"] == 0
    result = calculate([Obligation("a", date(2026, 8, 5), D("10000"))], date(2026, 8, 6), grace_days=2)
    assert result["dpd"] == 1 and result["bucket"] == "CURRENT" and not result["is_collection_eligible"]


def test_money_and_cutoff_validation():
    with pytest.raises(TypeError):
        Obligation("a", date(2026, 8, 5), 10000.1)
    with pytest.raises(ValueError):
        Obligation("a", date(2026, 8, 5), D("100"), D("101"))
    with pytest.raises(ValueError):
        Evaluation(business_date="2026-08-05", posting_cutoff="2026-08-06T10:00:00+05:00")
    with pytest.raises(ValueError):
        Evaluation(business_date="2026-08-05", posting_cutoff="2026-08-05T10:00:00")


@pytest.mark.parametrize("scenario", ["current", "missed", "multiple", "partial", "cure", "reversal", "late", "card"])
def test_reuse_seed_golden_scenarios(golden, scenario):
    on = date(2026, 10, 6)
    payments = []
    reversals = []
    if scenario == "current":
        payments = [(golden.at(2026, 8, 5), "30000")]
    if scenario == "partial":
        payments = [(golden.at(2026, 9, 20), "15000")]
    if scenario == "cure":
        payments = [(golden.at(2026, 10, 5), "30000")]
    if scenario == "reversal":
        payments = [(golden.at(2026, 8, 5), "10000")]
        reversals = [(golden.at(2026, 8, 8), 1)]
    if scenario == "late":
        payments = [(golden.at(2026, 8, 5), "10000", golden.at(2026, 8, 9))]
    if scenario == "card":
        on = date(2026, 8, 11)
        sim = golden.make_card(
            date(2026, 6, 20), on, purchases=[(golden.at(2026, 7, 10), "20000")], payments=[(golden.at(2026, 8, 8), "600")]
        )
    else:
        sim = golden.make_loan(date(2026, 7, 5), "120000", 12, on, payments=payments, reversals=reversals)
    obs = [Obligation(str(o.oid), o.eff_due, o.total_due, sum(o.paid.values(), D("0")), o.active) for o in sim.obls]
    result = calculate(obs, on)
    expected = golden.dpd_on(sim, on, "AS_OF")
    for key in ("dpd", "bucket", "overdue_amount", "overdue_obligation_count", "is_collection_eligible"):
        assert result[key] == expected[key]
