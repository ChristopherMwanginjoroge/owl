# Current Architecture Audit

Status: agent repository inspected; Nairobytes OS repository is now available and source-reviewed separately. This is a description of current code, not certification for production.

## Inventory and Milestones

| Area | Verified implementation | Limits |
| --- | --- | --- |
| M1 | FastAPI activity analysis, validated input/report, deterministic metrics and NVIDIA model factory | Personal daily activities, not company investigations; no provider evaluation here. |
| M2 | Native todo planning and virtual StateBackend files for complex analyses | Four or more activities trigger planning; artifacts are graph state, not a document library. |
| M3 | Supervisor delegates to `activity_reviewer` and `pattern_analyst`; typed result checks | Synchronous specialists are specific to activities, not company roles. |
| M4 | Version-controlled skills, per-role virtual copies and progressive disclosure | Guidance, not evidence that model always follows the procedure. |
| M5 | SQLite LangGraph Store, approved-memory candidates and management APIs | Configured single identity, not user authentication; process-local locks are not a multi-process coordination mechanism. |
| M6 | Middleware policies, execution bounds, audit records, per-call memory HITL and SQLite checkpoints | Approval resolution runs in the API; cancellation is for pending approval, not general running jobs. |
| M7 | No code-defined M7 milestone found | Worker, scheduler, PostgreSQL and OS integration are not implemented. |

Sources: [observer](../owl/backend/app/agents/observer.py), [metrics](../owl/backend/app/tools/activity_tools.py), [skills](../owl/backend/app/core/skills.py), [memory service](../owl/backend/app/core/memory_service.py), [middleware](../owl/backend/app/core/agent_middleware.py), and [approval service](../owl/backend/app/core/approval_service.py).

## API and Execution

`POST /api/v1/activities/analyze` accepts activities and optional goals, calls `start_analysis_execution` in the HTTP request, and returns a report (200) or pending approval (202). It enforces a 120-second execution timeout. Approval inspection, resolution and cancellation live under `/api/v1/approvals`; memory management lives under `/api/v1/memory`. There is no conversation API, SSE, background job queue, scheduler, or OS connector. A generated execution ID is used as the LangGraph thread ID; execution lifecycle and report data are stored in the user's SQLite Store namespace.

The [report schema](../owl/backend/app/schemas/intelligence.py) has summary, per-activity assessments, string patterns, recommendations and uncertainties. It is not a versioned company report with source IDs, time ranges, coverage or resource ACLs. API errors are sanitised in relevant routes, but provider/exception logging and all tracing paths require a sensitive-data review before production.

## Runtime and Storage

Deep Agents constructs a LangGraph agent with `StateBackend` and a `StoreBackend` memory route; no agent shell or host filesystem backend is enabled. Filesystem policy restricts writes and role-specific skill reads. The dedicated memory tool can only run after HITL approval. Memory, audit and execution records are stored in a custom SQLite `BaseStore`; the official `AsyncSqliteSaver` uses a separate SQLite database for graph checkpoints. Checkpoints may contain messages, virtual files, and input data: they are sensitive, durable copies subject to retention and deletion policy. SQLite is local single-user infrastructure, not a shared production deployment design.

[Requirements](../owl/backend/requirements.txt) pin Deep Agents `0.7.41`, NVIDIA integration `1.0.4` and SQLite checkpoint `3.1.3`; LangGraph is constrained to `>=1.2.24,<2`, not pinned to one version. A model catalog lookup happens when the cached model factory is first called, not during FastAPI startup. LangSmith dependency and environment settings exist; no company-specific evaluation pipeline was verified.

## Deployment and Security

The currently uncommitted [Dockerfile](../Dockerfile) and [Compose configuration](../compose.yaml) define one API container with non-root user, read-only root, dropped capabilities, writable named volumes, localhost port binding, and limits. A previous local smoke test built and ran it, but the settings are not per-investigation isolation, egress filtering, authentication, or an OS-level sandbox for untrusted code. `/health` is liveness; `/ready` checks state attributes, not real connectivity. The configured user ID is not a verified principal. No authorisation, rate limiting, worker, scheduler, Redis, PostgreSQL, event ingestion, TLS proxy or multi-user production boundary is implemented.

## Evidence and Risks

Tests cover activity API, specialist and skill behavior, memory, middleware, and real SQLite HITL restart/resume using scripted models. See [integration tests](../owl/backend/tests/integration/) and [unit tests](../owl/backend/tests/unit/). Historical run in this conversation: 66 tests passed; not a live NVIDIA or OS integration test. Evidence of one analysis does not prove quality, permission enforcement, cross-process safety, or production readiness.

Existing personal memory, execution ledger, checkpoint data, and validated report contracts must be preserved or explicitly migrated; a production design needs transaction-safe concurrency across processes, migration and restore tests, and permission-scoped retrieval. Preserve existing behavior during any rollout.