# Personal Signal Intelligence Agent

Personal Signal Intelligence Agent is a Python backend for assessing daily activities against a user's stated goals. Milestone 1 implements a baseline Observer Agent; it does not persist data or learn from previous assessments.

## Architecture

- FastAPI exposes the HTTP API in `owl/backend/app/api/routes/`.
- Pydantic schemas in `owl/backend/app/schemas/` validate requests and agent reports.
- `owl/backend/app/core/model.py` builds an NVIDIA-hosted chat model from environment configuration.
- `owl/backend/app/tools/activity_tools.py` provides deterministic activity metrics to the agent.
- `owl/backend/app/agents/observer.py` runs LangChain's `create_agent()` and returns a validated `IntelligenceReport`.

The observer compares activities to user goals and considers outcomes, duration, and context. Exploration, learning, and recreation are not treated as noise by default. Assessments must cite supplied activity details and acknowledge uncertainty rather than inventing information or making personal diagnoses.

## Installation

```bash
cd owl

python3 -m venv env
source env/bin/activate

cd backend

pip install -r requirements.txt
```

## Environment configuration

Copy `owl/backend/.env.example` to `owl/backend/.env`. Set `NVIDIA_API_KEY` and `NVIDIA_MODEL` using values available to you. Credentials are not included in the repository. LangSmith tracing is optional; when enabled, configure its API key and project locally.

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

The response contains an overall summary, per-activity classifications (`HIGH_SIGNAL`, `LOW_SIGNAL`, `NOISE`, or `UNCERTAIN`), evidence, confidence, patterns, potential distractions, recommendations, and uncertainties. Missing NVIDIA configuration returns `503`; provider or invalid agent-output failures return a generic `502` without exposing internal details.

## Agent, tools, and structured output

LangChain's `create_agent()` builds a tool-calling agent around `ChatNVIDIA` and the Observer system prompt. The prompt requires the agent to call `calculate_activity_metrics` before discussing counts or time distributions. That tool computes totals and grouped activity/time metrics deterministically, including safe handling for missing durations.

The agent is configured with `ToolStrategy(IntelligenceReport)`. LangChain requests the response using schema-backed structured output, validates it as the Pydantic report, and places it in the agent state under `structured_response`. The observer extracts and validates that field before returning it to FastAPI.

## Tests

From `owl/backend/`, run the mocked unit and API tests without making live NVIDIA calls:

```bash
python -m unittest discover -s tests -v
```

SQLite, SQLAlchemy persistence, subagents, long-term memory, monitoring integrations, and self-modification are outside this milestone.
