# Banking Simulator (development / demo only)

A deliberately small stand-in for the bank's LMS/CBS: fictional customers, financing accounts with generated repayment schedules, payments, and an explicit **simulated business date**. It is not the CMS and
it is not a core banking system. It exists so customer, loan, repayment and missed-payment facts **originate upstream** and reach the CMS only through the integration layer and Kafka.

* Refuses to start with `APP_ENV=production`; all endpoints need `platform.simulator.manage` (the `CBS_OPERATOR` role, login `cbs`; no longer SUPER_ADMIN), checked with IAM on every request (fail closed).
* Writes the shared `data_seed` banking tables for `BANKING_RUN_ID`, **only rows whose reference starts with `SIM-`**, so the seeded portfolio can never be changed. Reuses `seed.models.tables` and
  `seed.simulation.financial_rules` (schedule maths, oldest-first FIFO allocation: interest then principal) instead of inventing a second model.
* Facts leave the bank only as `banking_events` rows committed **in the same transaction** as the change (transactional outbox). It never writes `event_delivery_status` (the seeder's fake broker) and never touches Delinquency, Collections or Kafka.
* **Business date.** `simulator.state.business_date` (starts at the run's reference date) is the only clock; it also updates `seed_runs.as_of_date`, which Delinquency's adapter and Collections' `seed_run` clock follow. All timestamps derive from it and strictly increase. The system clock is never touched.
  Advancing the date emits `INSTALLMENT_DUE` for every installment that fell due in the interval, whether or not it is paid. "Simulate missed installment" only advances the timeline to just past the oldest unpaid due date.
* **Status is derived**: an installment is `OVERDUE` only if the date has passed its effective due date and posted allocations do not cover it. Nothing sets a status by hand.
* **Payments**: `PARTIAL`, `FULL_INSTALLMENT`, `OVERDUE_SETTLEMENT`; allocations posted per component; Decimal arithmetic; per-account idempotency key (a repeated submission returns the original result and emits nothing); reversals post `REVERSAL` allocations and a `PAYMENT_REVERSED` event.
* **Customers** are deactivated, not deleted, and only when they have no active accounts. Contact details must be fictional (`+92-000…`, `….invalid`).
* **Scheduled mode**: `SIMULATOR_AUTO_ADVANCE_SECONDS=N` advances one day every N real seconds (default 0 = manual only).

`POST /accounts` accepts `overdue_days` to back-date a loan so its first installment is already overdue (emits `INSTALLMENT_DUE` for each missed one); `DELETE /accounts/{id}` closes a fully settled account (`ACCOUNT_CLOSED`).

`GET /accounts/{id}/overdue-scenarios` previews five realistic overdue stories computed from the loan's schedule; `POST /accounts/{id}/simulate-overdue {scenario}` shifts only that loan's schedule earlier, emits `INSTALLMENT_DUE` for each now-due unpaid installment (never re-announcing one) and, for PARTIAL_PAYER, posts an ordinary partial payment. The simulated date never moves. `COLLECTION_MIN_DPD` / `COLLECTION_MIN_OVERDUE` only word the preview.

API: `/api/v1/simulator/{state,reference,history,customers,customers/{id},customers/{id}/accounts,accounts,accounts/{id},accounts/{id}/payments,accounts/{id}/payments/{txn}/reverse,business-date/advance,business-date/simulate-missed-installment}`.

Run: `alembic upgrade head` (owns only the `simulator` schema) then `uvicorn app.main:factory --factory --port 8006`. Grants: `../integration-service/scripts/grants.sql`.
Tests: `TEST_DATABASE_URL=… pytest` (disposable database).

Limitations: loans only (no card statements); monthly frequency only; no real-time payment rails, interest accrual on overdue amounts, penalties or restructuring.
