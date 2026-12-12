import hmac
import os

from fastapi import APIRouter, Header, HTTPException, status

from app.core.project_intelligence import build_project_intelligence_report
from app.core.model import ModelConfigurationError
from app.schemas.project_intelligence import (
    ProjectIntelligenceReport,
    ProjectIntelligenceRequest,
)

router = APIRouter(prefix="/api/v1/intelligence", tags=["intelligence"])


@router.post("/projects/analyze", response_model=ProjectIntelligenceReport)
async def analyze_project(
    request: ProjectIntelligenceRequest,
    x_agent_service_key: str | None = Header(default=None),
) -> ProjectIntelligenceReport:
    configured_key = os.getenv("AGENT_SERVICE_API_KEY", "").strip()
    if not configured_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Project intelligence service authentication is not configured.",
        )
    supplied_key = x_agent_service_key or ""
    if not hmac.compare_digest(configured_key, supplied_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication failed.",
        )
    try:
        return await build_project_intelligence_report(request)
    except ModelConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Project intelligence model is not configured.",
        ) from None
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Project intelligence provider failed to return a valid report.",
        ) from None
