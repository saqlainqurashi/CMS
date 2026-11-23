from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.schemas import AccountIn, CustomerIn, PaymentIn, ReversalIn
from app.service import SimError, derive_status

pytestmark = pytest.mark.db


def make_account(sim, principal="120000", term=6, first_due_in_days=4):
    c = sim.create_customer(CustomerIn(full_name="Demo Customer A", city="Lahore", branch_code="BR-T1"), "tester")
    return sim.create_account(AccountIn(customer_id=c["customer_id"], product_code="PL-STD", principal=Decimal(principal), term_months=term,
                                        annual_rate_pct=Decimal("12"), first_due_in_days=first_due_in_days), "tester")


def events(engine, account_id):
    with engine.connect() as c:
        return c.execute(text("SELECT event_type, account_sequence, occurred_at, recorded_at, payload FROM banking_events WHERE account_id=:a ORDER BY account_sequence"),
                         {"a": account_id}).mappings().all()


def test_creates_fictional_customer_and_rejects_real_looking_contacts(sim):
    c = sim.create_customer(CustomerIn(full_name="Demo Customer A", city="Lahore", branch_code="BR-T1"), "tester")
    assert c["customer_ref"].startswith("SIM-C-") and c["email_placeholder"].endswith(".invalid")
    with pytest.raises(SimError):
        sim.create_customer(CustomerIn(full_name="Real Person", city="Lahore", branch_code="BR-T1", email="real@gmail.com"), "tester")


def test_account_has_schedule_and_account_created_event(sim, engine):
    acct = make_account(sim)
    assert len(acct["schedule"]) == 6 and all(r["status"] in ("SCHEDULED", "DUE") for r in acct["schedule"])
    assert [e["event_type"] for e in events(engine, acct["account_id"])] == ["ACCOUNT_CREATED"]
    assert Decimal(acct["overdue_amount"]) == 0


def test_status_is_derived_from_date_and_payments_only(sim):
    acct = make_account(sim)
    first = acct["schedule"][0]
    row = dict(principal_paid=Decimal(0), interest_paid=Decimal(0), interest_waived=Decimal(0), total_due=Decimal(first["amount"]),
               effective_due_date=date.fromisoformat(first["effective_due_date"]))
    assert derive_status(row, row["effective_due_date"]) == "DUE"
    assert derive_status(row, date.fromordinal(row["effective_due_date"].toordinal() + 1)) == "OVERDUE"
    assert derive_status({**row, "principal_paid": row["total_due"]}, date(2030, 1, 1)) == "PAID"


def test_advance_emits_installment_due_and_marks_overdue_without_a_case(sim, engine):
    acct = make_account(sim)
    target = date.fromisoformat(acct["schedule"][0]["effective_due_date"])
    res = sim.advance(days=None, to_date=date.fromordinal(target.toordinal() + 1), actor="tester")
    assert res["installment_due_events"] == 1
    detail = sim.get_account(acct["account_id"])
    assert detail["schedule"][0]["status"] == "OVERDUE" and Decimal(detail["overdue_amount"]) == Decimal(detail["schedule"][0]["amount"])
    ev = events(engine, acct["account_id"])
    assert ev[-1]["event_type"] == "INSTALLMENT_DUE" and ev[-1]["recorded_at"] >= ev[-1]["occurred_at"]
    assert ev[-1]["payload"]["business_date"] == res["business_date"]
    with engine.connect() as c:  # the run's reference date moved with the simulated date; no delivery rows (Kafka is the only path)
        assert str(c.scalar(text("SELECT as_of_date FROM seed_runs WHERE run_id='sim-test-run'"))) == res["business_date"]
        assert c.scalar(text("SELECT count(*) FROM event_delivery_status")) == 0


def test_cannot_move_date_backwards(sim):
    sim.advance(days=3, to_date=None, actor="t")
    with pytest.raises(SimError):
        sim.advance(days=None, to_date=date(2026, 11, 1), actor="t")


def test_partial_then_full_overdue_settlement_allocates_oldest_first(sim, engine):
    acct = make_account(sim)
    sim.advance_past_due(type("B", (), {"account_id": acct["account_id"], "days_past_due": 1}), "t")
    first_amount = Decimal(acct["schedule"][0]["amount"])
    part = sim.post_payment(acct["account_id"], PaymentIn(kind="PARTIAL", amount=Decimal("1000"), idempotency_key="key-partial-1"), "t")
    detail = sim.get_account(acct["account_id"])
    assert Decimal(detail["overdue_amount"]) == first_amount - Decimal("1000") and detail["schedule"][0]["status"] == "OVERDUE"
    assert part["allocations"][0]["component"] == "INTEREST"  # interest before principal
    full = sim.post_payment(acct["account_id"], PaymentIn(kind="OVERDUE_SETTLEMENT", idempotency_key="key-settle-1"), "t")
    detail = sim.get_account(acct["account_id"])
    assert Decimal(detail["overdue_amount"]) == 0 and detail["schedule"][0]["status"] == "PAID"
    assert Decimal(full["amount"]) == first_amount - Decimal("1000")
    assert [e["event_type"] for e in events(engine, acct["account_id"])][-2:] == ["PAYMENT_POSTED", "PAYMENT_POSTED"]


def test_payment_is_idempotent(sim, engine):
    acct = make_account(sim)
    a = sim.post_payment(acct["account_id"], PaymentIn(kind="PARTIAL", amount=Decimal("500"), idempotency_key="same-key-001"), "t")
    b = sim.post_payment(acct["account_id"], PaymentIn(kind="PARTIAL", amount=Decimal("500"), idempotency_key="same-key-001"), "t")
    assert b["duplicate"] and a["transaction_id"] == b["transaction_id"]
    assert len([e for e in events(engine, acct["account_id"]) if e["event_type"] == "PAYMENT_POSTED"]) == 1


def test_overpayment_and_empty_settlement_rejected(sim):
    acct = make_account(sim)
    with pytest.raises(SimError):
        sim.post_payment(acct["account_id"], PaymentIn(kind="PARTIAL", amount=Decimal("99999999"), idempotency_key="over-key-001"), "t")
    with pytest.raises(SimError):
        sim.post_payment(acct["account_id"], PaymentIn(kind="OVERDUE_SETTLEMENT", idempotency_key="none-key-001"), "t")


def test_reversal_restores_the_obligation_and_emits_event(sim, engine):
    acct = make_account(sim)
    pay = sim.post_payment(acct["account_id"], PaymentIn(kind="FULL_INSTALLMENT", idempotency_key="full-key-0001"), "t")
    assert sim.get_account(acct["account_id"])["schedule"][0]["status"] == "PAID"
    sim.reverse_payment(acct["account_id"], pay["transaction_id"], ReversalIn(idempotency_key="rev-key-00001"), "t")
    assert sim.get_account(acct["account_id"])["schedule"][0]["status"] in ("SCHEDULED", "DUE")
    assert events(engine, acct["account_id"])[-1]["event_type"] == "PAYMENT_REVERSED"
    with pytest.raises(SimError):
        sim.reverse_payment(acct["account_id"], pay["transaction_id"], ReversalIn(idempotency_key="rev-key-00002"), "t")


def test_event_sequence_and_timestamps_strictly_increase(sim, engine):
    acct = make_account(sim)
    sim.post_payment(acct["account_id"], PaymentIn(kind="PARTIAL", amount=Decimal("100"), idempotency_key="seq-key-0001"), "t")
    sim.post_payment(acct["account_id"], PaymentIn(kind="PARTIAL", amount=Decimal("100"), idempotency_key="seq-key-0002"), "t")
    ev = events(engine, acct["account_id"])
    assert [e["account_sequence"] for e in ev] == [1, 2, 3]
    assert ev[1]["recorded_at"] < ev[2]["recorded_at"]


def test_customer_with_active_account_cannot_be_deactivated(sim):
    acct = make_account(sim)
    with pytest.raises(SimError) as err:
        sim.deactivate_customer(acct["customer"]["customer_id"], "t")
    assert err.value.status == 409


def test_seeded_rows_are_untouchable(sim, engine):
    import uuid

    from seed.models import tables as t
    from sqlalchemy import insert, select

    with engine.begin() as c:
        branch = c.scalar(select(t.branches.c.branch_id))
        cid = uuid.uuid4()
        c.execute(insert(t.customers).values(customer_id=cid, run_id="sim-test-run", customer_ref="CUST-000001", full_name="Seeded", gender="OTHER", birth_year=1980,
                                             city="Lahore", province="Punjab", employment_type="SALARIED", income_band="LOW", monthly_income=1,
                                             national_id_token="x", phone_placeholder="x", email_placeholder="x@x.invalid", home_branch_id=branch,
                                             customer_since=date(2020, 1, 1)))
    with pytest.raises(SimError) as err:
        sim.update_customer(str(cid), type("P", (), {"model_dump": lambda self, **k: {"full_name": "Hacked"}})(), "t")
    assert err.value.status == 404


def test_timestamps_ignore_seeded_events_of_the_same_day(sim, engine):
    """Regression (found by the end-to-end run): hundreds of seeded events late on the reference date must not exhaust the day."""
    from datetime import datetime

    from seed.models import tables as t
    from sqlalchemy import insert, select

    acct = make_account(sim)
    with engine.begin() as c:
        row = c.execute(select(t.accounts)).mappings().first()
        c.execute(insert(t.banking_events).values(
            event_id="SEED-EVT-1", event_type="PAYMENT_POSTED", source_system="MOCK_CORE_BANKING", account_id=row["account_id"], account_number=row["account_number"],
            customer_id=row["customer_id"], occurred_at=datetime(2026, 11, 6, 23, 59, 58, tzinfo=__import__("datetime").timezone(__import__("datetime").timedelta(hours=5))),
            recorded_at=datetime(2026, 11, 6, 23, 59, 59, tzinfo=__import__("datetime").timezone(__import__("datetime").timedelta(hours=5))), schema_version=1,
            account_sequence=99, payload={}))
    sim.post_payment(acct["account_id"], PaymentIn(kind="PARTIAL", amount=Decimal("100"), idempotency_key="ts-key-00001"), "t")


def test_seeded_rows_are_visible_read_only(sim, engine):
    import uuid
    from datetime import date

    from seed.models import tables as t
    from sqlalchemy import insert, select

    with engine.begin() as c:
        branch, product = c.scalar(select(t.branches.c.branch_id)), c.scalar(select(t.products.c.product_id))
        cid, aid = uuid.uuid4(), uuid.uuid4()
        c.execute(insert(t.customers).values(customer_id=cid, run_id="sim-test-run", customer_ref="CUST-000001", full_name="Seeded Customer", gender="OTHER", birth_year=1980,
                                             city="Lahore", province="Punjab", employment_type="SALARIED", income_band="LOW", monthly_income=1, national_id_token="x",
                                             phone_placeholder="x", email_placeholder="x@x.invalid", home_branch_id=branch, customer_since=date(2020, 1, 1)))
        c.execute(insert(t.accounts).values(account_id=aid, run_id="sim-test-run", account_number="ACC-000001", customer_id=cid, product_id=product, branch_id=branch,
                                            currency="PKR", status="ACTIVE", opened_date=date(2020, 1, 1)))
    make_account(sim)
    assert sim.list_customers(None, None, 10, 0)["total"] == 1  # default: simulator rows only
    both = sim.list_customers(None, None, 10, 0, "all")
    assert both["total"] == 2 and {x["seeded"] for x in both["items"]} == {True, False}
    assert sim.list_customers(None, None, 10, 0, "seeded")["items"][0]["customer_ref"] == "CUST-000001"
    assert sim.get_customer(str(cid))["seeded"] is True
    assert sim.get_account(str(aid))["seeded"] is True
    assert {a["seeded"] for a in sim.list_accounts(None, None, 10, 0, "all")["items"]} == {True, False}
    with pytest.raises(SimError):  # still no writes
        sim.post_payment(str(aid), PaymentIn(kind="PARTIAL", amount=Decimal("1"), idempotency_key="seed-pay-0001"), "t")
    with pytest.raises(SimError):
        sim.deactivate_customer(str(cid), "t")


def test_backdated_account_is_overdue_immediately_and_emits_installment_due(sim, engine):
    c = sim.create_customer(CustomerIn(full_name="Late Payer", city="Lahore", branch_code="BR-T1"), "tester")
    acct = sim.create_account(AccountIn(customer_id=c["customer_id"], product_code="PL-STD", principal=Decimal("120000"), term_months=6,
                                        annual_rate_pct=Decimal("12"), overdue_days=45), "tester")
    overdue = [r for r in acct["schedule"] if r["status"] == "OVERDUE"]
    assert len(overdue) == 2 and acct["overdue_installments"] == 2
    assert Decimal(acct["overdue_amount"]) == sum(Decimal(r["amount"]) for r in overdue)
    ev = events(engine, acct["account_id"])
    assert [e["event_type"] for e in ev] == ["ACCOUNT_CREATED", "INSTALLMENT_DUE", "INSTALLMENT_DUE"]
    assert all(e["recorded_at"] >= e["occurred_at"] for e in ev)
    assert [e["payload"]["installment_no"] for e in ev[1:]] == [1, 2]
    assert sim.state()["overdue_accounts"] == 1
    # advancing later never re-emits the installments that were already announced
    assert sim.advance(days=1, to_date=None, actor="t")["installment_due_events"] == 0


def test_overdue_days_and_first_due_in_days_are_exclusive():
    with pytest.raises(ValueError):
        AccountIn(customer_id="x", product_code="PL-STD", principal=Decimal("1000"), first_due_in_days=10, overdue_days=5)


def test_close_account_only_when_settled(sim, engine):
    acct = make_account(sim, term=1)
    with pytest.raises(SimError) as exc:
        sim.close_account(acct["account_id"], "tester")
    assert exc.value.status == 409
    sim.post_payment(acct["account_id"], PaymentIn(kind="FULL_INSTALLMENT", idempotency_key="close-key-1"), "tester")
    closed = sim.close_account(acct["account_id"], "tester")
    assert closed["status"] == "CLOSED"
    assert events(engine, acct["account_id"])[-1]["event_type"] == "ACCOUNT_CLOSED"
    with pytest.raises(SimError):
        sim.close_account(acct["account_id"], "tester")


def test_overdue_preview_is_computed_from_the_real_schedule_and_changes_nothing(sim, engine):
    acct = make_account(sim, first_due_in_days=20)
    before = sim.get_account(acct["account_id"])
    pre = sim.overdue_scenarios(acct["account_id"])
    by = {p["scenario"]: p for p in pre["scenarios"]}
    assert all(p["feasible"] for p in by.values())
    assert by["SALARY_DELAY"]["dpd"] > 0 and len(by["TWO_MISSED"]["missed"]) == 2 and by["SERIOUS"]["bucket"] == "90+ days"
    assert Decimal(by["PARTIAL_PAYER"]["partial_payment"]) > 0 and by["MISSED_INSTALLMENT"]["expected_case"] is True
    assert sim.get_account(acct["account_id"]) == before and len(events(engine, acct["account_id"])) == 1


def test_simulate_overdue_moves_only_this_loan_and_emits_the_missed_installments(sim, engine):
    a = make_account(sim, first_due_in_days=20)
    other = make_account(sim, first_due_in_days=20)
    other_before = sim.get_account(other["account_id"])
    res = sim.simulate_overdue(a["account_id"], "TWO_MISSED", "tester")
    detail = res["account"]
    assert res["installment_due_events"] == 2 and detail["overdue_installments"] == 2
    assert Decimal(detail["overdue_amount"]) == Decimal(res["plan"]["overdue_amount"])
    assert [r["status"] for r in detail["schedule"][:2]] == ["OVERDUE", "OVERDUE"] and detail["schedule"][2]["status"] != "OVERDUE"
    assert sim.state()["business_date"] == date(2026, 11, 6)  # the global simulated date is untouched
    assert sim.get_account(other["account_id"]) == other_before  # so is every other customer's loan
    ev = events(engine, a["account_id"])
    assert [e["event_type"] for e in ev] == ["ACCOUNT_CREATED", "INSTALLMENT_DUE", "INSTALLMENT_DUE"]
    assert all(e["recorded_at"] >= e["occurred_at"] for e in ev)
    with pytest.raises(SimError) as exc:  # a milder scenario cannot rewind an account that is already this late
        sim.simulate_overdue(a["account_id"], "SALARY_DELAY", "tester")
    assert exc.value.status == 409
    assert sim.advance(days=1, to_date=None, actor="t")["installment_due_events"] >= 0  # later rolls never re-announce 1 and 2
    assert [e["payload"]["installment_no"] for e in events(engine, a["account_id"]) if e["event_type"] == "INSTALLMENT_DUE"].count(1) == 1


def test_partial_payer_posts_a_real_payment(sim, engine):
    a = make_account(sim, first_due_in_days=20)
    res = sim.simulate_overdue(a["account_id"], "PARTIAL_PAYER", "tester")
    assert res["payment"]["status"] == "POSTED"
    types = [e["event_type"] for e in events(engine, a["account_id"])]
    assert types[-1] == "PAYMENT_POSTED" and types.count("INSTALLMENT_DUE") == 2
    assert Decimal(res["account"]["overdue_amount"]) == Decimal(res["plan"]["overdue_amount"])


def test_overdue_is_refused_for_seeded_or_settled_accounts(sim):
    a = make_account(sim, term=1)
    sim.post_payment(a["account_id"], PaymentIn(kind="FULL_INSTALLMENT", idempotency_key="settle-key-1"), "tester")
    with pytest.raises(SimError):
        sim.simulate_overdue(a["account_id"], "SERIOUS", "tester")
    assert sim.overdue_scenarios(a["account_id"])["scenarios"][0]["feasible"] is False


def test_demo_receipt_is_a_real_idempotent_partial_payment_and_refuses_seeded_accounts(sim, engine):
    a = make_account(sim, first_due_in_days=20)
    sim.simulate_overdue(a["account_id"], "MISSED_INSTALLMENT", "tester")
    key = "demo-ptp-0000000001"
    first = sim.post_payment(a["account_id"], PaymentIn(kind="PARTIAL", amount=Decimal("1000"), channel="BRANCH", idempotency_key=key), "svc-collections-service")
    again = sim.post_payment(a["account_id"], PaymentIn(kind="PARTIAL", amount=Decimal("1000"), channel="BRANCH", idempotency_key=key), "svc-collections-service")
    assert first["status"] == "POSTED" and again["duplicate"] is True and again["transaction_id"] == first["transaction_id"]
    types = [e["event_type"] for e in events(engine, a["account_id"])]
    assert types.count("PAYMENT_POSTED") == 1
    with pytest.raises(SimError):
        sim.post_payment("00000000-0000-0000-0000-000000000000", PaymentIn(kind="PARTIAL", amount=Decimal("1"), idempotency_key="demo-ptp-0000000002"), "svc")


def test_trail_has_a_timestamped_row_per_fact_with_running_balances(sim):
    acct = make_account(sim, principal="120000", term=6, first_due_in_days=2)
    aid = acct["account_id"]
    first = date.fromisoformat(acct["schedule"][0]["effective_due_date"])
    sim.advance(days=None, to_date=date.fromordinal(first.toordinal() + 1), actor="tester")  # installment 1 falls due, then is overdue
    sim.post_payment(aid, PaymentIn(kind="PARTIAL", amount=Decimal("1000"), channel="BRANCH", idempotency_key="k1"), "tester")
    sim.post_payment(aid, PaymentIn(kind="OVERDUE_SETTLEMENT", channel="BRANCH", idempotency_key="k2"), "tester")
    trail = sim.account_trail(aid)
    kinds = [i["kind"] for i in trail["items"]]
    assert kinds == ["DISBURSED", "INSTALLMENT_DUE", "BECAME_OVERDUE", "PAYMENT", "PAYMENT"]
    assert trail["consistent"] is True
    ats = [i["at"] for i in trail["items"]]
    assert ats == sorted(ats) and all(ats)  # every row is timestamped, oldest first
    rows = {i["kind"] + str(n): i for n, i in enumerate(trail["items"])}
    due_amount = Decimal(acct["schedule"][0]["amount"])
    overdue_row, part_row, settled_row = trail["items"][2], trail["items"][3], trail["items"][4]
    assert Decimal(overdue_row["overdue_amount"]) == due_amount and Decimal(overdue_row["paid_to_date"]) == 0
    assert Decimal(part_row["paid_to_date"]) == Decimal("1000") and Decimal(part_row["overdue_amount"]) == due_amount - Decimal("1000")
    assert Decimal(settled_row["overdue_amount"]) == 0 and Decimal(settled_row["paid_to_date"]) == due_amount
    assert Decimal(settled_row["outstanding_balance"]) < Decimal(overdue_row["outstanding_balance"])
    assert rows  # keeps the dict used above honest


def test_trail_shows_a_reversal_and_ends_on_the_accounts_current_figures(sim):
    acct = make_account(sim, first_due_in_days=1)
    aid = acct["account_id"]
    sim.advance(days=3, to_date=None, actor="tester")
    paid = sim.post_payment(aid, PaymentIn(kind="OVERDUE_SETTLEMENT", channel="BRANCH", idempotency_key="p1"), "tester")
    sim.reverse_payment(aid, paid["transaction_id"], ReversalIn(idempotency_key="r1", reason="RETURNED_CHEQUE"), "tester")
    trail = sim.account_trail(aid)
    assert trail["items"][-1]["kind"] == "PAYMENT_REVERSED" and Decimal(trail["items"][-1]["paid_to_date"]) == 0
    detail = sim.get_account(aid)
    assert trail["consistent"] is True and Decimal(trail["items"][-1]["overdue_amount"]) == Decimal(detail["overdue_amount"])


def test_simulate_overdue_moves_disbursement_to_one_month_before_the_first_due_date(sim):
    from seed.simulation.timeline import add_months

    acct = make_account(sim)
    sim.simulate_overdue(acct["account_id"], "MISSED_INSTALLMENT", "tester")
    detail = sim.get_account(acct["account_id"])
    first_due = date.fromisoformat(detail["schedule"][0]["due_date"])
    assert detail["terms"]["disbursement_date"] == add_months(first_due, -1, anchor_day=first_due.day).isoformat()
    assert detail["opened_date"] == detail["terms"]["disbursement_date"]
    trail = sim.account_trail(acct["account_id"])
    assert trail["items"][0]["kind"] == "DISBURSED" and trail["items"][0]["business_date"] == detail["opened_date"]


def test_full_payoff_completes_the_loan_and_closes_the_account(sim, engine):
    acct = make_account(sim)
    aid = acct["account_id"]
    sim.post_payment(aid, PaymentIn(kind="PARTIAL", amount=Decimal("1000"), channel="BRANCH", idempotency_key="k-part-0001"), "tester")
    res = sim.post_payment(aid, PaymentIn(kind="FULL_PAYOFF", channel="BRANCH", idempotency_key="k-payoff-001"), "tester")
    assert res["completed"] is True and res["close_reason"] == "PAID_OFF_EARLY"
    detail = sim.get_account(aid)
    assert detail["status"] == "CLOSED" and detail["closed_date"] and Decimal(detail["outstanding_balance"]) == 0
    assert [e["event_type"] for e in events(engine, aid)][-2:] == ["PAYMENT_POSTED", "ACCOUNT_CLOSED"]
    trail = sim.account_trail(aid)
    assert trail["items"][-1]["kind"] == "LOAN_COMPLETED" and Decimal(trail["items"][-1]["upcoming_amount"]) == 0
    with pytest.raises(SimError):  # a completed loan takes no more payments and its payments cannot be reversed
        sim.post_payment(aid, PaymentIn(kind="PARTIAL", amount=Decimal("5"), channel="BRANCH", idempotency_key="k-after-0001"), "tester")
    with pytest.raises(SimError):
        sim.reverse_payment(aid, res["transaction_id"], ReversalIn(idempotency_key="k-rev-000001", reason="BANK_ERROR"), "tester")


def test_settling_the_last_installment_completes_the_loan_automatically(sim):
    acct = make_account(sim, term=2)
    aid = acct["account_id"]
    for i in range(2):
        res = sim.post_payment(aid, PaymentIn(kind="FULL_INSTALLMENT", channel="BRANCH", idempotency_key=f"k-inst-000{i}"), "tester")
    assert res["completed"] is True and sim.get_account(aid)["status"] == "CLOSED"


def test_new_product_type_is_listed_usable_and_unique(sim):
    from app.schemas import ProductIn

    body = ProductIn(product_code="PL-GOLD", product_name="Gold Personal Loan", category="PERSONAL_LOAN", terms=[24, 12, 12],
                     rate_min=Decimal("15"), rate_max=Decimal("24"), principal_min=Decimal("100000"), principal_max=Decimal("3000000"))
    created = sim.create_product(body, "tester")
    assert created["source"] == "SIMULATOR" and created["terms"] == [12, 24] and created["supported"] is True
    assert "PL-GOLD" in [p["product_code"] for p in sim.products()]  # now offered by the New financing account form
    c = sim.create_customer(CustomerIn(full_name="Demo Customer A", city="Lahore", branch_code="BR-T1"), "tester")
    acct = sim.create_account(AccountIn(customer_id=c["customer_id"], product_code="PL-GOLD", principal=Decimal("120000"), term_months=12,
                                        annual_rate_pct=Decimal("18")), "tester")
    assert acct["account_number"].startswith("SIM-A-")
    with pytest.raises(SimError):
        sim.create_product(body, "tester")


def test_catalogue_products_are_added_once_and_loans_honour_the_products_own_method(sim):
    # the fixture database has no catalogue: ensure_default_products adds it, and a second call adds nothing
    first = sim.ensure_default_products()
    assert "HF-SYN" in first and "CIB-PUB-SYN" in first and sim.ensure_default_products() == []
    groups = {p["product_code"]: p["business_group"] for p in sim.list_products()}
    assert groups["HF-SYN"] == "CRBG" and groups["AGRI-SYN"] == "SME_AGRI" and groups["CIB-SYND-SYN"] == "CIBG"
    c = sim.create_customer(CustomerIn(full_name="Demo Customer A", city="Lahore", branch_code="BR-T1"), "tester")
    # Home Finance is an ASSET_FINANCING category product (collateral rules) but amortises on a reducing balance, unlike the category default
    home = sim.create_account(AccountIn(customer_id=c["customer_id"], product_code="HF-SYN", principal=Decimal("3000000"), term_months=60,
                                        annual_rate_pct=Decimal("14")), "tester")
    assert home["terms"]["calculation_method"] == "REDUCING_BALANCE" and home["product"]["family"] == "Home Finance"
    car = sim.create_account(AccountIn(customer_id=c["customer_id"], product_code="CF-SYN", principal=Decimal("1500000"), term_months=36,
                                       annual_rate_pct=Decimal("14")), "tester")
    assert car["terms"]["calculation_method"] == "FLAT_RATE"
