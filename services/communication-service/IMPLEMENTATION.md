# Implementation inventory and requirement coverage

This deliverable is a working sandbox MVP. No live provider or bank approval is implied.

| Requirement | Implemented behavior | Operational boundary |
|---|---|---|
| FR-01 requests | Case-associated UUID requests, account/customer references, exact template version, actor, correlation, policy, schedule and two-layer idempotency | Contacts must be explicitly verified by a scoped supervisor |
| FR-02 SMS | Local deterministic provider, address validation, durable dispatch, acceptance, signed simulated delivery and failure/retry | Live gateway deliberately unconfigured |
| FR-03 email | Equivalent sandbox email, subject/plain/formatting HTML validation and tracking | SMTP/live email deliberately unconfigured |
| FR-04 templates | New immutable revisions, submission, independent approval, activation/deactivation, retained approvals and history | Development seeds remain DRAFT; wording needs bank approval |
| FR-05 rendering | Strict allowlist, simple placeholders, HTML escaping, no expressions, masked account, authoritative PTP fields | Customer name defaults to neutral “Customer”; no raw IDs exposed as template variables |
| FR-06 schedule | Immediate/scheduled jobs, Karachi calendar, contact days/holidays/hours, customer-wide cap/interval, bounded attempts | Development configuration is global across SMS/email; channel-specific production strategies need policy-service contract |
| FR-07 eligibility | Encrypted contact, explicit source/verification/permission, opt-out, restrictions, suppression, permanent-failure suppression, contact revisions | No automatic core-bank consent connector; all categories require explicit permission |
| FR-08 lifecycle | Durable status machine/history; accepted/sent/delivered separated; terminal-state stale callback protection | Delivery never means customer read/contact outcome |
| FR-09 failures | Exponential backoff/jitter, bounded attempts, searchable failed/dead-letter state, scoped manual retry, uncertain outcome hold | Live reconciliation requires provider protocol; uncertain messages cannot be blindly retried |
| FR-10 callbacks | Sandbox-only HMAC/timestamp authentication, duplicate/out-of-order handling, provider correlation, sanitized history | Each real provider requires its actual verification protocol |
| FR-11 inbound | Encrypted inbound storage, verified-contact matching, unknown review state, configurable opt-out keywords | No PTP/payment/restructure interpretation; review UI/triage integration remains future work |
| FR-12 Collections | Authenticated read-only current-context API; ownership/PTP/call references; no upstream writes; durable status outbox/ack | Existing Collections does not automatically publish/consume Communications events |
| FR-13 Delinquency | Governed v1 trigger contract/mapping, current authoritative data recheck, closed/cured suppression | Automatic outbox consumer is not implemented or claimed |
| FR-14 audit | Creation/governance/preferences/dispatch/status/retry/cancel/callback/replay/denial audit; immutable DB history | Retention/deletion/KMS policy requires bank approval |
| FR-15 search/reports | Scoped customer/case/channel/status/time filtering, authorized pagination, template usage, queue/failure/suppression/retry and channel counts | Current-context-per-case reads favor correctness; portfolio-scale batch optimization remains |

## Files

New service:

- `app/main.py`: app factory, correlation IDs, request bounds, sanitized error handling, denial audit, probes and protected batch dispatch.
- `app/api.py`, `app/schemas.py`: public/internal versioned typed-input APIs and metadata responses.
- `app/service.py`, `app/worker.py`, `app/webhooks.py`, `app/cli.py`: application workflows, customer serialization, durable claiming/recovery, callback/inbound processing and operator commands.
- `app/core/{config,security,exceptions}.py`: environment validation, existing IAM token contract and safe errors.
- `app/domain/rules.py`: rendering, contact calendar, addresses, delivery transitions.
- `app/infrastructure/{models,context,iam,providers}.py`: owned tables, HTTP contracts, encryption and sandbox adapters.
- `migrations/env.py`, `migrations/versions/f77d7eece0de_initial_communication_schema.py`, `alembic.ini`: separate owned-schema migration history and explicit initial DDL.
- `scripts/db/init_communication_roles.sql`: separate migrator/runtime roles.
- `scripts/integration_scenario.py`: executable disposable cross-service SMS/email proof.
- `tests/{conftest,test_rules,test_workflow,test_migrations,test_clients}.py`: security, API, domain, persistence, worker concurrency, lifecycle and upstream-client tests.
- `.env.example`, `pyproject.toml`, `requirements.lock`, `Dockerfile`, `docker-compose.dev.yml`, `README.md`, `contracts/README.md`, `VERIFICATION.md`, this inventory.

Other service/seed changes:

- `services/collections-service/app/api/v1/communication_context.py`: new read-only trusted-service contract.
- `services/collections-service/app/{main,core/config}.py` and `.env.example`: register contract and explicit default-empty service allowlist.
- `services/collections-service/tests/integration/test_communication_context.py`: real banking/current-context and real IAM/Collections/Communications tests; optional live browser execution.
- `data_seed/seed/identity/{permissions,role_permissions}.py`: additive least-privilege communications grants; no administrator business grants.

Frontend:

- `app/api/communications/[...path]/route.ts`: same-origin, cookie-authenticated public-resource-only BFF. Internal/webhook routes never proxied.
- `app/collections/communications/page.tsx`, `features/communications/{workspace.tsx,workspace.css,client.ts}`: dashboard, history/status filters/pagination, compose/preview/schedule, templates/revisions/governance, failures/actions, verified recipient preferences.
- `features/collections/config.ts`, `features/collections/case-detail.tsx`: navigation and separate case communications section; original interaction workflow stays intact.
- `tests/communications.test.ts`, `tests/e2e/communications-live.mjs`: BFF security and real API browser workflow.
- `frontend/.env.example`: server-only upstream address.

Unrelated existing gateway, Compose, IAM/BFF and other concurrent workspace edits were preserved. No root Compose integration, deployment or push was performed.
