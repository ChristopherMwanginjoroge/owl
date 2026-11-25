from enum import StrEnum
from typing import Final


class ToolCategory(StrEnum):
    READ_ONLY = "read_only"
    WORKING_STATE = "working_state"
    PENDING_MEMORY = "pending_memory"
    APPROVAL_GATED = "approval_gated"
    DELEGATION = "delegation"


TOOL_CATEGORIES: Final[dict[str, ToolCategory]] = {
    "calculate_activity_metrics": ToolCategory.READ_ONLY,
    "read_file": ToolCategory.READ_ONLY,
    "ls": ToolCategory.READ_ONLY,
    "glob": ToolCategory.READ_ONLY,
    "grep": ToolCategory.READ_ONLY,
    "write_todos": ToolCategory.WORKING_STATE,
    "write_file": ToolCategory.WORKING_STATE,
    "edit_file": ToolCategory.WORKING_STATE,
    "task": ToolCategory.DELEGATION,
    "save_approved_memory": ToolCategory.APPROVAL_GATED,
}

PROHIBITED_TOOLS: Final[frozenset[str]] = frozenset(
    {"execute", "delete", "propose_memory_candidate", "update_memory", "clear_memories"}
)

APPROVAL_TOOL_DECISIONS: Final[dict[str, tuple[str, ...]]] = {
    "save_approved_memory": ("approve", "edit", "reject"),
}

ALLOWED_WORKSPACE_WRITES: Final[frozenset[str]] = frozenset(
    {
        "/workspace/analysis/activity-analysis.json",
        "/workspace/reports/intelligence-report.json",
    }
)

APPROVAL_TTL_SECONDS: Final[int] = 30 * 60
MAX_MODEL_STEPS: Final[int] = 32
MAX_TOOL_CALLS: Final[int] = 64
MAX_IDENTICAL_TOOL_CALLS: Final[int] = 3
MAX_MODEL_OUTPUT_CHARACTERS: Final[int] = 32_000
MAX_TASK_CALLS: Final[int] = 2
GRAPH_RECURSION_LIMIT: Final[int] = 120
MAX_EXECUTION_SECONDS: Final[int] = 120


def policy_category(tool_name: str) -> ToolCategory | None:
    if tool_name in PROHIBITED_TOOLS:
        return None
    return TOOL_CATEGORIES.get(tool_name)
