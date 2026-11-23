# Integration Service (development adapter for the banking simulator)

The replaceable **Integration Layer** between an upstream bank and the CMS. It turns committed banking facts into Kafka messages, drives the
Delinquency Service from them, relays Delinquency's derived state changes to Kafka, and hands those to Collections, which opens, refreshes and closes
cases through its **existing** event handler. It is **development/demo only**: it refuses to start with `APP_ENV=production`. A real bank would swap
only the first hop (the source adapter that reads committed facts); everything after Kafka is unchanged.

```
Banking Simulator ──commit──► banking_events (transactional outbox)           owner: simulator
        │  BankingRelay (validate · normalise · key by account id)            owner: integration
        ▼
   Kafka  banking.account-events.v1  ◄── key = account id (per-account order)
        │  DelinquencyBridge ── POST /internal/delinquency/events/replay ──►  Delinquency Service  (derives DPD · bucket · eligibility)
        │                                                                       │ its own outbox
        │  DelinquencyRelay ◄──────── GET /internal/delinquency/outbox ─────────┘ (ack only after Kafka acknowledged)
        ▼
   Kafka  cms.delinquency-events.v1
        │  CollectionsBridge ── POST /internal/delinquency-events ──►  Collections Service (existing ingestor: dedupe · sequence · locks · policy)
        ▼
  Supervisor "unassigned" queue  ─►  assign  ─►  agent works the case  ─►  payment  ─►  cure  ─►  policy-governed auto-close
   Kafka cms.integration-dlq.v1  = dead letters (invalid contract, permanent 4xx, retries exhausted)
```

| Hop | Owner of the data | What this service does |
| --- | --- | --- |
| `banking_events` rows | Banking Simulator / the bank | Reads **only committed** rows for the configured run and `source_system`; never writes banking tables. |
| Account events | Integration Layer | Validates `AccountEventV1` (schema v1), carries no personal data, refuses Delinquency-owned types (`ACCOUNT_DELINQUENT`, `DELINQUENCY_*`) coming from upstream. |
| DPD / bucket / eligibility | **Delinquency Service** | Called through its internal replay API; no second DPD calculation exists anywhere in this repo. |
| Cases and assignments | **Collections Service** | Called through `/internal/delinquency-events`; no case is ever inserted by this service. |
| Authorisation | **IAM** | Monitor API needs `platform.simulator.manage`; service calls use short-lived service tokens (`svc-integration-service`). |

## Delivery guarantees and recovery

* **At-least-once, effectively-once downstream.** Producer: idempotent, `acks=all`, a message is recorded as published only after the broker acknowledges it.
  Consumers commit offsets **after** the handler succeeds; a crash or restart re-delivers at most the uncommitted message. Every downstream step is idempotent
  (Delinquency `processed_events`, Collections `processed_events` + per-account sequence + unique active case).
* **Ordering.** Kafka key = account id, so one account's events share a partition. The relay stops at the first broker failure rather than skip ahead.
* **Broker outage.** Banking transactions are never lost: the outbox row is already committed; the relay resumes from the last published `(recorded_at, event_id)`.
* **Retries and dead letters.** Transient failures (network, 5xx, 401/408/429) retry with back-off up to `MAX_ATTEMPTS`; permanent failures (invalid contract, other 4xx)
  and exhausted retries go to `cms.integration-dlq.v1` and show as `DEAD_LETTERED` in the monitor, where they can be retried (`POST /api/v1/integration/flow/{id}/retry` re-publishes
  from the committed banking record).
* **Scheduled evaluation.** When the simulated business date moves, `DateTick` re-evaluates simulator accounts in Delinquency (DPD grows daily with no new bank event) and
  triggers Collections' existing reconciliation (promise-to-pay outcomes, cures). The same code path serves manual advancement and the simulator's scheduled mode.
* **Honest status.** `event_flow.status` is `PUBLISHED` (Kafka acknowledged) → `DELINQUENCY_PROCESSED` → `COLLECTIONS_PROCESSED`, or `FAILED` / `DEAD_LETTERED`. Kafka accepting a message is never reported as processed.
* **Correlation.** Envelope `correlation_id` = banking event id. Delinquency stamps its own request id on the events it derives; the flow row stores that id (`delinquency_correlation_id`) and links the derived events and the resulting `case_id`.

## Topics

| Topic | Producer | Consumer (group) | Key |
| --- | --- | --- | --- |
| `banking.account-events.v1` | Integration (BankingRelay) | Delinquency bridge (`cms-delinquency-bridge`) | account id |
| `cms.delinquency-events.v1` | Integration (DelinquencyRelay, relaying Delinquency's own outbox) | Collections bridge (`cms-collections-bridge`) | account id |
| `cms.integration-dlq.v1` | any stage that gives up | operators / monitor | account id |

Topics are created on start (`TOPIC_PARTITIONS`, default 3). Offsets and topics persist in the `redpanda-data` volume.

## Event contract `AccountEventV1`

```json
{"schema_version": 1, "event_id": "SIM-EVT-…", "event_type": "INSTALLMENT_DUE", "source_system": "BANKING_SIMULATOR",
 "account_id": "uuid", "account_sequence": 2, "occurred_at": "2026-11-10T00:00:01+05:00", "recorded_at": "2026-11-11T00:00:05+05:00",
 "business_date": "2026-11-11", "correlation_id": "SIM-EVT-…", "payload": {"installment_no": 1, "amount_due": "20000.00"}}
```

Types: `ACCOUNT_CREATED, INSTALLMENT_DUE, PAYMENT_POSTED, PAYMENT_REVERSED, REPAYMENT_SCHEDULE_CHANGED, ACCOUNT_RESTRUCTURED, ACCOUNT_CLOSED, CARD_STATEMENT_GENERATED`
(the existing `banking_events` vocabulary; Delinquency-owned state-transition events are deliberately excluded). Delinquency→Collections messages keep Delinquency's own `DelinquencyEvent` contract unchanged.

## Processes

| Command | Role |
| --- | --- |
| `uvicorn app.main:factory --factory --port 8007` | monitor API (`/health`, `/ready`, `/api/v1/integration/{status,flow,flow/{id},flow/{id}/retry,delinquency-events,accounts/{id}/delinquency}`) |
| `python -m app.worker` | all pipeline roles (threads); `INTEGRATION_ROLES=relay,delinquency-bridge,collections-bridge` to split them |

## Configuration

`INTEGRATION_DATABASE_URL` (own `integration` schema), `INTEGRATION_BANKING_DATABASE_URL` (read-only), `BANKING_RUN_ID`, `JWT_SECRET_KEY`, `IAM_BASE_URL`, `KAFKA_BOOTSTRAP_SERVERS`,
`DELINQUENCY_BASE_URL`, `COLLECTIONS_BASE_URL`, optional `TOPIC_*`, `GROUP_*`, `MAX_ATTEMPTS`, `POLL_INTERVAL_SECONDS`. Database roles and grants: `scripts/grants.sql`
(migration and runtime roles are separate). See the root `.env.example` and `docs/banking-simulator-demo.md`.

Services must additionally allow this identity: Delinquency `INTERNAL_IDENTITIES` gets `"svc-integration-service":["reconcile","replay","consume"]`; Collections gets
`INTEGRATION_SERVICE_SUBJECTS=svc-integration-service` and `DELINQUENCY_SERVICE_BASE_URL` (so `SIM-` accounts take their delinquency state from the Delinquency Service).

## Tests

```
export TEST_DATABASE_URL=postgresql+psycopg://<role that can CREATE DATABASE>@127.0.0.1:5432/postgres
export KAFKA_TEST_BOOTSTRAP=127.0.0.1:19092        # any Kafka-compatible broker, e.g. `docker compose --profile demo up -d redpanda`
pytest tests/test_pipeline.py     # relay, ordering, idempotency, DLQ, retries, broker outage, consumer-restart redelivery (real Kafka, real PostgreSQL)
pytest tests/e2e                  # the five business scenarios + worker restart, real IAM/Delinquency/Collections/Simulator/Integration processes
```

## Known limitations

* Single-node broker, replication factor 1 (development). Consumers are single-threaded per topic; scale-out would need partition-aware concurrency.
* `DateTick` reconciles every simulator account on each date move (fine for demo volumes, not for a bank-sized portfolio).
* Credit-card statements are not simulated; only the loan products in `data_seed` (personal loan, asset financing). There is no "home finance" product category in the shared banking schema.
