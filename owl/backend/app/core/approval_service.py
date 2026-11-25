import hashlib
import asyncio
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command

from app.agents.observer import _invoke_analysis, create_observer_agent
from app.core.agent_middleware import AgentExecutionLimitError
from app.core.agent_policy import MAX_EXECUTION_SECONDS
from app.core.agent_safety import (
    ApprovalConflictError,
    ExecutionNotFoundError,
    approval_is_expired,
    claim_approval_resolution,
    claim_execution_cancellation,
    create_execution,
    get_execution,
    record_pending_approval,
    update_execution,
    write_audit_event,
)
from app.core.memory_service import memory_namespace
from app.core.sqlite_store import SQLiteStore
from app.schemas.approvals import (
    ApprovalExecutionStatus,
    ApprovalPendingResponse,
    ApprovalProposal,
    ApprovalResolutionRequest,
)
from app.schemas.intelligence import ActivityInput, IntelligenceReport
from app.schemas.memory import MemoryCandidateCreate, MemoryCategory


def _graph_config(execution_id: str) -> dict[str, Any]:
    return {
        "configurable": {"thread_id": execution_id},
        "recursion_limit": 120,
    }


def _agent_for_execution(
    store: SQLiteStore,
    checkpointer: BaseCheckpointSaver,
    user_id: str,
    execution: dict[str, Any],
    execution_id: str,
):
    return create_observer_agent(
        bool(execution.get("complex_analysis")),
        store,
        user_id,
        checkpointer,
        execution_id,
    )


def _interrupt_records(snapshot: Any) -> list[Any]:
    return [interrupt for task in snapshot.tasks for interrupt in task.interrupts]


def _proposal_from_interrupt(interrupt: Any) -> ApprovalProposal:
    value = interrupt.value
    if not isinstance(value, dict) or value.get("type") != "tool_approval":
        raise ValueError(
            f"Unexpected approval interrupt payload: type={type(value).__name__}, "
            f"keys={sorted(value) if isinstance(value, dict) else 'n/a'}."
        )
    if value.get("name") != "save_approved_memory":
        raise ValueError("An unrecognized action requested approval.")
    args = value.get("args")
    if not isinstance(args, dict):
        raise ValueError("Approval tool arguments are invalid.")
    return ApprovalProposal(
        tool_name=value["name"],
        category=args.get("category"),
        content=args.get("content", ""),
        confidence=args.get("confidence", 0.8),
        tool_call_id=value.get("tool_call_id", ""),
        description=value.get("description", "Review this proposed memory action."),
    )


def _pending_response(execution_id: str, execution: dict[str, Any]) -> ApprovalPendingResponse:
    if not isinstance(execution.get("approval"), dict):
        raise ValueError("Pending approval metadata is unavailable.")
    approval = execution["approval"]
    proposal = ApprovalProposal(
        tool_name=approval["tool_name"],
        category=approval["args"].get("category"),
        content=approval["args"].get("content", ""),
        confidence=approval["args"].get("confidence", 0.8),
        tool_call_id=approval["tool_call_id"],
        description=approval.get("description", "Review this proposed memory action."),
    )
    return ApprovalPendingResponse(
        execution_id=execution_id,
        expires_at=execution["expires_at"],
        approval=proposal,
    )


async def start_analysis_execution(
    activities: list[ActivityInput],
    user_goals: list[str] | None,
    *,
    store: SQLiteStore,
    checkpointer: BaseCheckpointSaver,
    trusted_user_id: str,
) -> IntelligenceReport | ApprovalPendingResponse:
    execution_id = uuid4().hex
    complex_analysis = len(activities) >= 4
    create_execution(store, trusted_user_id, execution_id)
    store.atomic_update(
        (*memory_namespace(trusted_user_id), "executions"),
        execution_id,
        lambda record: {**(record or {}), "complex_analysis": complex_analysis},
    )
    try:
        try:
            async with asyncio.timeout(MAX_EXECUTION_SECONDS):
                report, state = await _invoke_analysis(
                    activities,
                    user_goals,
                    memory_store=store,
                    trusted_user_id=trusted_user_id,
                    checkpointer=checkpointer,
                    execution_id=execution_id,
                )
        except TimeoutError as error:
            raise AgentExecutionLimitError("Execution time limit reached.") from error
        interrupts = state.get("_pending_interrupts", [])
        if interrupts:
            if len(interrupts) != 1:
                raise ValueError("This execution requested an unsupported number of approvals.")
            interrupt = interrupts[0]
            proposal = _proposal_from_interrupt(interrupt)
            action = {
                "interrupt_id": interrupt.id,
                "tool_call_id": proposal.tool_call_id,
                "tool_name": proposal.tool_name,
                "args": {
                    "category": proposal.category.value,
                    "content": proposal.content,
                    "confidence": proposal.confidence,
                },
                "description": interrupt.value.get("description", "Review proposed memory."),
            }
            pending = record_pending_approval(
                store,
                trusted_user_id,
                execution_id,
                action["interrupt_id"],
                action["tool_call_id"],
                action["tool_name"],
                action["args"],
                action["description"],
            )
            return _pending_response(execution_id, pending)
        if report is None:
            raise ValueError("Analysis completed without a report.")
        update_execution(
            store,
            trusted_user_id,
            execution_id,
            status="COMPLETED",
            report=report.model_dump(mode="json"),
        )
        write_audit_event(store, trusted_user_id, execution_id, "EXECUTION_COMPLETED")
        return report
    except Exception as error:
        update_execution(store, trusted_user_id, execution_id, status="FAILED")
        write_audit_event(
            store,
            trusted_user_id,
            execution_id,
            "EXECUTION_LIMIT_REACHED" if isinstance(error, AgentExecutionLimitError) else "EXECUTION_FAILED",
        )
        raise


def get_approval_status(
    store: SQLiteStore,
    user_id: str,
    execution_id: str,
) -> ApprovalPendingResponse | ApprovalExecutionStatus:
    execution = get_execution(store, user_id, execution_id)
    if execution is None:
        raise ExecutionNotFoundError("Execution was not found.")
    if execution.get("status") == "PENDING_APPROVAL" and approval_is_expired(execution):
        execution = update_execution(store, user_id, execution_id, status="EXPIRED")
        write_audit_event(store, user_id, execution_id, "APPROVAL_EXPIRED")
    if execution.get("status") == "PENDING_APPROVAL":
        return _pending_response(execution_id, execution)
    report_data = execution.get("report")
    return ApprovalExecutionStatus(
        execution_id=execution_id,
        status=execution["status"],
        created_at=execution["created_at"],
        updated_at=execution["updated_at"],
        expires_at=execution.get("expires_at"),
        report=IntelligenceReport.model_validate(report_data) if report_data else None,
    )


def _decision_payload(
    request: ApprovalResolutionRequest,
    approval: dict[str, Any],
) -> tuple[dict[str, Any], str]:
    original_args = dict(approval["args"])
    if request.decision == "approve":
        payload = {"type": "approve"}
    elif request.decision == "reject":
        payload = {"type": "reject"}
        if request.message:
            payload["message"] = request.message
    else:
        edited_args = {
            **original_args,
            **(
                {"category": request.edited_category.value}
                if request.edited_category is not None
                else {}
            ),
            **(
                {"content": request.edited_content}
                if request.edited_content is not None
                else {}
            ),
            **(
                {"confidence": request.edited_confidence}
                if request.edited_confidence is not None
                else {}
            ),
        }
        candidate = MemoryCandidateCreate(
            category=MemoryCategory(edited_args["category"]),
            content=edited_args["content"],
            confidence=edited_args["confidence"],
        )
        payload = {
            "type": "edit",
            "edited_action": {
                "name": "save_approved_memory",
                "args": {
                    "category": candidate.category.value,
                    "content": candidate.content,
                    "confidence": candidate.confidence,
                },
            },
        }
    digest = hashlib.sha256(repr(sorted(payload.items())).encode("utf-8")).hexdigest()
    return payload, digest


async def resolve_approval(
    store: SQLiteStore,
    checkpointer: BaseCheckpointSaver,
    user_id: str,
    execution_id: str,
    request: ApprovalResolutionRequest,
) -> IntelligenceReport | ApprovalPendingResponse | ApprovalExecutionStatus:
    execution = get_execution(store, user_id, execution_id)
    if execution is None:
        raise ExecutionNotFoundError("Execution was not found.")
    if execution.get("status") == "COMPLETED" and execution.get("report"):
        return IntelligenceReport.model_validate(execution["report"])
    approval = execution.get("approval")
    if not isinstance(approval, dict):
        raise ApprovalConflictError("This execution has no pending approval.")
    payload, request_hash = _decision_payload(request, approval)
    try:
        claimed, retry = claim_approval_resolution(
            store,
            user_id,
            execution_id,
            decision=request.decision,
            request_hash=request_hash,
        )
    except ApprovalConflictError:
        latest_execution = get_execution(store, user_id, execution_id)
        if latest_execution is not None and latest_execution.get("status") == "EXPIRED":
            await checkpointer.adelete_thread(execution_id)
        raise
    if not retry:
        write_audit_event(
            store,
            user_id,
            execution_id,
            f"APPROVAL_{request.decision.upper()}",
            tool_call_id=approval["tool_call_id"],
            tool_name=approval["tool_name"],
            decision=request.decision,
            executed=None if request.decision in {"approve", "edit"} else False,
            summary="Human decision recorded; arguments omitted from audit.",
        )

    agent = _agent_for_execution(store, checkpointer, user_id, claimed, execution_id)
    config = _graph_config(execution_id)
    snapshot = await agent.aget_state(config)
    interrupts = _interrupt_records(snapshot)
    matching = [item for item in interrupts if item.id == approval["interrupt_id"]]
    if matching:
        try:
            async with asyncio.timeout(MAX_EXECUTION_SECONDS):
                result = await agent.ainvoke(
                    Command(resume={approval["interrupt_id"]: payload}), config=config
                )
            new_snapshot = await agent.aget_state(config)
            if _interrupt_records(new_snapshot):
                raise ApprovalConflictError("Execution paused for an unexpected additional approval.")
            report = IntelligenceReport.model_validate(result["structured_response"])
            terminal_status = "REJECTED" if request.decision == "reject" else "COMPLETED"
            update_execution(
                store,
                user_id,
                execution_id,
                status=terminal_status,
                report=report.model_dump(mode="json"),
            )
            write_audit_event(store, user_id, execution_id, "EXECUTION_COMPLETED")
            return report
        except TimeoutError as error:
            update_execution(store, user_id, execution_id, status="FAILED")
            write_audit_event(
                store,
                user_id,
                execution_id,
                "EXECUTION_LIMIT_REACHED",
                tool_call_id=approval.get("tool_call_id"),
                tool_name=approval.get("tool_name"),
                decision=request.decision,
                executed=False,
            )
            raise AgentExecutionLimitError("Execution time limit reached during approval resume.") from error
        except Exception:
            update_execution(store, user_id, execution_id, status="FAILED")
            write_audit_event(
                store,
                user_id,
                execution_id,
                "EXECUTION_FAILED",
                tool_call_id=approval.get("tool_call_id"),
                tool_name=approval.get("tool_name"),
                decision=request.decision,
                executed=False,
            )
            raise

    latest = await agent.aget_state(config)
    if latest.values.get("structured_response"):
        report = IntelligenceReport.model_validate(latest.values["structured_response"])
        update_execution(
            store,
            user_id,
            execution_id,
            status="COMPLETED",
            report=report.model_dump(mode="json"),
        )
        return report
    raise ApprovalConflictError("Approval checkpoint is no longer resumable.")


async def cancel_execution(
    store: SQLiteStore,
    checkpointer: BaseCheckpointSaver,
    user_id: str,
    execution_id: str,
) -> None:
    execution = get_execution(store, user_id, execution_id)
    if execution is None:
        raise ExecutionNotFoundError("Execution was not found.")
    claim_execution_cancellation(store, user_id, execution_id)
    await checkpointer.adelete_thread(execution_id)
    write_audit_event(store, user_id, execution_id, "APPROVAL_CANCELLED")
