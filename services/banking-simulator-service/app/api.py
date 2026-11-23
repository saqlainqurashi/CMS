from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, Request

from app.auth import caller, service_caller
from app.schemas import (AccountIn, AdvanceIn, CustomerIn, CustomerPatch, DemoReceiptIn, MissInstallmentIn, OverdueIn, PaymentIn, ProductIn,
                         ReversalIn)

router = APIRouter(prefix="/api/v1/simulator")


def sim(request: Request):
    return request.app.state.sim


@router.get("/state")
def state(request: Request, _: str = Depends(caller)):
    return sim(request).state()


@router.get("/reference")
def reference(request: Request, _: str = Depends(caller)):
    s = sim(request)
    return {"branches": s.branches(), "products": s.products()}


@router.get("/products")
def products(request: Request, _: str = Depends(caller)):
    """Every product type with its terms and usage (the Product types page)."""
    return {"items": sim(request).list_products()}


@router.post("/products", status_code=201)
def create_product(request: Request, body: ProductIn, actor: str = Depends(caller)):
    return sim(request).create_product(body, actor)


@router.get("/history")
def history(request: Request, _: str = Depends(caller), limit: int = Query(50, ge=1, le=200)):
    return {"items": sim(request).history(limit)}


@router.get("/customers")
def customers(request: Request, _: str = Depends(caller), q: str | None = Query(None, max_length=80), status: str | None = Query(None, pattern="^(ACTIVE|INACTIVE)$"),
              limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
              scope: str = Query("sim", pattern="^(sim|seeded|all)$")):
    return sim(request).list_customers(q, status, limit, offset, scope)


@router.post("/customers", status_code=201)
def create_customer(request: Request, body: CustomerIn, actor: str = Depends(caller)):
    return sim(request).create_customer(body, actor)


@router.get("/customers/{customer_id}")
def customer(request: Request, customer_id: str, _: str = Depends(caller)):
    return sim(request).get_customer(customer_id)


@router.patch("/customers/{customer_id}")
def update_customer(request: Request, customer_id: str, body: CustomerPatch, actor: str = Depends(caller)):
    return sim(request).update_customer(customer_id, body, actor)


@router.delete("/customers/{customer_id}")
def deactivate_customer(request: Request, customer_id: str, actor: str = Depends(caller)):
    """Controlled deactivation (financial history is never deleted)."""
    return sim(request).deactivate_customer(customer_id, actor)


@router.get("/customers/{customer_id}/accounts")
def customer_accounts(request: Request, customer_id: str, _: str = Depends(caller)):
    sim(request).get_customer(customer_id)
    return sim(request).list_accounts(customer_id, None, 100, 0, "all")


@router.get("/accounts")
def accounts(request: Request, _: str = Depends(caller), q: str | None = Query(None, max_length=80), limit: int = Query(25, ge=1, le=100),
             offset: int = Query(0, ge=0), scope: str = Query("sim", pattern="^(sim|seeded|all)$")):
    return sim(request).list_accounts(None, q, limit, offset, scope)


@router.post("/accounts", status_code=201)
def create_account(request: Request, body: AccountIn, actor: str = Depends(caller)):
    return sim(request).create_account(body, actor)


@router.get("/accounts/{account_id}")
def account(request: Request, account_id: str, _: str = Depends(caller)):
    return sim(request).get_account(account_id)


@router.get("/accounts/{account_id}/trail")
def account_trail(request: Request, account_id: str, _: str = Depends(caller)):
    """The account's transaction trail: one timestamped row per fact, each with the running overdue/paid/upcoming/outstanding balances."""
    return sim(request).account_trail(account_id)


@router.delete("/accounts/{account_id}")
def close_account(request: Request, account_id: str, actor: str = Depends(caller)):
    """Controlled closure of a fully settled account (financial history is never deleted)."""
    return sim(request).close_account(account_id, actor)


@router.get("/accounts/{account_id}/overdue-scenarios")
def overdue_scenarios(request: Request, account_id: str, _: str = Depends(caller), due_date: date | None = Query(None)):
    """What each realistic overdue scenario would do to THIS loan, computed from its real schedule (nothing is changed). With `due_date`, also
    the CUSTOM scenario: the oldest unpaid installment fell due on that date."""
    return sim(request).overdue_scenarios(account_id, due_date)


@router.post("/accounts/{account_id}/simulate-overdue", status_code=201)
def simulate_overdue(request: Request, account_id: str, body: OverdueIn, actor: str = Depends(caller)):
    return sim(request).simulate_overdue(account_id, body.scenario, actor, body.due_date)


@router.post("/accounts/{account_id}/payments", status_code=201)
def payment(request: Request, account_id: str, body: PaymentIn, actor: str = Depends(caller)):
    return sim(request).post_payment(account_id, body, actor)


@router.post("/accounts/{account_id}/payments/{transaction_id}/reverse", status_code=201)
def reverse(request: Request, account_id: str, transaction_id: str, body: ReversalIn, actor: str = Depends(caller)):
    return sim(request).reverse_payment(account_id, transaction_id, body, actor)


@router.post("/business-date/advance")
def advance(request: Request, body: AdvanceIn, actor: str = Depends(caller)):
    if (body.days is None) == (body.to_date is None):
        from app.service import SimError

        raise SimError("Give exactly one of days or to_date")
    return sim(request).advance(days=body.days, to_date=body.to_date, actor=actor)


@router.post("/business-date/simulate-missed-installment")
def missed(request: Request, body: MissInstallmentIn, actor: str = Depends(caller)):
    """Moves the TIMELINE just past the account's oldest unpaid due date. It never fabricates delinquency or a case."""
    return sim(request).advance_past_due(body, actor)


@router.post("/internal/accounts/{account_id}/demo-receipt", status_code=201)
def demo_receipt(request: Request, account_id: str, body: DemoReceiptIn, actor: str = Depends(service_caller)):
    """Called by the Collections Service when a demo payment is confirmed on a promise, so the payment really exists in the bank and every
    downstream state (Delinquency, the case, the monitor) follows from the normal PAYMENT_POSTED event. Seeded accounts are refused (404)."""
    from app.schemas import PaymentIn

    return sim(request).post_payment(account_id, PaymentIn(kind="PARTIAL", amount=body.amount, channel="BRANCH", idempotency_key=body.idempotency_key), actor)
