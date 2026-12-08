# Implementation Roadmap

Status: proposed, not authorised implementation. OS source inspection is complete; live contract, identity, security and retention decisions still require joint review. Each phase preserves current activity analysis and existing tests unless a separately approved compatibility migration is required.

## Phase 1: Architecture and Integration Foundation

- Deliverables: inspect both repositories, agree data/permission boundaries, service identity, delegation and source-access contracts; design agent persistence, migrations, retention and threat model.
- Dependencies: OS repository and owners, synthetic fixtures, security and provider data policies.
- Components: OS auth/API, agent API, storage and deployment designs.
- Risks: unsupported delegation, data leakage, false assumption of shared roles, incompatible schemas.
- Tests: contract examples, security threat review, permission matrix and migration/backup plans.
- Done: reviewed and approved contracts and acceptance tests; unverified OS assumptions resolved. No production integration implied.

## Phase 2: Read-Only OS Data

- Deliverables: narrowly scoped read connector for one project and source lineage; event ingestion design and, only if justified and supported, durable inbox.
- Dependencies: Phase 1 signed delegation and OS-authorised read mechanism.
- Components: OS API/gateway, agent connector and evidence schemas.
- Risks: over-broad service access, stale/revoked access, partial or deleted records, injection in source text.
- Tests: synthetic contract fixtures, allowed/denied users, field filtering, revocation, timeouts, retries and provenance.
- Done: one authorised project record set retrieved read-only with reproducible citations; denied users and service-only credentials cannot access it. Events may remain deferred until a verified OS mechanism exists.

## Phase 3: Conversational Intelligence

- Deliverables: OS entry point, scoped conversation history and on-demand investigation, durable execution and status; safe streaming where needed.
- Dependencies: Phase 2 scope checks, shared durable persistence, non-secret delegated reauthorisation, execution and migration design.
- Components: OS frontend/backend, agent API, worker, LangGraph checkpointing and storage.
- Risks: identity leakage between conversations, crashes/retries duplicating jobs, leaking reasoning, long-lived credentials.
- Tests: two users/two scopes, follow-up, cross-user access denial, revocation mid-job, crash/retry, cancellation, SSE reconnect and input validation.
- Done: a user asks a project question in OS and receives an evidence-cited answer; another user without access cannot view it. An in-progress job recovers safely without logging secrets.

## Phase 4: Intelligence and Investigations

- Deliverables: scoped evidence validation, project progress and risk taxonomy; limited specialists only when measured benefit warrants them.
- Dependencies: Phase 3 provenance and authorised retrieval; reviewed evaluation fixtures.
- Components: existing supervisor, skills, evidence validators, optional specialist.
- Risks: invented evidence, false causality, interpreting research or learning as waste, output quality/cost.
- Tests: cited-source validity, missing/stale/contradictory inputs, prompt injection, calibration and reviewed quality/cost baseline.
- Done: measurable improvement against reviewed data; unsupported findings are flagged or withheld and existing activity behavior remains intact.

## Phase 5: Reporting

- Deliverables: one on-demand project report with audience-scoped persistence, library/detail and comparison design; later add daily, weekly, risk and management types. PDF optional.
- Dependencies: Phase 4 validated evidence; storage, access and retention design.
- Components: agent report schema/storage/API and OS report interface.
- Risks: historical permission changes, exported copies, incompatible comparison periods, confidential fields.
- Tests: report schema, source/audience reauthorisation, history/search/export, revocation/deletion, compatibility of periods.
- Done: authorised users retrieve a versioned report with period, provenance, coverage and uncertainty; revoked users cannot read or export it.

## Phase 6: Continuous Observability

- Deliverables: independent scheduler, durable unique occurrences/history, event processing if OS-supported, bounded notifications and reconciliation.
- Dependencies: explicit approved scheduled principal/audience, Phase 5, agreed event contracts and deployment.
- Components: OS event/notification mechanisms, agent ingestion, scheduler, job store and worker.
- Risks: duplicate/missed/out-of-order events, alert fatigue, scope escalation, multi-instance scheduling races.
- Tests: duplicate/reordered events, signed webhook replay, crash recovery, concurrency, retries, missed occurrence reconciliation and audience filtering.
- Done: a scheduled, authorised observation survives restart without duplicate effects and delivers a traceable, scoped notification; failures are visible and recoverable.

## Phase 7: Advanced Capabilities

- Deliverables: reviewed feedback, scoped organisational memory, and separately approved action proposals or additional connectors.
- Dependencies: preceding security/retention guarantees, policy and explicit product approval for each action.
- Components: memory/HITL, evaluation, connector contracts, OS authorisation.
- Risks: memory contamination, privilege escalation, unintended changes, unbounded new infrastructure.
- Tests: poisoning, cross-scope access, approval/edit/reject/replay, idempotency, external permission changes and audit review.
- Done: each enabled feature has reviewed scope, evidence, approval, rollback and audit; no autonomous production changes.

## Smallest Useful Slice

After Phase 1 review, implement one read-only OS project question with actual authorised project records, evidence citations, and a cross-user denial test. Use minimal OS UI and a bounded execution path; do not start with general-purpose agents, company-wide reports, event ingestion, PDF or a large new platform. Make background durability a prerequisite before exposing long-running workloads, not a claim about the existing synchronous endpoint.