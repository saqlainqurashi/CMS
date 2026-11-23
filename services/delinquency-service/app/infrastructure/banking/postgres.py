"""Read-only, repeatable-read synthetic upstream adapter. Never uses final paid totals for historical dates."""

from datetime import time
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, text

from app.core.config import Settings
from app.core.exceptions import NotFound, Unprocessable
from app.domain.calculation import Obligation, calculate
from app.infrastructure.banking.base import INCOMING_TYPES
from app.schemas.contracts import Evaluation, Snapshot


class PostgresBankingAdapter:
    def __init__(self, engine: Engine, settings: Settings):
        self.engine, self.settings, self.s = engine, settings, settings.banking_schema

    def _connect(self):
        return self.engine.connect().execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)

    def ping(self):
        with self._connect() as c:
            c.execute(text(f"SELECT account_id FROM {self.s}.accounts LIMIT 1"))

    def accounts(self, evaluation, after, limit):
        with self._connect() as c:
            return list(
                c.scalars(
                    text(f"""SELECT account_id FROM {self.s}.accounts WHERE run_id=:run
                AND opened_date<=:day AND (CAST(:after AS uuid) IS NULL OR account_id>:after)
                ORDER BY account_id LIMIT :limit"""),
                    dict(run=self.settings.banking_run_id, day=evaluation.business_date, after=after, limit=limit),
                )
            )

    def snapshot(self, account_id: UUID, evaluation: Evaluation) -> Snapshot:
        s, cfg = self.s, self.settings
        params = dict(id=account_id, day=evaluation.business_date, cutoff=evaluation.cutoff, run=cfg.banking_run_id)
        with self._connect() as c:
            a = (
                c.execute(
                    text(f"""SELECT a.*, p.category AS product, b.branch_code AS branch, c.customer_ref,
                r.as_of_date AS seed_as_of, r.config AS seed_config, ld.early_settlement_date,
                (SELECT risk_band FROM {s}.risk_profiles rp WHERE rp.customer_id=a.customer_id
                   AND rp.effective_date<=:day ORDER BY effective_date DESC, profile_source DESC LIMIT 1) AS risk_band
                FROM {s}.accounts a JOIN {s}.customers c USING(customer_id) JOIN {s}.products p USING(product_id)
                JOIN {s}.branches b USING(branch_id) JOIN {s}.seed_runs r ON r.run_id=a.run_id
                LEFT JOIN {s}.loan_details ld USING(account_id)
                WHERE a.account_id=:id AND a.run_id=:run AND a.opened_date<=:day AND r.status='LOADED'"""),
                    params,
                )
                .mappings()
                .first()
            )
            if not a:
                raise NotFound("Account is unavailable in the selected banking run/date")
            if evaluation.business_date > a["seed_as_of"]:
                raise Unprocessable("Business date exceeds the synthetic run reference date")
            raw = (
                c.execute(
                    text(f"""SELECT * FROM {s}.delinquency_snapshots WHERE account_id=:id AND snapshot_date<=:day
                ORDER BY snapshot_date DESC, CASE snapshot_reason WHEN 'AS_OF' THEN 0 WHEN 'TRANSITION' THEN 1 ELSE 2 END LIMIT 1"""),
                    params,
                )
                .mappings()
                .first()
            )
            source_date = evaluation.business_date
            start = None
            if cfg.mode == "authoritative":
                if evaluation.posting_cutoff and evaluation.cutoff.astimezone(ZoneInfo("Asia/Karachi")).timetz().replace(
                    tzinfo=None
                ) != time(23, 59, 59, 999999):
                    raise Unprocessable("Synthetic authoritative snapshots support end-of-day cutoffs only")
                if not raw:
                    raise Unprocessable("No authoritative delinquency snapshot is available")
                fields = {
                    k: raw[k]
                    for k in (
                        "dpd",
                        "bucket",
                        "overdue_amount",
                        "overdue_obligation_count",
                        "oldest_unpaid_due_date",
                        "is_collection_eligible",
                    )
                }
                source_date, start = raw["snapshot_date"], raw["delinquency_start_date"]
                version = raw["policy_version"]
            else:
                # Prevent silently applying a different synthetic financial policy to the same seed run.
                policy = a["seed_config"].get("policy", {})
                for key in ("grace_days", "tolerance"):
                    if key in policy and Decimal(str(policy[key])) != Decimal(str(getattr(cfg, key))):
                        raise Unprocessable("Configured calculation policy differs from banking run")
                obligations = []
                for r in c.execute(
                    text(f"""SELECT rs.schedule_id AS oid, rs.effective_due_date, rs.total_due AS due,
                    rs.superseded_on, rs.status FROM {s}.repayment_schedules rs WHERE rs.account_id=:id"""),
                    params,
                ).mappings():
                    active = not (r["superseded_on"] and r["superseded_on"] <= evaluation.business_date)
                    if (
                        r["status"] == "SETTLED_EARLY"
                        and a["early_settlement_date"]
                        and a["early_settlement_date"] <= evaluation.business_date
                    ):
                        active = False
                    obligations.append(dict(r, active=active))
                for r in c.execute(
                    text(f"""SELECT statement_id AS oid, effective_due_date, own_minimum_due AS due
                    FROM {s}.card_statements WHERE account_id=:id AND statement_date<=:day"""),
                    params,
                ).mappings():
                    obligations.append(dict(r, active=True))
                # Exact signed moves, tied to their original obligation; MIN_DUE only for cards.
                moves = (
                    c.execute(
                        text(f"""SELECT al.*, t.txn_type, t.reverses_transaction_id
                    FROM {s}.payment_allocations al JOIN {s}.payment_transactions t USING(transaction_id)
                    WHERE al.account_id=:id AND t.account_id=:id AND t.status='POSTED' AND t.posted_at<=:cutoff
                    AND (al.schedule_id IS NOT NULL OR al.component='MIN_DUE')"""),
                        params,
                    )
                    .mappings()
                    .all()
                )
                paid: dict[UUID, Decimal] = {}
                applied: dict[tuple, Decimal] = {}
                reversed_amounts: dict[tuple, Decimal] = {}
                targets = {o["oid"] for o in obligations}
                for r in moves:
                    oid = r["schedule_id"] or r["statement_id"]
                    if oid not in targets:
                        raise Unprocessable("Allocation target is not an obligation of this account")
                    if (r["allocation_type"] == "REVERSAL") != (r["txn_type"] == "REVERSAL"):
                        raise Unprocessable("Allocation type does not match transaction")
                    if r["txn_type"] == "PAYMENT":
                        allocation_key = (r["transaction_id"], oid, r["component"])
                        applied[allocation_key] = applied.get(allocation_key, Decimal("0")) + r["amount"]
                    else:
                        allocation_key = (r["reverses_transaction_id"], oid, r["component"])
                        reversed_amounts[allocation_key] = reversed_amounts.get(allocation_key, Decimal("0")) + r["amount"]
                    paid[oid] = paid.get(oid, Decimal("0")) + (r["amount"] if r["allocation_type"] == "APPLY" else -r["amount"])
                if any(amount > applied.get(key, Decimal("0")) for key, amount in reversed_amounts.items()):
                    raise Unprocessable("Cumulative reversals do not match original posted allocations")
                obs = [
                    Obligation(str(o["oid"]), o["effective_due_date"], o["due"], paid.get(o["oid"], Decimal("0")), o["active"])
                    for o in obligations
                ]
                fields = calculate(
                    obs,
                    evaluation.business_date,
                    tolerance=cfg.tolerance,
                    grace_days=cfg.grace_days,
                    min_dpd=cfg.collection_min_dpd,
                    min_overdue=cfg.collection_min_overdue,
                )
                version = cfg.policy_version
                if raw and raw["snapshot_date"] == evaluation.business_date and evaluation.posting_cutoff is None:
                    fields["upstream_overdue_amount"] = raw["overdue_amount"]
                    fields["overdue_difference"] = fields["overdue_amount"] - raw["overdue_amount"]
                # Derive episode onset from timeline markers and confirmed allocation changes. Do not assume due+1 after a reversal.
                if fields["bucket"] != "CURRENT":
                    markers = (
                        c.execute(
                            text(f"""SELECT event_type, occurred_at FROM {s}.banking_events
                        WHERE account_id=:id AND occurred_at<=:cutoff AND event_type IN ('ACCOUNT_DELINQUENT','DELINQUENCY_CURED')
                        ORDER BY occurred_at DESC, account_sequence DESC LIMIT 1"""),
                            params,
                        )
                        .mappings()
                        .first()
                    )
                    if markers and markers["event_type"] == "ACCOUNT_DELINQUENT":
                        start = markers["occurred_at"].astimezone(ZoneInfo("Asia/Karachi")).date()
            resource = {
                "portfolio_id": {"PERSONAL_LOAN": "PF-PERSONAL-LOAN", "CREDIT_CARD": "PF-CARDS", "ASSET_FINANCING": "PF-SCOOTY"}[
                    a["product"]
                ],
                **cfg.branch_scope_map.get(a["branch"], {}),
            }
            return Snapshot(
                account_id=account_id,
                customer_id=a["customer_id"],
                customer_ref=a["customer_ref"],
                product=a["product"],
                branch=a["branch"],
                risk_band=a["risk_band"],
                currency=a["currency"],
                resource=resource,
                **fields,
                delinquency_start_date=start,
                effective_date=source_date,
                source_system=cfg.source_system,
                policy_version=version,
            )

    def events(self, evaluation, cursor, limit):
        with self._connect() as c:
            return [
                dict(r)
                for r in c.execute(
                    text(f"""SELECT e.*, d.delivery_id, d.delivered_at
                FROM {self.s}.event_delivery_status d JOIN {self.s}.banking_events e USING(event_id)
                JOIN {self.s}.accounts a ON a.account_id=e.account_id
                WHERE a.run_id=:run AND e.event_type=ANY(:types) AND d.delivered_at<=:cutoff
                AND e.recorded_at<=:cutoff AND e.occurred_at<=:cutoff
                AND (d.delivered_at,d.delivery_id)>(:ts,:delivery)
                ORDER BY d.delivered_at,d.delivery_id LIMIT :limit"""),
                    dict(
                        run=self.settings.banking_run_id,
                        types=list(INCOMING_TYPES),
                        cutoff=evaluation.cutoff,
                        ts=cursor[0],
                        delivery=cursor[1],
                        limit=limit,
                    ),
                ).mappings()
            ]

    def event(self, event_id):
        with self._connect() as c:
            r = (
                c.execute(
                    text(f"""SELECT e.* FROM {self.s}.banking_events e JOIN {self.s}.accounts a ON a.account_id=e.account_id
                WHERE e.event_id=:id AND a.run_id=:run"""),
                    dict(id=event_id, run=self.settings.banking_run_id),
                )
                .mappings()
                .first()
            )
            if not r or r["event_type"] not in INCOMING_TYPES:
                raise NotFound("Banking event not found")
            return dict(r)
