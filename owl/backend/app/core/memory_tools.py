from langchain_core.tools import BaseTool, tool

from app.core.memory_service import create_candidate
from app.core.sqlite_store import SQLiteStore
from app.schemas.memory import MemoryCandidateCreate, MemoryCategory, MemorySource


def create_memory_candidate_tool(store: SQLiteStore, trusted_user_id: str) -> BaseTool:
    """Create a tool that can propose pending memory but cannot approve or update it."""

    @tool
    def propose_memory_candidate(
        category: MemoryCategory,
        content: str,
        confidence: float = 0.8,
    ) -> dict[str, str | bool]:
        """Propose concise user context for approval; this does not save an approved memory."""
        candidate = create_candidate(
            store,
            trusted_user_id,
            MemoryCandidateCreate(
                category=category,
                content=content,
                source=MemorySource.AGENT_PROPOSAL,
                confidence=confidence,
            ),
        )
        return {
            "candidate_id": candidate.id,
            "status": "pending",
            "requires_user_approval": True,
        }

    return propose_memory_candidate
