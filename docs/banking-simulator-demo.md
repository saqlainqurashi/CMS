# Demo guide: from a fictional bank to a case in the CMS (Kafka-backed)

Everything here is **development/demo only** and uses fictional data. Architecture and guarantees: `services/integration-service/README.md`.

## 0. One-time setup

1. **Database** (new machine): `scripts/setup-dev-db.sh` creates every DB role, schema and grant with the throwaway password `12345` and prints the `.env` lines (re-run it after the data_seed migration and after services have migrated). It replaces the per-service SQL below for local development. Otherwise run `services/integration-service/scripts/grants.sql` as a superuser (replace `CHANGE_ME`), then add the new variables from `.env.example` ("Banking simulator + Kafka integration") to `.env`.
   Also extend `DELINQUENCY_INTERNAL_IDENTITIES` with `"svc-integration-service":["reconcile","replay","consume"]` and set `COLLECTIONS_INTEGRATION_SERVICE_SUBJECTS` / `COLLECTIONS_DELINQUENCY_SERVICE_BASE_URL`.
2. **Banking data**: Super admin → *Data seeding* → *Run data seeding* (creates the run named in `BANKING_RUN_ID`, syncs Delinquency, routes cases). This also loads the **product catalogue** (`data_seed/seed/catalogue.py`: home / car finance, SME, agriculture and corporate lending, grouped by business group). On a database seeded before the catalogue existed, run `cd data_seed && python -m seed.cli seed-products` once (idempotent). The simulator's *Product types* page lists them; adding products there needs `INSERT` on `products`, which `scripts/db/dev_roles_and_grants.sql` grants.
3. **Permissions**: *Data seeding → Add demo users* creates the separate core-banking login **`cbs` / `12345678`** (role `CBS_OPERATOR`, permission `platform.simulator.manage` only) and removes that permission from SUPER_ADMIN. The simulator now lives at **`/cbs`**.
4. **Start**: `docker compose --profile demo up -d --build` (adds Redpanda, simulator, integration API and worker; recreates Collections/Delinquency with the new settings).
   Check `http://localhost:8007/ready` (`"kafka": true`) and `http://localhost:8006/health`.
5. **Frontend**: `cd frontend && npm run dev` (the BFF defaults to `localhost:8006` / `:8007`).

## 1. The story (≈10 minutes). Users: `cbs` (core banking, `/cbs`), `supervisor002`, `agent003` (password `12345678`; Lahore routes to TEAM-002)

| # | Who | Do | What you should see |
| --- | --- | --- | --- |
| 1 | `cbs` → signs in straight to `/cbs` | **Customers → New customer** (city **Lahore**) | A `SIM-C-…` customer with placeholder contacts. |
| 2 | cbs | **Loans & accounts → New account** (PKR 120,000, 6 months, first due in 4 days) | Account `SIM-A-…` with a 6-row repayment schedule. Monitor: `ACCOUNT_CREATED` → *Delinquency processed* (account is current, no case). |
| 3 | cbs | Open the account → **Simulate missed installment** | The date moves 5 days; `INSTALLMENT_DUE` is committed. Nothing else is touched by hand. |
| 4 | cbs | **Integration monitor** | The event goes *Published to Kafka* (partition/offset) → *Delinquency processed* → *Collections processed* with an **Open case** link. |
| 5 | `supervisor002` | **Supervisor → Incoming cases (live)** | The new case is **OPEN, DPD 1, unassigned**, team TEAM-002. `supervisor001` (TEAM-001) does not see it. Press **Assign** → `agent003`. |
| 6 | `agent003` | **Collections → My cases** | The case is now visible; add an interaction and a **promise to pay** (existing workflow). |
| 7 | cbs | Repayment simulator → **Record partial payment** (e.g. 5,000) | `PAYMENT_POSTED` flows through; the case stays open with a smaller overdue amount. |
| 8 | cbs | **Advance +7 days** (past the promise date) | Collections' reconciliation marks the promise **BROKEN** (existing PTP logic). |
| 9 | cbs | **Settle all overdue** | Delinquency reports a cure; the case **auto-closes** (policy `auto_close_on_cure`). The loan itself stays active. |
| 10 | cbs | Advance past the next installment's due date | A repeat delinquency: within the reopen window the **same case reopens**, otherwise a new one opens. Never two active cases. |

Scheduled mode: set `SIMULATOR_AUTO_ADVANCE_SECONDS=20` and recreate the simulator to watch days pass on their own.

## 1b. Fast path: plant overdue customers on purpose

*Loans & accounts → New account → Repayment status at creation → **Overdue*** back-dates the loan so the first installment is already N days past due (45 days = 2 missed installments). The bank immediately reports `ACCOUNT_CREATED` + one `INSTALLMENT_DUE` per missed installment, so Delinquency/Collections open cases for the supervisor without moving the global date. Create several with different overdue days (e.g. 5, 35, 95) for a spread of DPD buckets. CRUD: customers can be created/edited/deactivated; accounts created, paid, reversed and closed once settled (history is never deleted).

### Simulate overdue on an existing customer

*Customers → Simulate overdue* (or the same button on a loan page) opens a confirmation dialog with five realistic stories: Salary delayed (6 days), Missed installment (18), Partial payer (35, 40% of the oldest installment paid), Two installments missed (45) and Serious delinquency (95). Each shows the DPD, bucket, overdue amount and installments computed from **that loan's own schedule**, and explains the chain of events before you confirm. Only that loan moves (its schedule is shifted earlier); the simulated date and other customers are untouched. A scenario already surpassed by the loan's current lateness is shown as unavailable.
Whether a case opens is decided by Delinquency/Collections (default: DPD >= 1 and overdue >= PKR 500); the dialog says "no case expected" when a scenario is below that. Routing is by the customer's city (Lahore/Punjab -> TEAM-002, Karachi/Sindh -> TEAM-001).

## 2. Show that Kafka really carries the flow

* Stop the worker: `docker compose stop integration-worker`, create a loan and miss an installment. The monitor shows **Waiting in outbox: N**; nothing reaches the CMS.
  `docker compose start integration-worker` → the backlog is published and processed exactly once.
* Stop Redpanda mid-demo: bank transactions still succeed (they only need PostgreSQL); the monitor shows *Kafka unreachable*; on restart the relay resumes from the last acknowledged event.
* Inspect messages: `docker compose exec redpanda rpk topic consume banking.account-events.v1 -n 3`.

## 3. Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| `/cbs` says *Access denied* | Sign in as `cbs` (re-run *Add demo users* if it does not exist). SUPER_ADMIN no longer has the permission. |
| Events stay at *Published* | Delinquency rejects the identity: add `svc-integration-service` to `DELINQUENCY_INTERNAL_IDENTITIES` and recreate Delinquency. |
| Events reach *Delinquency processed* but no case | Collections lacks `COLLECTIONS_INTEGRATION_SERVICE_SUBJECTS` / `COLLECTIONS_DELINQUENCY_SERVICE_BASE_URL`, or the account is not eligible under the Collections policy (min DPD / minimum overdue amount). |
| *Run … is not loaded* | Run *Data seeding* first; `BANKING_RUN_ID` must name that run. |
| The date cannot go back | By design. Create a new run (Data seeding → clear database) to restart a story. |

## 4. Tests

See `services/integration-service/README.md#tests`. Frontend: `cd frontend && npm test` (BFF security, simulator screens, live supervisor queue).

## Collection strategy (what to do with a case)

Once a case exists, Collections asks the Policy & Strategy service what the active policies say to do with it **as it is now** (days past due,
product, contacts made, promises kept or broken, hardship). The answer is advice, not an action: a recommended strategy, the next action,
priority, follow-up window, escalation, and what is allowed or to be avoided. It is shown on the case screen in the web app and the mobile app.

1. `.env`: `COLLECTIONS_POLICY_SERVICE_MODE=advisory`, then `docker compose --profile demo up -d collections-service`.
2. Publish the demo policies (real maker-checker: `policyadmin001` writes and submits, `policyapprover001` approves and activates):
   `python3 services/policy-strategy-service/scripts/seed_demo_policies.py`
3. If a case says "No active policy applies on <date>": a policy cannot start in the past and the demo's business date (the banking run date) can
   be behind the real date. Set `POLICY_STRATEGY_BUSINESS_DATE_MODE=fixed` and `POLICY_STRATEGY_BUSINESS_AS_OF_DATE=<run date>` in `.env`, restart
   `policy-strategy-service`, run the script with `--republish`, then remove both settings (the policies keep applying to every later date).

The demo thresholds live in the script (DPD bands, hardship, broken promises, unreachable customer, large late-stage amounts); change them there
or in the `/policy-strategy` workspace. They are demo values, not an approved bank policy.
