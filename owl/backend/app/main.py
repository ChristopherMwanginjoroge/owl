from fastapi import FastAPI

from app.api.routes import router
from app.core.config import configure_environment

configure_environment()

app = FastAPI(
    title="Personal Signal Intelligence API",
    version="0.1.0",
)

app.include_router(router)