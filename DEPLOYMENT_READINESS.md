# Deployment Readiness

## Audit Scope

This repository contains a Personal Signal Intelligence Deep Agents application. It has not yet been converted into a company observation engine.

## Actual Milestone Status

- M1 implemented: FastAPI, Pydantic schemas, NVIDIA model, activity metrics, structured reports.
- M2 implemented: planning, StateBackend virtual workspace, and controlled artifacts.
- M3 implemented: supervisor and two synchronous specialist subagents.
- M4 implemented: role-scoped native skills with progressive disclosure.
- M5 implemented: SQLite-approved memory and memory management APIs.
- M6 implemented: tool policy, execution limits, audit records, HITL approvals, and SQLite checkpoints.
- M7 not implemented: production background workers, schedulers, PostgreSQL, Redis, and company integrations.

## Current Runtime

- FastAPI and Uvicorn serve the API.
- Deep Agents 0.7.41 constructs LangGraph executions.
- LangGraph 1.2.24 runs the agent graph.
- NVIDIA ChatNVIDIA performs model inference.
- Agent investigations execute inside ordinary API request handlers today.
- StateBackend holds temporary virtual workspace files.
- SQLiteStore persists memory, approval execution records, and audit events.
- AsyncSqliteSaver persists LangGraph checkpoints.

## Container Isolation Added

The initial Docker foundation provides:

- A non-root application user.
- A read-only container root filesystem.
- Dropped Linux capabilities.
- `no-new-privileges`.
- A PID limit and CPU/memory limits.
- A dedicated `/app/data` volume.
- A dedicated `/app/artifacts` volume.
- A temporary `/tmp` tmpfs.
- No Docker socket mount.
- No host filesystem mount.
- A Docker health check.
- Localhost-only published API port by default.
- Environment-derived CORS and logging configuration.
- Separate liveness and readiness endpoints.

This is process/container isolation. It is not a sandbox for arbitrary code execution because this runtime exposes no shell or code-execution tool.

## Container Limits

Docker containers do not provide a strong untrusted-code sandbox alone. If shell, Python, browser, plugin, or generated-code execution is added later, it must run in ephemeral per-execution isolation stronger than the API container, such as a hardened VM/container sandbox with no host mounts and restricted egress.

## Production Persistence Status

PostgreSQL is not yet implemented. The Compose foundation retains SQLite for local development and testing.

Before PostgreSQL production deployment:

- Add `DATABASE_URL` support.
- Add SQLAlchemy or async PostgreSQL drivers only after choosing the implementation.
- Add Alembic migrations.
- Replace or add a LangGraph PostgreSQL Store and checkpoint saver.
- Keep Redis as a broker/coordination service only.
- Store Redis-queue jobs and worker claims durably in PostgreSQL or the chosen execution store.

## Worker Status

No background worker exists. Agent investigations still execute in API handlers. This is an isolation/deployment foundation only, not a claim that background execution is complete.

## Scheduler Status

No scheduler exists. No recurring observations or scheduled reporting are implemented.

## Event Integration Status

No Nairobytes OS integration exists. The future integration should use authenticated read-only APIs or emitted events and must not access Nairobytes OS storage directly.

## Local Docker Startup

1. Copy `.env.production.example` to `.env`.
2. Replace placeholders and set the exact allowed OS origin.
3. Run `docker compose config`.
4. Run `docker compose up --build -d`.
5. Check `http://127.0.0.1:8000/health` and `/ready`.

## VM Deployment

Run the API behind Nginx or another TLS reverse proxy. Do not publish PostgreSQL or Redis ports. Keep the container root read-only and use named volumes for required state. Back up named volumes and document restoration before production use.

## Security Boundary

The current agent is restricted by application middleware and tool allowlists. It has no authentication, shell execution, direct OS integration, or production worker isolation. Container isolation should be combined with service authentication and authorization before user-facing deployment.

## Database and Backup

SQLite is local-development infrastructure only. The container volumes preserve local state across restarts. Production must use PostgreSQL for shared, replicated execution state and a documented backup/restore procedure.

## Outstanding Work

- Authentication and authorization.
- PostgreSQL Store, checkpoints, execution models, and migrations.
- Redis queue and worker process.
- Independent scheduler process and duplicate-job protection.
- Artifact lifecycle and isolation policy.
- Nairobytes OS read-only integration.
- LangSmith trace/evaluation configuration.
- Nginx or TLS proxy configuration.
- Container and VM deployment smoke tests.
