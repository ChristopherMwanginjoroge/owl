# M2: Planning and Virtual Filesystem

This note documents the M2 additions to the existing Personal Signal Intelligence Observer. The implementation uses Deep Agents `0.7.41`, LangChain `1.5.2`, LangGraph `1.2.24`, and NVIDIA integration `1.0.4`. It keeps the M1 `/api/v1/activities/analyze` request and `IntelligenceReport` response unchanged.

## TodoListMiddleware

M2 uses the official `langchain.agents.middleware.TodoListMiddleware` supplied to the existing `create_deep_agent()` construction. It contributes a native `write_todos` tool and a `todos` state field. Each todo has `content` and a status of `pending`, `in_progress`, or `completed`. Calling the tool replaces the todo list in graph state; it is not a custom activity-agent tool and the endpoint does not expose todo state in its response.

The Observer prompt labels requests with four or more activities as complex and asks the model to plan and update progress. Smaller requests are labeled trivial and should skip todo planning and intermediate artifacts. This threshold is an application policy, not a feature automatically inferred by `TodoListMiddleware`.

For a four-activity request, the expected plan is:

1. Inspect the stated goals and supplied activity records.
2. Calculate deterministic counts and time metrics with `calculate_activity_metrics`.
3. Assess each activity using its supplied evidence.
4. Identify supported patterns and possible distractions.
5. Review uncertainty.
6. Write and reread the analysis and report artifacts.
7. Complete the todo list and return the structured report.

The model decides when to call the native todo tool. The app verifies that complex runs made todo updates, started work, and finished with completed todos; it does not fabricate todo updates on behalf of the model.

## Virtual Filesystem

`FilesystemMiddleware` exposes only `ls`, `read_file`, `write_file`, `edit_file`, `glob`, and `grep`. The M2 Observer uses these logical paths:

- `/workspace/activities/input.json`
- `/workspace/context/user-goals.json`
- `/workspace/analysis/activity-analysis.json`
- `/workspace/reports/intelligence-report.json`

The request inputs are seeded by passing a `files` mapping to the graph's `ainvoke()` call. Deep Agents virtual filesystem entries use `FileData`, which carries text content, encoding, and timestamps; this implementation uses the SDK's `create_file_data()` helper. The model reads the input files, writes its evidence artifact, reads it back, writes the final report artifact, and rereads that report. The application verifies tool-call order, JSON shape, activity ID coverage, and equality of the report artifact with `structured_response` before returning.

Example from `app/agents/observer.py`:

```python
files = {
    "/workspace/activities/input.json": create_file_data(
        json.dumps(activity_data, ensure_ascii=True, indent=2)
    ),
    "/workspace/context/user-goals.json": create_file_data(
        json.dumps(goals, ensure_ascii=True, indent=2)
    ),
}
state = await agent.ainvoke(
    {"messages": [{"role": "user", "content": json.dumps(user_input)}], "files": files},
    config={"configurable": {"thread_id": uuid4().hex}},
)
```

## StateBackend Lifetime and Isolation

`StateBackend` stores virtual files on LangGraph's `files` state channel. A run uses a fresh random thread ID and receives only its own seeded input files, so concurrent and independent HTTP calls do not share this workspace. The backend is not local disk storage and this API does not configure a persistent checkpointer. Do not treat artifacts as saved history or available on another day. Any checkpoint/state retention depends on a future explicitly configured persistence layer; M2 does not add one.

This filesystem is working context for a run, not long-term memory. M2 does not use Deep Agents' `memory=` parameter, `StoreBackend`, SQLite, or SQLAlchemy.

## How the Capabilities Interact

For complex requests, the plan tracks the analysis stages while filesystem artifacts hold evidence that should be verified before producing the final report. The metric tool remains the authoritative source for counts and duration distribution. The schema-backed `IntelligenceReport` remains the only production response. Internal `todos`, messages, and `files` stay in LangGraph state and are not returned by FastAPI.

No local-disk backend or shell backend is configured. The filesystem tool allowlist excludes `execute` and `delete`. At the M2 milestone, subagents were disabled and there were no custom subagents, persistent memory, external integrations, or autonomous actions. M3 adds only the two specialized synchronous subagents documented in [M3_SUBAGENTS_AND_DELEGATION.md](M3_SUBAGENTS_AND_DELEGATION.md).

## Tests and Synthetic Execution

From `owl/backend/`, run:

```bash
../env/bin/python -m unittest discover -s tests -v
```

The scripted graph test uses a LangChain fake chat model and synthetic activities. It exercises native todo status updates, activity metrics, workspace reads/writes, artifact verification, final structured output, and isolation across two independent runs without contacting NVIDIA.

A live development smoke test uses the same normal API call as M1:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/activities/analyze \
  -H 'Content-Type: application/json' \
  -d '{"user_goals":["Build useful AI products"],"activities":[{"id":"A1","description":"Implemented a prototype","duration_minutes":50,"activity_type":"engineering","outcome":"Prototype tested"},{"id":"A2","description":"Read a research paper","duration_minutes":40,"activity_type":"research","outcome":"Found a possible approach"},{"id":"A3","description":"Practiced model evaluation","duration_minutes":35,"activity_type":"learning","outcome":"Compared two metrics"},{"id":"A4","description":"Reviewed the prototype results","duration_minutes":25,"activity_type":"engineering","outcome":"Recorded a follow-up issue"}]}'
```

The sample is synthetic. A live call requires local NVIDIA credentials and a catalog-listed tool-capable model.

## Future Persistent Backends

A later milestone can replace or route `StateBackend` through a `CompositeBackend` to a durable filesystem or `StoreBackend`, with explicit per-user/thread namespaces, retention, access controls, and an appropriate checkpointer/store. Such a change would alter artifact lifetime and privacy characteristics and should be reviewed separately from this per-run workspace.
