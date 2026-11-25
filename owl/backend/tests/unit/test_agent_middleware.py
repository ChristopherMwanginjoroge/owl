import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool

from app.core.agent_middleware import (
    AgentExecutionLimitError,
    AuditMiddleware,
    ExecutionLimitsMiddleware,
    ToolPolicyMiddleware,
)
from app.core.agent_safety import audit_events
from app.core.sqlite_store import SQLiteStore


@tool
def read_file(path: str) -> str:
    """Read an approved path."""
    return path


@tool
def fake_registered_tool(value: int) -> str:
    """Test a registered tool schema."""
    return str(value)


class AgentMiddlewareTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.store = SQLiteStore(Path(self.temporary_directory.name) / "memory.sqlite3")
        self.user_id = "policy-test-user"
        self.execution_id = "policy-test-execution"

    def tearDown(self) -> None:
        self.store.close()
        self.temporary_directory.cleanup()

    def _request(
        self,
        name: str,
        args: dict[str, Any],
        *,
        tool: Any = read_file,
        state: dict[str, Any] | None = None,
    ) -> SimpleNamespace:
        return SimpleNamespace(
            tool_call={"name": name, "args": args, "id": "policy-call-1"},
            tool=tool,
            state=state or {"messages": []},
            runtime=SimpleNamespace(tools=[tool]),
        )

    def test_allowed_workspace_read_executes_and_is_audited(self) -> None:
        policy = ToolPolicyMiddleware(self.store, self.user_id, self.execution_id)
        request = self._request("read_file", {"path": "/workspace/activities/input.json"})
        result = policy.wrap_tool_call(
            request,
            lambda _: ToolMessage(content="activity contents", name="read_file", tool_call_id="policy-call-1"),
        )

        self.assertEqual(result.content, "activity contents")
        events = audit_events(self.store, self.user_id, self.execution_id)
        self.assertEqual([event["event"] for event in events], ["POLICY_ALLOWED", "TOOL_EXECUTED"])
        self.assertNotIn("activity contents", str(events))

    def test_prohibited_unregistered_and_schema_invalid_tools_fail_closed(self) -> None:
        policy = ToolPolicyMiddleware(self.store, self.user_id, self.execution_id)
        blocked_request = self._request("execute", {"command": "whoami"}, tool=None)
        blocked_request.tool_call["id"] = "blocked-call"
        blocked = policy.wrap_tool_call(
            blocked_request,
            lambda _: self.fail("prohibited tool must not execute"),
        )
        self.assertEqual(blocked.status, "error")

        unknown_request = self._request("unknown_tool", {}, tool=None)
        unknown_request.tool_call["id"] = "unknown-call"
        unknown = policy.wrap_tool_call(
            unknown_request,
            lambda _: self.fail("unregistered tool must not execute"),
        )
        self.assertEqual(unknown.status, "error")

        invalid_request = self._request(
            "fake_registered_tool", {"value": "not-an-int"}, tool=fake_registered_tool
        )
        invalid_request.tool_call["id"] = "invalid-call"
        invalid = policy.wrap_tool_call(
            invalid_request,
            lambda _: self.fail("schema-invalid call must not execute"),
        )
        self.assertEqual(invalid.status, "error")
        denied_events = [
            event
            for event in audit_events(self.store, self.user_id, self.execution_id)
            if event["event"] == "POLICY_DENIED"
        ]
        self.assertEqual(
            len(denied_events),
            3,
        )

    def test_memory_and_filesystem_paths_are_role_scoped(self) -> None:
        reviewer = ToolPolicyMiddleware(
            self.store, self.user_id, self.execution_id, role="activity_reviewer"
        )
        denied_other_skill = reviewer._denial(
            self._request("read_file", {"path": "/skills/pattern-analyst/pattern-analysis/SKILL.md"})
        )
        self.assertIsNotNone(denied_other_skill)

        denied_traversal = reviewer._denial(
            self._request("read_file", {"path": "/workspace/../memories/AGENTS.md"})
        )
        self.assertIsNotNone(denied_traversal)

        denied_identity = reviewer._denial(
            self._request("read_file", {"path": "/workspace/file", "user_id": "other-user"})
        )
        self.assertIsNotNone(denied_identity)

        denied_write = reviewer._denial(
            self._request("write_file", {"file_path": "/workspace/unapproved.txt", "content": "x"}, tool=None)
        )
        self.assertIsNotNone(denied_write)

    def test_execution_limits_bound_steps_repetition_and_tool_output(self) -> None:
        limits = ExecutionLimitsMiddleware(
            max_model_steps=2,
            max_tool_calls=4,
            max_identical_tool_calls=2,
            max_output_characters=8,
        )
        runtime = SimpleNamespace()
        with self.assertRaises(AgentExecutionLimitError):
            limits.before_model(
                {"messages": [AIMessage(content="one"), AIMessage(content="two")]}, runtime
            )

        repeated_call = {
            "name": "read_file",
            "args": {"path": "/workspace/x"},
            "id": "same",
            "type": "tool_call",
        }
        with self.assertRaises(AgentExecutionLimitError):
            limits.before_model(
                {"messages": [AIMessage(content="", tool_calls=[repeated_call, repeated_call])]},
                runtime,
            )

        request = self._request("read_file", {"path": "/workspace/x"})
        limited = limits.wrap_tool_call(
            request,
            lambda _: ToolMessage(
                content="sensitive large result", name="read_file", tool_call_id="policy-call-1"
            ),
        )
        self.assertEqual(limited.status, "error")
        self.assertNotIn("sensitive large result", limited.content)

    def test_audit_lifecycle_does_not_record_hidden_reasoning(self) -> None:
        audit = AuditMiddleware(self.store, self.user_id, self.execution_id)
        audit.before_agent({"messages": [AIMessage(content="private chain of thought")]}, SimpleNamespace())
        audit.after_agent({"messages": [AIMessage(content="private chain of thought")]}, SimpleNamespace())
        events = audit_events(self.store, self.user_id, self.execution_id)

        self.assertEqual(
            [event["event"] for event in events],
            ["AGENT_STARTED:supervisor", "AGENT_COMPLETED:supervisor"],
        )
        self.assertNotIn("private chain of thought", str(events))


if __name__ == "__main__":
    unittest.main()
