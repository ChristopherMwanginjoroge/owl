# Company Intelligence Vision

Status: discovery proposal, with Nairobytes OS source now available for review. No integration code or schema is implemented.

## Purpose

Help employees understand company operations through evidence-backed questions, investigations, and reports inside Nairobytes OS. This is an intelligence layer, not a second system for managing projects, people, finance, or tasks. Nairobytes OS remains the operational source of truth.

## Users and Use Cases

- Employees ask questions and follow-ups about the records they can access.
- Project owners inspect progress, dependencies, and blockers within their scope.
- Management reviews authorised cross-project developments, risks, and trends.
- Finance and executive audiences access sensitive intelligence only when explicitly permitted by the OS.

Initial value: answer a narrow project-progress question using a small authorised set of actual OS records and cite their source and reporting period. Later capabilities include daily briefs, weekly comparisons, project and risk reports, and notifications for justified findings.

## Principles

- Evidence over plausible narrative: cite accessible source records and show coverage, timestamps, uncertainty, and conflicting evidence.
- Respect authorisation on retrieval and on every later access to conversations, reports, and citations. Deny when scope cannot be verified.
- Treat research, planning, learning, mentoring, and exploration as potentially valuable. Missing delivery outcomes alone do not prove waste or poor performance.
- Minimise copied data, restrict retention, and do not infer diagnoses or rank employees based on incomplete information.
- Use separate service ownership, databases, deployments, and credentials. Do not query the OS database directly.
- Read-only integration first. No autonomous modification of operational records, finances, or personnel decisions.
- Show findings, evidence, confidence, and safe progress, not private chain-of-thought or raw tool state.

## Boundaries

OS owns the employee interface, login, operational records, and authoritative access decisions. The agent owns investigations, derived intelligence, and its own execution and report data, subject to OS access checks. Persistent conversations, events, schedules, company reports, and OS integration do not yet exist in the agent.

See [Target Architecture](TARGET_ARCHITECTURE.md) and [OS Integration Audit](NAIROBYTES_OS_INTEGRATION_AUDIT.md).