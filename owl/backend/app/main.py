from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
import os
import aiosqlite

from fastapi import FastAPI

from app.api.routes import router
from app.core.config import (
    configure_environment,
    get_checkpoint_database_path,
    get_memory_database_path,
    get_trusted_memory_user_id,
)
from app.agents.observer import create_observer_agent
from app.core.sqlite_store import SQLiteStore
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from app.schemas.intelligence import (
    ActivityAssessment,
    ActivityClassification,
    IntelligenceReport,
)

configure_environment()


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    user_id = get_trusted_memory_user_id()
    store = SQLiteStore(get_memory_database_path())
    checkpoint_path = get_checkpoint_database_path()
    checkpoint_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    async with aiosqlite.connect(str(checkpoint_path)) as checkpoint_connection:
        checkpointer = AsyncSqliteSaver(
            checkpoint_connection,
            serde=JsonPlusSerializer(
                allowed_msgpack_modules=[
                    IntelligenceReport,
                    ActivityAssessment,
                    ActivityClassification,
                ]
            ),
        )
        await checkpointer.setup()
        if checkpoint_path.exists():
            os.chmod(checkpoint_path, 0o600)
        application.state.memory_store = store
        application.state.memory_user_id = user_id
        application.state.agent_checkpointer = checkpointer
        try:
            yield
        finally:
            create_observer_agent.cache_clear()
            store.close()


app = FastAPI(
    title="Personal Signal Intelligence API",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(router)