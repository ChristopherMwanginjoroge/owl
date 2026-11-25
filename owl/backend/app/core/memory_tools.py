from uuid import NAMESPACE_URL, uuid5

from langchain_core.tools import BaseTool, tool
from langchain.tools import ToolRuntime

from app.core.memory_service import save_approved_memory_from_agent
from app.core.sqlite_store import SQLiteStore
from app.schemas.memory import MemoryCandidateCreate, MemoryCategory, MemorySource


def create_approved_memory_tool(
    store: SQLiteStore,
    trusted_user_id: str,
    execution_id: str,
) -> BaseTool:
    """Create the only agent memory-write tool; the graph gates it with native HITL."""

    @tool
    def save_approved_memory(
        category: MemoryCategory,
        content: str,
        confidence: float = 0.8,
        runtime: ToolRuntime = None,
    ) -> dict[str, str | bool]:
        """Save a user-approved personal context item after the approval interrupt."""
        tool_call_id = runtime.tool_call_id if runtime is not None else None
        if not tool_call_id:
            raise ValueError("An approved memory write requires a graph tool-call ID.")
        memory_id = uuid5(NAMESPACE_URL, f"{execution_id}:{tool_call_id}").hex
        record = save_approved_memory_from_agent(
            store,
            trusted_user_id,
            memory_id,
            MemoryCandidateCreate(
                category=category,
                content=content,
                confidence=confidence,
                source=MemorySource.AGENT_PROPOSAL,
            ),
        )
        return {
            "memory_id": record.id,
            "status": "approved_and_saved",
            "approved": True,
        }

    return save_approved_memory
