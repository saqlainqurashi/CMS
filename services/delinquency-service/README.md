# Delinquency Management Service

Operational FastAPI/PostgreSQL service for the Allied Bank CMS **synthetic development environment**. No Allied Bank policies or production banking connectivity are claimed. Financial state remains owned by Banking/LMS/Card systems. Delinquency owns derived state/history and publishes changes; Collections owns case opening, assignment, PTP and closure.

## Repository assessment and implementation

The existing IAM service provides HS256 access tokens, `/me/permissions` and service-authenticated `/authorization/check`. Banking data is in the `data_seed` PostgreSQL tables. Its simulator uses posted allocation movements, effective business-day due dates, statement **own** minimums, and explicit point-in-time dates. Collections had substantial uncommitted implementation when this work began, rather than being a placeholder. Its IAM conventions were inspected; its code and existing user changes were preserved. The new service does not assume that Collections consumes its outbox yet.

Implementation order: inspect financial and IAM contracts → owned-schema migration/security → calculation/authoritative adapters → transactional reconciliation/history → inbox/retry/outbox → scoped query APIs → live Next.js module → disposable PostgreSQL, IAM, regression and browser verification.

Two contexts are explicitly separated:

* `MODE=calculated`: reconstruct synthetic arrears from obligations and **POSTED** allocation/reversal rows. Mirrors `seed.simulation.financial_rules.compute_dpd` and `bucket_for`, tested against seeded point-in-time snapshots and reused golden scenarios. Defaults: PKR 1 tolerance, zero grace, eligibility DPD ≥1 and overdue ≥500, version `SYN-POLICY-v1`. These are development assumptions. Financial grace/tolerance must match the banking run; changes require a new policy version/run.
* `MODE=authoritative`: read the latest official upstream snapshot on/before the requested business date. Preserve its DPD, bucket, eligibility, policy and snapshot date. Do not calculate or extrapolate its DPD. The synthetic adapter supports end-of-day authoritative snapshots; it cannot represent intraday official feed revisions. This mode demonstrates the replaceable feed boundary, not a real bank integration.

Context identity is `mode:source_system:banking_run_id`; every state query and inbox key is scoped to it. One current row exists per account/context. Changing modes never overwrites another context. APIs expose only the configured context.

## Financial and temporal behavior

`DPD = business_date − oldest qualifying unpaid effective_due_date`. Due dates must be strictly before the business date. Grace affects **bucket classification**, preserving raw DPD during grace exactly like the seeder. `DPD_90_PLUS` means 91+ DPD. Each obligation's remaining amount must exceed tolerance independently.

Loan/asset obligations use `repayment_schedules.total_due`. Cards use `card_statements.own_minimum_due`; carried minimums are represented by earlier obligations and must not be counted twice. Never substitute the revolving balance or total outstanding loan principal for arrears. The adapter uses effective due dates already adjusted by the authoritative synthetic business calendar.

Only `status='POSTED'` transactions with `posted_at <= posting_cutoff` count. Pending/failed allocations are ignored even if present. Reversals restore the exact original obligation/component. Cumulative reversed allocations cannot exceed the original posted allocation. Later payments are never reallocated. Superseded obligations are excluded from their supersession date. Early-settled future obligations are excluded from settlement onward. Final paid totals and current schedule version are never used to reconstruct earlier arrears.

`business_date` is required for reconciliation, polling, replay and backfill. The optional timezone-aware `posting_cutoff` must lie on that Karachi date; default is Karachi end-of-day. Dates beyond the selected seed run's reference date are rejected. Seed dates are never treated as the live machine date. Money uses Python Decimal, NUMERIC(16,2), and JSON decimal **strings**.

Partial payments can reduce exposure without resetting DPD. Clearing the oldest obligation can reduce DPD while leaving other arrears. Cure occurs only on delinquent → CURRENT, emits once, and preserves previous DPD/bucket in history/outbox. Reversals can start a recurrent episode. Neither account status nor collection cases are changed.

Calculated onset prefers the upstream episode marker. Existing observed episodes retain their onset. Without a marker, first-observation onset is derived from the qualifying due date/grace; a newly observed return from CURRENT starts at the evaluation business date. Precise unobserved historical reversal/restructure episodes require chronological backfill or an authoritative timeline.

### Corrections and reproducibility

History is append-only, with database triggers rejecting UPDATE/DELETE. Every observation preserves its source/effective date, posting cutoff, processing timestamp, event occurrence/recording timestamps when event-triggered, prior/new values, correlation ID, policy and context. Corrections append a new observation. Earlier date/cutoff evaluations never replace newer current state or emit live cure/bucket events. Repeating the same historical observation is idempotent. Current same-day corrections must use an equal/later posting cutoff. A genuine reversal to an earlier value is still a new version.

The upstream adapter opens **read-only REPEATABLE READ** transactions. Banking rows remain upstream-owned and unchanged. Reproducibility assumes upstream obligations, posting timestamps and allocation journals are retained and immutable. The synthetic date-only snapshot/risk/schedule fields lack full bitemporal revision timestamps: arbitrary future edits to old upstream rows cannot be reconstructed as previously known. A real feed must supply immutable revisions and knowledge timestamps. Original service history remains intact regardless.

## Database and migration

Owned schema: `delinquency`. No cross-service foreign keys. UUID account/customer identifiers are stored by value.

```mermaid
erDiagram
    account_delinquency_state ||..o{ delinquency_history : "account_id + context (logical)"
    account_delinquency_state ||..o{ processed_events : "account_id + context (logical)"
    account_delinquency_state ||..o{ event_outbox : "account_id + context (logical)"
    event_outbox ||--o{ outbox_acknowledgements : event_id
    event_consumer_state {
        string source_context PK
        timestamptz delivered_at
        uuid delivery_id
    }
    account_delinquency_state {
        uuid account_id PK
        string source_context PK
        bigint version
        bigint source_sequence
        date effective_date
        timestamptz posting_cutoff
        integer dpd
        numeric overdue_amount
        jsonb snapshot
        jsonb resource
    }
    delinquency_history {
        uuid id PK
        uuid account_id
        string source_context
        string fingerprint UK
        date effective_date
        timestamptz posting_cutoff
        jsonb previous
        jsonb snapshot
        boolean applied_to_current
    }
    processed_events {
        string event_id PK
        string source_context PK
        string status
        integer attempts
        timestamptz next_retry_at
    }
    event_outbox {
        uuid id PK
        bigint position UK
        uuid account_id
        string source_context
        bigint account_sequence
        jsonb payload
    }
    reconciliation_runs {
        uuid id PK
        uuid account_id
        string source_context
        date business_date
        string status
        string error_code
    }
    delinquency_audit_logs {
        uuid id PK
        string actor
        string action
        uuid account_id
        string correlation_id
    }
```

`0001_delinquency` creates eight operational tables and an isolated Alembic version table. `migrations/initial_schema.py` freezes the initial schema so future model changes cannot mutate the old migration. Constraints enforce nonnegative values, valid buckets/inbox statuses, unique state, observation fingerprints and account/outbox versions. Indexes support source/bucket/product/branch/risk/eligibility searches, resource JSON predicates, timeline queries and retries. History combines the history and transitions tables; transition APIs filter its event type.

Account-scoped transaction advisory locks protect absent-row creation and subsequent reconciliation; row locks protect existing state. PostgreSQL is required; SQLite cannot verify these guarantees. Inbox, current state, history, audit and outbox commits are atomic. Failure inside reconciliation rolls back its savepoint and durably records FAILED inbox state. Manual reconciliation errors create FAILED run telemetry in an independent transaction.

Provision group roles using `scripts/db/init_delinquency_roles.sql`. Create local login roles/passwords outside source control and grant:

* migrator login → `delinquency_owner` (use `SET ROLE delinquency_owner` during migration so it owns created objects)
* runtime login → `delinquency_runtime`
* separate upstream login → `delinquency_banking_reader`

Run migrations, then `scripts/db/grant_runtime.sql` as owner/admin. The upstream role has SELECT only on required banking tables. Runtime cannot alter schema or mutate financial history/outbox records. No service has IAM table privileges. Do not use superuser credentials in service configuration.

## Local startup

Prerequisites: Python 3.11+, PostgreSQL 14+, Node 22.12+ for frontend. Existing repository PostgreSQL and IAM may be used; the root `compose.yml` does not provision a full stack. This service never automatically migrates or resets a database on startup.

```bash
# From repository root: start PostgreSQL with your existing local setup.
# Initialize banking schema and seed explicit historical data using banking-owner credentials.
cd data_seed
.venv/bin/python -m seed.cli run --profile small --seed 42 --as-of-date 2026-11-06

# Initialize and start IAM with its own configured credentials.
cd ../services/identity-access-service
.venv/bin/python -m alembic upgrade head
# Include svc-delinquency-service in IAM's SERVICE_SUBJECTS before starting it.
.venv/bin/python -m uvicorn app.main:factory --factory --host 127.0.0.1 --port 8000
```

In another terminal, seed the additive IAM permission catalog and demo users, using the existing IAM environment:

```bash
cd data_seed
.venv/bin/python -m seed.cli identity seed --demo-users
```

Do this after applying the new permission catalog; existing accounts receive new additive role grants. System Administrator receives no delinquency business permissions.

```bash
cd services/delinquency-service
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install -e '.[dev]'
cp .env.example .env
# Fill runtime, migration, read-only banking URLs, shared IAM secret and exact loaded BANKING_RUN_ID.
# Provision DB roles/schema as above. Include the service's IAM subject in IAM SERVICE_SUBJECTS.
.venv/bin/python -m alembic upgrade head
# Apply scripts/db/grant_runtime.sql as owner/admin after migration.
.venv/bin/python -m app.cli sync 2026-11-06
.venv/bin/python -m uvicorn app.main:factory --factory --host 127.0.0.1 --port 8002
```

Run a separate poller after or alongside synchronization:

```bash
.venv/bin/python -m app.cli poll 2026-11-06          # drain deliveries through that cutoff
.venv/bin/python -m app.cli poll 2026-11-06 --follow # bounded-interval local worker; date remains explicit
```

A sync is also a dated backfill command. For a complete timeline, synchronize desired historical business dates in ascending order **before** the final as-of date. A late backfill is history-only and deliberately cannot emit historical cure events as current changes. Polling uses events as **triggers to refresh the explicitly selected evaluation date**, not as instructions to copy possibly stale event payload DPD. A current-state bootstrap does not invent a historical migration/cure timeline. Backfill does not reset inbox deduplication.

Trusted host CLI commands use database credentials directly and must be restricted to operators. Network internal endpoints require signed, allowlisted service identities. `service-token SUBJECT PURPOSE` mints a short-lived development token only for configured operations; its output is a credential and must not be logged.

Container startup is available through the included Dockerfile/Compose file. The runtime dependency lock includes tzdata so Karachi cutoffs work in slim images. Supply container-reachable URLs explicitly; apply migrations separately. No Kafka broker or production deployment is implemented.

### Frontend

In `frontend/.env.local` configure:

```dotenv
IAM_ADAPTER=live
IAM_API_BASE_URL=http://127.0.0.1:8000
DELINQUENCY_API_BASE_URL=http://127.0.0.1:8002
```

Run `npm run dev` with Node 22.12+. Sign in as a permitted IAM user (for example the seeded executive or portfolio manager). Routes:

| Route | Purpose |
|---|---|
| `/delinquency` | Live dashboard, bucket/product distribution, observed exposure trend and bucket migrations |
| `/delinquency/accounts` | Server-side portfolio filtering, sorting and pagination |
| `/delinquency/accounts/{uuid}` | Current state, DPD/overdue charts, complete paginated timeline and bucket history |
| `/delinquency/cures` | Date-filtered cure history |
| `/executive/delinquency` | Existing executive route now uses the live dashboard |

The launcher links to the new workspace. IAM admin functionality is retained. Next.js forwards the HttpOnly IAM cookie as a bearer token through a GET-only, allowlisted server proxy. It never exposes internal replay/reconcile/outbox endpoints. No product mock data is generated. Loading, service-error, empty and denied states are explicit. Charts display the current history page; date defaults derive from synchronized data rather than today's date. History can contain multiple observations on one day.

## REST APIs

Development OpenAPI: `http://127.0.0.1:8002/docs` and `/openapi.json`. Health: `/health`; readiness: `/ready` checks owned tables, banking connectivity and IAM availability. Correlation IDs are generated per request and returned in `X-Request-ID`; user header values are not trusted. Error envelope: `{"error":{"code":"forbidden","message":"Resource access denied","request_id":"..."}}`. Validation errors omit input values. Statuses: 401 unauthenticated, 403 denied, 404 unknown, 422 invalid date/body, 503 IAM unavailable, 500 sanitized internal error. Data responses use `Cache-Control: no-store`.

All user routes start `/api/v1/delinquency`:

| Method/path | Parameters and output |
|---|---|
| GET `/accounts` | `bucket`, `product`, `branch`, `risk_band`, `eligible`, `delinquent=true`, `worsening=false`, `sort=dpd|overdue_amount|effective_date`, `direction=asc|desc`, `limit=1..200`, `offset>=0` |
| GET `/eligible-accounts` | Eligible delinquent accounts; `limit`, `offset` |
| GET `/accounts/{uuid}` | Typed current snapshot, source context/version and posting cutoff |
| GET `/accounts/{uuid}/history` | `from_date`, `to_date`, `transitions_only`, `limit`, `offset`; append-only observations |
| GET `/accounts/{uuid}/transitions` | Initial/bucket/cure transition history; `limit`, `offset` |
| GET `/buckets/summary` | Counts/Decimal exposure by current bucket in the authorized portfolio |
| GET `/dashboard` | Required `from_date`, `to_date`; ordered range ≤366 days; scoped current totals plus observed events/trends in range |
| GET `/cures` | Required `from_date`, `to_date`, plus `limit`, `offset`; cure transitions, including previous DPD/bucket |

Pages use `{items,total,limit,offset}`. Account rows include `{account_id,version,snapshot,updated_at}`. `worsening` means DPD increased at the latest applied observation; it is not an invented forecast. Dashboard state totals reflect synchronized current state and expose its earliest/latest dates. Date filters apply to historical transition counts/trends. Transition counts count episodes (a recurrently delinquent account may contribute more than once), not necessarily distinct customers/accounts. Exposure trends select the latest observation per account/day and include **observed accounts only**, with coverage counts; absent dates are not imputed.

Restricted service routes start `/api/v1/internal/delinquency`:

| Method/path | Required service purpose | Body |
|---|---|---|
| POST `/reconcile/{uuid}` | `reconcile` | `{"business_date":"2026-11-06","posting_cutoff":"2026-11-06T12:00:00+05:00"}` (cutoff optional) |
| POST `/reconcile/batch` | `reconcile` | Date/cutoff, `after` UUID and `limit` ≤1000; returns `next_after` for keyset paging and per-account failures |
| POST `/events/ingest` | `ingest` | Date/cutoff and `limit` ≤1000; retry due failures, then checkpointed deliveries |
| POST `/events/replay` | `replay` | Date/cutoff and `event_ids` (1–1000 IDs); source records fetched by ID, financial payloads never accepted from callers |
| GET `/processing-status` | `status` | Inbox counts, paginated failures/runs, checkpoint, outbox count; `limit`, `offset` |
| GET `/outbox` | `consume` | `limit` ≤1000; unacknowledged events for this service subject |
| POST `/outbox/{uuid}/ack` | `consume` | No body; idempotent 204 |
| GET `/audit` | User `delinquency.audit.read` + GLOBAL | Paginated service-wide audit records |

Example user read (supply a real IAM token):

```bash
curl -H "Authorization: Bearer $IAM_TOKEN" \
  'http://127.0.0.1:8002/api/v1/delinquency/accounts?bucket=DPD_31_60&limit=50'
curl -H "Authorization: Bearer $WORKER_TOKEN" -H 'Content-Type: application/json' \
  -d '{"business_date":"2026-11-06","limit":200}' \
  http://127.0.0.1:8002/api/v1/internal/delinquency/reconcile/batch
```

## IAM authorization mapping

JWT algorithm/issuer/audience match the existing IAM contract: HS256 and `bank-cms-iam`; require exp/iss/aud/sub. End-user identity/grants/scopes are resolved live through `/me/permissions`. Individual account reads ask `/authorization/check` with trusted persisted banking resource attributes. Lists/aggregates translate IAM grants/scopes to SQL predicates after confirming contributing scope grants through IAM. Denial, timeouts, bad status, invalid responses and identity mismatch fail closed. No IAM tables are queried.

| Permission | Scopes | Seeded roles |
|---|---|---|
| `delinquency.read` | BRANCH, REGION, PORTFOLIO, GLOBAL | Collection Manager, Portfolio Executive, Compliance Auditor |
| `delinquency.read_portfolio` | Same | Same |
| `delinquency.audit.read` | GLOBAL | Compliance Auditor |
| `delinquency.reconcile` | GLOBAL | None; reserved for governed operations |
| `delinquency.replay` | GLOBAL | None; reserved for governed operations |

Mutating network endpoints currently admit only configured service subjects/purposes, even if a human later receives a reserved permission. Worker identity example: `svc-delinquency-worker` with reconcile/ingest/replay/status. Consumer example: `svc-collections-service` with consume only. The `svc-delinquency-service` subject used to call IAM checks cannot also be an internal operator. Configure IAM `SERVICE_SUBJECTS` to recognize the authorization caller. Internal identities use the existing signed service-token trust convention; IAM currently has no per-service role catalog, so this service's explicit purpose allowlist restricts their operations.

Product-to-IAM portfolio mapping follows existing synthetic scopes: PERSONAL_LOAN→PF-PERSONAL-LOAN, CREDIT_CARD→PF-CARDS, ASSET_FINANCING→PF-SCOOTY. Banking branch codes are **not** IAM branch IDs. `BRANCH_SCOPE_MAP` must explicitly map approved banking codes to IAM `branch_id`/`region_id`. Unmapped branches grant no branch/region access. No city-based access inference. OWN/TEAM case scopes do not grant access to banking account delinquency. System Administrator receives no business-data access automatically.

## Banking adapter contract

`app/infrastructure/banking/base.py` defines the replaceable `BankingAdapter` protocol. The supplied adapter reads account/product/customer/branch attributes; loan/card obligations; posted allocations and exact reversals; risk as-of; official delinquency snapshots; immutable banking events and delivery attempts. Account balances are intentionally not copied because they are not overdue exposure.

An official banking adapter must supply:

1. Stable account/customer identifiers, reference, product, currency and trusted IAM scope attributes.
2. In authoritative mode: validated official DPD/bucket/overdue amount/count, oldest due date, episode start, eligibility/policy version, source effective/recorded timestamps and monotonic account revision. Never substitute calculated data when an official snapshot is unavailable.
3. In a calculation sandbox: effective due dates, versioned schedules with effective supersession/waiver/settlement dates, per-statement own minimums, immutable posted transaction and allocation journals, original transaction references for reversals, and posting/effective/knowledge timestamps.
4. Immutable event ID, schema version, account revision, occurrence/recording/delivery timestamps, source, and stable delivery cursor or broker offsets.
5. Explicit reference date/cutoff semantics, completeness/reconciliation indicators and correction policy. Missing or inconsistent state must fail visibly rather than default to CURRENT.

The synthetic adapter opens a consistent upstream snapshot, and calculated end-of-day responses include available official overdue amount and difference for reconciliation. Differences are exposed, not used to overwrite calculated or official DPD. Intraday comparisons to end-of-day official balances are omitted.

## Event reliability and Collections contract

Incoming: `PAYMENT_POSTED`, `PAYMENT_REVERSED`, `ACCOUNT_RESTRUCTURED`, `REPAYMENT_SCHEDULE_CHANGED`, `INSTALLMENT_DUE`, `CARD_STATEMENT_GENERATED`, `ACCOUNT_DELINQUENT`, `DELINQUENCY_BUCKET_CHANGED`, `DELINQUENCY_CURED`, `RISK_PROFILE_UPDATED`, `ACCOUNT_CLOSED`, `ACCOUNT_CREATED`. Incoming bank delinquency notifications and servicing events refresh the selected mode's authoritative source. A failed attempt alone is not consumed as a delinquency trigger and cannot create arrears.

Outgoing schema: `contracts/delinquency-event-v1.schema.json`, generated from the same Pydantic validator used at runtime. Examples for each outgoing type are in `contracts/examples/`.

* `ACCOUNT_DELINQUENT`: Collections assesses case opening/update.
* `DELINQUENCY_BUCKET_CHANGED`: Collections refreshes/reroutes an existing case under its own policies.
* `DELINQUENCY_CURED`: Collections assesses closure; the loan may still have outstanding principal.
* `DELINQUENCY_UPDATED`: Version-1 extension to refresh exposure, DPD or eligibility within the same bucket after partial payment/daily progression/risk or policy change. Consumers must explicitly support it or refresh on the three principal events plus scheduled state reads.

Every envelope includes event UUID/type, account UUID, source/context, per-account sequence, effective/recorded instants, correlation/schema version, previous DPD/bucket, and a validated `current` snapshot with customer reference, product, currency, arrears, eligibility, episode/policy/source fields. Decimal values are strings. Sequence numbers are monotonic and can have gaps due to non-event observations. Partition/order by `(source_context, account_id)` and deduplicate by event UUID. UUID is the canonical account ID; unlike some seed JSON envelopes, it is not the account-number string.

```json
{
  "schema_version": 1,
  "event_id": "10000000-0000-4000-8000-000000000004",
  "event_type": "DELINQUENCY_CURED",
  "account_id": "20000000-0000-4000-8000-000000000001",
  "account_sequence": 4,
  "previous_dpd": 61,
  "previous_bucket": "DPD_61_90",
  "current": {"dpd": 0, "bucket": "CURRENT", "overdue_amount": "0.00", "is_collection_eligible": false}
}
```

This excerpt omits required source/timestamp/account fields for readability; use the complete validated example files for contract testing.

Polling checkpoints `(delivered_at,delivery_id)` and commits inbox/state before advancing the checkpoint. A crash causes safe re-delivery. Duplicate events reuse the same inbox key. Older/equal per-account sequences are marked STALE; they never replace newer current state. FAILED entries retain an error **type**, attempt count, evaluation and exponential retry timestamp (capped at one hour); polling retries due failures. Failed rows remain visible indefinitely and can be retried explicitly by replay. A malformed/future event outside the selected cutoff is rejected. Retries never generate new financial postings.

Consumers fetch `/outbox`, process/persist each event idempotently, then acknowledge it. Delivery is **at least once**. Acknowledgements are per service subject, and one consumer cannot ack another's event. Unacknowledged reads avoid unsafe global-position high-water marks when concurrent account transactions commit in a different order. The local Collections implementation currently ingests banking events separately; adopting this outbox requires a consumer change there. No nonexistent Collections API is called and no case mutation is made by Delinquency.

## Operations, retention and verification SQL

Structured HTTP logs contain correlation ID, method, status and latency, without tokens, payloads or customer names. Processing status exposes retry/reconciliation counts, failed runs and sanitized failure types. Audit entries link internal actor/actions and financial changes by correlation ID. The service stores dates and timezone-aware instants; business cutoffs use Asia/Karachi.

Financial history, audit, outbox and inbox deduplication keys are retained. Default minimum retention is 3650 days for this development implementation, configurable independently of banking policy. `app.cli archive OUTPUT --before YYYY-MM-DD` streams immutable history to a new JSONL file, retaining originals. `app.cli prune-runs YYYY-MM-DD` deletes only expired reconciliation telemetry and enforces minimum retention. No financial purge is automatic. Production archival/deletion must be governed and independently verified before removing source/history/outbox or deduplication keys.

```sql
SELECT source_context, bucket, count(*), sum(overdue_amount)
FROM delinquency.account_delinquency_state GROUP BY 1,2 ORDER BY 1,2;

SELECT effective_date, posting_cutoff, event_type, previous->>'dpd' AS previous_dpd,
       snapshot->>'dpd' AS dpd, snapshot->>'overdue_amount' AS overdue, applied_to_current
FROM delinquency.delinquency_history
WHERE account_id = 'YOUR-ACCOUNT-UUID' ORDER BY effective_date, posting_cutoff, processed_at;

SELECT payload->>'event_type', count(*) FROM delinquency.event_outbox GROUP BY 1;
SELECT event_id, attempts, error_code, next_retry_at FROM delinquency.processed_events WHERE status='FAILED';
SELECT * FROM delinquency.reconciliation_runs WHERE status='FAILED' ORDER BY finished_at DESC;
SELECT * FROM delinquency.event_consumer_state;
-- Banking source remains unchanged and is still owned upstream:
SELECT snapshot_date,dpd,bucket,overdue_amount FROM public.delinquency_snapshots
WHERE account_id='YOUR-ACCOUNT-UUID' ORDER BY snapshot_date;
```

## Tests

See `VERIFICATION.md` for executed commands/results. The service's PostgreSQL suite creates and drops **only UUID-named disposable databases**. Supply an administrator URL allowed to create test databases; it is never migrated itself. Without that URL DB tests explicitly skip. Tests cover bucket boundaries, tolerance/grace, golden loan/card scenarios, all seeded historical snapshot parity, immutable/read-only boundaries, concurrent reconciliation, duplicate/out-of-order/retried delivery, checkpoint recovery, separate modes, API filtering/scopes, IAM failures, exact-once cure emission, partial/cure/reversal workflow, outbox consumption and live browser/API/IAM integration.

```bash
cd services/delinquency-service
TEST_DATABASE_URL=postgresql+psycopg://TEST_USER@127.0.0.1:TEST_PORT/postgres .venv/bin/python -m pytest -q
.venv/bin/python -m ruff check .
.venv/bin/python -m mypy app --ignore-missing-imports --check-untyped-defs
# Real Chromium + isolated Next.js copy, disposable banking DB and IAM:
RUN_FRONTEND_E2E=1 TEST_DATABASE_URL=postgresql+psycopg://TEST_USER@127.0.0.1:TEST_PORT/postgres \
  .venv/bin/python -m pytest -q tests/test_api_workflow.py::test_live_browser_disposable_stack
```

The live browser test needs Node >=22 and installed frontend Chromium (`npx playwright install chromium`). It copies frontend source to a temporary directory, preserving any running developer Next.js instance. Default frontend Playwright config remains for existing mock-IAM tests.

## Production integration considerations and limits

This is an operational synthetic-development service, not production-certified banking infrastructure. `APP_ENV=production` fails startup while the only adapter is synthetic. Production requires an official bank adapter, validated bitemporal revisions/account sequences, policy governance, approved branch mappings, reconciliation exception workflow, and appropriate capacity/availability/retention controls. Replace the inherited shared-HS256 service trust with bank-approved asymmetric/workload identities when IAM supports them.

There is no Kafka integration, no official bank feed, no automated collection case lifecycle, no business policy approval workflow, and no automatic archival deletion. The outbox is ready for a future broker publisher or Collections consumer, but those integrations are not claimed. Dashboard timelines reflect actual captured observations only. Backfilled dates do not synthesize missed live transitions; run a chronological backfill to capture a complete development timeline. Date-only synthetic snapshots cannot model multiple official feed revisions within one business day. No performance/load certification is claimed. Container image building is separate from Python/PostgreSQL/browser verification.
