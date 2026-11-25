import logging

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.core.approval_service import start_analysis_execution
from app.core.agent_middleware import AgentExecutionLimitError
from app.core.model import ModelConfigurationError
from app.schemas.approvals import ApprovalPendingResponse
from app.schemas.intelligence import ActivityAnalysisRequest, IntelligenceReport

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/activities", tags=["activities"])


@router.post(
    "/analyze",
    response_model=IntelligenceReport | ApprovalPendingResponse,
    responses={202: {"model": ApprovalPendingResponse, "description": "Analysis is waiting for explicit approval."}},
)
async def analyze_daily_activities(
    request: ActivityAnalysisRequest, http_request: Request, response: Response
) -> IntelligenceReport | ApprovalPendingResponse:
    memory_store = getattr(http_request.app.state, "memory_store", None)
    trusted_user_id = getattr(http_request.app.state, "memory_user_id", None)
    checkpointer = getattr(http_request.app.state, "agent_checkpointer", None)
    if memory_store is None or checkpointer is None or not isinstance(trusted_user_id, str):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Activity analysis is not configured.",
        )
    try:
        result = await start_analysis_execution(
            request.activities,
            request.user_goals,
            store=memory_store,
            checkpointer=checkpointer,
            trusted_user_id=trusted_user_id,
        )
        if isinstance(result, ApprovalPendingResponse):
            response.status_code = status.HTTP_202_ACCEPTED
        return result
    except ModelConfigurationError as error:
        logger.warning("Observer model configuration is unavailable: %s", error)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Activity analysis is not configured. Set the required model environment variables.",
        ) from None
    except AgentExecutionLimitError as error:
        logger.warning("Observer execution limit reached: %s", error)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Analysis exceeded a configured execution limit. Retry with a smaller request.",
        ) from None
    except Exception:
        logger.exception("Observer activity analysis failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Activity analysis provider failed to return a valid report.",
        ) from None