# Executed verification

Executed on 8 November 2026 (Asia/Karachi). Tests used an isolated `postgres:16-alpine` container on loopback port 55439. Database/IAM/Collections fixture databases were created with unique names and dropped after use. Existing development database contents and running gateway/services were not modified.

## Results

| Check | Exact result |
|---|---|
| Communications unit/domain/API/security/PostgreSQL/concurrency/migrations | **56 passed**, 1 dependency warning, 7.10 seconds (final run) |
| IAM regression suite | **231 passed**, 3 warnings, 107.71 seconds |
| Collections full regression suite including the two new integration tests | **138 passed**, 2 warnings, 56.71 seconds |
| Delinquency regression suite | **42 passed, 1 skipped**, 2 warnings, 101.57 seconds |
| Banking seeder suite | **62 passed**, 34.85 seconds |
| Frontend Vitest | **9 files, 87 tests passed**, 2.19 seconds |
| Live cross-service/browser tests, explicitly enabled | **2 passed**, 1 warning, 16.71 seconds (final run) |
| Frontend ESLint | Passed |
| Frontend TypeScript | Passed |
| Next.js production build | Passed; 103 static/partial pages generated, including Communications route/BFF |
| Ruff on service app/tests and new Collections contract/tests | All checks passed |
| `git diff --check` | Passed |
| Docker image build | Passed, `communication-service:sandbox` |
| Docker disposable-schema migration | Passed |
| Docker worker `--once` | Passed |
| Docker API `/api/v1/health/ready` | HTTP 200, `{"status":"ready","provider_mode":"sandbox"}` |
| OpenAPI export | Generated `contracts/openapi.json`, 23 route patterns |

The one skipped Delinquency test is its existing optional frontend browser test (`RUN_FRONTEND_E2E` was not enabled). The new Communications live-browser workflow was independently enabled and executed. Warnings are Starlette/httpx deprecation and pre-existing intentionally invalid-token key-length warnings; no test failures remain in the reported runs.

The initial frontend invocation found an older Node runtime; final checks used Node 24.18.0. The repository's existing Tailwind/Turbopack dependencies require `NODE_OPTIONS=--experimental-require-module` for the successful build. No dependency downgrade or unrelated runtime configuration change was committed.

## What the sandbox proof actually exercised

The real-IAM/Collections scenario migrates Communications into a disposable database, logs in real seeded users, and uses a real Collections HTTP server. A policy maker creates/submits templates; an independent policy approver approves/activates them. A scoped supervisor records synthetic verified SMS/email contacts; an assigned agent previews and queues each channel. Each communication is persisted, claimed and sandbox-accepted, then updated by a timestamped HMAC-signed simulated delivery callback. Assertions prove that acceptance is distinct from delivery, a repeated request returns the original UUID, and another agent receives HTTP 403. It also exercises transient failure → scheduled retry → acceptance, suppression after queueing, and real scoped dashboard totals with exactly two simulated confirmed deliveries.

The live Chromium workflow uses a real HttpOnly IAM session cookie through the same-origin Next.js BFF. It visits the Communications dashboard/history, previews and queues another sandbox SMS, verifies queued history in the case Communications tab, checks another agent's case denial, and verifies anonymous sign-in enforcement. No mocked browser metrics are used. A synthetic case screenshot was captured at `/tmp/communication-live-browser.png` on the execution host.

The service suite additionally tests scheduled dispatch at the permitted time; an active PTP reminder and suppression after a promise becomes broken; quiet-hour rescheduling; contact caps/intervals; opt-out/suppression after enqueue; integer contact revision invalidation; cross-case notification deduplication; wrong/unapproved templates; immutable version/history/audit protection; retry exhaustion/permanent/uncertain failures; concurrent claiming and dispatch; committed queue restart recovery; expired uncertain worker leases; forged/duplicate/out-of-order callbacks; unknown inbound commitments without PTP creation; closed/cured suppression; IAM failure; malformed upstream contracts; protected internal endpoints; durable failed-event replay; source-event deduplication; outbox acknowledgement; and migration downgrade/upgrade/check without touching an upstream sentinel schema.

No external SMS, SMTP, email-provider or telephony delivery was performed. Sandbox `DELIVERED` always remains `simulated=true`.

## Reproduce

Start an isolated test PostgreSQL and export its admin URL as `TEST_DATABASE_URL`; suites create and drop their own databases. Install sibling IAM/Collections/Delinquency/seeder virtualenvs as described in their READMEs first.

```sh
# From repository root, with TEST_DATABASE_URL already exported:
services/communication-service/.venv/bin/python -m pytest -q services/communication-service/tests
services/identity-access-service/.venv/bin/python -m pytest -q services/identity-access-service/tests
services/collections-service/.venv/bin/python -m pytest -q services/collections-service/tests
# Run these from their respective directories to use their configured test imports:
(cd services/delinquency-service && .venv/bin/python -m pytest -q)
(cd data_seed && .venv/bin/python -m pytest -q)

cd frontend
npm run lint
npm run typecheck
npm test
NODE_OPTIONS=--experimental-require-module npm run build
cd ..
# Node 24 must be discoverable; a production frontend build must already exist.
RUN_COMMUNICATION_BROWSER=1 NODE_BINARY="$(command -v node)" \
  services/collections-service/.venv/bin/python -m pytest -q \
  services/collections-service/tests/integration/test_communication_context.py
```

The optional browser harness uses a separate `next start` process and ports, preserving any existing `next dev` server. Its temporary processes and databases are terminated by fixture cleanup. The proof uses an explicitly permissive **test** contact calendar/cap so it is independent of wall-clock quiet hours; it is not a bank-approved contact policy. Production mode remains disabled by configuration validation.
