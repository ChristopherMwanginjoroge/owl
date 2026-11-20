# M3: Specialist Subagents and Supervisor Orchestration

This note documents the M3 extension of the Personal Signal Intelligence Observer. The implementation uses Deep Agents `0.7.41`, LangChain `1.5.2`, and LangGraph `1.2.24`. It retains the M1/M2 FastAPI request and `IntelligenceReport` response contracts.

## Supervisor and Specialists

The main Observer is the supervisor. For complex requests (the existing threshold is four or more activities), it owns the final report, performs M2 planning and artifact verification, and delegates two distinct tasks using Deep Agents' native synchronous `task` tool:

- `activity_reviewer` assesses each supplied activity against the stated goals and returns exactly one evidence-grounded assessment per activity plus uncertainties.
- `pattern_analyst` sees the complete activity set and returns cross-activity patterns or possible distractions. Every finding must cite at least two supplied activity IDs and specific evidence; otherwise the schema rejects it.

Both subagents use the configured NVIDIA ChatNVIDIA model. Each receives only the task description and the supplied activity/goals included in that description, plus a read-only filesystem middleware restricted to `read_file`. Neither can calculate extra data through tools, write artifacts, alter goals, execute shell commands, or delegate recursively. The main agent disables the SDK's default general-purpose subagent and exposes only these two specialists.

## Native `task` Tool

Deep Agents' `SubAgentMiddleware` builds the `task(description, subagent_type)` tool from the `subagents=` declarations. The supervisor selects a specialist and passes a focused task description with the relevant goals and activities. Synchronous means each task completes before the parent continues. The specialist graph receives isolated task context and returns one result to the parent as a `ToolMessage`; the configured Pydantic response format is JSON-serialized into that message. The parent then resumes its own LangGraph execution with that result.

The supervisor does not treat the child result as authoritative. Application validation parses each result into its Pydantic model, checks the reviewer has exactly one assessment per supplied ID, rejects duplicates and unknown IDs, and checks all pattern IDs. Final assessments and patterns are still validated against the original request. If the supervisor changes a reviewer classification or a reviewed high-signal activity also appears in a possible-distraction finding, its final report must record an uncertainty. Invalid, missing, or malformed specialist output fails the analysis and is returned by the existing API as a sanitized `502`.

## Simple and Complex Paths

The M2 threshold is unchanged:

- Fewer than four activities: the Observer uses the same NVIDIA model and metrics tool, but a lightweight compiled graph without `TodoListMiddleware`, subagents, or writable filesystem tools. It does not seed workspace files or require artifacts.
- Four or more activities: the Observer enables `TodoListMiddleware`, restricted state-backed filesystem tools, metrics, and exactly the two synchronous specialist subagents. It seeds the existing activity and goals files, writes and rereads the existing analysis and report artifacts, updates todo statuses, and validates all results before returning.

Both paths keep the same external `POST /api/v1/activities/analyze` endpoint and `IntelligenceReport` response. Internal task messages, child results, files, and todos are not added to the API response.

## Isolation and Tool Boundaries

Subagents run as child graphs in isolated context and return compact typed results rather than sharing a mutable conversation. They receive the user goals and activity records intentionally included in their task description. Their `FilesystemMiddleware` exposes only `read_file` against the same `StateBackend`; the parent alone can write the M2 artifacts. The parent filesystem allowlist remains `ls`, `read_file`, `write_file`, `edit_file`, `glob`, and `grep`. No `execute`, `delete`, local-disk backend, interpreter, async subagent, or custom subagent recursion is enabled.

## Diagram

```mermaid
flowchart TD
    API[FastAPI request] --> Gate{Activity count >= 4?}
    Gate -->|No| Simple[Observer simple graph]
    Simple --> Metrics[calculate_activity_metrics]
    Metrics --> Report[Structured IntelligenceReport]
    Gate -->|Yes| Supervisor[Observer supervisor graph]
    Supervisor --> Plan[TodoListMiddleware]
    Supervisor --> Reviewer[activity_reviewer]
    Supervisor --> Analyst[pattern_analyst]
    Reviewer --> Validate[Validate specialist outputs]
    Analyst --> Validate
    Validate --> Artifacts[Write and reread M2 artifacts]
    Artifacts --> Synthesize[Supervisor synthesis and validation]
    Synthesize --> Report
    Report --> APIResponse[Existing API response]
```

## Testing

From `owl/backend/`, run:

```bash
../env/bin/python -m unittest discover -s tests -v
```

M3 tests use a scripted fake chat model and deterministic subagent outputs, so they do not call NVIDIA. The scripted graph test exercises the installed Deep Agents delegation middleware, both specialist graphs, task result serialization, supervisor validation, todo planning, and M2 filesystem behavior.

## Limitations and Next Work

The existing NVIDIA key and model configuration are required for live requests; the automated suite validates graph behavior without provider calls. Pydantic validates structure and the supervisor compares claims to supplied activity IDs/evidence, but model judgments still require evaluation against a reviewed dataset. Subagents are synchronous, so the parent waits for each delegate; they are issued as separate task calls and are not parallelized. StateBackend artifacts remain per-run and are not durable history. No goals are modified, no persistent memory is used, and no integration or autonomous action is enabled.
