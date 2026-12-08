# Architectural Decisions

Status: proposed decisions; OS source is reviewed, while live deployment, service delegation and several operational mechanisms require joint review. No code change is approved by this document.

## ADR 1: Separate Services, One User Experience

Keep separate repositories, deployments and databases. Nairobytes OS owns the UI, sessions and operational data; the agent owns intelligence and execution data. Compared with embedding the agent in OS, this permits independent deployment and workload isolation at the cost of network, contract and operational complexity. Same workspace is for development convenience only, not a deployment dependency.

## ADR 2: Read-Only, Permission-Aware Data Access

Use authenticated OS APIs or authorised snapshots, never a direct OS database connection. Prefer delegated user-scoped access validated by OS; determine mechanism after inspection. Broad service-token-only access is rejected because it can bypass individual permissions. Source access and derived report access must be rechecked, including after revocation. A dedicated scheduled principal requires explicitly approved scope and audience.

## ADR 3: Reuse Deep Agents and Add Specialists Only with Evidence

Retain Deep Agents, LangGraph, typed outputs, skills, tool policy and HITL where suitable. Deterministic code owns permissions, calculations and validation. LLMs synthesise bounded evidence. Do not replace the harness with a custom loop or add a swarm of specialists without measured need. Existing activity specialists cannot be assumed suitable for company data.

## ADR 4: Durable Agent-Owned State

Prefer PostgreSQL for production records and compatible LangGraph persistence after checking library compatibility, atomicity and migrations. Retain SQLite for development and tests. Evaluate database-backed queue versus Redis broker; Redis cannot be the durable source of truth. No queue library has been selected. Defer object storage until actual report/artifact needs warrant it. Recovery, backups, retention, sensitive checkpoint contents and deletion semantics are part of the design, not follow-up decoration.

## ADR 5: Bounded Events and Background Work

Start with read-only requests; add event-driven observation only after verifying OS mechanisms and operational needs. A transactional outbox and durable inbox are preferred where feasible; signed webhooks or polling/reconciliation are alternatives. Assume at-least-once delivery and design idempotent handlers, leases and recovery. No exactly-once execution guarantee. Schedule occurrences with durable uniqueness, approved scope and history.

## ADR 6: Isolation and Observability

Run API, worker and scheduler independently when implemented. Non-root containers, reduced privileges, limited volumes, resource bounds and controlled network access are the baseline; containers alone are not a hardened untrusted-code sandbox. Add stronger ephemeral isolation before exposing shell, browser or generated-code execution. Logs and optional LangSmith tracing require explicit data classification, redaction, retention and provider approval; never expose chain-of-thought or credentials.

## ADR 7: Versioned, Evidence-First Reports

Store minimal findings and source lineage, not a full OS replica. Show period, coverage, uncertainty and evidence; reauthorise reports and citations on access. Historical comparisons require compatible access and data windows. PDF and broad search are deferred until permission and deletion behavior are defined.

## Open Decisions

OS auth/delegation mechanism, user/tenant identifiers, permission revalidation API, source snapshots, event reliability, scheduled principal, retention and deletion across backups/traces, model-provider approval, database migration strategy, queue choice, SSE versus polling, report export, and notification ownership require OS inspection and stakeholder agreement.