from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

router = APIRouter()


@router.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def readiness_check(request: Request):
    store = getattr(request.app.state, "memory_store", None)
    checkpointer = getattr(request.app.state, "agent_checkpointer", None)
    user_id = getattr(request.app.state, "memory_user_id", None)
    if store is None or checkpointer is None or not isinstance(user_id, str):
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "dependencies": ["agent_runtime"]},
        )
    return {"status": "ready", "dependencies": ["agent_runtime", "memory_store", "checkpointer"]}


@router.get("/")
def api_information() -> dict[str, str]:
    return {
        "name": "Personal Signal Intelligence API",
        "version": "0.1.0",
        "status": "running",
    }