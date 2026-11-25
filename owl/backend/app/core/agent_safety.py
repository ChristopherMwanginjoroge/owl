import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.agent_policy import APPROVAL_TTL_SECONDS
from app.core.memory_service import memory_namespace
from app.core.sqlite_store import SQLiteStore

EXECUTION_NAMESPACE = "executions"
AUDIT_NAMESPACE = "audit"
RESOLUTION_LEASE_SECONDS = 180


class ApprovalConflictError(ValueError):
    """Raised when an approval is expired, already resolved, or being resolved differently."""


class ExecutionNotFoundError(LookupError):
    """Raised when an execution is absent from the trusted user's namespace."""


def _timestamp() -> datetime:
    return datetime.now(timezone.utc)


def _namespace(user_id: str, section: str) -> tuple[str, ...]:
    return (*memory_namespace(user_id), section)


def write_audit_event(
    store: SQLiteStore,
    user_id: str,
    execution_id: str,
    event: str,
    *,
    tool_call_id: str | None = None,
    tool_name: str | None = None,
    decision: str | None = None,
    executed: bool | None = None,
    summary: str | None = None,
) -> None:
    identity = "|".join((execution_id, tool_call_id or "", event))
    event_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
    payload = {
        "execution_id": execution_id,
        "event": event,
        "tool_call_id": tool_call_id,
        "tool_name": tool_name,
        "decision": decision,
        "executed": executed,
        "summary": summary,
        "timestamp": _timestamp().isoformat(),
    }
    store.put(_namespace(user_id, AUDIT_NAMESPACE), event_id, payload)


def create_execution(
    store: SQLiteStore,
    user_id: str,
    execution_id: str,
) -> None:
    now = _timestamp()
    store.put(
        _namespace(user_id, EXECUTION_NAMESPACE),
        execution_id,
        {
            "execution_id": execution_id,
            "status": "RUNNING",
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
            "expires_at": None,
            "approval": None,
            "report": None,
            "resolution": None,
        },
    )
    write_audit_event(store, user_id, execution_id, "EXECUTION_STARTED")


def get_execution(
    store: SQLiteStore,
    user_id: str,
    execution_id: str,
) -> dict[str, Any] | None:
    item = store.get(_namespace(user_id, EXECUTION_NAMESPACE), execution_id)
    return dict(item.value) if item else None


def update_execution(
    store: SQLiteStore,
    user_id: str,
    execution_id: str,
    *,
    status: str,
    report: dict[str, Any] | None = None,
    approval: dict[str, Any] | None = None,
    resolution: dict[str, Any] | None = None,
) -> dict[str, Any]:
    updated: dict[str, Any] | None = None

    def apply(current: dict[str, Any] | None) -> dict[str, Any] | None:
        nonlocal updated
        if current is None:
            return None
        current.update({"status": status, "updated_at": _timestamp().isoformat()})
        if report is not None:
            current["report"] = report
        if approval is not None:
            current["approval"] = approval
            current["expires_at"] = (
                _timestamp() + timedelta(seconds=APPROVAL_TTL_SECONDS)
            ).isoformat()
        if resolution is not None:
            current["resolution"] = resolution
        updated = current
        return current

    store.atomic_update(_namespace(user_id, EXECUTION_NAMESPACE), execution_id, apply)
    if updated is None:
        raise ExecutionNotFoundError("Execution was not found.")
    return updated


def claim_approval_resolution(
    store: SQLiteStore,
    user_id: str,
    execution_id: str,
    *,
    decision: str,
    request_hash: str,
) -> tuple[dict[str, Any], bool]:
    """Claim a pending execution once; same-decision retries are idempotent."""
    outcome: dict[str, Any] | None = None
    retry = False

    def apply(current: dict[str, Any] | None) -> dict[str, Any] | None:
        nonlocal outcome, retry
        if current is None:
            return None
        if current.get("status") == "RESOLVING":
            resolution = current.get("resolution") or {}
            if resolution.get("request_hash") != request_hash:
                raise ApprovalConflictError("A different approval decision is already being processed.")
            started_at = resolution.get("started_at")
            try:
                lease_is_active = (
                    isinstance(started_at, str)
                    and datetime.fromisoformat(started_at)
                    > _timestamp() - timedelta(seconds=RESOLUTION_LEASE_SECONDS)
                )
            except ValueError:
                lease_is_active = False
            if lease_is_active:
                raise ApprovalConflictError("This approval decision is already being processed.")
            retry = True
        elif current.get("status") != "PENDING_APPROVAL":
            raise ApprovalConflictError("This execution no longer has a pending approval.")
        elif approval_is_expired(current):
            current.update({"status": "EXPIRED", "updated_at": _timestamp().isoformat()})
            outcome = current
            return current
        if approval_is_expired(current):
            current.update({"status": "EXPIRED", "updated_at": _timestamp().isoformat()})
            outcome = current
            return current
        current.update(
            {
                "status": "RESOLVING",
                "updated_at": _timestamp().isoformat(),
                "resolution": {
                    "decision": decision,
                    "request_hash": request_hash,
                    "started_at": _timestamp().isoformat(),
                },
            }
        )
        outcome = current
        return current

    store.atomic_update(_namespace(user_id, EXECUTION_NAMESPACE), execution_id, apply)
    if outcome is None:
        raise ExecutionNotFoundError("Execution was not found.")
    if outcome.get("status") == "EXPIRED":
        write_audit_event(store, user_id, execution_id, "APPROVAL_EXPIRED", decision=decision)
        raise ApprovalConflictError("Approval expired; the tool was not executed.")
    return outcome, retry


def claim_execution_cancellation(
    store: SQLiteStore,
    user_id: str,
    execution_id: str,
) -> None:
    def apply(current: dict[str, Any] | None) -> dict[str, Any] | None:
        if current is None:
            raise ExecutionNotFoundError("Execution was not found.")
        if current.get("status") != "PENDING_APPROVAL":
            raise ApprovalConflictError("Only pending approvals can be cancelled.")
        current.update({"status": "CANCELLED", "updated_at": _timestamp().isoformat()})
        return current

    store.atomic_update(_namespace(user_id, EXECUTION_NAMESPACE), execution_id, apply)


def record_pending_approval(
    store: SQLiteStore,
    user_id: str,
    execution_id: str,
    interrupt_id: str,
    tool_call_id: str,
    tool_name: str,
    args: dict[str, Any],
    description: str,
) -> dict[str, Any]:
    allowed = get_execution(store, user_id, execution_id)
    if allowed is None:
        raise LookupError("Execution was not found.")
    approval = {
        "interrupt_id": interrupt_id,
        "tool_call_id": tool_call_id,
        "tool_name": tool_name,
        "args": args,
        "description": description,
    }
    execution = update_execution(
        store,
        user_id,
        execution_id,
        status="PENDING_APPROVAL",
        approval=approval,
    )
    write_audit_event(
        store,
        user_id,
        execution_id,
        "PENDING_APPROVAL",
        tool_call_id=tool_call_id,
        tool_name=tool_name,
        summary=description[:240],
    )
    return execution


def approval_is_expired(execution: dict[str, Any]) -> bool:
    expires_at = execution.get("expires_at")
    if not isinstance(expires_at, str):
        return False
    try:
        return datetime.fromisoformat(expires_at) <= _timestamp()
    except ValueError:
        return True


def audit_events(store: SQLiteStore, user_id: str, execution_id: str) -> list[dict[str, Any]]:
    items = store.search(_namespace(user_id, AUDIT_NAMESPACE), limit=1000)
    events = [dict(item.value) for item in items if item.value.get("execution_id") == execution_id]
    return sorted(events, key=lambda event: event.get("timestamp", ""))
