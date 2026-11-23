"""Banking simulator domain logic. Every mutation is ONE database transaction under a per-run advisory lock.

Rules that make this a faithful (if tiny) upstream bank rather than a UI toy:

* Obligation status is DERIVED from posted allocations and the simulated business date (`derive_status`); nothing is ever set by
  hand, so an installment is overdue only when the date has passed and payments do not cover it.
* A payment is a `payment_transactions` row plus `payment_allocations` that move the schedule's paid columns (oldest installment
  first, interest then principal: `seed.simulation.financial_rules.allocate_fifo`, the same rules the seeder uses).
* Facts leave the bank only as `banking_events` rows committed in the SAME transaction (that table is the transactional outbox).
  The simulator never writes `event_delivery_status` (the seeder's fake broker) and never touches Delinquency/Collections tables.
* Time is the simulated business date, never the wall clock. Timestamps are derived from it and are strictly increasing.
* Only rows whose reference starts with `SIM-` are readable/writable here: the seeded portfolio can never be altered.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

from seed.models import tables as t
from app.schemas import PaymentIn
from seed.simulation.financial_rules import ZERO, Obligation, allocate_fifo, build_installments, money
from seed.simulation.timeline import Calendar, add_months, local_date, local_dt
from sqlalchemy import Engine, and_, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

SIM_CUSTOMER = "SIM-C-"
SIM_ACCOUNT = "SIM-A-"
SOURCE = "BANKING_SIMULATOR"
LOAN_METHOD = {"PERSONAL_LOAN": "REDUCING_BALANCE", "ASSET_FINANCING": "FLAT_RATE"}
MAX_ADVANCE_DAYS = 366

# The bank's product catalogue (synthetic) lives in the seeder package (seed.catalogue): the same definition the seeder loads, so every system has it.


def product_method(category: str, cfg: dict | None) -> str:
    """The installment method of a product: its own setting, else the category's default."""
    return (cfg or {}).get("method") or LOAN_METHOD[category]

# Realistic "customer stops paying" stories. days_past_due is how late the OLDEST unpaid installment is after the scenario; later monthly
# installments that have also passed are overdue too. partial_pct: the customer pays part of that installment on the same day.
OVERDUE_SCENARIOS = {
    "SALARY_DELAY": dict(label="Salary delayed", days_past_due=6, partial_pct=0,
                         story="Salary arrived late, so the customer missed the due date by a few days. Usually cures on its own."),
    "MISSED_INSTALLMENT": dict(label="Missed installment", days_past_due=18, partial_pct=0,
                               story="One installment missed and the customer has not responded to reminders."),
    "PARTIAL_PAYER": dict(label="Partial payer", days_past_due=35, partial_pct=40,
                          story="The customer is struggling: 40% of the oldest installment was paid, the rest (and the next installment) is overdue."),
    "TWO_MISSED": dict(label="Two installments missed", days_past_due=45, partial_pct=0,
                       story="Two consecutive installments missed; the account moves into the 31-60 days bucket."),
    "SERIOUS": dict(label="Serious delinquency", days_past_due=95, partial_pct=0,
                    story="Three or more installments missed and no contact for months; a candidate for recovery escalation."),
}
# Default Collections routing rules (cities -> team); the Collections Service is the authority, this is only explanatory text.
TEAM_NAMES = {"TEAM-001": "Karachi Early Bucket (Retail)", "TEAM-002": "Lahore Early Bucket (Retail)"}
CITY_TEAM = {"Karachi": "TEAM-001", "Hyderabad": "TEAM-001", "Sukkur": "TEAM-001"}
BUCKETS = ((30, "1-30 days"), (60, "31-60 days"), (90, "61-90 days"))


class SimError(Exception):
    status = 422

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        if status:
            self.status = status


class NotFound(SimError):
    status = 404


def _json(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dict):
        return {k: _json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json(v) for v in value]
    return value


def derive_status(row, today: date) -> str:
    paid = row["principal_paid"] + row["interest_paid"] + row["interest_waived"]
    if row["total_due"] - paid <= ZERO:
        return "PAID"
    if row["effective_due_date"] < today:
        return "OVERDUE"
    if row["effective_due_date"] == today:
        return "DUE"
    return "PARTIALLY_PAID" if paid > ZERO else "SCHEDULED"


def remaining(row) -> Decimal:
    return row["total_due"] - row["principal_paid"] - row["interest_paid"] - row["interest_waived"]


class Simulator:
    def __init__(self, engine: Engine, run_id: str, *, min_dpd: int = 1, min_overdue: Decimal = Decimal("500"), auto_assign_min_dpd: int = 8,
                 auto_assign_enabled: bool = True):
        self.engine, self.run_id, self.calendar = engine, run_id, Calendar()
        self.auto_assign_min_dpd = auto_assign_min_dpd
        self.auto_assign_enabled = auto_assign_enabled
        self.min_dpd, self.min_overdue = min_dpd, min_overdue  # only used to word the preview; Delinquency/Collections decide for real

    # ------------------------------------------------------------------ plumbing
    def _lock(self, conn) -> None:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k,0))"), {"k": f"sim:{self.run_id}"})

    def business_date(self, conn) -> date:
        d = conn.scalar(text("SELECT business_date FROM simulator.state WHERE run_id=:r"), {"r": self.run_id})
        if d is not None:
            return d
        base = conn.scalar(select(t.seed_runs.c.as_of_date).where(t.seed_runs.c.run_id == self.run_id, t.seed_runs.c.status == "LOADED"))
        if base is None:
            raise SimError(f"Banking run {self.run_id!r} is not loaded. Run data seeding first.", 503)
        conn.execute(text("INSERT INTO simulator.state(run_id, business_date) VALUES (:r,:d) ON CONFLICT DO NOTHING"),
                     {"r": self.run_id, "d": base})
        return base

    def _log(self, conn, actor: str, action: str, today: date, details: dict) -> None:
        conn.execute(text("INSERT INTO simulator.scenario_log(run_id,action,actor,business_date,details) VALUES (:r,:a,:u,:d,CAST(:j AS json))"),
                     {"r": self.run_id, "a": action, "u": actor, "d": today, "j": __import__("json").dumps(_json(details))})

    def _next_ts(self, conn, day: date, start_hour: int) -> datetime:
        lo, hi = local_dt(day), local_dt(day + timedelta(days=1))
        e, a = t.banking_events, t.accounts
        last = conn.scalar(select(func.max(e.c.recorded_at)).select_from(e.join(a, a.c.account_id == e.c.account_id))
                           .where(a.c.run_id == self.run_id, e.c.source_system == SOURCE, e.c.recorded_at >= lo, e.c.recorded_at < hi))
        ts = max(last + timedelta(seconds=1) if last else local_dt(day, start_hour), local_dt(day, start_hour))
        if ts >= hi:
            raise SimError("Too many simulated events for one business day; advance the date")
        return ts

    def _emit(self, conn, acct, event_type: str, occurred: datetime, recorded: datetime, payload: dict, today: date) -> str:
        e = t.banking_events
        seq = (conn.scalar(select(func.max(e.c.account_sequence)).where(e.c.account_id == acct["account_id"])) or 0) + 1
        event_id = f"SIM-EVT-{uuid.uuid4()}"
        conn.execute(insert(e).values(
            event_id=event_id, event_type=event_type, source_system=SOURCE, account_id=acct["account_id"],
            account_number=acct["account_number"], customer_id=acct["customer_id"], occurred_at=occurred, recorded_at=recorded,
            schema_version=1, account_sequence=seq, payload=_json({**payload, "business_date": today})))
        return event_id

    def _sim_account(self, conn, account_id, *, lock_row: bool = False, any_source: bool = False):
        a = t.accounts
        q = select(a).where(a.c.account_id == account_id, a.c.run_id == self.run_id, *([] if any_source else [a.c.account_number.like(SIM_ACCOUNT + "%")]))
        row = conn.execute(q.with_for_update() if lock_row else q).mappings().first()
        if not row:
            raise NotFound("Simulated account not found")
        return row

    def _schedule(self, conn, account_id):
        s = t.repayment_schedules
        return conn.execute(select(s).where(s.c.account_id == account_id, s.c.superseded_on.is_(None))
                            .order_by(s.c.installment_no).with_for_update()).mappings().all()

    def _refresh(self, conn, account_id, today: date) -> None:
        s = t.repayment_schedules
        for row in self._schedule(conn, account_id):
            status = derive_status(row, today)
            if status != row["status"]:
                conn.execute(update(s).where(s.c.schedule_id == row["schedule_id"]).values(status=status))
        rows = self._schedule(conn, account_id)
        principal_out = sum((r["principal_due"] - r["principal_paid"] for r in rows), ZERO)
        overdue = sum((remaining(r) for r in rows if r["effective_due_date"] < today and remaining(r) > ZERO), ZERO)
        b = t.account_balance_snapshots
        values = dict(snapshot_type="AS_OF", outstanding_balance=principal_out, overdue_amount=overdue)
        conn.execute(pg_insert(b).values(snapshot_id=uuid.uuid4(), account_id=account_id, snapshot_date=today, **values)
                     .on_conflict_do_update(index_elements=[b.c.account_id, b.c.snapshot_date], set_=values))

    # ------------------------------------------------------------------ state
    def state(self) -> dict:
        with self.engine.begin() as conn:
            today = self.business_date(conn)
            c, a, e, s = t.customers, t.accounts, t.banking_events, t.repayment_schedules
            sim_acct = and_(a.c.run_id == self.run_id, a.c.account_number.like(SIM_ACCOUNT + "%"))
            customers = conn.scalar(select(func.count()).select_from(c).where(c.c.run_id == self.run_id, c.c.customer_ref.like(SIM_CUSTOMER + "%")))
            active = conn.scalar(select(func.count()).select_from(a).where(sim_acct, a.c.status == "ACTIVE"))
            upcoming = conn.scalar(select(func.count()).select_from(s.join(a, a.c.account_id == s.c.account_id)).where(
                sim_acct, s.c.superseded_on.is_(None), s.c.status.in_(("SCHEDULED", "DUE", "PARTIALLY_PAID")),
                s.c.effective_due_date.between(today, today + timedelta(days=30))))
            overdue = conn.scalar(select(func.count(func.distinct(s.c.account_id))).select_from(s.join(a, a.c.account_id == s.c.account_id)).where(
                sim_acct, s.c.superseded_on.is_(None), s.c.status == "OVERDUE"))
            events = conn.scalar(select(func.count()).select_from(e.join(a, a.c.account_id == e.c.account_id)).where(sim_acct, e.c.source_system == SOURCE))
            return dict(run_id=self.run_id, business_date=today, customers=customers, active_accounts=active,
                        upcoming_installments=upcoming, overdue_accounts=overdue, events_recorded=events)

    def history(self, limit: int = 50) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(text("SELECT id,action,actor,business_date,details,created_at FROM simulator.scenario_log WHERE run_id=:r "
                                     "ORDER BY id DESC LIMIT :n"), {"r": self.run_id, "n": limit}).mappings().all()
            return [_json(dict(r)) for r in rows]

    # ------------------------------------------------------------------ customers
    def _customer_row(self, conn, customer_id, *, any_source: bool = False):
        c = t.customers
        try:
            cid = uuid.UUID(str(customer_id))
        except ValueError:
            raise NotFound("Customer not found") from None
        row = conn.execute(select(c, t.branches.c.branch_code).join(t.branches, t.branches.c.branch_id == c.c.home_branch_id).where(
            c.c.customer_id == cid, c.c.run_id == self.run_id, *([] if any_source else [c.c.customer_ref.like(SIM_CUSTOMER + "%")]))).mappings().first()
        if not row:
            raise NotFound("Simulated customer not found")
        return row

    @staticmethod
    def _customer_out(row) -> dict:
        keys = ("customer_id", "customer_ref", "full_name", "national_id_token", "phone_placeholder", "email_placeholder", "city",
                "province", "branch_code", "monthly_income", "status", "customer_since")
        return _json({**{k: row[k] for k in keys}, "seeded": not row["customer_ref"].startswith(SIM_CUSTOMER)})

    def _branch(self, conn, code: str):
        row = conn.execute(select(t.branches).where(t.branches.c.branch_code == code, t.branches.c.is_active)).mappings().first()
        if not row:
            raise SimError(f"Unknown branch {code!r}")
        return row

    def branches(self) -> list[dict]:
        with self.engine.connect() as conn:
            return [_json(dict(r)) for r in conn.execute(select(t.branches.c.branch_code, t.branches.c.branch_name, t.branches.c.city)
                                                         .where(t.branches.c.is_active).order_by(t.branches.c.branch_code)).mappings()]

    def products(self) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(t.products.c.product_code, t.products.c.product_name, t.products.c.category, t.products.c.config)
                                .where(t.products.c.category.in_(tuple(LOAN_METHOD))).order_by(t.products.c.product_code)).mappings()
            return [dict(product_code=r["product_code"], product_name=r["product_name"], category=r["category"],
                         method=product_method(r["category"], r["config"]), family=(r["config"] or {}).get("family"),
                         business_group=(r["config"] or {}).get("business_group")) for r in rows]

    def list_products(self) -> list[dict]:
        """Every product type of the bank (seeded and added here), with its terms and how many accounts use it. Cards are listed too but
        flagged unsupported: the simulator cannot open card accounts in this release."""
        p, a = t.products, t.accounts
        with self.engine.connect() as conn:
            uses = dict(conn.execute(select(a.c.product_id, func.count()).where(a.c.run_id == self.run_id).group_by(a.c.product_id)).all())
            out = []
            for r in conn.execute(select(p).order_by(p.c.category, p.c.product_code)).mappings():
                cfg = r["config"] or {}
                out.append(dict(product_code=r["product_code"], product_name=r["product_name"], category=r["category"], currency=r["currency"],
                                method=product_method(r["category"], cfg) if r["category"] in LOAN_METHOD else None, supported=r["category"] in LOAN_METHOD,
                                family=cfg.get("family"), business_group=cfg.get("business_group"),
                                source="SIMULATOR" if cfg.get("source") == "SIMULATOR" else "SEEDED", accounts=uses.get(r["product_id"], 0),
                                terms=cfg.get("terms"), rate_range=cfg.get("rate_range"), principal_range=cfg.get("principal_range"),
                                card=({k: cfg[k] for k in ("min_pct", "min_floor", "late_fee", "monthly_finance_rate_pct", "statement_due_days") if k in cfg}
                                      if r["category"] == "CREDIT_CARD" else None)))
            return _json(out)

    @staticmethod
    def _insert_product(conn, *, code, name, category, method, family, group, terms, rate_range, principal_range) -> None:
        cfg = dict(terms=sorted(set(terms)), method=method or LOAN_METHOD[category], source="SIMULATOR",
                   rate_range=[float(rate_range[0]), float(rate_range[1])], principal_range=[float(principal_range[0]), float(principal_range[1])])
        if family:
            cfg["family"] = family
        if group:
            cfg["business_group"] = group
        conn.execute(insert(t.products).values(product_id=uuid.uuid4(), product_code=code, product_name=name, category=category, currency="PKR",
                                               config=cfg, is_synthetic=True))

    def create_product(self, body, actor: str) -> dict:
        with self.engine.begin() as conn:
            self._lock(conn)
            today = self.business_date(conn)
            if conn.scalar(select(func.count()).select_from(t.products).where(t.products.c.product_code == body.product_code)):
                raise SimError(f"A product with code {body.product_code!r} already exists", 409)
            self._insert_product(conn, code=body.product_code, name=body.product_name, category=body.category, method=body.method,
                                 family=body.family, group=body.business_group, terms=body.terms, rate_range=(body.rate_min, body.rate_max),
                                 principal_range=(body.principal_min, body.principal_max))
            self._log(conn, actor, "product.create", today, {"product_code": body.product_code, "category": body.category})
        return next(x for x in self.list_products() if x["product_code"] == body.product_code)

    def ensure_default_products(self) -> list[str]:
        """Idempotent: add any catalogue product (seed.catalogue) that is missing. Existing products are never changed (use `python -m seed.cli
        seed-products` to refresh them). Returns the codes added."""
        from seed import catalogue

        added = []
        with self.engine.begin() as conn:
            have = set(conn.scalars(select(t.products.c.product_code)).all())
            for r in catalogue.rows():
                if r["product_code"] not in have:
                    conn.execute(insert(t.products).values(**r))
                    added.append(r["product_code"])
        return added

    def create_customer(self, body, actor: str) -> dict:
        email = body.email or None
        if email and not email.lower().endswith(".invalid"):
            raise SimError("Only fictional contact details are allowed: the e-mail must end with .invalid")
        if body.phone and not body.phone.startswith("+92-000"):
            raise SimError("Only fictional contact details are allowed: the phone must start with +92-000")
        income = body.monthly_income
        band = "LOW" if income < 40000 else "LOWER_MIDDLE" if income < 80000 else "MIDDLE" if income < 200000 else "UPPER_MIDDLE" if income < 500000 else "HIGH"
        with self.engine.begin() as conn:
            self._lock(conn)
            today = self.business_date(conn)
            branch = self._branch(conn, body.branch_code)
            n = (conn.scalar(select(func.count()).select_from(t.customers).where(t.customers.c.run_id == self.run_id,
                                                                                    t.customers.c.customer_ref.like(SIM_CUSTOMER + "%"))) or 0) + 1
            cid = uuid.uuid4()
            conn.execute(insert(t.customers).values(
                customer_id=cid, run_id=self.run_id, customer_ref=f"{SIM_CUSTOMER}{n:06d}", full_name=body.full_name, gender="OTHER",
                birth_year=1985, city=body.city, province=body.province, employment_type=body.employment_type, income_band=band,
                monthly_income=income, national_id_token=f"SIM-ID-{n:09d}", phone_placeholder=body.phone or f"+92-000-{n:07d}",
                email_placeholder=email or f"sim{n}@example.invalid", home_branch_id=branch["branch_id"], customer_since=today))
            self._log(conn, actor, "customer.create", today, {"customer_id": cid, "ref": f"{SIM_CUSTOMER}{n:06d}"})
            return self._customer_out(self._customer_row(conn, cid))

    def get_customer(self, customer_id) -> dict:
        """Read-only: seeded customers can be viewed too (flagged `seeded`); every write path stays SIM- only."""
        with self.engine.connect() as conn:
            return self._customer_out(self._customer_row(conn, customer_id, any_source=True))

    def list_customers(self, q: str | None, status: str | None, limit: int, offset: int, scope: str = "sim") -> dict:
        c = t.customers
        where = [c.c.run_id == self.run_id]
        if scope == "sim":
            where.append(c.c.customer_ref.like(SIM_CUSTOMER + "%"))
        elif scope == "seeded":
            where.append(~c.c.customer_ref.like(SIM_CUSTOMER + "%"))
        if q:
            like = f"%{q.replace('%', '').replace('_', ' ')}%"
            where.append(c.c.full_name.ilike(like) | c.c.customer_ref.ilike(like))
        if status:
            where.append(c.c.status == status)
        with self.engine.connect() as conn:
            total = conn.scalar(select(func.count()).select_from(c).where(*where))
            rows = conn.execute(select(c, t.branches.c.branch_code).join(t.branches, t.branches.c.branch_id == c.c.home_branch_id)
                                .where(*where).order_by(c.c.customer_ref.desc()).limit(limit).offset(offset)).mappings().all()
            return dict(items=[self._customer_out(r) for r in rows], total=total, limit=limit, offset=offset)

    def update_customer(self, customer_id, body, actor: str) -> dict:
        changes = body.model_dump(exclude_unset=True)
        if "email" in changes and changes["email"] and not changes["email"].lower().endswith(".invalid"):
            raise SimError("Only fictional contact details are allowed: the e-mail must end with .invalid")
        if changes.get("phone") and not changes["phone"].startswith("+92-000"):
            raise SimError("Only fictional contact details are allowed: the phone must start with +92-000")
        with self.engine.begin() as conn:
            self._lock(conn)
            row = self._customer_row(conn, customer_id)
            values = {}
            for key, col in (("full_name", "full_name"), ("city", "city"), ("province", "province"), ("phone", "phone_placeholder"),
                             ("email", "email_placeholder"), ("monthly_income", "monthly_income")):
                if changes.get(key) is not None:
                    values[col] = changes[key]
            if changes.get("branch_code"):
                values["home_branch_id"] = self._branch(conn, changes["branch_code"])["branch_id"]
            if values:
                conn.execute(update(t.customers).where(t.customers.c.customer_id == row["customer_id"]).values(**values))
            self._log(conn, actor, "customer.update", self.business_date(conn), {"customer_id": row["customer_id"], "fields": sorted(values)})
            return self._customer_out(self._customer_row(conn, customer_id))

    def deactivate_customer(self, customer_id, actor: str) -> dict:
        with self.engine.begin() as conn:
            self._lock(conn)
            row = self._customer_row(conn, customer_id)
            open_accounts = conn.scalar(select(func.count()).select_from(t.accounts).where(t.accounts.c.customer_id == row["customer_id"],
                                                                                           t.accounts.c.status == "ACTIVE"))
            if open_accounts:
                raise SimError("The customer still has active financing accounts; close or settle them first", 409)
            conn.execute(update(t.customers).where(t.customers.c.customer_id == row["customer_id"]).values(status="INACTIVE"))
            self._log(conn, actor, "customer.deactivate", self.business_date(conn), {"customer_id": row["customer_id"]})
            return self._customer_out(self._customer_row(conn, customer_id))

    # ------------------------------------------------------------------ accounts
    def create_account(self, body, actor: str) -> dict:
        with self.engine.begin() as conn:
            self._lock(conn)
            today = self.business_date(conn)
            customer = self._customer_row(conn, body.customer_id)
            if customer["status"] != "ACTIVE":
                raise SimError("The customer is inactive")
            product = conn.execute(select(t.products).where(t.products.c.product_code == body.product_code)).mappings().first()
            if not product:
                raise SimError(f"Unknown product {body.product_code!r}")
            if product["category"] not in LOAN_METHOD:
                raise SimError("This simulator release supports PERSONAL_LOAN and ASSET_FINANCING products only (no credit cards yet)")
            method = product_method(product["category"], product["config"])
            installments = build_installments(body.principal, body.annual_rate_pct, body.term_months, method)
            n = (conn.scalar(select(func.count()).select_from(t.accounts).where(t.accounts.c.run_id == self.run_id,
                                                                                   t.accounts.c.account_number.like(SIM_ACCOUNT + "%"))) or 0) + 1
            account_id, number = uuid.uuid4(), f"{SIM_ACCOUNT}{n:06d}"
            backdated = body.overdue_days is not None
            first_due = today - timedelta(days=body.overdue_days) if backdated else today + timedelta(days=body.first_due_in_days)
            opened = first_due - timedelta(days=30) if backdated else today  # a back-dated loan was disbursed a month before its first due date
            dues = [add_months(first_due, k, anchor_day=first_due.day) for k in range(body.term_months)]
            effective = [self.calendar.next_business_day(d) for d in dues]
            conn.execute(insert(t.accounts).values(account_id=account_id, run_id=self.run_id, account_number=number,
                                                   customer_id=customer["customer_id"], product_id=product["product_id"],
                                                   branch_id=customer["home_branch_id"], currency=product["currency"], status="ACTIVE",
                                                   opened_date=opened))
            conn.execute(insert(t.loan_details).values(
                account_id=account_id, original_principal=money(body.principal), term_months=body.term_months,
                annual_markup_rate=body.annual_rate_pct, calculation_method=method, disbursement_date=opened, first_due_date=first_due,
                maturity_date=dues[-1], installment_amount=installments[0].amount,
                total_scheduled_markup=sum((i.interest for i in installments), ZERO)))
            conn.execute(insert(t.repayment_schedules), [dict(
                schedule_id=uuid.uuid4(), account_id=account_id, schedule_version=1, installment_no=i.no, due_date=dues[i.no - 1],
                effective_due_date=effective[i.no - 1], opening_principal=i.opening_principal,
                principal_due=i.principal, interest_due=i.interest, total_due=i.amount, status="SCHEDULED") for i in installments])
            ts = self._next_ts(conn, today, 9)
            opened_at = local_dt(opened, 9) if backdated else ts
            conn.execute(insert(t.ledger_entries).values(entry_id=uuid.uuid4(), account_id=account_id, entry_type="DISBURSEMENT",
                                                         amount=money(body.principal), entry_date=opened, posted_at=opened_at))
            acct = dict(account_id=account_id, account_number=number, customer_id=customer["customer_id"])
            self._emit(conn, acct, "ACCOUNT_CREATED", opened_at, ts, {"product_code": product["product_code"], "category": product["category"],
                                                                      "principal": money(body.principal), "term_months": body.term_months,
                                                                      "first_due_date": first_due}, today)
            if backdated:  # the same facts the daily date roll would have produced: one INSTALLMENT_DUE per installment already due
                for i in installments:
                    if effective[i.no - 1] <= today:
                        self._emit(conn, acct, "INSTALLMENT_DUE", local_dt(effective[i.no - 1], 0, 0, 1), self._next_ts(conn, today, 9), dict(
                            installment_no=i.no, due_date=dues[i.no - 1], effective_due_date=effective[i.no - 1], amount_due=i.amount), today)
            self._refresh(conn, account_id, today)
            self._log(conn, actor, "account.create", today, {"account_id": account_id, "number": number, "product": product["product_code"],
                                                              "overdue_days": body.overdue_days})
            return self._account_detail(conn, account_id, today)

    def _complete_account(self, conn, acct, rows, today: date) -> str:
        """Mark a fully settled loan COMPLETED (status CLOSED) and announce it with an ACCOUNT_CLOSED fact. Returns the closing reason."""
        reason = "MATURED" if rows and rows[-1]["effective_due_date"] <= today else "PAID_OFF_EARLY"
        conn.execute(update(t.accounts).where(t.accounts.c.account_id == acct["account_id"]).values(
            status="CLOSED", closed_date=max(today, acct["opened_date"]), close_reason=reason))
        ts = self._next_ts(conn, today, 9)
        self._emit(conn, acct, "ACCOUNT_CLOSED", ts, ts, {"reason": reason, "closed_date": today}, today)
        return reason

    def close_account(self, account_id, actor: str) -> dict:
        """Close a fully settled account (financial history is never deleted). An account with money outstanding cannot be closed. Normally
        unnecessary: the last payment completes the loan automatically."""
        aid = self._parse(account_id)
        with self.engine.begin() as conn:
            self._lock(conn)
            today = self.business_date(conn)
            acct = self._sim_account(conn, aid, lock_row=True)
            if acct["status"] != "ACTIVE":
                raise SimError("The account is already closed", 409)
            rows = self._schedule(conn, aid)
            if any(remaining(r) > ZERO for r in rows):
                raise SimError("The account still has outstanding installments; settle them (payments) before closing it", 409)
            reason = self._complete_account(conn, acct, rows, today)
            self._refresh(conn, aid, today)
            self._log(conn, actor, "account.close", today, {"account_id": aid, "reason": reason})
            return self._account_detail(conn, aid, today)

    # ------------------------------------------------------------------ overdue scenarios (demo control)
    def _overdue_plan(self, rows, today: date, key: str, city: str, custom_days: int | None = None) -> dict:
        """Pure computation: shift this loan's WHOLE timeline earlier so its oldest unpaid installment is N days late. Nothing else moves.
        `key == "CUSTOM"` uses `custom_days` (the user picked the date the installment fell due) instead of a canned story."""
        sc = OVERDUE_SCENARIOS[key] if key != "CUSTOM" else dict(
            label="Custom date", days_past_due=custom_days, partial_pct=0,
            story="You choose the date the oldest unpaid installment fell due; days past due follow from the simulated date. Use it to test thresholds such as automatic agent assignment.")
        out = dict(scenario=key, label=sc["label"], story=sc["story"], days_past_due=sc["days_past_due"], feasible=False, reason=None)
        unpaid = [r for r in rows if remaining(r) > ZERO]
        if not unpaid:
            return {**out, "reason": "Every installment is already settled"}
        oldest = unpaid[0]
        delta = (today - timedelta(days=sc["days_past_due"])) - oldest["due_date"]
        if delta >= timedelta(0):
            late = max((today - oldest["effective_due_date"]).days, 0)
            return {**out, "reason": f"The oldest unpaid installment is already {late} day(s) late; pick a scenario that is later than that"
                    if late else "This loan's next installment is further out than the scenario can reach; use a longer-running loan"}
        new_due = {r["schedule_id"]: r["due_date"] + delta for r in rows}
        new_eff = {r["schedule_id"]: self.calendar.next_business_day(new_due[r["schedule_id"]]) for r in rows}
        missed = [r for r in unpaid if new_eff[r["schedule_id"]] < today]
        if not missed:
            return {**out, "reason": "No installment would be overdue on the current simulated date"}
        overdue_amount = sum((remaining(r) for r in missed), ZERO)
        partial = money(remaining(oldest) * Decimal(sc["partial_pct"]) / Decimal(100)) if sc["partial_pct"] else ZERO
        dpd = (today - new_eff[missed[0]["schedule_id"]]).days
        net_overdue = overdue_amount - partial
        bucket = next((name for hi, name in BUCKETS if dpd <= hi), "90+ days")
        team = CITY_TEAM.get(city, "TEAM-002")
        eligible = dpd >= self.min_dpd and net_overdue >= self.min_overdue
        assigned = self.auto_assign_enabled and dpd >= self.auto_assign_min_dpd
        return {**out, "auto_assign": assigned, "auto_assign_min_dpd": self.auto_assign_min_dpd,
                "assign_note": (f"The case goes to the {TEAM_NAMES.get(team, team)} supervisor, who assigns an agent." if not self.auto_assign_enabled else
                                f"At {dpd} days past due (threshold {self.auto_assign_min_dpd}) an agent is assigned automatically." if assigned else
                                f"At {dpd} days past due (below {self.auto_assign_min_dpd}) the case stays in the team's unassigned queue for early follow-up; an agent is assigned once it reaches {self.auto_assign_min_dpd}."),
                "feasible": True, "delta_days": delta.days, "new_due": new_due, "new_eff": new_eff, "missed": [r["installment_no"] for r in missed],
                "missed_ids": [r["schedule_id"] for r in missed], "overdue_amount": net_overdue, "partial_payment": partial, "dpd": dpd, "bucket": bucket,
                "expected_case": eligible, "team_code": team, "team_name": TEAM_NAMES.get(team, team),
                "case_note": (f"Collections should open a case for the {TEAM_NAMES.get(team, team)} supervisor ({city} routing)." if eligible else
                              f"Below the collection threshold (DPD >= {self.min_dpd} and overdue >= PKR {self.min_overdue}): no case is expected.")}

    def _plan_inputs(self, conn, account_id):
        aid = self._parse(account_id)
        acct = self._sim_account(conn, aid, lock_row=True)
        city = conn.scalar(select(t.customers.c.city).where(t.customers.c.customer_id == acct["customer_id"]))
        return aid, acct, city, self._schedule(conn, aid)

    @staticmethod
    def _custom_days(today: date, due_date: date) -> int:
        days = (today - due_date).days
        if days < 1:
            raise SimError(f"Pick a date before the simulated date ({today.isoformat()}): an installment that fell due today or later is not overdue yet")
        if days > 365:
            raise SimError("Pick a date within the last 365 days")
        return days

    def overdue_scenarios(self, account_id, due_date: date | None = None) -> dict:
        with self.engine.begin() as conn:
            today = self.business_date(conn)
            aid, acct, city, rows = self._plan_inputs(conn, account_id)
            plans = [self._overdue_plan(rows, today, k, city) for k in OVERDUE_SCENARIOS]
            if due_date is not None:
                try:
                    plans.append(self._overdue_plan(rows, today, "CUSTOM", city, self._custom_days(today, due_date)))
                except SimError as exc:
                    plans.append(dict(scenario="CUSTOM", label="Custom date", story="Pick the date the oldest unpaid installment fell due.", days_past_due=0,
                                      feasible=False, reason=str(exc)))
            if acct["status"] != "ACTIVE":
                plans = [{**p, "feasible": False, "reason": "The account is closed"} for p in plans]
            clean = [{k: v for k, v in p.items() if k not in ("new_due", "new_eff", "missed_ids")} for p in plans]
            return _json(dict(account_id=aid, business_date=today, city=city, scenarios=clean))

    def simulate_overdue(self, account_id, scenario: str, actor: str, due_date: date | None = None) -> dict:
        if scenario not in OVERDUE_SCENARIOS and scenario != "CUSTOM":
            raise SimError("Unknown overdue scenario")
        with self.engine.begin() as conn:
            self._lock(conn)
            today = self.business_date(conn)
            aid, acct, city, rows = self._plan_inputs(conn, account_id)
            if acct["status"] != "ACTIVE":
                raise SimError("The account is closed", 409)
            plan = self._overdue_plan(rows, today, scenario, city, self._custom_days(today, due_date) if scenario == "CUSTOM" else None)
            if not plan["feasible"]:
                raise SimError(plan["reason"], 409)
            delta = timedelta(days=plan["delta_days"])
            s, e = t.repayment_schedules, t.banking_events
            for r in rows:
                conn.execute(update(s).where(s.c.schedule_id == r["schedule_id"]).values(
                    due_date=plan["new_due"][r["schedule_id"]], effective_due_date=plan["new_eff"][r["schedule_id"]]))
            # The disbursement moves back with the story: exactly one month before the (new) first due date, so "disbursed -> first
            # installment due -> overdue" reads at a glance on every screen. Only the loan's own dates/ledger row change; events already
            # committed to the outbox are immutable facts and are left alone.
            first_due_new = plan["new_due"][rows[0]["schedule_id"]]
            disbursed_on = add_months(first_due_new, -1, anchor_day=first_due_new.day)
            conn.execute(update(t.accounts).where(t.accounts.c.account_id == aid).values(opened_date=disbursed_on))
            loan = conn.execute(select(t.loan_details).where(t.loan_details.c.account_id == aid)).mappings().first()
            if loan:
                conn.execute(update(t.loan_details).where(t.loan_details.c.account_id == aid).values(
                    disbursement_date=disbursed_on, first_due_date=first_due_new, maturity_date=loan["maturity_date"] + delta))
            conn.execute(update(t.ledger_entries).where(t.ledger_entries.c.account_id == aid, t.ledger_entries.c.entry_type == "DISBURSEMENT")
                         .values(entry_date=disbursed_on, posted_at=local_dt(disbursed_on, 9)))
            announced = {r[0] for r in conn.execute(text("SELECT (payload->>'installment_no')::int FROM banking_events "
                                                         "WHERE account_id=:a AND event_type='INSTALLMENT_DUE'"), {"a": aid})}
            acct_ref = dict(account_id=aid, account_number=acct["account_number"], customer_id=acct["customer_id"])
            emitted = []
            for r in rows:  # the facts the daily roll would have produced: one INSTALLMENT_DUE per unpaid installment that is now due
                if remaining(r) > ZERO and plan["new_eff"][r["schedule_id"]] <= today and r["installment_no"] not in announced:
                    emitted.append(self._emit(conn, acct_ref, "INSTALLMENT_DUE", local_dt(plan["new_eff"][r["schedule_id"]], 0, 0, 1),
                                              self._next_ts(conn, today, 9), dict(
                        installment_no=r["installment_no"], due_date=plan["new_due"][r["schedule_id"]],
                        effective_due_date=plan["new_eff"][r["schedule_id"]], amount_due=r["total_due"]), today))
            self._refresh(conn, aid, today)
            self._log(conn, actor, "account.simulate_overdue", today, {"account_id": aid, "scenario": scenario, "shift_days": plan["delta_days"],
                                                                      "missed": plan["missed"], "installment_due_events": len(emitted)})
        payment = None
        if plan["partial_payment"] > ZERO:  # a separate, ordinary payment: it reaches the CMS as PAYMENT_POSTED like any other
            payment = self.post_payment(aid, PaymentIn(kind="PARTIAL", amount=plan["partial_payment"], channel="BRANCH",
                                                       idempotency_key=f"overdue-{uuid.uuid4().hex[:24]}"), actor)
        with self.engine.connect() as conn:
            detail = self._account_detail(conn, aid, today)
        public = {k: v for k, v in plan.items() if k not in ("new_due", "new_eff", "missed_ids")}
        return _json(dict(plan=public, installment_due_events=len(emitted), payment=payment, account=detail))

    def _account_summary(self, conn, row, today: date) -> dict:
        sched = self._schedule_plain(conn, row["account_id"])
        overdue = sum((remaining(r) for r in sched if r["effective_due_date"] < today and remaining(r) > ZERO), ZERO)
        outstanding = sum((r["principal_due"] - r["principal_paid"] for r in sched), ZERO)
        nxt = next((r for r in sched if remaining(r) > ZERO), None)
        late = [r["effective_due_date"] for r in sched if r["effective_due_date"] < today and remaining(r) > ZERO]
        overdue_since = min(late) + timedelta(days=1) if late else None  # the day after the oldest unpaid due date: when it starts counting as overdue
        pt = t.payment_transactions
        last_payment_at = conn.scalar(select(func.max(pt.c.posted_at)).where(pt.c.account_id == row["account_id"], pt.c.status == "POSTED"))
        return _json(dict(last_payment_at=last_payment_at, account_id=row["account_id"], account_number=row["account_number"], customer_id=row["customer_id"],
                          seeded=not row["account_number"].startswith(SIM_ACCOUNT),
                          status=row["status"], opened_date=row["opened_date"], closed_date=row["closed_date"], close_reason=row["close_reason"],
                          overdue_since=overdue_since, overdue_days=(today - overdue_since).days if overdue_since else None,
                          outstanding_balance=outstanding, overdue_amount=overdue,
                          overdue_installments=sum(1 for r in sched if r["effective_due_date"] < today and remaining(r) > ZERO),
                          next_due_date=nxt["effective_due_date"] if nxt else None, next_due_amount=remaining(nxt) if nxt else None))

    def _schedule_plain(self, conn, account_id):
        s = t.repayment_schedules
        return conn.execute(select(s).where(s.c.account_id == account_id, s.c.superseded_on.is_(None)).order_by(s.c.installment_no)).mappings().all()

    def list_accounts(self, customer_id, q, limit, offset, scope: str = "sim") -> dict:
        a, c = t.accounts, t.customers
        where = [a.c.run_id == self.run_id]
        if scope == "sim":
            where.append(a.c.account_number.like(SIM_ACCOUNT + "%"))
        elif scope == "seeded":
            where.append(~a.c.account_number.like(SIM_ACCOUNT + "%"))
        if customer_id:
            where.append(a.c.customer_id == uuid.UUID(str(customer_id)))
        if q:
            where.append(a.c.account_number.ilike(f"%{q}%") | c.c.full_name.ilike(f"%{q}%"))
        with self.engine.connect() as conn:
            today = self.business_date(conn)
            base = select(a, c.c.full_name, c.c.customer_ref, t.products.c.product_code, t.products.c.product_name, t.products.c.category,
                          t.products.c.config).select_from(
                a.join(c, c.c.customer_id == a.c.customer_id).join(t.products, t.products.c.product_id == a.c.product_id)).where(*where)
            total = conn.scalar(select(func.count()).select_from(base.subquery()))
            rows = conn.execute(base.order_by(a.c.account_number.desc()).limit(limit).offset(offset)).mappings().all()
            items = [{**self._account_summary(conn, r, today), "customer_name": r["full_name"], "customer_ref": r["customer_ref"],
                      "product_code": r["product_code"], "product_name": r["product_name"], "category": r["category"],
                      "product_family": (r["config"] or {}).get("family"), "business_group": (r["config"] or {}).get("business_group")}
                     for r in rows]
            return dict(items=items, total=total, limit=limit, offset=offset)

    def _account_detail(self, conn, account_id, today: date) -> dict:
        row = self._sim_account(conn, account_id, any_source=True)
        c = t.customers
        cust = conn.execute(select(c.c.customer_id, c.c.customer_ref, c.c.full_name).where(c.c.customer_id == row["customer_id"])).mappings().one()
        prow = conn.execute(select(t.products.c.product_code, t.products.c.product_name, t.products.c.category, t.products.c.config)
                            .where(t.products.c.product_id == row["product_id"])).mappings().one()
        prod = dict(product_code=prow["product_code"], product_name=prow["product_name"], category=prow["category"],
                    family=(prow["config"] or {}).get("family"), business_group=(prow["config"] or {}).get("business_group"))
        loan = conn.execute(select(t.loan_details).where(t.loan_details.c.account_id == account_id)).mappings().first()
        sched = self._schedule_plain(conn, account_id)
        p = t.payment_transactions
        payments = []
        for r in conn.execute(select(p).where(p.c.account_id == account_id).order_by(p.c.initiated_at.desc(), p.c.transaction_id)).mappings():
            payments.append(_json(dict(
                transaction_id=r["transaction_id"], txn_type=r["txn_type"], status=r["status"], amount=r["amount"], channel=r["channel"],
                initiated_at=r["initiated_at"], failure_reason=r["failure_reason"], posted_at=r["posted_at"], effective_date=r["effective_date"], payment_context=r["payment_context"],
                reverses_transaction_id=r["reverses_transaction_id"], reversal_reason=r["reversal_reason"])))
        reversed_ids = {x["reverses_transaction_id"] for x in payments if x["reverses_transaction_id"]}
        for x in payments:
            x["reversed"] = x["transaction_id"] in reversed_ids
        events = conn.execute(select(t.banking_events.c.event_id, t.banking_events.c.event_type, t.banking_events.c.account_sequence,
                                     t.banking_events.c.occurred_at, t.banking_events.c.recorded_at)
                              .where(t.banking_events.c.account_id == account_id).order_by(t.banking_events.c.account_sequence.desc()).limit(25)).mappings()
        return _json(dict(
            **self._account_summary(conn, row, today), customer=dict(cust), product=prod, business_date=today,
            terms=dict(loan) if loan else None, assumptions="Synthetic demonstration terms; not a real bank product.",
            schedule=[dict(installment_no=r["installment_no"], due_date=r["due_date"], effective_due_date=r["effective_due_date"],
                           amount=r["total_due"], principal=r["principal_due"], interest=r["interest_due"], paid=r["principal_paid"] + r["interest_paid"],
                           remaining=remaining(r), status=derive_status(r, today), last_payment_date=r["last_payment_effective_date"])
                      for r in sched],
            payments=payments, events=[dict(r) for r in events]))

    def get_account(self, account_id) -> dict:
        with self.engine.connect() as conn:
            return self._account_detail(conn, self._parse(account_id), self.business_date(conn))

    # ------------------------------------------------------------------ transaction trail
    def account_trail(self, account_id) -> dict:
        """The loan's history as a ledger: one row per fact that changed its position (disbursement, installment falling due, becoming
        overdue, payment, reversal, failed attempt), oldest first, each carrying the balances AFTER that row. Nothing here is stored: the
        trail is replayed from the schedule and the posted allocations, so it can never disagree with them. `consistent` says whether the
        replay ended on the same overdue/outstanding figures the account shows today (it cannot for restructured/waived history)."""
        aid = self._parse(account_id)
        with self.engine.connect() as conn:
            today = self.business_date(conn)
            acct = self._sim_account(conn, aid, any_source=True)
            sched = self._schedule_plain(conn, aid)
            if not sched:
                return _json(dict(account_id=aid, account_number=acct["account_number"], business_date=today, consistent=True, items=[],
                                  note="This account has no repayment schedule, so there is no installment trail."))
            prow = conn.execute(select(t.products.c.product_code, t.products.c.product_name, t.products.c.category, t.products.c.config)
                                .where(t.products.c.product_id == acct["product_id"])).mappings().first()
            pcfg = (prow["config"] or {}) if prow else {}
            product = dict(product_code=prow["product_code"], product_name=prow["product_name"], category=prow["category"], family=pcfg.get("family"),
                           business_group=pcfg.get("business_group")) if prow else None
            label = (pcfg.get("family") or (prow["product_name"] if prow else "")) or ""
            state = {r["schedule_id"]: dict(no=r["installment_no"], eff=r["effective_due_date"], total=r["total_due"], principal=r["principal_due"],
                                            pp=ZERO, ip=ZERO) for r in sched}
            ev: list[dict] = []  # prio orders rows that share a timestamp

            led = t.ledger_entries
            dis = conn.execute(select(led).where(led.c.account_id == aid, led.c.entry_type == "DISBURSEMENT").order_by(led.c.posted_at).limit(1)).mappings().first()
            if dis:  # "simulate overdue" moves the loan's dates back (entry_date) but not the moment the row was written, so trust the earlier of the two
                at = local_dt(dis["entry_date"], 9) if dis["entry_date"] < local_date(dis["posted_at"]) else dis["posted_at"]
                ev.append(dict(at=at, prio=0, kind="DISBURSED", title="Loan disbursed", amount=dis["amount"]))
            else:
                loan = conn.execute(select(t.loan_details).where(t.loan_details.c.account_id == aid)).mappings().first()
                if loan:
                    ev.append(dict(at=local_dt(acct["opened_date"], 9), prio=0, kind="DISBURSED", title="Loan disbursed", amount=loan["original_principal"]))
            for sid, st in state.items():
                if st["eff"] <= today:
                    ev.append(dict(at=local_dt(st["eff"], 0, 0, 1), prio=1, kind="INSTALLMENT_DUE", title=f"Installment {st['no']} fell due",
                                   amount=st["total"], installment_no=st["no"], detail=f"Due {st['eff'].isoformat()}", sid=sid))
                if st["eff"] + timedelta(days=1) <= today:
                    ev.append(dict(at=local_dt(st["eff"] + timedelta(days=1), 0, 0, 1), prio=2, kind="BECAME_OVERDUE",
                                   title=f"Installment {st['no']} became overdue", installment_no=st["no"], sid=sid))
            p, al = t.payment_transactions, t.payment_allocations
            allocs: dict = {}
            for a in conn.execute(select(al).where(al.c.account_id == aid)).mappings():
                allocs.setdefault(a["transaction_id"], []).append(a)
            stray = False
            for r in conn.execute(select(p).where(p.c.account_id == aid)).mappings():
                at = r["posted_at"] or r["initiated_at"]
                base = dict(at=at, prio=3, amount=r["amount"], transaction_id=r["transaction_id"], status=r["status"], txn_type=r["txn_type"])
                if r["status"] == "FAILED":
                    ev.append({**base, "kind": "PAYMENT_FAILED", "title": "Payment attempt failed",
                               "detail": (r["failure_reason"] or "").replace("_", " ").lower() + f" via {r['channel'].lower()}", "applies": []})
                    continue
                if r["status"] != "POSTED":
                    ev.append({**base, "kind": "PAYMENT_PENDING", "title": "Payment pending", "detail": f"via {r['channel'].lower()}", "applies": []})
                    continue
                applies, parts = [], {}
                for a in allocs.get(r["transaction_id"], []):
                    if a["schedule_id"] not in state or a["component"] not in ("PRINCIPAL", "INTEREST"):
                        stray = True
                        continue
                    sign = 1 if a["allocation_type"] == "APPLY" else -1
                    applies.append((a["schedule_id"], a["component"], sign * a["amount"]))
                    parts.setdefault(state[a["schedule_id"]]["no"], []).append(f"{a['component'].lower()} {money(a['amount'])}")
                where = "; ".join(f"installment {n}: " + ", ".join(v) for n, v in sorted(parts.items()))
                if r["txn_type"] == "REVERSAL":
                    ev.append({**base, "kind": "PAYMENT_REVERSED", "title": "Payment reversed", "applies": applies,
                               "detail": ((r["reversal_reason"] or "").replace("_", " ").lower() + ("; " if where else "") + where).strip("; ")})
                else:
                    ctx = r["payment_context"].replace("_", " ").lower()
                    ev.append({**base, "kind": "PAYMENT", "title": "Payment received", "applies": applies,
                               "detail": f"{ctx} via {r['channel'].lower()}" + (f" → {where}" if where else "")})
            closed = conn.execute(select(t.banking_events.c.occurred_at, t.banking_events.c.payload).where(
                t.banking_events.c.account_id == aid, t.banking_events.c.event_type == "ACCOUNT_CLOSED")
                .order_by(t.banking_events.c.account_sequence).limit(1)).mappings().first()
            if closed:
                code = str((closed["payload"] or {}).get("reason", ""))
                why = code.replace("_", " ").lower()
                if code in ("MATURED", "PAID_OFF_EARLY", "EARLY_SETTLEMENT"):
                    ev.append(dict(at=closed["occurred_at"], prio=4, kind="LOAN_COMPLETED", title="Loan completed · paid out",
                                   detail=f"Fully repaid ({why}); the account is closed"))
                else:
                    ev.append(dict(at=closed["occurred_at"], prio=4, kind="LOAN_COMPLETED", title="Account closed",
                                   detail=(why or "closed") + "; the account is closed"))
            ev.sort(key=lambda e: (e["at"], e["prio"]))

            def position(as_of: date) -> dict:
                paid = overdue = upcoming = outstanding = ZERO
                nxt: tuple | None = None  # the next installment still to be paid that is not overdue yet: (due date, number, amount left)
                for st in state.values():
                    rem = max(st["total"] - st["pp"] - st["ip"], ZERO)
                    paid += st["pp"] + st["ip"]
                    outstanding += st["principal"] - st["pp"]
                    if rem > ZERO:
                        if st["eff"] < as_of:
                            overdue += rem
                        else:
                            upcoming += rem
                            if nxt is None or (st["eff"], st["no"]) < nxt[:2]:
                                nxt = (st["eff"], st["no"], rem)
                return dict(paid_to_date=paid, overdue_amount=overdue, upcoming_amount=upcoming, outstanding_balance=outstanding,
                            next_installment_amount=nxt[2] if nxt else ZERO)

            items = []
            for e in ev:
                for sid, comp, amt in e.get("applies", []):
                    state[sid]["pp" if comp == "PRINCIPAL" else "ip"] += amt
                if e["kind"] == "BECAME_OVERDUE":
                    st = state[e["sid"]]
                    unpaid = st["total"] - st["pp"] - st["ip"]
                    if unpaid <= ZERO:
                        continue  # settled before it could become overdue
                    e["amount"], e["detail"] = unpaid, "Unpaid at midnight after the due date" + (f" · {label}" if label else "")
                as_of = min(local_date(e["at"]), today)
                items.append(dict(seq=len(items) + 1, at=e["at"], business_date=as_of, kind=e["kind"], title=e["title"], detail=e.get("detail"),
                                  amount=e.get("amount"), installment_no=e.get("installment_no"), transaction_id=e.get("transaction_id"),
                                  status=e.get("status"), **position(as_of)))
            now = position(today)
            cur_overdue = sum((remaining(r) for r in sched if r["effective_due_date"] < today and remaining(r) > ZERO), ZERO)
            cur_out = sum((r["principal_due"] - r["principal_paid"] for r in sched), ZERO)
            consistent = not stray and now["overdue_amount"] == cur_overdue and now["outstanding_balance"] == cur_out
            return _json(dict(account_id=aid, account_number=acct["account_number"], business_date=today, consistent=consistent, product=product,
                              items=items))

    @staticmethod
    def _parse(value) -> uuid.UUID:
        try:
            return uuid.UUID(str(value))
        except ValueError:
            raise NotFound("Simulated account not found") from None

    # ------------------------------------------------------------------ payments
    def _obligations(self, rows) -> list[Obligation]:
        out = []
        for r in rows:
            if remaining(r) <= ZERO and r["effective_due_date"] is None:
                continue
            ob = Obligation(oid=r["schedule_id"], kind="INSTALLMENT", no=r["installment_no"], due_date=r["due_date"],
                            eff_due=r["effective_due_date"], due={"INTEREST": r["interest_due"], "PRINCIPAL": r["principal_due"]})
            ob.paid = {"INTEREST": r["interest_paid"] + r["interest_waived"], "PRINCIPAL": r["principal_paid"]}
            out.append(ob)
        return out

    def post_payment(self, account_id, body, actor: str) -> dict:
        aid = self._parse(account_id)
        with self.engine.begin() as conn:
            self._lock(conn)
            today = self.business_date(conn)
            acct = self._sim_account(conn, aid, lock_row=True)
            p = t.payment_transactions
            dup = conn.execute(select(p).where(p.c.account_id == aid, p.c.idempotency_key == body.idempotency_key)).mappings().first()
            if dup:  # a repeated submission returns the original result and emits nothing new
                return _json(dict(transaction_id=dup["transaction_id"], amount=dup["amount"], status=dup["status"], duplicate=True))
            if acct["status"] != "ACTIVE":
                raise SimError("The account is closed", 409)
            rows = self._schedule(conn, aid)
            unpaid = [r for r in rows if remaining(r) > ZERO]
            if not unpaid:
                raise SimError("Nothing is outstanding on this account", 409)
            overdue = [r for r in unpaid if r["effective_due_date"] < today]
            if body.kind == "PARTIAL":
                if body.amount is None:
                    raise SimError("A partial payment needs an amount")
                amount, context = money(body.amount), "REGULAR"
            elif body.kind == "FULL_INSTALLMENT":
                amount, context = remaining(unpaid[0]), "REGULAR"
            elif body.kind == "FULL_PAYOFF":  # the customer pays out the whole loan: every unpaid installment, overdue or not
                amount, context = sum((remaining(r) for r in unpaid), ZERO), "PAYOFF"
            else:
                if not overdue:
                    raise SimError("There is no overdue amount to settle", 409)
                amount, context = sum((remaining(r) for r in overdue), ZERO), "OVERDUE_SETTLEMENT"
            if amount > sum((remaining(r) for r in unpaid), ZERO):
                raise SimError("The payment exceeds the outstanding obligations")
            plan = allocate_fifo(amount, self._obligations(unpaid))
            by_oid = {r["schedule_id"]: r for r in unpaid}
            txn_id, ts = uuid.uuid4(), self._next_ts(conn, today, 9)
            conn.execute(insert(p).values(transaction_id=txn_id, account_id=aid, txn_type="PAYMENT", status="POSTED", amount=amount,
                                          currency=acct["currency"], channel=body.channel, initiated_at=ts, posted_at=ts, effective_date=today,
                                          payment_context=context, idempotency_key=body.idempotency_key))
            s = t.repayment_schedules
            allocations = []
            for ob, comp, amt in plan:
                row = by_oid[ob.oid]
                col = "interest_paid" if comp == "INTEREST" else "principal_paid"
                conn.execute(update(s).where(s.c.schedule_id == ob.oid).values({col: row[col] + amt, "last_payment_effective_date": today}))
                conn.execute(insert(t.payment_allocations).values(allocation_id=uuid.uuid4(), transaction_id=txn_id, account_id=aid,
                                                                  allocation_type="APPLY", component=comp, amount=amt, schedule_id=ob.oid))
                allocations.append(dict(installment_no=ob.no, component=comp, amount=amt))
            event_id = self._emit(conn, acct, "PAYMENT_POSTED", ts, ts, dict(
                transaction_id=txn_id, amount=amount, channel=body.channel, effective_date=today, payment_context=context,
                allocations=allocations), today)
            completed = None
            if not any(remaining(r) > ZERO for r in self._schedule(conn, aid)):  # nothing left to pay: the loan is completed, no manual step
                completed = self._complete_account(conn, acct, rows, today)
            self._refresh(conn, aid, today)
            self._log(conn, actor, f"payment.{body.kind.lower()}", today, {"account_id": aid, "transaction_id": txn_id, "amount": amount,
                                                                           "loan_completed": completed})
            return _json(dict(transaction_id=txn_id, amount=amount, status="POSTED", event_id=event_id, allocations=allocations, duplicate=False,
                              completed=completed is not None, close_reason=completed))

    def reverse_payment(self, account_id, txn_id, body, actor: str) -> dict:
        aid = self._parse(account_id)
        with self.engine.begin() as conn:
            self._lock(conn)
            today = self.business_date(conn)
            acct = self._sim_account(conn, aid, lock_row=True)
            p = t.payment_transactions
            dup = conn.execute(select(p).where(p.c.account_id == aid, p.c.idempotency_key == body.idempotency_key)).mappings().first()
            if dup:
                return _json(dict(transaction_id=dup["transaction_id"], amount=dup["amount"], status=dup["status"], duplicate=True))
            if acct["status"] != "ACTIVE":
                raise SimError("The loan is completed and closed, so its payments can no longer be reversed", 409)
            orig = conn.execute(select(p).where(p.c.transaction_id == self._parse(txn_id), p.c.account_id == aid).with_for_update()).mappings().first()
            if not orig or orig["txn_type"] != "PAYMENT" or orig["status"] != "POSTED":
                raise NotFound("Posted payment not found")
            if conn.scalar(select(func.count()).select_from(p).where(p.c.reverses_transaction_id == orig["transaction_id"])):
                raise SimError("The payment is already reversed", 409)
            rid, ts = uuid.uuid4(), self._next_ts(conn, today, 9)
            conn.execute(insert(p).values(transaction_id=rid, account_id=aid, txn_type="REVERSAL", status="POSTED", amount=orig["amount"],
                                          currency=orig["currency"], channel=orig["channel"], initiated_at=ts, posted_at=ts, effective_date=today,
                                          reverses_transaction_id=orig["transaction_id"], reversal_reason=body.reason,
                                          payment_context=orig["payment_context"], idempotency_key=body.idempotency_key))
            s, al = t.repayment_schedules, t.payment_allocations
            for a in conn.execute(select(al).where(al.c.transaction_id == orig["transaction_id"], al.c.allocation_type == "APPLY")).mappings().all():
                row = conn.execute(select(s).where(s.c.schedule_id == a["schedule_id"])).mappings().one()
                col = "interest_paid" if a["component"] == "INTEREST" else "principal_paid"
                conn.execute(update(s).where(s.c.schedule_id == a["schedule_id"]).values({col: row[col] - a["amount"]}))
                conn.execute(insert(al).values(allocation_id=uuid.uuid4(), transaction_id=rid, account_id=aid, allocation_type="REVERSAL",
                                               component=a["component"], amount=a["amount"], schedule_id=a["schedule_id"]))
            event_id = self._emit(conn, acct, "PAYMENT_REVERSED", ts, ts, dict(
                transaction_id=rid, reverses_transaction_id=orig["transaction_id"], amount=orig["amount"], reason=body.reason), today)
            self._refresh(conn, aid, today)
            self._log(conn, actor, "payment.reverse", today, {"account_id": aid, "transaction_id": rid, "reverses": orig["transaction_id"]})
            return _json(dict(transaction_id=rid, amount=orig["amount"], status="POSTED", event_id=event_id, duplicate=False))

    # ------------------------------------------------------------------ business date
    def advance(self, *, days: int | None, to_date: date | None, actor: str, action: str = "date.advance") -> dict:
        with self.engine.begin() as conn:
            self._lock(conn)
            old = self.business_date(conn)
            new = to_date or old + timedelta(days=days or 1)
            if new <= old:
                raise SimError("The simulated business date can only move forward")
            if (new - old).days > MAX_ADVANCE_DAYS:
                raise SimError(f"Advance at most {MAX_ADVANCE_DAYS} days at a time")
            conn.execute(text("UPDATE simulator.state SET business_date=:d, updated_at=now() WHERE run_id=:r"), {"d": new, "r": self.run_id})
            # Downstream services (Delinquency's adapter, Collections' seed_run clock) read the run's reference date.
            conn.execute(update(t.seed_runs).where(t.seed_runs.c.run_id == self.run_id).values(as_of_date=new))
            s, a = t.repayment_schedules, t.accounts
            due = conn.execute(select(s, a.c.account_number, a.c.customer_id).join(a, a.c.account_id == s.c.account_id).where(
                a.c.run_id == self.run_id, a.c.account_number.like(SIM_ACCOUNT + "%"), a.c.status == "ACTIVE", s.c.superseded_on.is_(None),
                s.c.effective_due_date > old, s.c.effective_due_date <= new).order_by(s.c.effective_due_date, s.c.account_id, s.c.installment_no)).mappings().all()
            emitted = []
            for r in due:
                occurred = local_dt(r["effective_due_date"], 0, 0, 1)
                recorded = self._next_ts(conn, new, 0)
                acct = dict(account_id=r["account_id"], account_number=r["account_number"], customer_id=r["customer_id"])
                emitted.append(self._emit(conn, acct, "INSTALLMENT_DUE", occurred, recorded, dict(
                    installment_no=r["installment_no"], due_date=r["due_date"], effective_due_date=r["effective_due_date"],
                    amount_due=r["total_due"]), new))
            for account_id in conn.scalars(select(a.c.account_id).where(a.c.run_id == self.run_id, a.c.account_number.like(SIM_ACCOUNT + "%"))).all():
                self._refresh(conn, account_id, new)
            self._log(conn, actor, action, new, {"from": old, "to": new, "installments_due": len(due)})
            return _json(dict(previous_date=old, business_date=new, installment_due_events=len(emitted)))

    def advance_past_due(self, body, actor: str) -> dict:
        aid = self._parse(body.account_id)
        with self.engine.connect() as conn:
            today = self.business_date(conn)
            self._sim_account(conn, aid)
            unpaid = [r for r in self._schedule_plain(conn, aid) if remaining(r) > ZERO]
        if not unpaid:
            raise SimError("Nothing is outstanding on this account", 409)
        target = unpaid[0]["effective_due_date"] + timedelta(days=body.days_past_due)
        if target <= today:
            raise SimError(f"The account is already {(today - unpaid[0]['effective_due_date']).days} day(s) past its oldest unpaid due date", 409)
        return self.advance(days=None, to_date=target, actor=actor, action="date.simulate_missed_installment")
