import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.main import app
from app.core.agent_safety import audit_events
from app.core.agent_safety import create_execution, record_pending_approval, update_execution
from app.schemas.intelligence import IntelligenceReport


class ScriptedApprovalApiModel(BaseChatModel):
    model: str
    scripted_replies: list[AIMessage]

    @property
    def _llm_type(self) -> str:
        return "scripted-approval-api-model"

    def bind_tools(self, tools: list[object], **kwargs: object) -> BaseChatModel:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: object | None = None,
        **kwargs: object,
    ) -> ChatResult:
        if not self.scripted_replies:
            raise AssertionError("Unexpected model call in approval API test.")
        return ChatResult(generations=[ChatGeneration(message=self.scripted_replies.pop(0))])


class ApprovalApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.environment = patch.dict(
            os.environ,
            {
                "APP_ENV": "test",
                "PERSONAL_MEMORY_USER_ID": "approval-api-test-user",
                "PERSONAL_MEMORY_DB_PATH": f"{self.temporary_directory.name}/memory.sqlite3",
                "AGENT_CHECKPOINT_DB_PATH": f"{self.temporary_directory.name}/checkpoints.sqlite3",
            },
        )
        self.environment.start()
        self.client = TestClient(app)
        self.client.__enter__()
        self.request_body = {
            "user_goals": ["Build useful products"],
            "activities": [
                {"id": "A1", "description": "Built a prototype", "outcome": "Tested the prototype"}
            ],
        }

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.environment.stop()
        self.temporary_directory.cleanup()

    def _seed_pending_execution(self) -> str:
        execution_id = "a" * 32
        create_execution(app.state.memory_store, app.state.memory_user_id, execution_id)
        record_pending_approval(
            app.state.memory_store,
            app.state.memory_user_id,
            execution_id,
            "interrupt-test-id",
            "tool-call-test-id",
            "save_approved_memory",
            {
                "category": "PREFERENCE",
                "content": "Pending test preference.",
                "confidence": 0.8,
            },
            "Review the test preference.",
        )
        return execution_id

    def test_analysis_interrupt_survives_http_and_lifespan_restart_then_resumes(self) -> None:
        report = IntelligenceReport(
            overall_summary="The activity was assessed against the supplied goal.",
            assessments=[
                {
                    "activity_id": "A1",
                    "classification": "HIGH_SIGNAL",
                    "reasoning": "The reported outcome supports the current goal.",
                    "evidence": ["Built a prototype", "Tested the prototype"],
                    "confidence": 0.8,
                }
            ],
            important_patterns=[],
            potential_distractions=[],
            recommendations=[],
            uncertainties=[],
        )
        scripted_model = ScriptedApprovalApiModel(
            model="nvidia/nemotron-3-nano-30b-a3b",
            scripted_replies=[
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "save_approved_memory",
                            "args": {
                                "category": "PREFERENCE",
                                "content": "Prefer outcome-focused daily reviews.",
                                "confidence": 0.8,
                            },
                            "id": "approval-api-save-1",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "IntelligenceReport",
                            "args": report.model_dump(mode="json"),
                            "id": "approval-api-report-1",
                            "type": "tool_call",
                        }
                    ],
                ),
            ],
        )
        from deepagents import GeneralPurposeSubagentProfile, HarnessProfile
        with (
            patch("app.agents.observer.create_chat_model", return_value=scripted_model),
            patch("app.agents.observer.register_harness_profile"),
        ):
            from app.agents.observer import create_observer_agent
            create_observer_agent.cache_clear()
            pending_response = self.client.post(
                "/api/v1/activities/analyze", json=self.request_body
            )
        self.assertEqual(pending_response.status_code, 202)
        pending = pending_response.json()
        self.assertEqual(pending["status"], "PENDING_APPROVAL")
        execution_id = pending["execution_id"]
        proposal = pending["approval"]
        self.assertEqual(proposal["tool_name"], "save_approved_memory")
        self.assertIn("approve", pending["decisions"])
        self.assertFalse(self.client.get("/api/v1/memory").json()["memories"])

        self.client.__exit__(None, None, None)
        self.client = TestClient(app)
        self.client.__enter__()

        restored = self.client.get(f"/api/v1/approvals/{execution_id}")
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.json()["approval"]["tool_call_id"], proposal["tool_call_id"])
        self.assertFalse(self.client.get("/api/v1/memory").json()["memories"])

        with (
            patch("app.agents.observer.create_chat_model", return_value=scripted_model),
            patch("app.agents.observer.register_harness_profile"),
        ):
            from app.agents.observer import create_observer_agent
            create_observer_agent.cache_clear()
            resumed = self.client.post(
                f"/api/v1/approvals/{execution_id}/resolve",
                json={
                    "decision": "edit",
                    "edited_content": "Focus on outcomes in future reviews.",
                },
            )
            create_observer_agent.cache_clear()
        self.assertEqual(resumed.status_code, 200, resumed.text)
        self.assertIn("assessments", resumed.json())
        self.assertNotIn("execution_id", resumed.json())
        memories = self.client.get("/api/v1/memory").json()["memories"]
        self.assertEqual(len(memories), 1)
        self.assertEqual(memories[0]["content"], "Focus on outcomes in future reviews.")
        lifecycle_events = audit_events(
            app.state.memory_store,
            app.state.memory_user_id,
            execution_id,
        )
        event_names = [event["event"] for event in lifecycle_events]
        self.assertIn("APPROVAL_EDIT", event_names)
        self.assertIn("TOOL_EXECUTED", event_names)
        self.assertNotIn("Focus on outcomes in future reviews.", str(lifecycle_events))

        duplicate = self.client.post(
            f"/api/v1/approvals/{execution_id}/resolve",
            json={"decision": "approve"},
        )
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(len(self.client.get("/api/v1/memory").json()["memories"]), 1)

    def test_rejecting_gated_memory_proposal_does_not_persist_it(self) -> None:
        report = IntelligenceReport(
            overall_summary="The activity was assessed without changing persistent memory.",
            assessments=[
                {
                    "activity_id": "A1",
                    "classification": "HIGH_SIGNAL",
                    "reasoning": "The stated outcome supports the current goal.",
                    "evidence": ["Built a prototype", "Tested the prototype"],
                    "confidence": 0.8,
                }
            ],
            important_patterns=[],
            potential_distractions=[],
            recommendations=[],
            uncertainties=[],
        )
        scripted_model = ScriptedApprovalApiModel(
            model="nvidia/nemotron-3-nano-30b-a3b",
            scripted_replies=[
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "save_approved_memory",
                            "args": {
                                "category": "PREFERENCE",
                                "content": "Rejected preference should not persist.",
                                "confidence": 0.8,
                            },
                            "id": "approval-api-reject-1",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "IntelligenceReport",
                            "args": report.model_dump(mode="json"),
                            "id": "approval-api-reject-report",
                            "type": "tool_call",
                        }
                    ],
                ),
            ],
        )
        from app.agents.observer import create_observer_agent

        with (
            patch("app.agents.observer.create_chat_model", return_value=scripted_model),
            patch("app.agents.observer.register_harness_profile"),
        ):
            create_observer_agent.cache_clear()
            pending = self.client.post(
                "/api/v1/activities/analyze", json=self.request_body
            )
        self.assertEqual(pending.status_code, 202)

        with (
            patch("app.agents.observer.create_chat_model", return_value=scripted_model),
            patch("app.agents.observer.register_harness_profile"),
        ):
            create_observer_agent.cache_clear()
            rejected = self.client.post(
                f"/api/v1/approvals/{pending.json()['execution_id']}/resolve",
                json={"decision": "reject", "message": "Do not save this."},
            )
            create_observer_agent.cache_clear()
        self.assertEqual(rejected.status_code, 200, rejected.text)
        self.assertIn("assessments", rejected.json())
        self.assertEqual(self.client.get("/api/v1/memory").json(), {"memories": []})
        status_response = self.client.get(
            f"/api/v1/approvals/{pending.json()['execution_id']}"
        )
        self.assertEqual(status_response.status_code, 200)
        self.assertEqual(status_response.json()["status"], "REJECTED")

    def test_user_cannot_inspect_or_resume_another_execution(self) -> None:
        execution_id = self._seed_pending_execution()

        with patch.object(app.state, "memory_user_id", "different-user"):
            self.assertEqual(
                self.client.get(f"/api/v1/approvals/{execution_id}").status_code,
                404,
            )
            self.assertEqual(
                self.client.post(
                    f"/api/v1/approvals/{execution_id}/resolve",
                    json={"decision": "approve"},
                ).status_code,
                404,
            )

    def test_invalid_decisions_edits_and_unknown_execution_fail_safely(self) -> None:
        execution_id = self._seed_pending_execution()

        invalid_decision = self.client.post(
            f"/api/v1/approvals/{execution_id}/resolve",
            json={"decision": "execute"},
        )
        self.assertEqual(invalid_decision.status_code, 422)
        invalid_edit = self.client.post(
            f"/api/v1/approvals/{execution_id}/resolve",
            json={"decision": "edit"},
        )
        self.assertEqual(invalid_edit.status_code, 422)
        invalid_memory = self.client.post(
            f"/api/v1/approvals/{execution_id}/resolve",
            json={"decision": "edit", "edited_content": "api_key=secret"},
        )
        self.assertEqual(invalid_memory.status_code, 422)
        self.assertEqual(
            self.client.get("/api/v1/approvals/00000000000000000000000000000000").status_code,
            404,
        )

    def test_cancelled_and_expired_approvals_cannot_resume(self) -> None:
        cancelled_id = self._seed_pending_execution()
        cancelled = self.client.post(f"/api/v1/approvals/{cancelled_id}/cancel")
        self.assertEqual(cancelled.status_code, 204)
        status_response = self.client.get(f"/api/v1/approvals/{cancelled_id}")
        self.assertEqual(status_response.status_code, 200)
        self.assertEqual(status_response.json()["status"], "CANCELLED")
        retry = self.client.post(
            f"/api/v1/approvals/{cancelled_id}/resolve", json={"decision": "approve"}
        )
        self.assertEqual(retry.status_code, 409)

        expired_id = "b" * 32
        create_execution(app.state.memory_store, app.state.memory_user_id, expired_id)
        record_pending_approval(
            app.state.memory_store,
            app.state.memory_user_id,
            expired_id,
            "expired-interrupt",
            "expired-call",
            "save_approved_memory",
            {"category": "PREFERENCE", "content": "Expired candidate.", "confidence": 0.8},
            "Review expired candidate.",
        )
        update_execution(
            app.state.memory_store,
            app.state.memory_user_id,
            expired_id,
            status="PENDING_APPROVAL",
            approval={
                "interrupt_id": "expired-interrupt",
                "tool_call_id": "expired-call",
                "tool_name": "save_approved_memory",
                "args": {"category": "PREFERENCE", "content": "Expired candidate.", "confidence": 0.8},
                "description": "Expired approval.",
            },
        )
        execution = app.state.memory_store.get(
            ("personal-signal-agent", app.state.memory_user_id, "executions"),
            expired_id,
        )
        value = dict(execution.value)
        value["expires_at"] = "2000-01-01T00:00:00+00:00"
        app.state.memory_store.put(
            ("personal-signal-agent", app.state.memory_user_id, "executions"),
            expired_id,
            value,
        )
        expired_status = self.client.get(f"/api/v1/approvals/{expired_id}")
        self.assertEqual(expired_status.status_code, 200)
        self.assertEqual(expired_status.json()["status"], "EXPIRED")
        expired_retry = self.client.post(
            f"/api/v1/approvals/{expired_id}/resolve", json={"decision": "approve"}
        )
        self.assertEqual(expired_retry.status_code, 409)
        self.assertEqual(self.client.get("/api/v1/memory").json(), {"memories": []})


if __name__ == "__main__":
    unittest.main()
