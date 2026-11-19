from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/")
def api_information() -> dict[str, str]:
    return {
        "name": "Personal Signal Intelligence API",
        "version": "0.1.0",
        "status": "running",
    }