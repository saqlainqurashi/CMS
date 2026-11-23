# Communications Service

Working **development sandbox** for Collect360. FastAPI, SQLAlchemy 2, psycopg 3, PostgreSQL, Alembic and a durable database queue. No real SMS gateway, email sender, telephony system or bank contact feed is configured. Production mode deliberately fails configuration validation until those integrations and policy governance exist.

## Boundaries and repository findings

IAM owns identities, grants, scopes and decisions. Its actual contracts are HS256 JWTs (`iss`/`aud` = `bank-cms-iam`), `GET /api/v1/me/permissions`, and service-authenticated `POST /api/v1/authorization/check` with `{user_id, permission, resource}`. Communications reuses the Collections token/IAM client contract; no IAM SQL access exists.

Collections owns cases, interactions, PTPs, follow-up tasks, assignments and closure. Existing public case APIs require user tokens and have no communication event publisher or recipient contacts. The added **read-only**, explicitly enabled `/api/v1/internal/communication-context/{case_id}` contract returns trusted ownership, case/customer/account references, authoritative banking snapshot data at Collections' business date, PTP context and call interaction references. Communications does not write Collections or banking tables and never records delivery as successful agent contact.

Delinquency owns DPD/buckets/cure and already has an internal outbox/ack API. It does not automatically publish the proposed Communications request envelope. A governed producer must translate its events into the contract in [contracts/README.md](contracts/README.md); automatic subscription is **not** claimed. Before every dispatch Communications reloads current authoritative data through Collections' banking adapter. The policy service remains a placeholder; all included policies and templates are synthetic development examples.

## Local startup

Use Python 3.12 and Node 24 (frontend minimum is in its package.json).

```sh
cd services/communication-service
uv venv --python 3.12
uv pip install --python .venv/bin/python -e '.[dev]'
cp .env.example .env
```

Configure the database URLs, IAM's actual shared JWT secret, a stable Fernet encryption key, and a random webhook secret. Generate a key with:

```sh
.venv/bin/python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

Do not regenerate this key on restart: existing recipient/content ciphertext needs it. Keep it outside source control and protect database backups and key access separately. Fernet provides authenticated encryption for addresses, rendered content and inbound content; it is not a complete bank KMS/retention solution.

Have a DBA run `scripts/db/init_communication_roles.sql` with the documented psql password variables, then migrate with the migration role. The runtime role receives rights only in `communication`; no upstream table grants are needed. Development Compose uses a dedicated isolated database owner for convenience; production requires the separate roles.

```sh
.venv/bin/alembic upgrade head
.venv/bin/python -m app.cli seed-templates
.venv/bin/uvicorn app.main:factory --factory --port 8003 --no-access-log
# Separate terminal, same .env and encryption key:
.venv/bin/python -m app.cli worker
```

IAM and Collections must also be running (see their READMEs). Add `svc-communication-service` to IAM's `SERVICE_SUBJECTS` without dropping existing entries. Explicitly set `COMMUNICATION_SERVICE_SUBJECTS=svc-communication-service` in Collections and restart it. This list defaults to empty. Both services use the same IAM signing contract. Shared-HS256 service credentials are an existing repository limitation; move to constrained asymmetric/mTLS identities before production.

Re-seed IAM additively to add Communications grants:

```sh
cd ../../data_seed
# Set IAM_DATABASE_URL to the intended development IAM database; never a production target.
.venv/bin/python -m seed.cli identity seed --demo-users
```

Set server-only `COMMUNICATION_API_BASE_URL=http://localhost:8003` in `frontend/.env.local`, together with its existing live IAM/Collections configuration. Communications uses its own direct BFF destination; it does not modify the separately developed gateway. Open `/collections/communications` or a case's Communications tab.

```sh
cd ../../frontend
# Use Node 24; this repository's Tailwind/Turbopack dependency needs ESM require enabled.
NODE_OPTIONS=--experimental-require-module npm run build
npm run start
```

## Docker local startup

Copy/configure `.env` as above. Set `COMMUNICATION_DEV_DB_PASSWORD` to a URL-safe development password. With IAM on host port 8000 and Collections on 8100:

```sh
docker compose -f docker-compose.dev.yml up --build -d
# Draft development templates; approval is still required:
docker compose -f docker-compose.dev.yml exec api python -m app.cli seed-templates
```

This starts a separate Postgres at host port 55433, migrates it, then starts API on 8003 and a separate worker. Secrets come from `.env`; no send adapter opens external connections. The existing root Compose/gateway work is preserved.

## Development sending walkthrough

1. Seed draft templates. As `policyadmin001`, use Template governance to submit a draft. As `policyapprover001`, approve and activate it. Maker-checker is enabled. Seeded examples are never automatically approved.
2. Assign a real development case to `agent001` through Collections.
3. As the case's scoped supervisor, record a **synthetic** recipient in the Preferences screen with explicit verified address, channel permission, source and suppression disabled. Absent/unverified preferences suppress communication. The banking seed's contact fields are never treated as permission to send.
4. As the assigned agent, compose SMS or email, choose the active template, enter a stable intended-notification reference, preview and check eligibility, then queue. A duplicate idempotency key with changed content conflicts; a repeated customer/channel/purpose/notification reference coalesces across cases.
5. Run the worker. `ACCEPTED` is sandbox provider acceptance, with `simulated=true`. It is not delivery or customer contact.
6. Post a signed sandbox callback (protocol below) to simulate `SENT` or `DELIVERED`. The UI retains the simulated label. Cancellation only applies to pending jobs.
7. Schedule a PTP reminder with the actual Collections PTP UUID. Promise date/amount come from Collections; inactive or broken PTP context cannot be used for active reminders. The worker revalidates at dispatch.
8. To exercise retry, set `SANDBOX_FAILURE=transient`, run one cycle, inspect `RETRY_SCHEDULED`, then restart the worker with `SANDBOX_FAILURE=none` after the due time. `permanent` ends in `FAILED` and suppresses that contact; `uncertain` prevents manual/automatic resend. Fault injection is server configuration, never a browser input.
9. Suppress or opt out the recipient after queueing and verify the queued job becomes `SUPPRESSED` at dispatch. Contact revision changes also invalidate queued jobs.

Neutral seeded example: `Development sandbox notice for account {account_masked}. {help_reference}.` The nine purposes each have SMS/email drafts; they are synthetic examples, not approved Allied Bank wording.

## API

Interactive OpenAPI: `/docs`; machine-readable: `/openapi.json` (a generated snapshot is in `contracts/openapi.json`). All public business routes require a current IAM user token. Error envelope: `{error: {code, message, request_id}}`; `X-Request-ID` is accepted after validation or generated. Input validation omits submitted values from error responses. Public responses exclude ciphertext and recipient addresses.

| Routes under `/api/v1` | Behavior / permission |
|---|---|
| `POST /communications` | Create durable request; `communication.create` on current case |
| `GET /communications` | Authorized history; case/customer/channel/status/start/end filters, limit/offset |
| `GET /communications/{id}` | Scoped message metadata |
| `POST /communications/{id}/cancel`, `/retry` | Scoped cancellation or bounded manual retry |
| `GET /communications/{id}/attempts`, `/history`, `/audit` | Paginated attempts/status/audit; audit additionally gated |
| `GET /communications/dashboard`, `/failures`, `/scheduled` | Scoped real database metrics and queues; all sandbox-labelled |
| `GET /cases/{id}/communications` | Current case scope checked explicitly |
| `GET/POST /cases/{id}/call-references` | References only to existing inbound/outbound Collections call interactions |
| `GET/POST /templates`, `GET/PATCH /templates/{id}` | Template list/history/create/new immutable revision |
| `POST /templates/{id}/submit`, `/approve`, `/activate`, `/deactivate` | Controlled governance transitions |
| `POST /templates/preview` | Same case/recipient/template/policy validation as create; no enqueue |
| `GET/PATCH /preferences/{customer_ref}` | Matching `case_id` required; writes need scoped preference grant |
| `POST /internal/events/ingest`, `/replay` | Explicitly allowlisted service identity; current approving-user IAM scope |
| `POST /internal/messages/dispatch` | Protected bounded operator batch (10 jobs); never browser-proxied |
| `GET /internal/outbox`, `POST /internal/outbox/{id}/ack` | At-least-once v1 status events, per-consumer durable acknowledgements |
| `GET /internal/queue-health` | Protected queue depth, dead letters, oldest pending, provider latency |
| `POST /webhooks/sandbox-sms`, `/sandbox-email` | Signed callbacks/inbound; no unauthenticated provider updates |
| `GET /health/live`, `/health/ready` | Liveness / database migration readiness |

Example create request (UUIDs must come from actual case/template APIs):

```json
{
  "case_id": "<case-uuid>", "template_id": "<template-uuid>", "template_version": 1,
  "channel": "SMS", "idempotency_key": "stable-request-key-1",
  "notification_ref": "customer-notice-2026-11-09", "scheduled_at": null, "ptp_id": null
}
```

A server-generated content preview is plain text. Formatting HTML is restricted to basic tags without attributes; variables are escaped, expressions/attribute traversal/specifiers are rejected, and headers cannot contain CR/LF. Full account/customer IDs are never template variables. Masking exposes only the final four account-reference characters. Free user-supplied template variable values are not accepted by compose.

## IAM mapping

Existing `communication.read/create` retain OWN/TEAM/PORTFOLIO semantics from the actual catalog. Agents receive template read, schedule, cancel, retry and OWN reporting. Supervisors additionally manage preferences within TEAM scope. Managers/auditors receive scoped reporting/audit and template read. Policy administrators manage/submit templates; separate policy approvers approve/activate. **System administrators receive no new business permissions.** Exact catalog and role additions are in `data_seed/seed/identity/{permissions,role_permissions}.py`.

Per-message/list/report authorization fetches current Collections context and checks IAM with trusted assigned-user/team/branch/region/portfolio attributes. It never trusts frontend ownership. IAM or case-context unavailability fails closed. The MVP list path rechecks each distinct case and paginates authorized results; this is correct but not yet optimized for portfolio-scale volumes.

## Queue and failure semantics

The request row is the durable scheduled job; a separate `scheduled_messages` table would duplicate its state. API enqueue, initial history, audit and outbox are one transaction. Workers commit `DISPATCHING` leases using `FOR UPDATE SKIP LOCKED`, then revalidate before sandbox provider submission. Customer advisory locks serialize contact checks/preferences across cases and concurrent workers. Pending messages survive process restarts.

Retryable failures use exponential backoff + jitter with `MAX_ATTEMPTS`; permanent failures remain in the searchable `FAILED` dead-letter state. Accepted messages are never marked delivered without a verified callback. Out-of-order/duplicate callbacks do not regress final states. Crashes with an expired in-flight lease become `WORKER_OUTCOME_UNCERTAIN`; no blind resend. A future real adapter needs provider-specific idempotency/reconciliation APIs before enabling live mode. Sandbox references are deterministic per communication ID. A policy version change suppresses existing queued work for review.

Every preference update advances an integer contact revision; queued requests retain their original revision. Opt-outs apply even after enqueue and cannot be bypassed by retry. All categories currently require verified channel permission; no legal servicing exemption is invented. The contact calendar, timezone, holidays, interval, daily cap and retry limits are configurable development policy. Calls/WhatsApp/IVR/push/letters are not operational delivery channels.

Operator commands:

```sh
.venv/bin/python -m app.cli worker --once --batch-size 100
.venv/bin/python -m app.cli health
.venv/bin/python -m app.cli retry <message-uuid> <approving-user-uuid>
.venv/bin/python -m app.cli replay <event-id> <configured-source-subject>
```

Internal HTTP operations require `EVENT_SERVICE_SUBJECTS` to explicitly allow the signed subject (JSON array, empty by default). Keep this administrative list restricted; those identities can ingest, dispatch and consume status events. CLI workers sign IAM checks with their configured service identity; user bearer tokens are not stored. `health` uses database credentials only. Replay retains successful-event idempotency and can reprocess a persisted failed event after eligibility is fixed.

## Sandbox webhook protocol

`X-Provider-Timestamp`: Unix seconds, within 300 seconds. `X-Provider-Signature`: hex HMAC-SHA256 using `WEBHOOK_SECRET` over `timestamp + '.' + exact raw JSON bytes`. Provider/event uniqueness protects against replay within the timestamp window. Unknown providers are rejected.

```json
{"event_id":"unique-provider-event","type":"status","provider_id":"sandbox-sms-...","status":"DELIVERED"}
```

```json
{"event_id":"unique-inbound-event","type":"inbound","channel":"SMS","sender":"+920001234567","content":"STOP"}
```

Inbound content is encrypted. Matching uses verified known contacts; unknown/ambiguous messages require review. Shared matching addresses are conservatively suppressed on opt-out. Inbound messages never create a PTP, payment, restructure or Collections interaction. `STOP`/`UNSUBSCRIBE` are configurable **development** keywords.

## Schema and migrations

The service owns `communication` and `communication.alembic_version_communication`. The initial explicit Alembic migration creates tables/indexes/checks, plus database triggers protecting append-only audits/history/attempts/outbox and immutable template-version content. No other migration history or schema is changed. Upgrade/downgrade/autogenerate-check are tested against a disposable database with an untouched upstream sentinel.

```mermaid
erDiagram
    message_templates ||--o{ template_versions : versions
    template_versions ||--o{ communication_requests : exact_version
    communication_preferences ||..o{ communication_requests : recipient_and_revision
    communication_requests ||--o{ message_dispatch_attempts : attempts
    communication_requests ||--o{ message_status_history : lifecycle
    communication_requests ||..o{ event_outbox : status_events
    event_outbox ||--o{ outbox_acknowledgements : consumers
    provider_webhook_events ||--o| inbound_messages : inbound
    processed_events }o..o| communication_requests : idempotent_trigger
    communication_audit_logs }o..o| communication_requests : resource_reference
    call_activity_references }o..|| collection_interactions : external_reference_only
```

Message content is consolidated into the encrypted request record; suppressions/preferences share a per-customer/channel record; approvals are retained on immutable-content template versions plus append-only audit. Template status, approver and approval timestamp accompany the exact version. Provider event history stores sanitized metadata, not credentials or raw content. UUID service references are not cross-service foreign keys.

## Verification and operational limits

See [VERIFICATION.md](VERIFICATION.md) for exact executed checks and [contracts/README.md](contracts/README.md) for versioned upstream/downstream contracts and provider interfaces.

This is a functional sandbox MVP, **not production-ready**. Before production:

- Integrate verified customer contacts/consent and approved channel/category policy from authoritative systems.
- Implement and verify real provider adapters, outbound endpoint restrictions, provider reconciliation and production callback signature schemes.
- Obtain bank approval for wording, treatment, contact calendars/frequency, category exceptions and retention/deletion rules. No bank retention policy is invented; automated purging is intentionally absent.
- Implement bank KMS/key rotation, TLS/mTLS/asymmetric service identities, infrastructure rate limiting, provider quotas, monitoring/alert routing and backup/restore testing.
- Optimize authorized portfolio queries with a versioned batch scope contract; load-test worker/database contention.
- Govern automated trigger producers, freshness/business-date rules, dead-letter/replay operations and inbound review workflow. No Kafka or automatic upstream event publisher is claimed.

No financial balances, DPD, case status, PTP acceptance or banking data are changed by this service. No push or deployment is part of this implementation.
