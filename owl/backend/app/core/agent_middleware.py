import hashlib
import json
from pathlib import PurePosixPath
from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.errors import GraphInterrupt
from langgraph.runtime import Runtime
from langgraph.types import Command
from pydantic import BaseModel

from app.core.agent_policy import (
    ALLOWED_WORKSPACE_WRITES,
    GRAPH_RECURSION_LIMIT,
    MAX_IDENTICAL_TOOL_CALLS,
    MAX_MODEL_OUTPUT_CHARACTERS,
    MAX_MODEL_STEPS,
    MAX_TASK_CALLS,
    MAX_TOOL_CALLS,
    PROHIBITED_TOOLS,
    TOOL_CATEGORIES,
    ToolCategory,
    policy_category,
)
from app.core.agent_safety import write_audit_event
from app.core.sqlite_store import SQLiteStore


class AgentExecutionLimitError(RuntimeError):
    """Raised when a configured model or tool execution bound is exceeded."""


def _short_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, default=str, ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def _safe_summary(tool_name: str, args: dict[str, Any]) -> str | None:
    if tool_name in {"read_file", "write_file", "edit_file", "ls", "glob", "grep"}:
        path = args.get("file_path") or args.get("path")
        return f"path={path}"[:240] if isinstance(path, str) else None
    if tool_name in {"save_approved_memory"}:
        return f"category={args.get('category', 'unknown')}"
    if tool_name == "task":
        return f"subagent={args.get('subagent_type', 'unknown')}"
    return None


def _path_is_under(path: Any, roots: tuple[str, ...]) -> bool:
    if not isinstance(path, str) or "\\" in path:
        return False
    components = PurePosixPath(path).parts
    if ".." in components:
        return False
    return any(path == root.rstrip("/") or path.startswith(root) for root in roots)


class ToolPolicyMiddleware(AgentMiddleware):
    """Fail-closed application policy for the Observer's registered tools."""

    def __init__(
        self,
        store: SQLiteStore,
        user_id: str,
        execution_id: str,
        *,
        role: str = "supervisor",
    ) -> None:
        self.store = store
        self.user_id = user_id
        self.execution_id = execution_id
        self.role = role
        self.allowed_tools = frozenset(TOOL_CATEGORIES)
        if set(TOOL_CATEGORIES) & PROHIBITED_TOOLS:
            raise ValueError("Agent tool policy contains a prohibited tool.")

    def _denial(self, request: ToolCallRequest) -> str | None:
        call = request.tool_call
        name = call.get("name")
        args = call.get("args")
        if not isinstance(name, str) or name in PROHIBITED_TOOLS:
            return "Prohibited tool operation."
        if name not in self.allowed_tools or request.tool is None or request.tool.name != name:
            return "Tool is not registered in the application policy."
        if not isinstance(args, dict):
            return "Tool arguments must be an object."
        if {"user_id", "namespace", "thread_id", "execution_id", "tool_call_id"} & args.keys():
            return "Identity and execution scope cannot be supplied as tool arguments."
        schema = getattr(request.tool, "tool_call_schema", None)
        if isinstance(schema, type) and issubclass(schema, BaseModel):
            try:
                schema.model_validate(args)
            except Exception:
                return "Tool arguments did not pass the declared schema."

        if name == "task" and args.get("subagent_type") not in {
            "activity_reviewer",
            "pattern_analyst",
        }:
            return "Subagent is not permitted by application policy."
        if name in {"write_file", "edit_file"}:
            path = args.get("file_path") or args.get("path")
            if path not in ALLOWED_WORKSPACE_WRITES:
                return "Filesystem write path is not permitted by application policy."
        elif name == "read_file":
            path = args.get("file_path") or args.get("path")
            allowed_skill_root = {
                "supervisor": "/skills/supervisor/",
                "activity_reviewer": "/skills/activity-reviewer/",
                "pattern_analyst": "/skills/pattern-analyst/",
            }.get(self.role)
            roots = ("/workspace/",)
            if allowed_skill_root:
                roots = (*roots, allowed_skill_root)
            if not (_path_is_under(path, roots) or path == "/memories/AGENTS.md"):
                return "Filesystem read path is not permitted by application policy."
        elif name == "ls":
            path = args.get("path", "/")
            if not _path_is_under(path, ("/workspace/", "/skills/")):
                return "Filesystem listing path is not permitted by application policy."
        elif name in {"glob", "grep"}:
            path = args.get("path", "/workspace/")
            if not _path_is_under(path, ("/workspace/", "/skills/")):
                return "Filesystem search path is not permitted by application policy."

        if policy_category(name) is None:
            return "Tool category is not permitted by application policy."
        if name == "task":
            calls = [
                call
                for message in request.state.get("messages", [])
                if isinstance(message, AIMessage)
                for call in message.tool_calls
                if call.get("name") == "task"
                and call.get("id") != request.tool_call.get("id")
            ]
            if len(calls) >= MAX_TASK_CALLS:
                return "Delegation limit reached for this execution."
        return None

    def _record(self, request: ToolCallRequest, event: str, *, executed: bool | None, summary: str | None = None) -> None:
        call = request.tool_call
        name = str(call.get("name", "unknown"))
        call_id = call.get("id")
        write_audit_event(
            self.store,
            self.user_id,
            self.execution_id,
            event,
            tool_call_id=call_id if isinstance(call_id, str) else None,
            tool_name=name,
            executed=executed,
            summary=summary or _safe_summary(name, call.get("args", {})),
        )

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        denial = self._denial(request)
        if denial:
            self._record(request, "POLICY_DENIED", executed=False, summary=denial)
            return ToolMessage(
                content=denial,
                name=str(request.tool_call.get("name", "unknown")),
                tool_call_id=str(request.tool_call.get("id", "policy-denied")),
                status="error",
            )
        self._record(request, "POLICY_ALLOWED", executed=None)
        try:
            result = handler(request)
        except GraphInterrupt:
            raise
        except Exception:
            self._record(request, "TOOL_FAILED", executed=False)
            raise
        if isinstance(result, ToolMessage):
            decision = None
            for item in result.additional_kwargs.get("__langchain_notifications", []):
                if isinstance(item, dict):
                    decision = item.get("data", {}).get("decision")
            if decision:
                self._record(
                    request,
                    f"APPROVAL_{str(decision).upper()}",
                    executed=decision == "approve" or decision == "edit",
                )
            elif result.status == "error":
                self._record(request, "TOOL_FAILED", executed=False)
            else:
                self._record(request, "TOOL_EXECUTED", executed=True)
        return result

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        denial = self._denial(request)
        if denial:
            self._record(request, "POLICY_DENIED", executed=False, summary=denial)
            return ToolMessage(
                content=denial,
                name=str(request.tool_call.get("name", "unknown")),
                tool_call_id=str(request.tool_call.get("id", "policy-denied")),
                status="error",
            )
        self._record(request, "POLICY_ALLOWED", executed=None)
        try:
            result = await handler(request)
        except GraphInterrupt:
            self._record(request, "PENDING_APPROVAL", executed=False)
            raise
        except Exception:
            self._record(request, "TOOL_FAILED", executed=False)
            raise
        if isinstance(result, ToolMessage):
            if result.status == "error":
                self._record(request, "TOOL_REJECTED_OR_FAILED", executed=False)
            else:
                self._record(request, "TOOL_EXECUTED", executed=True)
        return result


class ExecutionLimitsMiddleware(AgentMiddleware):
    """Bound model turns, tool calls, repeated calls, task delegation and output size."""

    def __init__(
        self,
        *,
        max_model_steps: int = MAX_MODEL_STEPS,
        max_tool_calls: int = MAX_TOOL_CALLS,
        max_identical_tool_calls: int = MAX_IDENTICAL_TOOL_CALLS,
        max_output_characters: int = MAX_MODEL_OUTPUT_CHARACTERS,
    ) -> None:
        self.max_model_steps = max_model_steps
        self.max_tool_calls = max_tool_calls
        self.max_identical_tool_calls = max_identical_tool_calls
        self.max_output_characters = max_output_characters

    def before_model(self, state: dict[str, Any], runtime: Runtime[Any]) -> dict[str, Any] | None:
        messages = state.get("messages", [])
        model_steps = sum(isinstance(message, AIMessage) for message in messages)
        if model_steps >= self.max_model_steps:
            raise AgentExecutionLimitError("Model step limit reached; retry with a smaller request.")
        tool_calls = [
            call
            for message in messages
            if isinstance(message, AIMessage)
            for call in message.tool_calls
        ]
        if len(tool_calls) >= self.max_tool_calls:
            raise AgentExecutionLimitError("Tool call limit reached; retry with a smaller request.")
        signatures = Counter(
            (call.get("name", ""), _short_hash(call.get("args", {})))
            for call in tool_calls
        )
        if any(count >= self.max_identical_tool_calls for count in signatures.values()):
            raise AgentExecutionLimitError("Repeated tool call limit reached; retry the request.")
        return None

    def after_model(self, state: dict[str, Any], runtime: Runtime[Any]) -> dict[str, Any] | None:
        messages = state.get("messages", [])
        last_ai = next((message for message in reversed(messages) if isinstance(message, AIMessage)), None)
        if last_ai is None:
            return None
        output_size = len(str(last_ai.content)) + sum(
            len(json.dumps(call.get("args", {}), default=str)) for call in last_ai.tool_calls
        )
        if output_size > self.max_output_characters:
            raise AgentExecutionLimitError("Model output exceeded the configured size limit.")
        task_calls = sum(
            call.get("name") == "task"
            for message in messages
            if isinstance(message, AIMessage)
            for call in message.tool_calls
        )
        if task_calls > MAX_TASK_CALLS:
            raise AgentExecutionLimitError("Delegation limit reached for this execution.")
        return None

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        result = handler(request)
        return self._limit_result(request, result)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        result = await handler(request)
        return self._limit_result(request, result)

    def _limit_result(
        self, request: ToolCallRequest, result: ToolMessage | Command[Any]
    ) -> ToolMessage | Command[Any]:
        if isinstance(result, ToolMessage) and len(str(result.content)) > self.max_output_characters:
            return result.model_copy(
                update={
                    "content": "Tool output exceeded the configured size limit and was discarded.",
                    "status": "error",
                }
            )
        return result


class AuditMiddleware(AgentMiddleware):
    """Record lifecycle events without storing reasoning, arguments or memory text."""

    def __init__(
        self,
        store: SQLiteStore,
        user_id: str,
        execution_id: str,
        *,
        role: str = "supervisor",
    ) -> None:
        self.store = store
        self.user_id = user_id
        self.execution_id = execution_id
        self.role = role

    def before_agent(self, state: dict[str, Any], runtime: Runtime[Any]) -> dict[str, Any] | None:
        write_audit_event(
            self.store,
            self.user_id,
            self.execution_id,
            f"AGENT_STARTED:{self.role}",
        )
        return None

    def after_agent(self, state: dict[str, Any], runtime: Runtime[Any]) -> dict[str, Any] | None:
        write_audit_event(
            self.store,
            self.user_id,
            self.execution_id,
            f"AGENT_COMPLETED:{self.role}",
        )
        return None
