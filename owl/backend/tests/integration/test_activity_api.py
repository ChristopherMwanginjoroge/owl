import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.core.model import ModelConfigurationError
from app.main import app
from app.schemas.intelligence import IntelligenceReport


class ActivityAnalysisApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.environment = patch.dict(
            os.environ,
            {
                "APP_ENV": "test",
                "PERSONAL_MEMORY_USER_ID": "activity-api-test-user",
                "PERSONAL_MEMORY_DB_PATH": f"{self.temporary_directory.name}/memory.sqlite3",
                "AGENT_CHECKPOINT_DB_PATH": f"{self.temporary_directory.name}/checkpoints.sqlite3",
            },
        )
        self.environment.start()
        self.client = TestClient(app)
        self.client.__enter__()
        self.request_body = {
            "user_goals": ["Become a strong ML engineer", "Build useful AI products"],
            "activities": [
                {
                    "id": "A1",
                    "description": "Implemented a LangChain tool",
                    "duration_minutes": 90,
                    "activity_type": "engineering",
                    "outcome": "Successfully implemented and tested the tool",
                },
                {
                    "id": "A2",
                    "description": "Watched AI tutorials",
                    "duration_minutes": 120,
                    "activity_type": "learning",
                    "outcome": "No practical implementation",
                },
                {
                    "id": "A3",
                    "description": "Fixed a production bug",
                    "duration_minutes": 60,
                    "activity_type": "engineering",
                    "outcome": "Resolved the issue",
                },
                {
                    "id": "A4",
                    "description": "Explored an unfamiliar research paper",
                    "duration_minutes": 45,
                    "activity_type": "research",
                    "outcome": "Identified a potentially useful research direction",
                },
            ],
        }
        self.report = IntelligenceReport(
            overall_summary="A goal-aligned implementation was completed.",
            assessments=[
                {
                    "activity_id": "A1",
                    "classification": "HIGH_SIGNAL",
                    "reasoning": "The implementation directly supports the user's goals.",
                    "evidence": ["Implemented a LangChain tool", "tested the tool"],
                    "confidence": 0.9,
                },
                {
                    "activity_id": "A2",
                    "classification": "LOW_SIGNAL",
                    "reasoning": "The input reports learning but no practical implementation.",
                    "evidence": ["Watched AI tutorials", "No practical implementation"],
                    "confidence": 0.75,
                },
                {
                    "activity_id": "A3",
                    "classification": "HIGH_SIGNAL",
                    "reasoning": "Resolving a production issue supports useful product work.",
                    "evidence": ["Fixed a production bug", "Resolved the issue"],
                    "confidence": 0.9,
                },
                {
                    "activity_id": "A4",
                    "classification": "HIGH_SIGNAL",
                    "reasoning": "The exploration identified a potentially useful direction.",
                    "evidence": ["Explored an unfamiliar research paper", "potentially useful research direction"],
                    "confidence": 0.8,
                },
            ],
            important_patterns=[],
            potential_distractions=[],
            recommendations=[],
            uncertainties=[],
        )

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.environment.stop()
        self.temporary_directory.cleanup()

    def test_valid_request_returns_report(self) -> None:
        with patch(
            "app.api.routes.activities.start_analysis_execution",
            new=AsyncMock(return_value=self.report),
        ) as analyze_mock:
            response = self.client.post(
                "/api/v1/activities/analyze", json=self.request_body
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["activity_id"] for item in response.json()["assessments"]],
            ["A1", "A2", "A3", "A4"],
        )
        analyze_mock.assert_awaited_once()
        self.assertNotIn("files", response.json())
        self.assertNotIn("todos", response.json())

    def test_analysis_verification_failure_returns_sanitized_502(self) -> None:
        with patch(
            "app.api.routes.activities.start_analysis_execution",
            new=AsyncMock(side_effect=ValueError("workspace artifact mismatch")),
        ):
            response = self.client.post(
                "/api/v1/activities/analyze", json=self.request_body
            )

        self.assertEqual(response.status_code, 502)
        self.assertNotIn("workspace artifact mismatch", response.text)

    def test_subagent_validation_failure_returns_sanitized_502(self) -> None:
        with patch(
            "app.api.routes.activities.start_analysis_execution",
            new=AsyncMock(side_effect=ValueError("unknown activity ID from specialist")),
        ):
            response = self.client.post(
                "/api/v1/activities/analyze", json=self.request_body
            )

        self.assertEqual(response.status_code, 502)
        self.assertNotIn("unknown activity ID", response.text)

    def test_analysis_route_is_documented(self) -> None:
        self.assertIn("/api/v1/activities/analyze", self.client.get("/openapi.json").json()["paths"])

    def test_invalid_request_is_rejected_by_pydantic(self) -> None:
        invalid_request = {
            "user_goals": [],
            "activities": [{"id": "A1", "description": "", "unexpected": True}],
        }

        response = self.client.post("/api/v1/activities/analyze", json=invalid_request)

        self.assertEqual(response.status_code, 422)

    def test_empty_activity_list_is_rejected(self) -> None:
        response = self.client.post(
            "/api/v1/activities/analyze",
            json={"activities": [], "user_goals": []},
        )

        self.assertEqual(response.status_code, 422)

    def test_missing_model_configuration_returns_sanitized_503(self) -> None:
        with patch(
            "app.api.routes.activities.start_analysis_execution",
            new=AsyncMock(side_effect=ModelConfigurationError("NVIDIA_API_KEY is missing")),
        ):
            response = self.client.post(
                "/api/v1/activities/analyze", json=self.request_body
            )

        self.assertEqual(response.status_code, 503)
        self.assertNotIn("NVIDIA_API_KEY", response.text)

    def test_provider_failure_returns_sanitized_502(self) -> None:
        with patch(
            "app.api.routes.activities.start_analysis_execution",
            new=AsyncMock(side_effect=RuntimeError("private provider detail")),
        ):
            response = self.client.post(
                "/api/v1/activities/analyze", json=self.request_body
            )

        self.assertEqual(response.status_code, 502)
        self.assertNotIn("private provider detail", response.text)
        self.assertNotIn("Traceback", response.text)

    def test_health_and_readiness_endpoints(self) -> None:
        health = self.client.get("/health")
        ready = self.client.get("/ready")

        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok"})
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.json()["status"], "ready")
        self.assertIn("memory_store", ready.json()["dependencies"])
        self.assertIn("checkpointer", ready.json()["dependencies"])


if __name__ == "__main__":
    unittest.main()
