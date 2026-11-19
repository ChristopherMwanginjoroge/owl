import logging

from fastapi import APIRouter, HTTPException, status

from app.agents.observer import analyze_activities
from app.core.model import ModelConfigurationError
from app.schemas.intelligence import ActivityAnalysisRequest, IntelligenceReport

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/activities", tags=["activities"])


@router.post("/analyze", response_model=IntelligenceReport)
async def analyze_daily_activities(
    request: ActivityAnalysisRequest,
) -> IntelligenceReport:
    try:
        return await analyze_activities(request.activities, request.user_goals)
    except ModelConfigurationError as error:
        logger.warning("Observer model configuration is unavailable: %s", error)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Activity analysis is not configured. Set the required model environment variables.",
        ) from None
    except Exception:
        logger.exception("Observer activity analysis failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Activity analysis provider failed to return a valid report.",
        ) from None