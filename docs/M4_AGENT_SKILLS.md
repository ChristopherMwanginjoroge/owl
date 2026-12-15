# M4: Native Agent Skills

This note documents M4 Skills support for the Personal Signal Intelligence Observer. It uses the installed Deep Agents `0.7.41` `SkillsMiddleware` through `create_deep_agent(skills=...)` and each custom subagent's `skills` declaration. The M1-M3 endpoint, report schema, planning, filesystem artifacts, and specialist validation remain unchanged.

## Project Skills

The canonical, version-controlled skill definitions live under `owl/backend/app/skills/`:

- `goal-alignment/SKILL.md` explains how to relate activities to only the user's stated goals.
- `evidence-based-assessment/SKILL.md` describes evidence traceability, calibrated classification, and uncertainty.
- `pattern-analysis/SKILL.md` covers cross-activity patterns, supported distractions, and limits on causal claims.

Each file uses Agent Skills YAML frontmatter with a matching directory/name and a concise description. Project-side validation checks required metadata, the directory/name match, name syntax and length, and description length before any file is seeded. Missing, empty, or invalid project skills fail the run rather than silently dropping instructions.

Skills are analytical guidance, not authorization. They cannot expand tool access, change user priorities, approve integrations, or enable filesystem writes. The existing model prompt, Pydantic schemas, application checks, and tool allowlists remain authoritative.

## Role Scopes

Each agent receives only the skill metadata relevant to its job:

| Role | Skills |
| --- | --- |
| Supervisor | `goal-alignment`, `evidence-based-assessment`, `pattern-analysis` |
| `activity_reviewer` | `goal-alignment`, `evidence-based-assessment` |
| `pattern_analyst` | `evidence-based-assessment`, `pattern-analysis` |

The supervisor and each specialist are configured separately. Custom subagents do not inherit the supervisor's skill configuration. For simple analyses, there are no specialists, so only the three supervisor skill copies are seeded.

## StateBackend Seeding and Progressive Disclosure

The repository files above are canonical. Before each graph invocation, `app/core/skills.py` reads those files and creates fresh `FileData` copies in the request's `files` state. The virtual layout is role-scoped:

- `/skills/supervisor/<skill-name>/SKILL.md`
- `/skills/activity-reviewer/<skill-name>/SKILL.md`
- `/skills/pattern-analyst/<skill-name>/SKILL.md`

The source passed to SkillsMiddleware is the corresponding parent directory, such as `/skills/supervisor/`, not an individual skill directory. With StateBackend, seeding on every invocation is required because the backend has no automatic access to repository files. A fresh thread ID and fresh `files` mapping isolate independent API calls. The files are not durable history or cross-request memory.

Native progressive disclosure works in two stages:

1. Before the model starts, SkillsMiddleware lists the configured virtual source and loads each `SKILL.md` frontmatter. The system prompt receives only available skill names, descriptions, and paths.
2. The model chooses whether the skill is relevant and calls the existing `read_file` tool on that skill's path. Only then does the full skill body enter the conversation context. Other skill bodies remain unread.

The installed subagent middleware carries the shared StateBackend `files` state into isolated task graphs, but excludes the parent's `skills_metadata`; each specialist consequently discovers only its own configured skill sources.

## Filesystem and Agent Boundaries

The existing read/write behavior is preserved. The supervisor retains the prior M2 workspace tools and may write its analysis and report artifacts under `/workspace/`. `FilesystemPermission` denies writes under `/skills/**`; project instructions are read-only at runtime. Both specialists continue to expose only `read_file`, with no write, delete, execute, or delegation tools. The general-purpose default subagent remains disabled.

No local-disk backend, persistent store, memory parameter, new integration, or additional dependency is introduced. Skill files are ordinary source files in the repository; StateBackend copies only exist inside the current graph state.

## Flow

```mermaid
flowchart TD
    Source[Versioned app/skills definitions] --> Seed[Read and validate per request]
    Seed --> State[Fresh StateBackend files state]
    State --> Supervisor[Supervisor SkillsMiddleware]
    State --> Reviewer[activity_reviewer SkillsMiddleware]
    State --> Analyst[pattern_analyst SkillsMiddleware]
    Supervisor --> Meta[Discover metadata and add names/descriptions]
    Reviewer --> RMeta[Discover reviewer metadata]
    Analyst --> AMeta[Discover analyst metadata]
    Meta --> Read{Model chooses relevant skill?}
    Read -->|Yes| Body[read_file loads only selected SKILL.md]
    Read -->|No| Continue[Continue without full skill body]
    RMeta --> RRead[Reviewer reads relevant instructions on demand]
    AMeta --> ARead[Analyst reads relevant instructions on demand]
    Body --> Continue
    Continue --> Validate[Existing supervisor and schema validation]
```

## Tests

From `owl/backend/`, run the complete suite:

```bash
../env/bin/python -m unittest discover -s tests -v
```

The mocked tests do not contact NVIDIA. M4 coverage checks valid frontmatter and directory names, missing and malformed project skills, independent per-run seeding, role-specific virtual paths and source configuration, and the actual installed SkillsMiddleware graph behavior. The scripted native graph confirms that the first model prompt contains skill metadata without the full goal-alignment body, then the full body appears after a `read_file` call. Existing M1-M3 tests continue to exercise the API contract, simple/complex routing, planning, filesystem artifacts, typed specialist delegation, and analysis validation.

## Limitations and Next Work

Progressive disclosure tells the model which procedures are available; it does not guarantee that the model will read or follow a skill. Runtime checks enforce report shape, activity coverage, specialist results, and M2 artifacts, but do not prove that natural-language reasoning strictly followed every skill step. These tests use scripted models, not live NVIDIA behavior.

Role scopes limit discovery and prompt metadata. The shared StateBackend file mapping means an agent with `read_file` can technically request another role's virtual path if it guesses it; the paths are not an authorization boundary. Skills do not grant additional access, and filesystem writes to all skill paths are denied. A future milestone could add backend-level read restrictions if strict file isolation becomes a requirement.

M5 can evaluate skill adherence against a reviewed dataset, measure when skills are selected, and consider backend-enforced read isolation or versioned skill revisions. Any persistent memory or user-specific skill adaptation would require a separate privacy and retention design. M4 stops here pending approval.

## Company Intelligence Skills

The company-analysis endpoint uses a separate set of validated skill files under `owl/backend/app/skills/`:

- `project-delivery-assessment` for project, milestone, update, report, issue and task evidence.
- `scheduled-expectation-checks` for explicit schedules, due periods and grace windows.
- `finance-analysis` for authorised finance source records and comparable periods.
- `workload-exceptions` for scoped overdue, blocked and stale work.
- `company-reporting` for report scope, evidence, coverage and limitations.

Unlike the personal activity observer, company analysis currently runs structured model inference directly rather than through Deep Agents SkillsMiddleware. `app/core/company_skills.py` validates the selected skill frontmatter and loads only guidance selected from the authorised source types and the question. These skills provide analysis guidance only; OS tool authorization and field filtering remain authoritative. A skill cannot grant access to sources absent from the OS-provided request.
