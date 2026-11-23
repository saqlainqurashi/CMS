# Implementation inventory

All paths below are repository-relative. Existing Collections/IAM user work was preserved.

## Functional coverage

| Requirements | Implementation |
|---|---|
| FR-01–04 | Source-isolated detection, DPD/buckets, exact overdue exposure, current snapshots and source reconciliation difference |
| FR-05–08 | Posted allocation reconciliation, partial/full payments, cure, exact/cumulative reversal validation, explicit posting cutoffs and append-only dated corrections |
| FR-09 | Current state plus immutable observations, bucket/cure transitions and episode history |
| FR-10 | Versioned synthetic eligibility configuration, exposed in APIs/events |
| FR-11 | Validated v1 outbox envelopes and idempotent banking event inbox/poll/replay |
| FR-12 | IAM-scoped filtering/sorting/pagination, account timeline, worsening and cure queries |
| FR-13 | Record-backed portfolio totals, bucket/product distribution, observed exposure trends and migration/cure counts |

Official bank feeds, bitemporal upstream revision support and Collections adoption of the outbox are explicit remaining integrations; see README limitations.

## Delinquency service files

- `services/delinquency-service/.env.example`
- `services/delinquency-service/Dockerfile`
- `services/delinquency-service/README.md`
- `services/delinquency-service/VERIFICATION.md`
- `services/delinquency-service/alembic.ini`
- `services/delinquency-service/app/__init__.py`
- `services/delinquency-service/app/api/__init__.py`
- `services/delinquency-service/app/api/deps.py`
- `services/delinquency-service/app/api/routes.py`
- `services/delinquency-service/app/application/__init__.py`
- `services/delinquency-service/app/application/reconciliation.py`
- `services/delinquency-service/app/cli.py`
- `services/delinquency-service/app/core/__init__.py`
- `services/delinquency-service/app/core/config.py`
- `services/delinquency-service/app/core/exceptions.py`
- `services/delinquency-service/app/core/security.py`
- `services/delinquency-service/app/domain/__init__.py`
- `services/delinquency-service/app/domain/calculation.py`
- `services/delinquency-service/app/infrastructure/__init__.py`
- `services/delinquency-service/app/infrastructure/banking/__init__.py`
- `services/delinquency-service/app/infrastructure/banking/base.py`
- `services/delinquency-service/app/infrastructure/banking/postgres.py`
- `services/delinquency-service/app/infrastructure/iam/__init__.py`
- `services/delinquency-service/app/infrastructure/iam/client.py`
- `services/delinquency-service/app/infrastructure/models.py`
- `services/delinquency-service/app/main.py`
- `services/delinquency-service/app/schemas/__init__.py`
- `services/delinquency-service/app/schemas/contracts.py`
- `services/delinquency-service/contracts/delinquency-event-v1.schema.json`
- `services/delinquency-service/contracts/examples/account_delinquent.json`
- `services/delinquency-service/contracts/examples/delinquency_bucket_changed.json`
- `services/delinquency-service/contracts/examples/delinquency_cured.json`
- `services/delinquency-service/contracts/examples/delinquency_updated.json`
- `services/delinquency-service/docker-compose.dev.yml`
- `services/delinquency-service/migrations/env.py`
- `services/delinquency-service/migrations/initial_schema.py`
- `services/delinquency-service/migrations/script.py.mako`
- `services/delinquency-service/migrations/versions/0001_delinquency.py`
- `services/delinquency-service/pyproject.toml`
- `services/delinquency-service/requirements.lock`
- `services/delinquency-service/scripts/db/grant_runtime.sql`
- `services/delinquency-service/scripts/db/init_delinquency_roles.sql`
- `services/delinquency-service/scripts/export_contracts.py`
- `services/delinquency-service/tests/conftest.py`
- `services/delinquency-service/tests/test_api_workflow.py`
- `services/delinquency-service/tests/test_calculation.py`
- `services/delinquency-service/tests/test_contracts_config.py`
- `services/delinquency-service/tests/test_integration.py`

## Frontend files created

- `frontend/app/api/v1/delinquency/[...path]/route.ts`
- `frontend/app/delinquency/accounts/[id]/page.tsx`
- `frontend/app/delinquency/accounts/page.tsx`
- `frontend/app/delinquency/cures/page.tsx`
- `frontend/app/delinquency/layout.tsx`
- `frontend/app/delinquency/page.tsx`
- `frontend/features/delinquency/api.ts`
- `frontend/features/delinquency/views.tsx`
- `frontend/tests/delinquency.test.tsx`
- `frontend/tests/e2e/delinquency-live.mjs`

## Existing files modified

- `data_seed/seed/identity/permissions.py`
- `data_seed/seed/identity/role_permissions.py`
- `frontend/.env.example`
- `frontend/README.md`
- `frontend/lib/api/client.ts`
- `frontend/components/layout/workspace-shell.tsx`
- `frontend/features/executive/config.ts`
- `frontend/features/executive/delinquency-page.tsx`
- `frontend/features/workspaces/registry.ts`
- `frontend/tests/workspaces.test.ts`
