# Integration Contract

Status: illustrative proposal, not an implemented API or verified Nairobytes OS contract. Agree and version actual schemas jointly after OS review. No direct OS database access.

## Trust and Identity

OS authenticates the user and the calling agent service. Agent validates service identity and a short-lived, signed, audience-restricted user delegation (issuer, subject, organisation, expiry, scope and token identity); the exact OAuth/token-exchange or equivalent mechanism depends on OS. TLS is required; consider mTLS where supported. Never trust a user ID supplied as an unsigned request header. Service permissions are the intersection of service grants and the user's current resource/field permissions, not their union.

Agent checks conversation/investigation/report ownership and audience for every API request. It reauthorises source evidence when generating, resuming, exporting, and reading reports, and on every citation access. If authorised coverage changes, redact or withhold the derived result; do not rely solely on stale role claims. Scheduled observations require a separately approved service principal and explicit scope and audience. Revocation and expiry fail closed. No long-lived user credentials in messages, jobs, logs, checkpoints or traces. Credential rotation and audit identity are mandatory.

## Proposed API Shape

These are example agent endpoints, not current routes:

| Method and example path | Purpose | Security and result |
| --- | --- | --- |
| `POST /v1/conversations` | Create conversation | Authenticate user, bind owner/organisation/scope; return opaque ID. |
| `POST /v1/conversations/{id}/messages` | Ask or follow up | Require `Idempotency-Key`; atomically create a durable investigation and return `202` and status URL. |
| `GET /v1/investigations/{id}` | Get authorised status and result | Recheck conversation, report and source permissions; 200 or non-disclosing 404. |
| `GET /v1/investigations/{id}/events` | Optional SSE safe progress | Authenticate before stream and on reconnect; bounded safe events, no raw state or reasoning. |
| `GET /v1/reports` and `GET /v1/reports/{id}` | List and access reports | Filter and reauthorise audience and source scope; allow pagination. |
| `POST /v1/investigations/{id}/cancel` | Request cancellation | Authorise owner or designated operator; cooperative worker cancellation. |

The OS backend acts as a gateway for the UI, including SSE proxy where available. API routes, payload formats, auth and streaming mechanisms are subject to review. Preserve existing activity and approval APIs during migration.

Example request body with synthetic identifiers:

```json
{"question":"What changed in project Atlas this week?","project_id":"proj-example","period":{"from":"2026-01-05T00:00:00Z","to":"2026-01-12T00:00:00Z"}}
```

The principal and scope are verified from delegation, not accepted from this body. A typical `202` returns an opaque `investigation_id`, `status: queued` and status URL. Status may be `queued`, `running`, `waiting_for_approval`, `completed`, `failed`, or `cancelled`; only permitted user-visible outputs are returned. Define bounded inputs, structured errors, request/correlation IDs and retention in the eventual OpenAPI contract.

## Read-Only OS Data

Use the OS's actual authorised endpoints or a narrowly scoped snapshot API only after review. Contract fields should include stable resource ID, source type, version/updated timestamp, canonical accessible reference, reporting time, and explicit pagination/coverage. Do not fetch a whole organisation when a project subset suffices. Source content is untrusted data, not instructions. Define conflict and deleted-source behavior, access checks and field filtering with OS owners.

## Events

Optional event envelope, subject to OS capability:

```json
{"event_id":"evt-example","type":"project.updated","schema_version":"1","occurred_at":"2026-01-05T10:00:00Z","organisation_id":"org-example","resource":{"type":"project","id":"proj-example","version":"42"}}
```

Send minimal metadata, not sensitive record payloads or credentials. Verify sender and transport; for webhooks sign the raw body with timestamp and key ID, verify against rotated secrets, restrict replay, and enforce body limits. Persist an inbox record with uniqueness on `(source, event_id)` before acknowledging; process idempotently and return retryable failures. A transactional OS outbox is desirable only if the OS supports it; otherwise use an agreed retry/reconciliation strategy. Account for duplicates, delayed and out-of-order delivery using source versions; poison events require bounded retries, recorded failure and operator recovery. No exactly-once delivery claim.

## Compatibility, Errors and Retries

Version endpoint and event schemas independently; use additive changes where compatible and documented deprecation windows for breaking changes. `400/422` indicates invalid input, `401` invalid authentication, `403` forbidden operation, non-disclosing `404` unavailable resource, `409` idempotency conflict, `429` rate limit, and `503` temporary dependency failure. Error bodies must not reveal secrets, inaccessible records or model internals.

Reuse an idempotency key with the same principal, operation and canonical request hash; reject a reused key with different content. Persist request and enqueue intent atomically or use a transactional outbox; reconcile missed dispatch. Retries use exponential backoff and jitter, bounded attempts and leases with fencing, and must handle crash after external model calls without claiming exactly-once execution. Persist no credentials in queue payloads. Validate all event, job and report access against current scope.