# Policy & Strategy Service

The governed decision engine for overdue collections. It owns **policy configuration, versioning, maker-checker approval, simulation and
strategy evaluation**. It does **not** execute anything: no customer contact, case closure, legal referral, payment posting or reassignment.
Every output is a recommendation (advisory unless an integration contract says `MANDATORY`).

> **No bank policy lives in this repository.** Thresholds, products, timings and escalation conditions are *data* in PostgreSQL, authored and
> approved through the workflow below. The sample policies in `app/fixtures.py` are **synthetic development fixtures**, flagged `synthetic`,
> loadable only with `ALLOW_SYNTHETIC_FIXTURES=true` outside production, created as `DRAFT`s, and refused at activation in production.

## Boundaries

| Concern | Owner | How this service relates |
|---|---|---|
| Authentication, roles, permissions | IAM | Verifies IAM JWTs (HS256, `iss`/`aud` = `bank-cms-iam`, `exp` required); asks IAM `GET /me/permissions` and, for approve / reject / activate, `POST /authorization/check`. Uses the existing `policy.*` codes only. |
| DPD, overdue, bucket, balances | Delinquency / banking | Never computed here. Callers pass facts; missing facts stay **unknown**. |
| Cases, interactions, PTP outcomes, closure | Collections | Calls `/api/internal/v1/**`; decisions are recorded on the case (`policy_source`, `policy_decisions`). |
| Sending SMS / email / calls, consent | Communication | Contact-restriction policies are recommendations; Communication's own controls stay authoritative. |

```mermaid
flowchart LR
  UI[Next.js workspace /policy-strategy] -->|BFF, HttpOnly cookie| GW[Kong /v1/policy-strategy]
  GW -->|JWT checked, allow-listed routes| PS[Policy & Strategy :8004]
  COL[Collections :8100] -->|service token, /api/internal/v1| PS
  PS -->|/me/permissions, /authorization/check| IAM[IAM :8000]
  PS --> DB[(PostgreSQL schema policy_strategy)]
  GW -. never routed .- INT[/api/internal/**/]
```

Layers: `app/api` (FastAPI routers, `deps.py` auth) → `app/application` (use cases, IAM authorization, audit) → `app/domain` (pure rule
engine, lifecycle, conflict analysis; no I/O) → `app/infrastructure` (SQLAlchemy models, IAM client). Migrations in `migrations/`.

## Policy lifecycle

```
DRAFT ──submit──► SUBMITTED ──approve──► APPROVED ──activate──► ACTIVE ──(replaced / rollback)──► RETIRED
                      └──reject──► REJECTED (terminal: copy into a new DRAFT)        RETIRED ──activate (approved before)──► ACTIVE (rollback)
```

* A `policies` row is the stable identity (code + category). Content lives in `policy_versions` (+ `policy_rules`); each edit cycle is a new version.
* Only `DRAFT` is editable (optimistic concurrency via `expected_row_version`). `submit` validates, runs conflict analysis and **seals** the content with a SHA-256. The hash is re-verified at approve, activate and **every evaluation** (a mismatch fails closed with 503).
* **Maker-checker:** the approver/rejector/activator must differ from the creator, the last editor and the submitter. Enforced in the application, and as a backstop by a `CHECK (decided_by <> submitted_by)` constraint. Identities come only from the verified token; request bodies containing actor fields are rejected (`extra=forbid`).
* **Immutability in the database:** triggers reject content changes once a version leaves `DRAFT`, reject illegal status transitions, reject rule changes on non-draft versions, and make `policy_audit_logs`, `policy_approval_history`, `policy_activations`, `strategy_decisions` and `simulation_runs` append-only for every role including the owner.
* **Activation** is serialised per policy (`SELECT … FOR UPDATE`), requires an unchanged hash and a clean validation, refuses a back-dated `effective_from` ("never rewrite history"), and refuses a second active policy of the same category and scope. A future `effective_from` schedules it: the current version keeps running until the new one's start date (resolution picks, per policy, the active version with the latest `effective_from` ≤ the business date). `python -m app.cli sweep` is optional housekeeping that retires superseded versions.
* **Rollback** = activating a previously approved (now `RETIRED`) version; recorded as `ROLLED_BACK` / activation kind `ROLLBACK`. Past decisions keep the version they were made with.
* Deleting a draft is allowed only when the policy has other versions (the first version is edited instead).

## Rules engine

Rules are **data**, validated against a versioned schema (`RULES_SCHEMA_VERSION = 1`), never code: no `eval`, SQL or expression strings exist anywhere.

* Condition = tree of `all` / `any` over leaves `{field, op, value}`. Fields come from a closed allow-list (`app/domain/rules.py::FIELDS`: DPD, bucket, overdue/outstanding amounts, product, account status, risk class, contact attempts/outcomes, PTP status/counts, hardship indicator, case priority, region/branch/portfolio, …). **No PII field can be referenced.** Operators: `eq ne gt gte lt lte in not_in between`. Limits: depth 4, 40 nodes, 50 list values, 200 rules per version.
* Money is `Decimal` end to end and stored as strings (a float never reaches evaluation or storage); integers reject booleans/floats; enums are checked against their vocabulary.
* Outcome (all recommendations): `eligible`, `strategy_code` (must exist in the strategy catalogue), `recommended_action`, `recommended_priority`, `follow_up_{min,max}_days`, `escalation{required,destination}`, `allowed_actions` / `restricted_actions`, `manual_review`, `reason_codes`, `explanation`, and typed `parameters` (`ptp_max_horizon_days`, `ptp_grace_days`, `ptp_tolerance_*`, `ptp_creation_allowed`, `reopen_window_days`, `auto_close_on_cure`, `min_dpd`, `min_overdue`, …). Each policy category requires the outcome fields it needs (e.g. `ELIGIBILITY` ⇒ `eligible`).

### Rule precedence (deterministic)

1. Evaluation is **three-valued** (`true` / `false` / *unknown* when a needed fact was not supplied). `false` beats unknown inside `all`; `true` beats unknown inside `any`.
2. Among rules that **match**: higher `priority` wins → then higher **specificity** (number of distinct facts a rule must satisfy; `any` counts its least specific branch) → equal precedence with **different** outcomes ⇒ `AMBIGUOUS` (manual review, never an arbitrary pick). Equal precedence with the same outcome is harmless.
3. A rule that could not be evaluated for missing facts and that would rank at or above the best match ⇒ `INSUFFICIENT_FACTS` (manual review). A *lower*-ranked unknown cannot change the answer, so it is ignored.
4. Nothing matched ⇒ the version's explicit `fallback` outcome, else `NO_MATCH` (manual review). There is no implicit permissive default.
5. Rule-level `effective_from/to` windows are honoured against the business date.
6. **Pre-activation conflict analysis** (`app/domain/conflicts.py`) expands conditions into constraint boxes (interval and set arithmetic) and blocks submission/activation when two rules have equal priority and specificity, overlapping windows, different outcomes and a jointly satisfiable condition. Unsatisfiable or too-complex rules produce warnings; the runtime still answers `AMBIGUOUS` if such rules ever tie.

Decision statuses: `DECIDED`, `MANUAL_REVIEW`, `INSUFFICIENT_FACTS`, `AMBIGUOUS`, `NO_MATCH`, `NO_ACTIVE_POLICY`. Callers that enforce must treat anything but `DECIDED` as "a human decides".

### Policy resolution

Per category and business date: active versions whose window covers the date → per policy the latest start wins → scope match (`product_categories`, `region_ids`, `branch_ids`, `portfolio_ids`; empty = all; a restricted dimension whose fact is missing is *unknown*, never assumed) → most specific scope wins → equal specificity across different policies ⇒ `AMBIGUOUS`.

## API (`/api/v1`, OpenAPI at `/docs` outside production)

Public (through Kong at `/v1/policy-strategy/…`; IAM permission in brackets):

| Method & path | Purpose |
|---|---|
| `GET /policies` `[read]`, `GET /policies/summary` `[read]`, `GET /policies/history` `[view_audit]` | list (search / status / category), dashboard counters, lifecycle events |
| `POST /policies` `[create]` | create policy + draft v1 |
| `GET /policies/{id}`, `GET …/versions`, `GET …/versions/{n}` `[read]` | policy, version list, version with rules |
| `POST …/versions` `[create]` | new draft copied from a version |
| `PATCH …/draft` `[update_draft]`, `DELETE …/draft` `[delete_draft]` | edit (optimistic concurrency) / delete draft |
| `POST …/validate` `[simulate]` | schema, catalogue and conflict report |
| `POST …/submit` `[submit]`, `…/approve` `[approve]`, `…/reject` `[reject]` (comment required), `…/activate[?version_no=n]` `[activate]` | workflow; approve/reject/activate also pass IAM `/authorization/check` |
| `GET …/history`, `GET …/audit` `[view_audit]` | approval ledger / audit trail |
| `POST /strategies/evaluate` `[read]` | advisory evaluation against the ACTIVE policy (recorded) |
| `GET/POST /strategies/definitions` `[read]/[create]` | strategy catalogue |
| `POST /simulations` `[simulate]`, `GET /simulations[/{id}]` | simulate stored version(s) on **synthetic** cases (single, batch, grid, compare to active/another version) |
| `GET /health/live`, `GET /health/ready` | probes (ready = DB reachable and migrated) |

Internal (**never routed by the gateway**; present only when `INTERNAL_SERVICE_SUBJECTS` is set; callers need an IAM-signed token whose `sub` is allow-listed, e.g. `svc-collections-service`):
`POST /api/internal/v1/evaluate`, `POST /api/internal/v1/evaluate/bundle`, `GET /api/internal/v1/policies/resolve`. `evaluation_key` makes a retried POST return the stored decision.

Errors use the CMS envelope `{"error": {"code", "message", "request_id", "details"?}}`: 400, 401 (`WWW-Authenticate: Bearer`), 403, 404, 409 (invalid transition, `version_conflict`, `maker_checker_violation` is 403), 413, 422 (`rule_validation_failed`, `validation_failed`, …), 503 (IAM down ⇒ fail closed; integrity failure).

### Decision output
`decision_id`, `category`, `status`, `advisory`/`enforcement`, `case_ref`/`account_ref`, `policy_id`/`policy_code`/`policy_version`/`version_id`, `matched_rule`, `eligible`, `strategy_code`/`strategy_name`, `recommended_action`, `recommended_priority`, `follow_up_window`, `escalation`, `allowed_actions`/`restricted_actions`, `parameters`, `reason_codes`, `explanation`, `missing_fields`, `effective_business_date`, `evaluated_at`, `input_snapshot` (the supplied facts only), optional `trace` (every rule and condition: expected vs. actual vs. result).

## Database (`policy_strategy` schema)

`policies`, `policy_versions`, `policy_rules`, `policy_approval_requests`, `policy_approval_history`, `policy_activations`, `strategy_definitions`, `strategy_decisions`, `simulation_runs`, `policy_audit_logs`. UUID keys; FKs only inside the schema (none into IAM / Collections / Delinquency / banking); effective-window `CHECK`s; partial unique indexes (one draft per policy; one `ACTIVE` per `(policy, effective_from)`; one pending approval per version; idempotency key per caller); UTC `timestamptz` with the business date (Asia/Karachi) stored separately.

```bash
# as a DBA, once (passwords are psql variables)
psql -d bank-cms -v migrator_pw="'…'" -v runtime_pw="'…'" -f scripts/db/init_policy_strategy_roles.sql
# migrations (MIGRATION_DATABASE_URL is used when set, else DATABASE_URL)
python -m alembic upgrade head
```
Migration 0001 narrows the runtime role: ledgers `SELECT, INSERT` only; `policies` `SELECT, INSERT`; no DDL.

## Security

JWT verification with fixed algorithm; per-operation IAM permissions fetched live; sensitive transitions double-checked through IAM; fail closed (503) when IAM is unreachable; strict `extra=forbid` request models; 1 MB body limit (413); no tokens, DB URLs or bodies in logs (`RedactFilter`; access log records the path only); audit payload redaction; `X-Request-ID` validated and echoed; `/docs` and `/openapi.json` off in production; production refuses `JWT_SECRET_KEY` < 32 chars, wildcard CORS, fixed business date, enabled docs and `ALLOW_SYNTHETIC_FIXTURES`. Kong rate-limits evaluation/simulation (60/min/token) separately from other routes (300/min).

## Configuration

See `.env.example`. Key variables: `DATABASE_URL`, `MIGRATION_DATABASE_URL`, `JWT_SECRET_KEY`, `IAM_BASE_URL`, `SERVICE_SUBJECT` (`svc-policy-strategy-service`, **must be added to IAM's `SERVICE_SUBJECTS`**), `INTERNAL_SERVICE_SUBJECTS`, `BUSINESS_TIMEZONE`, `ALLOW_SYNTHETIC_FIXTURES`. Check a configuration: `python -m app.cli check-config`.

## Run

```bash
cp .env.example .env                # fill DATABASE_URL, JWT_SECRET_KEY …
python -m alembic upgrade head
python -m app.cli fixtures load     # optional, development only: SYNTHETIC DRAFT policies
uvicorn app.main:factory --factory --port 8004
# or: docker compose up -d --build   (root compose.yml, port 8004, migrations on start)
```
Operational signals: `GET /api/v1/health/ready`; structured request log lines (`request_id`, method, path, status, duration); Kong exports Prometheus metrics. Graceful shutdown is uvicorn's (SIGTERM drains in-flight requests; every request is one transaction).

## Tests

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.lock pytest ruff mypy
.venv/bin/pytest tests/unit                       # pure domain tests, no services needed
export TEST_DATABASE_URL=postgresql+psycopg://<superuser>@127.0.0.1:5432/postgres   # may CREATE DATABASE
.venv/bin/pytest                                  # + PostgreSQL migrations, workflow, security (real IAM process; needs sibling venvs)
```
The suite creates and drops its own databases and starts a real IAM from `services/identity-access-service/.venv` seeded by `data_seed/.venv`. Without `TEST_DATABASE_URL` the DB tests are skipped loudly.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| 503 `authorization_unavailable` on every call | IAM unreachable / `IAM_BASE_URL`; or `svc-policy-strategy-service` missing from IAM `SERVICE_SUBJECTS` (approve/reject/activate use `/authorization/check`). |
| 503 `policy_integrity_failure` | A sealed version no longer matches its hash (out-of-band edit). Decisions are suspended on purpose; restore from backup or roll back to another approved version. |
| 403 `maker_checker_violation` | The reviewer authored, edited or submitted the version. Use a different approver. |
| 422 `effective_date_in_past` | Activation date has passed; create a new version with a current/future `effective_from`. |
| 422 `validation_failed` / `CONFLICTING_RULES` | Two rules tie on priority + specificity with different outcomes; raise one priority or narrow a condition. |
| Decision `INSUFFICIENT_FACTS` | The caller omitted a fact a higher-ranked rule needs (`missing_fields` lists them). Supply it or restructure the rule (e.g. guard with `contact_attempts >= 1`). |
| Internal API 404 | `INTERNAL_SERVICE_SUBJECTS` is empty (the router is not mounted). |

## Known limitations and open items

* **Bank-approved policies, risk classification source and hardship indicator contract are not provided**: none were invented. Policies must be authored and approved by the bank; rules that need `risk_class` / `hardship_indicator` return `INSUFFICIENT_FACTS` until an authoritative source supplies them.
* Simulation accepts **synthetic** cases only (v1). Using real case snapshots needs a data-minimisation and scope-authorisation contract first.
* Policy `scope` is evaluated by exact membership; IAM resource scopes (team/branch/region) do not yet filter who may *read* a policy.
* The in-process counters/metrics are minimal; production monitoring should rely on Kong's Prometheus metrics and log aggregation.
* The first version of a policy cannot be deleted (edit it instead); superseded scheduled versions are retired lazily (`app.cli sweep`) rather than by a scheduler.
* Collections maps its interaction outcomes to `failed_contact_attempts` (`NO_ANSWER`, `WRONG_NUMBER`); the bank should confirm that definition.


### Policy submission fails with `permission denied for table policies`

If reads succeed but submission fails at `SELECT ... FOR UPDATE`, apply migration `0003`.
The runtime role needs column-level `UPDATE (id)` permission to lock the policy row. A trigger
continues to reject actual policy identity updates. Do not use the migration role as the runtime role.

From the repository root (where `compose.yml` lives):

```sh
docker compose up -d --build --no-deps policy-strategy-service
```

With the default `RUN_MIGRATIONS=true`, startup applies the migration using `MIGRATION_DATABASE_URL`.
If automatic migrations are disabled, run `docker compose exec policy-strategy-service python -m alembic upgrade head`
using the configured migration credentials.
