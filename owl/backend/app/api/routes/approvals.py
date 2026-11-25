from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request, Response, status
from starlette.concurrency import run_in_threadpool

from app.core.agent_safety import (
    ApprovalConflictError,
    ExecutionNotFoundError,
)
from app.core.approval_service import (
    cancel_execution,
    get_approval_status,
    resolve_approval,
)
from app.core.agent_middleware import AgentExecutionLimitError
from app.schemas.approvals import (
    ApprovalExecutionStatus,
    ApprovalPendingResponse,
    ApprovalResolutionRequest,
)
from app.schemas.intelligence import IntelligenceReport

router = APIRouter(prefix="/api/v1/approvals", tags=["approvals"])
ExecutionPathId = Annotated[str, Path(pattern=r"^[a-f0-9]{32}$")]
ApprovalStatusResponse = ApprovalPendingResponse | ApprovalExecutionStatus
ResolutionResponse = IntelligenceReport | ApprovalPendingResponse | ApprovalExecutionStatus


def _context(request: Request):
    store = getattr(request.app.state, "memory_store", None)
    user_id = getattr(request.app.state, "memory_user_id", None)
    checkpointer = getattr(request.app.state, "agent_checkpointer", None)
    if store is None or checkpointer is None or not isinstance(user_id, str):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Approval service is unavailable.",
        )
    return store, checkpointer, user_id


def _service_error(error: Exception) -> None:
    if isinstance(error, ExecutionNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Execution was not found.") from None
    if isinstance(error, ApprovalConflictError):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None
    if isinstance(error, AgentExecutionLimitError):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(error)) from None
    if isinstance(error, ValueError):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    raise error


@router.get("/{execution_id}", response_model=ApprovalStatusResponse)
async def inspect_approval(execution_id: ExecutionPathId, request: Request):
    store, checkpointer, user_id = _context(request)
    try:
        result = await run_in_threadpool(get_approval_status, store, user_id, execution_id)
        if isinstance(result, ApprovalExecutionStatus) and result.status == "EXPIRED":
            await checkpointer.adelete_thread(execution_id)
        return result
    except (ExecutionNotFoundError, ApprovalConflictError, ValueError) as error:
        _service_error(error)


@router.post("/{execution_id}/resolve", response_model=ResolutionResponse)
async def decide_approval(
    execution_id: ExecutionPathId,
    resolution: ApprovalResolutionRequest,
    request: Request,
):
    store, checkpointer, user_id = _context(request)
    try:
        return await resolve_approval(
            store,
            checkpointer,
            user_id,
            execution_id,
            resolution,
        )
    except (ExecutionNotFoundError, ApprovalConflictError, AgentExecutionLimitError, ValueError) as error:
        _service_error(error)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Approval could not be completed safely.",
        ) from None


@router.post("/{execution_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_approval(execution_id: ExecutionPathId, request: Request) -> Response:
    store, checkpointer, user_id = _context(request)
    try:
        await cancel_execution(store, checkpointer, user_id, execution_id)
    except (ExecutionNotFoundError, ApprovalConflictError, ValueError) as error:
        _service_error(error)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
