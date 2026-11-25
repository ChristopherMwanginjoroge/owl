# M6: Middleware, Human-in-the-Loop and Agent Safety

M6 adds application-enforced tool policy, bounded execution, operational audit events, and a durable approval interrupt for one state-changing operation: saving an approved memory. It retains M1-M5 schemas, analysis semantics, specialists, skills, StateBackend workspace, and SQLite memory Store. The implementation uses Deep Agents `0.7.41`, LangChain `1.5.2`, LangChain Core `1.8.4`, LangGraph `1.2.24`, LangGraph Checkpoint `4.3.2`, and `langgraph-checkpoint-sqlite 3.1.3`.

## Middleware Lifecycle and Composition

LangChain middleware has two useful shapes:

- **Node-style hooks** such as `before_agent`, `before_model`, `after_model`, and `after_agent` run at defined points in the agent loop and can inspect/update graph state.
- **Wrapper hooks** such as `wrap_tool_call` / `awrap_tool_call` intercept a specific call and compose around a handler. The handler is the boundary that executes the next middleware or the tool itself.

M6 uses `wrap_tool_call` for fail-closed policy decisions, result-size bounding, and tool execution outcomes. `ExecutionLimitsMiddleware` uses before/after model hooks to count steps, repeated calls, tool calls, output size, and delegation. `AuditMiddleware` records start/end lifecycle events. Deep Agents supplies the base filesystem, task/subagent, summarization, and repair middleware; M4 SkillsMiddleware and M5 MemoryMiddleware remain enabled. The M6 custom stack is passed through `middleware=`:

1. Existing `TodoListMiddleware` (complex path) and restricted `FilesystemMiddleware`.
2. `ToolPolicyMiddleware`.
3. `ExecutionLimitsMiddleware`.
4. `AuditMiddleware`.
5. Native `HumanInTheLoopMiddleware` in `per_call` mode.
6. Approval-safe `MemoryMiddleware` override.
7. Deep Agents SkillsMiddleware, prompt-cache middleware, structured response, refusal handling, and remaining harness tail.

The main agent explicitly registers `save_approved_memory` as the only memory-mutating agent tool. Its native `HumanInTheLoopMiddleware` configuration allows only `approve`, `edit`, and `reject`. `edit` arguments are checked against the tool call schema by the middleware, then revalidated by application memory models. `respond` is not enabled. The runtime default batched HITL middleware is replaced by name with an explicit native per-call instance so each interrupt has an ID and typed decision schema.

## Policy and Tool Categories

The central policy is `app/core/agent_policy.py`:

- Read-only: metrics, scoped file reads/listing/search, and reading approved memory.
- Working state: todo updates and only the two pre-existing M2 analysis/report artifacts.
- Delegation: only `activity_reviewer` and `pattern_analyst`; at most two parent task calls.
- Approval-gated: `save_approved_memory` only.
- Prohibited/unavailable: shell execution, arbitrary delete, candidate mutation tools, direct memory update/clear tools, unknown tools, unregistered tools, identity/namespace overrides, and paths outside policy.

`ToolPolicyMiddleware` checks the real tool registration, public `tool_call_schema`, user/namespace/thread arguments, subagent names, role-specific skill paths, `/memories/AGENTS.md`, and exact writable artifact paths. It fails closed. Agent permissions still deny filesystem writes to `/skills/**` and `/memories/**`; the dedicated memory tool performs application persistence only after the HITL gate.

`ExecutionLimitsMiddleware` enforces 32 model turns, 64 tool calls, at most three identical tool-call signatures, two delegations, and a 32,000-character model/tool output bound. LangGraph receives `recursion_limit=120`; the service applies a 120-second request/resume execution timeout. Approval requests expire after 30 minutes. Execution-limit failures return a recoverable `429` without changing the report schema.

## Approval Lifecycle

The approval path is:

```text
PROPOSED
   -> PENDING_APPROVAL
       -> REJECTED
       -> APPROVED/EDITED -> EXECUTED -> COMPLETED
       -> EXPIRED
       -> CANCELLED
       -> FAILED
```

When the model calls `save_approved_memory`, native `HumanInTheLoopMiddleware` raises a LangGraph interrupt before the tool executes. The API returns HTTP `202` with an `execution_id`, tool name, concise description, proposal category/content/confidence, expiration time, and allowed decisions. The proposal is not yet a memory record. M5 pending candidates and application approval APIs remain available; the HITL path uses the same M5 application `approve_candidate` service after the user approves the tool call, so persistence provenance and validation are shared.

Approval endpoints:

- `GET /api/v1/approvals/{execution_id}` inspects the owner-scoped lifecycle state.
- `POST /api/v1/approvals/{execution_id}/resolve` accepts only `approve`, `edit`, or `reject`; edited fields are typed and validated.
- `POST /api/v1/approvals/{execution_id}/cancel` cancels a pending approval and deletes its checkpoint thread.

Completed analyses still return the unchanged `IntelligenceReport` with HTTP `200`. Paused analyses use the additive `ApprovalPendingResponse` and HTTP `202`. No new fields are added to `IntelligenceReport`.

The execution ID is a server-generated UUID hex string and is also the LangGraph `thread_id`. The user ID is resolved from M5's trusted server configuration, never from request data. The execution ledger, approval status, and checkpoint access are all addressed within that trusted user's Store namespace. Cross-user lookups therefore appear absent and cannot resume another user's graph.

A SQLite compare-and-set claim changes only `PENDING_APPROVAL` executions to `RESOLVING`. It records the decision hash and a 180-second worker lease; conflicting decisions and concurrent duplicate submissions fail with `409`. A completed retry returns the cached report without resuming. `save_approved_memory` derives its memory ID deterministically from the execution ID and LangGraph tool-call ID, and the M5 persistence service returns the existing identical record on replay rather than duplicating it. Expired and cancelled approvals are terminal; their checkpoint threads are deleted.

## Persistent Checkpointing

LangGraph interrupts require a checkpointer. M6 adds the official compatible `langgraph-checkpoint-sqlite==3.1.3` package and uses `AsyncSqliteSaver` with `aiosqlite` in the FastAPI lifespan. This is a separate file from M5's `SQLiteStore` database:

- Default memory Store: `owl/backend/data/personal-signal-memory.sqlite3`.
- Default graph checkpoint database: `owl/backend/data/agent-checkpoints.sqlite3`.
- Override with `PERSONAL_MEMORY_DB_PATH` and `AGENT_CHECKPOINT_DB_PATH` in server environment.

The saver connection is opened at startup, `setup()` initializes its schema, and the connection is closed at shutdown. The database directory is owner-only when created; the database file is set to `0600`; database and WAL files are ignored by Git. A narrow `JsonPlusSerializer` allowlist includes the existing `IntelligenceReport`, `ActivityAssessment`, and `ActivityClassification` state types; arbitrary msgpack type imports are not enabled.

The real integration test closes the saver after the interrupt, constructs a new saver and agent on the same SQLite file, and resumes using `Command(resume={interrupt_id: decision})` and the original thread ID. It verifies the approved tool did not run before resume and only ran once afterward.

## Custom Middleware and Audit

`ToolPolicyMiddleware` and `ExecutionLimitsMiddleware` are installed on the supervisor and specialists. Specialists receive only `read_file`, their role-specific skill roots, the same approved memory source, and their own policy/limit/audit controls. The main prompt and stored memory are never used as permission sources.

`AuditMiddleware` and policy/HITL service events persist operational records in the M5 SQLite Store under the trusted user namespace's `audit` section. Events include execution ID, event name, tool-call ID/name, decision, executed flag, timestamp, and a short safe summary. They do not include tool arguments, memory content, model messages, chain-of-thought, credentials, or raw provider errors. Supervisor and specialist lifecycle event names include the role. The audit data is separate from the graph messages and is not exposed as a public route.

Failures are recorded as `TOOL_FAILED`, `EXECUTION_FAILED`, `EXECUTION_LIMIT_REACHED`, `EXPIRED`, `CANCELLED`, or `REJECTED` events/statuses. HTTP handlers return sanitized errors. A failed or timed-out execution is not silently resumed as if approval had succeeded.

## Sequence

```mermaid
sequenceDiagram
    participant U as User
    participant API as FastAPI
    participant O as Observer
    participant H as HumanInTheLoopMiddleware
    participant C as SQLite Checkpointer
    participant M as M5 Memory Store

    U->>API: POST /activities/analyze
    API->>O: Invoke with trusted identity and execution ID
    O->>H: save_approved_memory tool call
    H->>C: Persist interrupt before tool execution
    H-->>API: tool_approval interrupt
    API-->>U: 202 pending proposal and execution ID
    Note over M: No approved memory is written yet
    U->>API: POST /approvals/{id}/resolve (edit/approve/reject)
    API->>C: Verify owner and resume same thread via Command(resume=...)
    C->>H: Restore pending tool call and validate decision
    alt approve or valid edit
        H->>M: M5 approval service writes approved memory
        M-->>H: Memory saved with approved provenance
        H-->>O: Tool result
        O-->>API: Structured IntelligenceReport
        API-->>U: 200 report
    else reject
        H-->>O: Rejection result; save tool not executed
        O-->>API: Structured IntelligenceReport
        API-->>U: 200 report; no memory saved
    end
```

## Tests

Run from `owl/backend/`:

```bash
../env/bin/python -m unittest discover -s tests -v
```

Tests use scripted models and temporary databases, not live NVIDIA. M6 tests exercise the installed `HumanInTheLoopMiddleware`, `AsyncSqliteSaver`, and `Command(resume=...)`; they verify restart persistence, approve/edit/reject behavior, invalid edit rejection, no pre-approval tool execution, same-tool-call idempotency, API ownership, cancellation, expiration, and memory persistence only after an approved/edit decision. Unit tests cover fail-closed tool registration/schema/path policy, role-scoped skill paths, execution bounds, and audit redaction. M1-M5 regression tests remain in the full suite.

## Limitations

The application still has no authentication and is single-user development only. A server-configured identity is not authentication; do not expose this service as a public multi-user API. SQLite is appropriate for this local workflow but has limited concurrent write throughput and no encryption at rest. The checkpointer has no background retention worker: expired approvals are finalized lazily when inspected or resolved, though they cannot execute after expiry. Audit records are bounded by SQLite filesystem security but have no external tamper-evident sink. Tool output and turn limits reduce runaway behavior but do not guarantee semantic correctness. No shell, arbitrary local filesystem, external account integration, autonomous skill editing, or autonomous memory write is enabled.

A later milestone should add real authentication and server-side principal derivation before multi-user deployment, define retention/backup policies for both SQLite databases, and consider a managed database for higher concurrency. M6 stops here pending approval.
