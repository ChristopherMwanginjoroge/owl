# Nairobytes OS Integration Audit

Status: blocked on access to the OS repository. Only the agent repository is currently open in the workspace; no OS implementation, live API, database or credentials were inspected. The product capabilities in the brief are requirements, not verified implementation facts.

## Verified from the Agent Side

There is no OS client, event ingestion, company frontend, employee identity integration, resource-level authorisation, or OS data model in this repository. The existing activity-analysis API consumes caller-supplied data, and the server identity is configured once for all requests. The example CORS origin is a placeholder, not proof of an OS endpoint. See [Current Architecture Audit](CURRENT_ARCHITECTURE_AUDIT.md).

## What We Need to Inspect

Add the existing OS repository as a separate VS Code workspace folder: **File > Add Folder to Workspace**, then select its repository root. This does not merge repositories or copy either database. Alternatively provide a read-only repository path or accessible repository reference. Do not share keys, session cookies, production databases, or personal records.

Review read-only source and documentation for:

1. Backend framework, API routing, OpenAPI/versioning, pagination, filtering, errors, service identities, and deployment topology.
2. Authentication/session lifecycle; organisation/tenant identity; role, project membership, field-level permissions, revocation and authorization tests.
3. Project, milestone, task, standup, blocker, issue and report models; stable IDs, timestamps, histories, source references and deletion semantics.
4. Finance, personnel and executive data boundaries, including fields that must never be exported to a model provider.
5. Existing event, notification, webhook or transactional-outbox mechanisms, retries, ordering, delivery signatures and retention.
6. Frontend navigation, design conventions, existing chat or streaming patterns, report viewer, approvals and accessible UI components.
7. Test fixtures, synthetic records, development setup and expected rate/volume so contract and authorisation tests can be designed without production data.

## Questions to Resolve Together

- What operations can each role perform on each resource and field? Can the OS authorise an agent service on behalf of a user, including at a later time?
- Does the OS have multiple organisations, and which memberships and permissions can change after a report is generated?
- Is a server-to-server identity or token exchange available? How are credentials rotated and revoked?
- Can authorised reads expose versioned snapshots, stable references and provenance without leaking restricted fields?
- Which event delivery guarantees exist? Is an outbox or a polling/reconciliation fallback feasible?
- Who authorises company-wide scheduled investigations? What audience is allowed to see their findings?
- What are the data classification, retention, deletion, model-provider and LangSmith policies?

## Integration Opportunities and Constraints

Potential reuse of OS APIs, permission checks, event infrastructure, navigation, and notification components is **unverified**. Do not invent endpoint names or infer permission coverage from the brief. Contract examples elsewhere in this discovery are proposed, not OS capabilities. The OS remains the operational source of truth; the agent must not read its database directly. OS inspection and agreement on identity, data access, and retention are prerequisites for implementation.