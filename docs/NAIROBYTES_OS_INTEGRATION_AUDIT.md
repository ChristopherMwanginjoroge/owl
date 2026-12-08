# Nairobytes OS Integration Audit

Status: reviewed from source in the multi-root workspace. Live production services and credentials were not inspected or used.

## Verified OS Architecture

Nairobytes OS is a separate Python 3.13/FastAPI, SQLAlchemy/Alembic and React 19/Vite application. The backend exposes `/api/v2`, uses Argon2 passwords and database-backed session cookies, and applies role-based capabilities plus CSRF origin checks. Its documented default database is SQLite, but `DATABASE_URL` selects the SQLAlchemy database. It serves `web/dist` at `/app`, has a production Nginx example and systemd unit, and supports web/mobile clients.

Verified source areas include [OS main application](/Users/mac/os_nairobytes/os/api/main.py), [authentication dependencies](/Users/mac/os_nairobytes/os/api/deps.py), [RBAC](/Users/mac/os_nairobytes/os/api/services/rbac.py), [data scopes](/Users/mac/os_nairobytes/os/api/services/scope.py), [data API](/Users/mac/os_nairobytes/os/api/routers/kv.py), [project reports](/Users/mac/os_nairobytes/os/api/routers/project_reports.py), [issues](/Users/mac/os_nairobytes/os/api/routers/issues.py), [metrics](/Users/mac/os_nairobytes/os/api/routers/metrics.py), and [frontend navigation](/Users/mac/os_nairobytes/os/web/src/App.jsx).

## Identity and Permissions

The OS stores users, roles, role capabilities, active status, team and `dataScope` values of `all`, `team` or `own`. Sessions are 7-day records by default, identified by an HTTP-only `nsos2` cookie containing a random token while the database stores only its SHA-256 digest. `current_user` rejects missing, expired, revoked or inactive sessions. Password change and rate-limit services are also present.

Capability checks cover finance, execution, projects, standups, todos, people, partnerships, procurement, capital, data, management, issues and notifications. Project reports are visible to their author, project collaborators, or users with `view:all_issues`/`view:cto`. Issue visibility includes assigned recipients, open-help issues, the reporter, accepted help and company oversight; this is more specific than a role-only gate. Generic KV stores apply read/write capability pairs and additionally filter records by owner, assignee, collaborator, author or team for users outside `dataScope=all`.

## Operational Data Available for Read-Only Integration

The OS already exposes capability-filtered reads for:

- Projects, milestones, project updates, standups and todos through `/api/v2/kv/{store}`.
- Weekly project reports through `/api/v2/project-reports`.
- Issues, routed recipients, accepted help and resolution state through `/api/v2/issues`.
- Management overview and project/partnership summaries through `/api/v2/metrics/management-overview`.
- Delivery metrics through `/api/v2/metrics/delivery`.
- Company metrics through `/api/v2/metrics/company`, with finance details restricted to `view:finance` users and a limited company-status fallback for others.
- Alerts through `/api/v2/alerts`, filtered by finance, project and venture visibility.
- Notifications and read state through `/api/v2/notifications`.
- Authenticated user identity and effective capabilities through `/api/v2/auth/me`.

KV data is stored as JSON, with stable record IDs and field names varying by store. Project, milestone, update and standup records are currently shared by `filter_records` for some execution stores. Todos, finance and many other stores use owner/assignee/team/author-style filtering. The implementation and tests are the source of truth; generic listing must not be treated as universal access until it has passed a field-level audit.

The OS contains project-report SQL models, issue recipient and help models, task history, audit entries and notifications. It has notification sync and alert generation but no verified webhook, transactional outbox, Redis queue, scheduler, SSE stream or external event transport in source review. Nginx is reverse-proxy documentation, not an agent API contract.

## Agent Repository Interface Gap

The agent repository has no OS client and no existing endpoint for receiving a delegated OS identity. It is currently configured for one server-side identity, so it cannot safely accept OS cookie sessions or users directly. The agent must not forward or validate the `nsos2` cookie itself. A separate OS gateway and service-to-service delegation contract are required.

## Integration Boundary Decision

For the smallest useful slice, the OS backend should remain the authentication and permission broker. It should create a short-lived signed agent request containing the OS user ID, organisation/tenant if introduced, current role/capability snapshot or delegated scope, purpose and expiry. The agent should verify the OS issuer/audience/signature and receive only already-authorised source snapshots or use a secure OS read gateway. It must recheck permission-sensitive project/report access before returning or continuing a job.

Do not implement a service account that bypasses `dataScope`, project membership or issue visibility. Do not directly connect the agent to the OS SQLite database. Do not expose agent routes to browsers or mobile clients before OS gateway authentication exists. OS cookie sessions should not be copied into agent queues or LangGraph checkpoints.

## Remaining Questions

- Does production use one organisation or introduce tenants before release; what identifiers are authoritative?
- Is token exchange, mutual TLS or signed service calls available or must it be designed?
- Which OS endpoints can be used as a source contract, and can they produce stable versions, periods and pagination rather than mutable generic snapshots?
- How should project collaborator, team and `dataScope=own/team` filtering be mirrored or delegated for data fetched asynchronously?
- Is `view:management`, `view:cto` or `view:all_issues` sufficient for company-wide agent results; what fields remain restricted?
- How are permissions revoked for an already-running investigation or report, and how soon must derived output be revoked?
- Are notifications and alerts sufficient for continuous observation, or will an OS outbox/webhook be added?
- What finance, executive and employee-sensitive data is forbidden from model-provider transmission or LangSmith traces?
- What live deployment PostgreSQL/SQLite, retention and backup behavior applies; is OS scheduled data refresh required?

## Verification Completed

- OS backend test suite: 32 tests passed in 56.93 seconds.
- OS frontend test suite: 14 tests passed in 9.73 seconds.
- The source review found no direct agent integration, event transport or SSE implementation.
- No OS database, credentials or production service were read.

## Recommendation

Implement a read-only OS gateway in the OS repository later, while keeping agent code independently deployable. The gateway should expose only the project, project-report, issue, milestone/update/standup, metric and alert data needed for the first authorised question. The agent backend should receive a scoped principal and source snapshot contract, store its own derived state, and never receive broad OS database credentials or session tokens.