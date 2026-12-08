# Target Architecture

Status: proposed, conditional on OS inspection and access-policy agreement. No implementation is implied.

```mermaid
flowchart LR
  User[Employee] --> UI[OS frontend]
  UI --> OS[OS backend: session and authorisation]
  OS -->|service auth and scoped principal| API[Agent API]
  API --> DB[(Agent PostgreSQL)]
  API --> Q[Durable job dispatch]
  Q --> Worker[Agent worker: Deep Agents / LangGraph]
  Worker -->|authorised scoped reads| OS
  Worker --> DB
  OS -. versioned events .-> Ingest[Agent event ingestion]
  Ingest --> DB
  Scheduler[Independent scheduler] --> DB
  Scheduler --> Q
  Worker --> Model[Approved model provider]
```

## Ownership

OS owns operational records, employee identity, source permission decisions, the UI and existing notifications. The agent owns conversations, investigations, jobs, derived observations/signals, reports, checkpoints, approved organisational memory, feedback, event-processing state and its audit records. It stores source references and minimal authorised evidence, not an OS database replica. Source records can be changed or revoked; derived data must retain lineage and be reauthorised on access.

## Request and Execution Flow

1. OS authenticates the employee and enforces the requested UI operation.
2. OS calls the private agent API using authenticated service credentials plus a short-lived, signed audience-bound delegated principal, subject, organisation and authorised scope. Exact mechanism is undecided pending OS review. Agent verifies issuer, audience, expiry and scope; a plain identity header or shared service token is insufficient.
3. Agent persists an idempotent investigation request and queues it only after its transaction commits. The worker claims it with a lease and fencing; durable state, retry count, and outcomes live in the agent database, never solely in Redis.
4. Data retrieval uses an OS-authorised on-behalf-of request or OS-produced, authorisation-filtered snapshot. A broad service account must not bypass employee access. Revalidate permission before retrieval and before returning an answer, report or citation; deny or redact on revocation, expired scope or uncertain policy.
5. The existing Deep Agents runtime evolves around bounded read tools, evidence validation and explicit uncertainty. Send only approved, minimised data to an approved model provider. Report status and safe progress, not chain-of-thought or raw tool calls.

For long jobs do not store end-user bearer tokens in a queue. Define a delegated reauthorisation mechanism before implementation; if reauthorisation fails, pause or fail closed. Scheduled jobs use an explicitly approved non-human principal, bounded scope and audience, not impersonation or unrestricted management access.

## Observations and Reports

Start with authorised REST reads. Evaluate signed webhooks with durable inbox, transactional outbox on the OS side when supported, and reconciliation for missed events. Events signal what to re-read; they do not automatically grant data access. Schedulers must claim uniquely keyed scheduled occurrences in durable storage and record failure and retry history. Report consumers retrieve history through OS, with fresh source and report authorisation, period, citations, confidence and data coverage. Historical comparisons require compatible scope and reporting periods.

## Persistence and Deployment Choices

PostgreSQL is the proposed durable shared store for execution, report, inbox and memory state, plus a supported LangGraph PostgreSQL checkpointer/Store after compatibility and transaction testing. Versioned migrations and tested backups are required; preserve SQLite local workflows. Redis is optional for delivery and coordination only, never the source of truth; decide after worker requirements are measured. A DB-backed queue may be sufficient initially. Object storage is deferred until artifact size or retention warrants it; start with constrained database metadata and dedicated access-controlled volumes if needed. Secure state, checkpoint and trace retention independently.

API, worker and scheduler are independently deployable processes; they are not currently present as separate processes. Container hardening is a baseline, not a per-run sandbox. Restrict service egress, storage, credentials and logs; add stronger ephemeral isolation before any untrusted code execution. The architecture requires no Kubernetes and must not depend on the OS sharing a host or database.