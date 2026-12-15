# Personal Signal Intelligence Agent

Personal Signal Intelligence Agent is a Python backend for assessing daily activities against a user's stated goals. The Observer is a Deep Agents supervisor with a simple path for small requests and two focused specialists for complex analyses. It never persists activity history; only explicitly approved, user-controlled personal context is retained across requests.

## Architecture

- FastAPI exposes the HTTP API in `owl/backend/app/api/routes/`.
- Pydantic schemas in `owl/backend/app/schemas/` validate requests and agent reports.
- `owl/backend/app/core/model.py` builds an NVIDIA-hosted or local Ollama chat model from environment configuration.
- `owl/backend/app/core/sqlite_store.py` implements LangGraph's `BaseStore` contract on a local SQLite database for approved long-term memory.
- `owl/backend/app/core/memory_service.py` controls candidate approval, correction, retrieval, and deletion.
- `owl/backend/app/tools/activity_tools.py` provides deterministic activity metrics to the agent.
- `owl/backend/app/agents/observer.py` builds a LangGraph runnable with Deep Agents' `create_deep_agent()`, native SkillsMiddleware, synchronous specialist subagents for complex requests, and a validated `IntelligenceReport` response.

The observer compares activities to user goals and considers outcomes, duration, and context. Exploration, learning, and recreation are not treated as noise by default. Assessments must cite supplied activity details and acknowledge uncertainty rather than inventing information or making personal diagnoses.

## Installation

From a fresh checkout, create the virtual environment once from `owl/` with `python3 -m venv env`. Then activate the existing environment and install the backend dependencies:

```bash
cd owl
source env/bin/activate

cd backend

pip install -r requirements.txt
```

## Environment configuration

Copy `owl/backend/.env.example` to `owl/backend/.env`. For NVIDIA, leave `MODEL_PROVIDER=nvidia` and set `NVIDIA_API_KEY` and `NVIDIA_MODEL`. The model must support tool calling; the factory checks NVIDIA's available-model catalog when first used. Credentials are not included in the repository. LangSmith tracing is optional; when enabled, configure its API key and project locally.

For Ollama Desktop, start Ollama and choose a locally downloaded, tool-capable model:

```dotenv
MODEL_PROVIDER=ollama
OLLAMA_MODEL=qwen3.5:4b
OLLAMA_BASE_URL=http://127.0.0.1:11434
```

Restart the API after changing providers: the model and agent are cached. This setting selects one provider for the whole server; it does not route individual requests or automatically fall back to another provider. In Docker Desktop, set `OLLAMA_BASE_URL=http://host.docker.internal:11434` for the agent container (Compose uses this as its default when the variable is unset). `127.0.0.1` inside a container refers to that container, not the host. For other hosts, configure a reachable Ollama address and restrict access to trusted networks. Ollama must support both tool calling and structured outputs for the existing agents. Separate thinking output is disabled for Ollama requests. LangSmith tracing, if enabled, may still send traces externally even when model inference is local.

For local development, review `PERSONAL_MEMORY_USER_ID=local-development-user` and optionally set `PERSONAL_MEMORY_DB_PATH` and `AGENT_CHECKPOINT_DB_PATH`. The memory Store and graph checkpoint database are separate SQLite files created under `owl/backend/data/` on application startup and ignored by Git. Without authentication, the API is single-user only and must not be exposed as a public multi-user service.

## Run the API

```bash
cd owl/backend
uvicorn app.main:app --reload
```

The API is available at `http://127.0.0.1:8000`. Interactive documentation is at `/docs`; health and service information are at `/health` and `/`.

## Analyze activities

Send a non-empty list of activities and optional goals to `POST /api/v1/activities/analyze`:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/activities/analyze \
  -H 'Content-Type: application/json' \
  -d '{
    "user_goals": ["Become a strong ML engineer", "Build useful AI products"],
    "activities": [
      {
        "id": "A1",
        "description": "Implemented a LangChain tool",
        "duration_minutes": 90,
        "activity_type": "engineering",
        "outcome": "Successfully implemented and tested the tool"
      },
      {
        "id": "A2",
        "description": "Watched AI tutorials",
        "duration_minutes": 120,
        "activity_type": "learning",
        "outcome": "No practical implementation"
      },
      {
        "id": "A3",
        "description": "Fixed a production bug",
        "duration_minutes": 60,
        "activity_type": "engineering",
        "outcome": "Resolved the issue"
      },
      {
        "id": "A4",
        "description": "Explored an unfamiliar research paper",
        "duration_minutes": 45,
        "activity_type": "research",
        "outcome": "Identified a potentially useful research direction"
      }
    ]
  }'
```

Completed analyses return the existing report with an overall summary, per-activity classifications (`HIGH_SIGNAL`, `LOW_SIGNAL`, `NOISE`, or `UNCERTAIN`), evidence, confidence, patterns, potential distractions, recommendations, and uncertainties. When the agent proposes a durable memory write, the endpoint returns `202` with an approval ID and proposal; inspect or resolve it at `/api/v1/approvals/{execution_id}` and `/api/v1/approvals/{execution_id}/resolve`. Missing NVIDIA configuration returns `503`; provider or invalid agent-output failures return a generic `502` without exposing internal details.

## Deep Agents harness

Deep Agents is an agent harness built on LangChain's model/tool building blocks and executed by LangGraph. Compared with a basic LangChain agent, it assembles reusable middleware for context management and filesystem-backed working state around the tool-calling loop. We use `create_deep_agent()` as the application's construction API so those capabilities are explicit and inspectable; the application does not call LangChain's `create_agent()` directly.

The Observer receives a reusable `ChatNVIDIA` instance configured from `NVIDIA_API_KEY` and `NVIDIA_MODEL` with temperature `0`. Before construction, the model factory verifies that NVIDIA's model catalog lists the configured ID and marks it as supporting tools. The provider can still fail at request time, which the API reports as a sanitized `502`.

The Observer passes the deterministic `calculate_activity_metrics` tool to `create_deep_agent()`. Deep Agents wraps the configured model, system prompt, response schema, backend, and middleware in a compiled LangGraph state graph. The request handler calls its async runnable interface (`ainvoke`), then validates `structured_response` as an `IntelligenceReport` and checks that every input activity has exactly one assessment.

### Active capabilities and boundaries

- `StateBackend` stores virtual filesystem data in the current graph state. No local-disk or shell backend is configured, so the agent cannot browse arbitrary host files.
- `FilesystemMiddleware` is configured with an allowlist for `ls`, `read_file`, `write_file`, `edit_file`, `glob`, and `grep`. `execute` and `delete` are not exposed.
- `TodoListMiddleware` adds `write_todos` for explicit, state-backed task planning. In current Deep Agents versions, planning is opt-in, so this middleware is added explicitly.
- Deep Agents' context summarization, dangling-tool-call repair, unsupported-content handling, and model-refusal handling remain active. Prompt-caching middleware is registered by the SDK but is a no-op for the NVIDIA model unless a compatible provider profile is selected.
- The SDK's general-purpose subagent is disabled. Complex requests expose only `activity_reviewer` and `pattern_analyst` through the native synchronous `task` tool; simple requests expose no delegation tool.
- Three version-controlled skills provide goal alignment, evidence-based assessment, and cross-activity pattern analysis. Deep Agents discovers only each role's skill metadata at startup and loads a full `SKILL.md` into context only when that agent reads it. Skill files are seeded into each request's StateBackend state and cannot be written by the agent.
- Native Deep Agents `MemoryMiddleware` loads only the user-scoped approved memory snapshot from a persistent SQLite LangGraph Store. The only agent memory mutation is `save_approved_memory`, which is intercepted by native per-call `HumanInTheLoopMiddleware`; it cannot execute before an explicit approve or schema-validated edit. Rejection never saves. M5 memory-management APIs remain separate, application-validated operations. Filesystem tools cannot write to `/skills/**` or `/memories/**`.
- LangGraph interrupts use the official SQLite `AsyncSqliteSaver`, separate from the M5 memory Store. Pending approvals survive an application restart and resume on their original server-generated execution/thread ID. Approval ownership is checked against the trusted configured identity. Local filesystem access and code/shell execution are not enabled.

The `IntelligenceReport` Pydantic class is passed via Deep Agents' `response_format` parameter. The harness validates structured output and puts it in `structured_response`; the application validates it again and enforces activity-ID coverage before returning the API response.

For the M2 walkthrough of native todo planning, StateBackend lifetime, filesystem tool execution, and the synthetic graph test, see [docs/M2_PLANNING_AND_FILESYSTEM.md](docs/M2_PLANNING_AND_FILESYSTEM.md).

For M3 supervisor orchestration, typed specialist outputs, task-result validation, and simple-versus-complex execution, see [docs/M3_SUBAGENTS_AND_DELEGATION.md](docs/M3_SUBAGENTS_AND_DELEGATION.md).

For M4 native SkillsMiddleware, per-run StateBackend seeding, role-specific skill scopes, progressive disclosure, tests, and limitations, see [docs/M4_AGENT_SKILLS.md](docs/M4_AGENT_SKILLS.md).

For M5 persistent memory architecture, SQLite Store implementation, trusted single-user identity, approval workflow, memory APIs, deletion, and security limitations, see [docs/M5_PERSISTENT_MEMORY.md](docs/M5_PERSISTENT_MEMORY.md).

For M6 middleware composition, tool policy, execution limits, audit records, native per-call human approval, durable SQLite checkpointing, and resume workflow, see [docs/M6_MIDDLEWARE_HITL_AND_SAFETY.md](docs/M6_MIDDLEWARE_HITL_AND_SAFETY.md).

### Observer behavior

The system prompt assesses activities against stated goals, weighs reported outcomes, duration, and context, and distinguishes direct work from learning or exploration. Leisure is not automatically noise. Assessments must use supplied evidence, acknowledge missing context, and avoid diagnoses or changing the user's priorities. The metrics tool supplies deterministic totals, activity counts, category counts, and time distribution; it safely handles absent durations.

## Tests

From `owl/backend/`, run the mocked unit and API tests without making live NVIDIA calls:

```bash
python -m unittest discover -s tests -v
```

The analysis endpoint does not store activities or reports. Persistent memory contains only bounded, explicitly approved context; it is not autonomous self-improvement. Multi-user authentication and public deployment remain outside this milestone.
