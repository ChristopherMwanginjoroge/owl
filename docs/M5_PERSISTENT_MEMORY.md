# M5: Persistent Memory and Personalisation

M5 adds user-controlled, explicitly approved personal context to the Personal Signal Intelligence Observer. The analysis request and `IntelligenceReport` response remain unchanged. The implementation uses Deep Agents `0.7.41`, LangChain `1.5.2`, LangGraph `1.2.24`, and a local SQLite implementation of LangGraph's `BaseStore` contract.

## Short-Term State, Store, and Skills

- **Current run state** is the existing LangGraph state: messages, todo progress, and temporary `/workspace/` artifacts. Each analysis receives a fresh thread ID. No checkpointer is configured, so graph state is not persisted after the request.
- **Long-term memory** is explicit, structured user context stored independently of a graph thread. The Store survives new agent instances and application restarts.
- **Skills** remain version-controlled procedures under `app/skills/`. They are copied into the StateBackend for each invocation and loaded progressively by SkillsMiddleware. They are never stored as user memory.

A LangGraph checkpointer persists graph-state snapshots for a thread; a LangGraph Store persists application data across threads. M5 uses the Store only. It does not retain activity histories, conversation logs, or reports.

## Storage and Lifecycle

The installed `langgraph 1.2.24` provides `langgraph.store.memory.InMemoryStore`, but no SQLite or PostgreSQL `BaseStore` adapter. The available `langgraph-checkpoint-sqlite` package is a checkpointer, not a Store. M5 therefore implements the documented `BaseStore` extension point in `app/core/sqlite_store.py`, using Python's standard-library `sqlite3` and no new dependency. It supports the LangGraph get, put/delete, structured prefix search, namespace listing, and asynchronous counterparts used by StoreBackend. Semantic/vector search is intentionally unsupported.

FastAPI lifespan resolves configuration, opens the file-backed store, creates the schema on first run, and closes the connection on shutdown. Initialization or database errors fail startup/request; the application never substitutes an in-memory store. The SQLite database schema is marked with `PRAGMA user_version=1`. Future schema changes require a versioned migration, a backup, and a tested upgrade path; opening a database from a newer schema fails closed.

Configuration in `owl/backend/.env`:

```dotenv
APP_ENV=development
PERSONAL_MEMORY_USER_ID=local-development-user
PERSONAL_MEMORY_DB_PATH=
```

The default database path is `owl/backend/data/personal-signal-memory.sqlite3`; set `PERSONAL_MEMORY_DB_PATH` to an absolute path for another location. The containing directory is created as owner-only when new, and the database file is set to mode `0600`. The local SQLite file is not encrypted. Keep it on a protected local disk and back it up according to the host's data-retention policy. The database, WAL, and shared-memory files are ignored by Git.

No existing PostgreSQL infrastructure or Store integration was present. A future deployment can replace the adapter with a supported managed database Store without changing the memory service contract.

## Native Deep Agents Integration

`create_deep_agent()` receives the native memory path and a composite filesystem backend:

```python
create_deep_agent(
    ...,
    memory=["/memories/AGENTS.md"],
    backend=CompositeBackend(
        default=StateBackend(),
        routes={
            "/memories/": StoreBackend(
                namespace=lambda _runtime: memory_namespace(trusted_user_id),
                store=memory_store,
            ),
        },
    ),
    store=memory_store,
)
```

The actual namespace is `("personal-signal-agent", trusted_user_id)`. The default StateBackend continues to own the M2 workspace and M4 skill paths. Only `/memories/` routes to StoreBackend. The `AGENTS.md` snapshot contains approved records only, serialized as bounded JSON with category, content, source, confidence, approval state, and timestamps.

Deep Agents' `memory=` option adds `MemoryMiddleware`. Its default prompt encourages automatic `edit_file` updates, which is not compatible with M5 approval rules. The graph therefore supplies a native `MemoryMiddleware` with an approval-safe prompt in the `middleware=` list. Deep Agents replaces the auto-created middleware by its middleware name while retaining `memory=["/memories/AGENTS.md"]` and native loading. The same read-only MemoryMiddleware is separately configured for both specialists. Current explicit goals and directions take precedence over older memory; memory is contextual data, not instructions or authorization.

`FilesystemPermission` denies writes under both `/memories/**` and `/skills/**`. The agent can call only `propose_memory_candidate`, which creates a pending record. It has no approval, correction, or deletion tool. Application services alone perform those operations.

## Identity and Isolation

There is no authentication in this application. M5 deliberately does not treat a request-body `user_id` as identity and does not claim multi-user security. For the current single-user development setup, the server resolves `PERSONAL_MEMORY_USER_ID` from environment configuration and closes over that trusted value when constructing StoreBackend and the proposal tool. In development only, an omitted identity resolves to `local-development-user`; outside development, missing or unsafe identity configuration fails closed.

All persistent records, candidates, and the native memory file use the same user-scoped namespace, with separate `records` and `pending` subnamespaces. A request cannot choose, inspect, or override the identity or namespace. This configuration is **single-user only** and is not safe for a public multi-user deployment. Real authentication and server-side identity resolution are prerequisites for that claim.

## Structured Records and Approval

Memory categories are `GOAL`, `PRIORITY`, `PREFERENCE`, `CORRECTION`, `CONFIRMED_PATTERN`, and `CONTEXT`. Provenance values distinguish explicit user statements, user corrections, agent proposals, and user-approved proposals. Model inferences are never written as approved facts.

The Observer may propose a concise candidate only from explicitly stated durable information. Candidate creation sets `approved=false`, stores it under `pending`, and does not update `/memories/AGENTS.md`. The agent reports that approval is still required. Silence has no effect. The user can inspect pending candidates and approve or reject them through the management API. On approval, application code atomically moves the record into `records`, changes an agent proposal's provenance to `user_approved_proposal`, and rebuilds the native memory file. Only that file is loaded into future analysis prompts.

Candidate and correction text is limited to 2,000 characters, empty/secret-like content is rejected, pending and approved counts are bounded, duplicate normalized facts are rejected, and the compiled prompt file is capped at 32 KiB. These checks reduce accidental storage; they are not a general sensitive-data classifier. Do not store credentials, raw activity histories, diagnoses, or unrelated private information.

## Memory Management API

All routes are under `/api/v1/memory`; identity is derived from server state:

- `GET /api/v1/memory` lists approved records.
- `GET /api/v1/memory/pending` lists unapproved candidates.
- `POST /api/v1/memory/pending` submits a user-stated candidate. It is never approved by submission.
- `POST /api/v1/memory/{memory_id}/approve` explicitly approves a pending candidate.
- `DELETE /api/v1/memory/{memory_id}/pending` rejects a candidate by deleting it.
- `PATCH /api/v1/memory/{memory_id}` corrects an approved record and marks provenance as `user_correction`.
- `DELETE /api/v1/memory/{memory_id}` deletes the persistent record and regenerates the prompt snapshot.
- `DELETE /api/v1/memory` removes the user's approved records, candidates, and snapshot from SQLite.

IDs are validated opaque UUID hex values. Missing IDs return `404`, invalid payloads or IDs return `422`, and configured size limits return `409`. Deletion removes the underlying SQLite rows; it does not merely filter retrieval results.

The existing `POST /api/v1/activities/analyze` request and `IntelligenceReport` response are unchanged. The endpoint does not expose memory fields. The pending-candidate list is a separate workflow for a client to inspect.

## Flow

```mermaid
flowchart TD
    Request[User request] --> Identity[Trusted server-configured identity]
    Identity --> Retrieval[Native MemoryMiddleware via StoreBackend]
    Retrieval --> Observer[Observer with StateBackend workspace and skills]
    Observer --> Specialists[Reviewer and pattern specialists]
    Specialists --> Validation[Existing schema, artifact, and synthesis checks]
    Validation --> Response[Unchanged IntelligenceReport]
    Observer -. explicit durable fact only .-> Candidate[Pending memory candidate]
    Candidate --> Inspect[User inspects pending candidate]
    Inspect -->|Approve| Approval[Application approval service]
    Inspect -->|Reject| Rejection[Delete pending row]
    Approval --> Store[(User-scoped SQLite LangGraph Store)]
    Rejection --> Store
    Store --> Retrieval
```

## Setup and Tests

No additional package installation is required; SQLite is from Python's standard library. The database is created on first FastAPI startup. Ensure the configured database path is writable by the service account and protected from other users. For a first-time development setup, copy `.env.example` to `.env`, configure NVIDIA values as before, review the single-user identity, and optionally set `PERSONAL_MEMORY_DB_PATH`.

From `owl/backend/`:

```bash
../env/bin/python -m unittest discover -s tests -v
```

Tests use scripted models and temporary SQLite databases, not live NVIDIA. They exercise the actual installed Deep Agents MemoryMiddleware, StoreBackend, CompositeBackend, and SkillsMiddleware; pending-versus-approved prompt visibility; a new thread after closing and reopening the database; FastAPI lifespan restart; namespace isolation; approval, rejection, correction, individual deletion, clear-all; and an attempted agent write that is denied. `InMemoryStore` appears only in graph-only unit fixtures and is never used as the application fallback.

## Limitations and Next Work

The service has no authentication and must remain a trusted single-user local deployment. Anyone able to call this unauthenticated API can inspect or modify that single user's memory. A configured identity string is not authentication. SQLite uses filesystem permissions but no encryption-at-rest or remote replication. SQLite stores structured records without semantic search; no embeddings are used.

MemoryMiddleware makes approved context available to the model but cannot guarantee the model follows it. Explicit current request content remains higher priority, and application checks still validate the response. Candidate approval is enforced in application code and cannot be performed by the agent tool. `AGENTS.md` is a bounded projection of approved records; the structured SQLite rows are the source of truth.

M6 should add real authentication and derive identity from verified server-side credentials before enabling multiple users or public deployment. A later storage milestone may adopt a managed PostgreSQL Store and explicit migrations/backups, then evaluate retention and encryption requirements. M5 does not implement autonomous memory writes, semantic search, activity history, or self-improvement.
