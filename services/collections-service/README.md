# Collections Service

Owns the **operational lifecycle of overdue collection cases** for the Bank Collection Management System: case creation from
banking events, assignment, interactions, Promises to Pay, follow-up tasks, escalation, closure/reopening and the case audit trail.

> Everything financial in this repository is **synthetic**. Collection-eligibility thresholds, priority bands, PTP rules and the
> reopen window are **development assumptions** (configuration), not Allied Bank policy. The future Policy & Strategy Service owns
> the real ones.

## Responsibilities and boundaries

| Concern | Owner |
|---|---|
| Who may act (permissions, scopes, teams, identities) | **Identity & Access Service** (IAM) |
| Balances, payments, allocations, DPD, delinquency state, eligibility | **Banking / Delinquency system** (the seeder's tables in development) |
| Case lifecycle, assignment, interactions, PTP, tasks, escalation, audit | **Collections Service (this)** |
| Delivering SMS / e-mail / calls | Communication Service (future) |
| Strategy / policy authoring | Policy & Strategy Service (future) |

This service never recomputes DPD, never posts payments and never writes to banking tables. It copies the bank's state into a
**dated read model** on each case (`financial_as_of`, `delinquency_snapshot_date`, `balance_as_of`) so a stale number is always labelled.

## Architecture

```
app/
  api/            FastAPI routers (thin) + auth dependency
  application/    use cases: case_service, ptp_service, assignment_service, escalation_service, task_service, interaction_service,
                  queries (SQL-level visibility), authz (IAM-backed), audit
  domain/         pure rules, no I/O: state_machine, ptp (outcome evaluation), closure, policy, routing, enums
  infrastructure/
    banking/      BankingDataAdapter protocol + read-only PostgreSQL adapter (data_seed tables)   <- swap for a real bank/Delinquency API
    iam/          IamClient (me/permissions, authorization/check, team membership)
    events/       reliable polling ingestor (dedupe, ordering, replay, retry)
    models.py     SQLAlchemy models for schema `collections`
  core/           settings, database, security (token verification), business clock, logging, errors
migrations/       Alembic (version table: collections.alembic_version_collections)
```

### Identity: how IAM is used

1. The caller's IAM access token (HS256, issuer/audience `bank-cms-iam`) is verified locally (signature, expiry, issuer, audience).
2. `GET /api/v1/me/permissions` (with the caller's token) returns the IAM user id, permissions and scopes. **Case assignees are IAM user
   UUIDs.** `data_seed.collection_agents.agent_id` is a different, seeder-only identifier and is never used for assignment.
3. For every action on a specific case the service calls `POST /api/v1/authorization/check` with **its own service token**
   (`sub = svc-collections-service`, which must be in IAM's `SERVICE_SUBJECTS`) and **trusted resource attributes read from the case in
   our database** (`assigned_user_id`, `assigned_team_id`, `branch_id`, `region_id`, `portfolio_id`). Request bodies are never trusted for these.
4. For lists, the caller's permissions and scopes are translated into a SQL predicate (`application/authz.visibility_filter`) so
   unauthorized rows never leave the database.
5. If IAM cannot answer (timeout, 5xx, malformed body) the request is denied with `503 authorization_unavailable` (**fails closed**).

No foreign keys point into the IAM schema or the banking tables; IAM ids and banking ids are stored as plain values.

### Case lifecycle

```
            ┌──────────── OPEN ◄──────────┐
            │              │ first contact / PTP / PATCH
            │              ▼              │ unassign / return to queue
            │        IN_PROGRESS ─────────┤
            │              │ escalate     │
            │              ▼              │
            │          ESCALATED ─────────┘  (PATCH: accept -> IN_PROGRESS)
            ▼
          CLOSED  ──(reopen policy)──► OPEN
```

* Only the operations below change status; **there is no "set any status" endpoint.** `PATCH` allows OPEN⇄IN_PROGRESS and
  ESCALATED→IN_PROGRESS only. Closing and reopening have their own endpoints, permissions and rules. Invalid transitions return `409`.
* **One active case per account** is enforced by a partial unique index (`status <> 'CLOSED'`), per-account advisory locks and
  idempotent event handling.
* **Closing** re-reads the bank's state first. `CURED` is refused while the bank still reports arrears; `ACCOUNT_CLOSED` /
  `RESTRUCTURED` / `NO_LONGER_ELIGIBLE` are verified the same way. A cure means *arrears cleared*, not *loan settled*.
  With `AUTO_CLOSE_ON_CURE=true` (default) the case also closes automatically when the bank reports the cure (actor `SYSTEM`).
* **Reopening**: if the account becomes delinquent again within `REOPEN_WINDOW_DAYS` (default 30) of a cure, the **same case is reopened**
  (`reopen_count`+1); otherwise a **new case** is created. Manual reopen (`case.reopen`) additionally requires the bank to report the
  account eligible *now*.
* Automatic priority changes only ever **raise** priority; a manual override is never lowered by a sync.

### Promise to Pay

Statuses `ACTIVE, KEPT, PARTIALLY_KEPT, BROKEN, CANCELLED`. **Users cannot set an outcome**: it is derived from authoritative
*posted* payments by `domain/ptp.py`, re-evaluated on every reconciliation:

* A payment counts if it is `POSTED`, not reversed (a reversal posted on/before the evaluation date cancels it), has an effective date
  within `[promise creation date, promise date + PTP_GRACE_DAYS]`, and was **posted on/before the business as-of date** (so late-posted
  payments count only once posted, back-valued to their effective date). `PENDING` and `FAILED` attempts never count.
* `KEPT` when the total ≥ promised − tolerance (`PTP_TOLERANCE_AMOUNT`, `PTP_TOLERANCE_PCT`); after the deadline `PARTIALLY_KEPT` (some)
  or `BROKEN` (none); before it, `ACTIVE` with progress shown. A later reversal can turn `KEPT` back into `ACTIVE`/`BROKEN`.
* Only one `ACTIVE` promise per case: a new one cancels the previous (`SUPERSEDED_BY_NEW_PTP`).

### Business time

Nothing compares synthetic business dates with the machine's wall clock. `BUSINESS_DATE_MODE`: `system` (production: today in
`Asia/Karachi`), `fixed` (`BUSINESS_AS_OF_DATE`) or `seed_run` (development: the loaded seed run's `as_of_date`). PTP creation dates,
closure dates and every evaluation use this business date, so replaying historical data never marks promises "broken" because the laptop's
calendar moved on.

### Event ingestion (no Kafka)

Kafka is **not** operational in this repository, so ingestion is a polling consumer over the seeder's simulated broker
(`event_delivery_status` → `banking_events`), built for at-least-once delivery. The adapter boundary
(`BankingDataAdapter.fetch_events`) is where a real topic consumer would plug in.

* **Dedupe**: `processed_events.event_id` is a primary key; redeliveries/replays are counted as duplicates and do nothing.
* **Ordering**: per-account `account_sequence` high-water mark (`account_event_state`): an older event is `SKIPPED_STALE` and can never
  overwrite newer state. Handlers always re-read the bank's authoritative state, so a delayed event cannot reintroduce old data.
  A case also refuses a synchronisation with an older `as_of` than its last one.
* **Recovery**: the cursor `(delivered_at, delivery_id)` is checkpointed after each batch; failures are stored (`FAILED`, attempts,
  sanitized error) and retried with `events retry-failed` up to `INGESTION_MAX_ATTEMPTS`; `events replay` rewinds the cursor.
* **Snapshot discovery** (`scan`): opens cases for every account whose latest delinquency snapshot is eligible, covering missed events.
* Deliveries after the business as-of date are not consumed yet (delayed events); counters are at `GET /api/v1/health/ingestion`.

## Database

Schema `collections`, owned by `collections_migrator`; the runtime role `collections_user` has DML on it and **SELECT-only** on the banking
tables. Audit/history tables (`case_audit_logs`, `case_status_history`, `case_assignments`, `escalations`) are **append-only**
(trigger rejects UPDATE/DELETE; the runtime role only has SELECT, INSERT).

**Compatibility with the seeder's tables.** `data_seed` also defines empty, CMS-owned `public.collection_cases`, `promises_to_pay`,
`collection_interactions`, `escalations` (schema-only, "NOT seeded"). Those are **left untouched** (no rename, drop or write): Collections uses
its own `collections.*` tables so it never has foreign keys into, or depends on, banking-owned tables. The public copies are now unused and can
be retired by a future seeder migration.

```mermaid
erDiagram
    COLLECTION_CASES ||--o{ CASE_ASSIGNMENTS : "assignment history"
    COLLECTION_CASES ||--o{ CASE_STATUS_HISTORY : "lifecycle"
    COLLECTION_CASES ||--o{ COLLECTION_INTERACTIONS : "contacts"
    COLLECTION_CASES ||--o{ PROMISES_TO_PAY : "promises"
    COLLECTION_CASES ||--o{ CASE_TASKS : "follow-ups"
    COLLECTION_CASES ||--o{ ESCALATIONS : "escalations"
    COLLECTION_CASES ..o{ CASE_AUDIT_LOGS : "case_id (no FK: denials may reference unknown ids)"
    COLLECTION_CASES {
        uuid case_id PK
        text case_number UK
        uuid account_id "banking ref, unique while status<>CLOSED"
        text account_number
        uuid customer_id "banking ref"
        text status "OPEN|IN_PROGRESS|ESCALATED|CLOSED"
        text priority
        int dpd "synced, dated"
        numeric overdue_amount "synced, dated"
        date financial_as_of
        uuid assigned_user_id "IAM user id"
        text assigned_team_id "IAM team code"
        text branch_id
        text region_id
        text portfolio_id
        text closure_reason
        date closed_business_date
        int reopen_count
    }
    CASE_ASSIGNMENTS { uuid id PK  uuid case_id FK  text assignment_type  uuid assigned_user_id  uuid previous_user_id  uuid assigned_by }
    CASE_STATUS_HISTORY { uuid id PK  uuid case_id FK  text from_status  text to_status  uuid actor_id  text source_event_id }
    COLLECTION_INTERACTIONS { uuid interaction_id PK  uuid case_id FK  uuid agent_user_id  text channel  text outcome  timestamptz next_follow_up_at }
    PROMISES_TO_PAY { uuid ptp_id PK  uuid case_id FK  numeric promised_amount  date promise_date  date created_business_date  text status  numeric fulfilled_amount  jsonb payment_refs }
    CASE_TASKS { uuid task_id PK  uuid case_id FK  uuid assigned_user_id  timestamptz due_at  text status }
    ESCALATIONS { uuid escalation_id PK  uuid case_id FK  text destination_type  text from_team_id  text to_team_id  text previous_status  text resulting_status }
    CASE_AUDIT_LOGS { bigint id PK  uuid case_id  text action  uuid actor_id  jsonb before  jsonb after  text request_id  text source_event_id }
    PROCESSED_EVENTS { text event_id PK  text outcome  int attempts  int duplicate_deliveries }
    ACCOUNT_EVENT_STATE { uuid account_id PK  int last_sequence }
    EVENT_CONSUMER_STATE { text consumer PK  timestamptz cursor_delivered_at  uuid cursor_delivery_id }
    TEAM_ROUTING_RULES { uuid id PK  int priority UK  text city  text product_category  text team_id  text branch_id  text region_id }
```

## IAM permissions

Used: `case.read_assigned` (OWN), `case.read_team` (TEAM), `case.read_portfolio` (PORTFOLIO/BRANCH/REGION/GLOBAL), `case.create`, `case.update`,
`case.assign`, `case.escalate`, `ptp.create`, `ptp.read`, `ptp.update`. **Added** (via `data_seed/seed/identity`, additive, no grants to the System
Administrator): `case.close` (agent, supervisor), `case.reopen` (supervisor, manager), `case.interaction.create` (agent, supervisor, hardship),
`case.task.manage` (agent, supervisor, hardship). Re-run `python -m seed.cli identity seed` to load them.

## REST API (`/api/v1`, OpenAPI at `/docs` outside production)

| Method | Endpoint | Purpose / permission |
|---|---|---|
| GET | `/cases` | List/search work queues (`view=my|team|unassigned|escalated|closed|followup_due|all`, filters, sort, pagination); any `case.read_*`, scoped in SQL |
| GET | `/cases/{id}` | Details (case, financial read model, interactions, PTPs, tasks, escalations, assignments) |
| POST | `/cases` | Create for an eligible account (`case.create`); 422 if ineligible, 409 if one is active |
| PATCH | `/cases/{id}` | Priority, OPEN⇄IN_PROGRESS, accept escalation (`case.update`) |
| POST | `/cases/{id}/assign` · GET `/assignments` | Assign / reassign / unassign (`case.assign`) · history |
| GET/POST | `/cases/{id}/interactions` | History · record (`case.interaction.create`) |
| GET/POST | `/cases/{id}/ptps` · PATCH `/ptps/{id}` | `ptp.read` / `ptp.create` · edit or cancel an ACTIVE PTP (`ptp.update`) |
| GET/POST | `/cases/{id}/tasks` · PATCH `/tasks/{id}` | List · schedule · complete/cancel/edit (`case.task.manage`) |
| POST | `/cases/{id}/escalate` · GET `/escalations` | Escalate (`case.escalate`) · history |
| POST | `/cases/{id}/close` · `/reopen` | `case.close` · `case.reopen` (policy-controlled) |
| POST | `/cases/{id}/reconcile` | Refresh from the bank's current state (financials, PTP outcomes, cure) (`case.update`) |
| GET | `/cases/{id}/history` | Lifecycle + audit trail (paginated) |
| GET | `/dashboard/summary` | Counts and totals for the cases the caller may read |
| GET | `/health/live` · `/ready` · `/ingestion` | Probes (ready checks DB, banking source, IAM) · ingestion counters |

Errors use IAM's envelope `{"error": {"code", "message", "request_id"}}` with `401/403/404/409/422/503`; every response carries `X-Request-ID`.

## Run it locally

Prerequisites: Python 3.12, PostgreSQL with the `bank-cms` database, the banking seed loaded, IAM migrated (`alembic upgrade head` in
`services/identity-access-service`) and seeded.

```bash
# 1. banking data + IAM reference data / demo users
cd data_seed && python -m seed.cli run --profile small --seed 42                  # banking tables
python -m seed.cli identity seed --demo-users                                      # roles, permissions (48), teams, demo users

# 2. database roles + schema (as a superuser; passwords are psql variables, never stored in the file)
psql -d bank-cms -v migrator_pw="'<pw1>'" -v runtime_pw="'<pw2>'" -f services/collections-service/scripts/db/init_collections_roles.sql

# 3. service
cd services/collections-service
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
cp .env.example .env     # set DATABASE_URL / MIGRATION_DATABASE_URL (the two passwords above), JWT_SECRET_KEY (= IAM's), BANKING_RUN_ID
.venv/bin/python -m app.cli migrate
.venv/bin/python -m app.cli routing seed-dev      # DEV routing rules: synthetic banking branches -> seeded IAM teams

# 4. IAM must accept our service identity:   SERVICE_SUBJECTS=svc-collections-service uvicorn app.main:factory --factory --port 8000
# 5. ingest banking events and run the API
.venv/bin/python -m app.cli events poll           # consume deliveries up to the business as-of date -> cases
.venv/bin/python -m app.cli scan                  # (optional) snapshot discovery
.venv/bin/uvicorn app.main:factory --factory --port 8100
```

CLI: `migrate`, `routing seed-dev`, `events poll|replay|retry-failed|status`, `scan`, `reconcile` (all accept `--as-of YYYY-MM-DD`).
Frontend: `cd frontend && npm run dev` with `COLLECTIONS_ADAPTER=live` and `COLLECTIONS_API_BASE_URL=http://localhost:8100` (see `frontend/README.md`).

Demo logins use the seeder's shared development password; try `agent001`, `supervisor001` (TEAM-001), `manager001`, `legal001`.

## Tests

```bash
export TEST_DATABASE_URL=postgresql+psycopg://<superuser>:<pw>@127.0.0.1:5432/postgres   # a role that may CREATE DATABASE
.venv/bin/pytest                    # unit + integration + API + security (~35 s)
.venv/bin/ruff check app tests && .venv/bin/mypy app
```

The suite creates and drops its own disposable databases: one holds the **real seeded banking data** (`seed.cli run --profile small`) plus the
Collections schema; the other holds a **real IAM process** (migrated, seeded with the repo's IAM seed and demo users, started with its own
virtualenv). The `upstream` fixture plays the bank by posting payments / reversals / delinquency snapshots into those disposable tables.
Without `TEST_DATABASE_URL` or the sibling virtualenvs the integration tests are skipped, not faked.

## Recovery / legal referral review
Escalating a case to `RECOVERY_LEGAL` names a receiving officer (who must hold `recovery.read`) and sets the case `ESCALATED`. That officer decides the referral with
`POST /api/v1/cases/{id}/recovery-review` `{decision: ACCEPT | RETURN, note}` (note 3-400 characters, required):

| Decision | Effect |
|---|---|
| `ACCEPT` | `ESCALATED -> IN_PROGRESS`; the case stays assigned to the officer. |
| `RETURN` | `-> OPEN`, unassigned, back in the originating team's queue (taken from the escalation's `from_team_id`); an `UNASSIGN` assignment is recorded. |

Authorised by IAM `recovery.review` against this case (the officer's scope must cover it; fails closed). Refused with 409 when the case is not an open recovery referral
(`not_a_recovery_referral`) or is already accepted (`already_accepted`). Audited as `case.recovery_accepted` / `case.recovery_returned` with the note. It records a decision
only: it starts no legal or recovery action.

## Governed policy (Policy & Strategy Service)
Policy values in `app/core/config.py` / `app/domain/policy.py` are **development assumptions**. The governed source is the Policy & Strategy Service
(`services/policy-strategy-service`). Collections keeps owning cases, PTP outcomes and closure; it only asks "what do the approved rules say?" through
`app/infrastructure/policy/client.py` (internal API, service token `svc-collections-service`, 1.5 s timeout, one retry of connection-level failures; evaluations carry an idempotency key)
and `app/application/policy_gateway.py`.

`POLICY_SERVICE_MODE` (default **`off`** = behaviour unchanged, nothing is called):
| Mode | Behaviour |
|---|---|
| `off` | local development-assumption policy decides. |
| `advisory` | local policy still decides; governed decisions are fetched and their refs recorded. If the service is down the recommendation is reported as unavailable and operations continue. |
| `enforced` | the ACTIVE governed policy decides **eligibility, initial/reassessed priority, PTP horizon/grace/tolerance/creation, reopen window and auto-close-on-cure**. Anything but a clear `DECIDED` answer **fails closed**: outage ⇒ 503 `policy_unavailable`; manual review / no active policy / missing facts / missing parameters ⇒ 422 `policy_decision_required` (no case is opened on a guess). Upstream facts (`account ACTIVE`, bank `is_collection_eligible`) still apply first. |

`POLICY_LEGACY_FALLBACK=true` (only with `enforced`, **refused when `APP_ENV=production`**) lets a development environment fall back to the local policy; every use is logged at WARNING,
counted (`GET /api/v1/health/policy`) and recorded on the case as `policy_source=LEGACY_FALLBACK`.

Traceability: `collection_cases.policy_source` (`LOCAL | POLICY_SERVICE | LEGACY_FALLBACK`), `policy_decisions` (last 20 `{category, decision_id, policy_code, policy_version, status}`) and
`policy_version` (`PSS:<policy>:v<n>,…` when governed) are set at open / reopen / priority escalation and copied into the `case.created` / `case.reopened` audit entries; the same `decision_id`
is retrievable from the Policy service. `GET /api/v1/cases/{id}/policy-recommendation` returns the advisory strategy / escalation / follow-up decision (`available: false` with a reason when off or down).
Migration `0002` is additive and backward compatible. Automatic reassessment still only ever raises priority.

## Remaining limitations

* Ingestion is polling, not Kafka (see above). The in-process poller is off by default (`INGESTION_POLL_INTERVAL_SECONDS=0`); use the CLI/cron.
* Team routing rules are a development stand-in mapping synthetic branches to the seeded IAM teams; production routing belongs to the Policy & Strategy Service.
* The synthetic bank publishes delinquency snapshots at transitions, month-ends and the as-of date (not daily) and balances at month-end/as-of, so
  figures between snapshots show the latest known state with its date. A real Delinquency Service would supply daily DPD.
* Escalation to recovery/legal hands the case to a named officer; no legal/recovery workflow exists yet. No outbound communication is sent.
* Assignee team membership is verified with the *caller's* IAM rights (`iam.team.read`); callers without it get a clear error
  (`REQUIRE_TEAM_MEMBERSHIP_FOR_ASSIGNMENT=false` relaxes this, still validating the assignee through an IAM authorization check).

### Demonstration payment confirmation

Set `COLLECTIONS_DEMO_PAYMENTS_ENABLED=true` in the root Compose `.env` (or `DEMO_PAYMENTS_ENABLED=true`
when running this service directly). This is refused in production and disabled by default.
After applying migrations, users with `ptp.update` and access to the case can use
`POST /api/v1/ptps/{ptp_id}/demo-payment` to confirm the remaining amount of an active promise within its payment window.

The web case's Promises tab and the mobile Promises list/case tab show **Confirm payment received (demo)**.
Confirmation records a synthetic receipt on that promise, a `DEMO-…` reference, and an audit event.
The normal promise evaluator includes the receipt on subsequent reconciliations while the demo feature is enabled.
Retries are idempotent. It does not write to banking tables, change account balances, or close the case.
