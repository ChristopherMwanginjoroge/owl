# Intelligence and Reporting Design

Status: proposed; the current personal-activity `IntelligenceReport` does not implement these capabilities.

## Conversation and Investigations

OS owns the conversational interface and forwards requests through its backend. The agent stores an organisation- and owner-scoped conversation and bounded message history, with configurable retention and deletion. Each user question starts or continues an investigation with a durable ID, scope, reporting period, status, timestamps, versioned data references, safe progress, result, failure code and audit linkage. Follow-ups may reference prior context only after current authorisation checks; changes to membership can invalidate previous evidence. Neither raw graph messages nor private chain-of-thought are public output.

The supervisor uses deterministic code for permission checks, time windows, deduplication, aggregations and report validation; LLM reasoning can synthesise bounded evidence, qualify uncertainty and answer follow-ups. Start with one supervisor and existing applicable skills. Introduce a project/delivery investigator for a scoped dataset only if evaluation shows a measurable benefit; consider cross-project dependencies or pattern specialists only when their inputs, outputs, permissions and contribution are independently justified. Existing activity specialists are not automatically company investigators.

## Evidence and Taxonomy

Each finding needs a stable ID, category (`progress`, `risk`, `blocker`, `dependency`, `pattern`, `information_gap`), severity where justified, narrative, source IDs/versions and accessible references, observation period, scope, confidence rationale and limitations. Require evidence diversity and history where a trend or repeated blocker is claimed. A missing source or incomplete window must lower coverage and may require an `insufficient_evidence` result; no false precision or unsupported causation. Confidence is calibrated against reviewed examples, not treated as an objective probability from the model.

Signal assessment must not equate activity counts, hours, research, mentoring, planning or learning with productivity. Avoid employee ranking or performance surveillance; significant people-sensitive uses require an explicit policy and review. Recommendations are suggestions, not autonomous actions. Validate source IDs and authorisation deterministically before output; do not fabricate references.

## Report Types and Proposed Schema

Daily company brief, weekly company report, project intelligence, risk/blocker, management, special investigation and historical comparison are proposed types. The initial slice should produce a single scoped project-progress answer; add reports after evidence and access rules are validated.

Minimum report fields: `schema_version`, opaque `report_id`, `type`, `title`, organisation and access policy reference, reporting period with timezone, `generated_at`, `as_of`, executive summary, findings, progress, risks, trends, recommendations, confidence/rationale, coverage/omissions, evidence references, generator/model version, and lifecycle status. Fields must be filtered by authorised audience. Historical comparisons require matching authorised datasets, time windows, provenance and explicit gaps. References must resolve through OS access checks and may become unavailable later.

Store report metadata and permitted content in agent persistence, with secure indexed search and time-based history; recheck current audience and source permission on list, detail, search, export and notification. PDF export is optional later, generated with the same authorisation and deletion/retention guarantees; avoid permanent copies unless required. Revocation, OS deletion and retention policies cover reports, conversation text, checkpoints, caches, event payloads, backups and traces, with documented backup expiry and deletion limits.

## Evaluation and Safety

Build synthetic and reviewed datasets for project progress, stale records, conflicting sources, insufficient coverage, access revocation, prompt injection, minority/role visibility and non-delivery work. Measure citation validity, factual support, false risk alerts, omission, latency and cost. Human review is required for sensitive recommendations and all future action proposals. User-facing progress is high-level and sanitised; logs and tracing must not contain unrestricted company data or secrets.