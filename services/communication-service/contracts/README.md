# Communications contracts v1

## Collections → Communications

New read-only endpoint: `GET /api/v1/internal/communication-context/{case_uuid}`. Authenticate using an IAM-contract JWT whose subject appears in Collections' `COMMUNICATION_SERVICE_SUBJECTS`. Default is no trusted subject. HTTP 401 invalid/missing token; 403 subject not allowed; 404 absent case; 503 unavailable banking context.

Response fields: `schema_version:1`, `case_id`, `status`, `account.{account_id,account_number,product_category,...}`, `customer.{customer_id,customer_ref,...}`, `ownership.{assigned_user_id,assigned_team_id,branch_id,region_id,portfolio_id}`, `financial.{dpd,bucket,overdue_amount,financial_as_of,...}`, `business_date`, `payment_due_date`, `ptps[]`, and `call_interactions[{interaction_id,channel}]`. The current financial view uses Collections' read-only authoritative banking adapter at its explicit business date. It is not a Communications DPD calculation. Case assignment and status remain Collections-owned.

PTP UUIDs resolve against that case's PTP records; no browser-provided promised amount/date is trusted. Call references must point to existing Collections CALL_INBOUND/CALL_OUTBOUND interactions. No call is initiated and no interaction is created by this contract.

The endpoint is enabled only on an explicit trusted-service allowlist. Communications then performs its own IAM decision with these trusted resource attributes. There is no circular synchronous call from Collections to Communications.

## Governed trigger ingestion

`POST /api/v1/internal/events/ingest`, allowlisted service bearer token:

```json
{
  "schema_version": 1,
  "event_id": "stable-source-event-id",
  "event_type": "PTP_DUE_SOON",
  "occurred_at": "2026-11-09T10:00:00+05:00",
  "approved_by_user_id": "<current-authorized-user-uuid>",
  "request": {
    "case_id": "<case-uuid>", "template_id": "<active-template-uuid>",
    "template_version": 1, "channel": "SMS", "idempotency_key": "source-event-stable-key",
    "notification_ref": "customer-ptp-unique-reference", "ptp_id": "<actual-ptp-uuid>",
    "scheduled_at": "2026-11-10T09:00:00+05:00"
  }
}
```

Source is the authenticated subject, never a caller-controlled field. `(source,event_id)` is unique. Successful replay returns the original communication; rejected business processing is persisted as FAILED and can be revalidated by an authenticated source replay. Ingest rejects events more than one day old or more than five minutes in the future; governed replay does not create an alternate notification key. The approving user's current business permission and scope are checked both at creation and dispatch; a service identity cannot independently manufacture a user grant.

Development mapping:

| Trigger | Required template purpose |
|---|---|
| CASE_OPENED / ACCOUNT_DELINQUENT | OVERDUE_REMINDER |
| FOLLOWUP_DUE | PAYMENT_DUE_FOLLOWUP |
| PTP_CREATED | PTP_CONFIRMATION |
| PTP_DUE_SOON | PTP_REMINDER |
| PTP_BROKEN | PTP_BROKEN |
| CASE_ESCALATED | CASE_ESCALATION |
| CASE_CLOSED / DELINQUENCY_CURED | CASE_RESOLUTION |
| DELINQUENCY_BUCKET_CHANGED | DELINQUENCY_STATUS_UPDATE |

These are governed adapters, not assertions that Collections publishes these events. Template approval is still required. Event-driven payment acknowledgements need an approved producer contract; manually approved notices are supported.

## Delinquency adapter boundary

The existing Delinquency service exposes `GET /api/v1/internal/delinquency/outbox` and `POST .../outbox/{event_id}/ack` under its own configured internal identity action permissions. Its data has a context, business date, source version and event identity; it is not the above envelope. An approved producer must correlate account/customer to a Collections case, map the event type to an approved purpose, carry stable intended-notification identity, and submit the envelope. Acknowledge the source only after Communications persists the result. No automatic feed consumer is implemented or enabled in this MVP.

Dispatch always reloads authoritative state. Overdue notices are suppressed for closed/cured/non-overdue cases; PTP reminders require a current active promise. Historical synthetic business dates are never relabelled as wall-clock financial dates. Intraday authoritative-feed revisions and production freshness SLAs require a real upstream contract and review.

## Communications → consumers

`GET /api/v1/internal/outbox?limit=100`: durable rows `{id,message_id,payload,occurred_at}`. Payload:

```json
{"schema_version":1,"event_type":"COMMUNICATION_STATUS_CHANGED","communication_id":"<uuid>","case_id":"<uuid>","status":"ACCEPTED","simulated":true,"correlation_id":"<request-id>","reason_code":null}
```

Consumer calls `POST /api/v1/internal/outbox/{id}/ack` after idempotent processing. Per-consumer acknowledgements avoid lost events when transactions commit out of order; reads are at least once. No addresses/message bodies/tokens are included. Consumers must deduplicate event UUIDs. Collections does not yet consume this feed automatically; no interaction creation is assumed. Delivery is not a successful customer contact outcome.

## Provider interface

`Provider.send(idempotency_key, address, content) -> ProviderResult(status, provider_id, reason, retryable, uncertain)`. SMS/email sandbox adapters never open sockets; deterministic IDs are based on communication ID. They return ACCEPTED, not DELIVERED. Faults are configured as none/transient/permanent/uncertain. Unknown provider configurations fail safely.

Real adapters require a documented verified protocol, configured trusted destinations, TLS, secret management, timeouts, external recipient verification, synthetic-address rejection, provider-specific authentication/replay rules and idempotency/reconciliation semantics. No SMTP or live gateway is claimed. Synthetic validation explicitly rejects seeded `+92000...`, reserved domains and example domains for any external delivery path. Production configuration currently rejects all live dispatch.
