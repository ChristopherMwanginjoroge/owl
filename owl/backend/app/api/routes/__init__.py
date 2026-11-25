from fastapi import APIRouter

from app.api.routes.activities import router as activities_router
from app.api.routes.approvals import router as approvals_router
from app.api.routes.memory import router as memory_router
from app.api.routes.system import router as system_router

router = APIRouter()
router.include_router(system_router)
router.include_router(activities_router)
router.include_router(memory_router)
router.include_router(approvals_router)