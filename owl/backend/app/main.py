from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI

from app.api.routes import router
from app.core.config import (
    configure_environment,
    get_memory_database_path,
    get_trusted_memory_user_id,
)
from app.core.sqlite_store import SQLiteStore

configure_environment()


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    user_id = get_trusted_memory_user_id()
    store = SQLiteStore(get_memory_database_path())
    application.state.memory_store = store
    application.state.memory_user_id = user_id
    try:
        yield
    finally:
        store.close()


app = FastAPI(
    title="Personal Signal Intelligence API",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(router)