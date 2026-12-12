import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app


class ProjectIntelligenceApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.environment = patch.dict(
            os.environ,
            {
                "APP_ENV": "test",
                "PERSONAL_MEMORY_USER_ID": "project-intelligence-test-user",
                "PERSONAL_MEMORY_DB_PATH": f"{self.temporary_directory.name}/memory.sqlite3",
                "AGENT_CHECKPOINT_DB_PATH": f"{self.temporary_directory.name}/checkpoints.sqlite3",
                "AGENT_SERVICE_API_KEY": "test-service-key",
            },
        )
        self.environment.start()
        self.client = TestClient(app)
        self.client.__enter__()
        self.payload = {
            "request_id": "req-project-1",
            "project_id": "project-atlas",
            "question": "What is the current project status?",
            "requested_at": "2026-12-09T10:00:00Z",
            "principal": {
                "subject_id": "user-1",
                "organisation_id": "nairobytes",
                "roles": ["CPO"],
                "permissions": ["view:execution", "view:management"],
                "data_scope": "all",
            },
            "sources": [
                {
                    "source_type": "projectReport",
                    "source_id": "report-1",
                    "source_updated_at": "2026-12-08T12:00:00Z",
                    "data": {
                        "status": "Blocked",
                        "progress": 35,
                        "summary": "Client decision is outstanding.",
                        "blockers": "Waiting for client approval.",
                        "nextSteps": "Schedule the approval call.",
                    },
                },
                {
                    "source_type": "issue",
                    "source_id": "issue-1",
                    "data": {
                        "title": "Client approval missing",
                        "status": "In Progress",
                        "priority": "High",
                    },
                },
            ],
        }

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.environment.stop()
        self.temporary_directory.cleanup()

    def test_missing_service_key_returns_503(self) -> None:
        with patch.dict(os.environ, {"AGENT_SERVICE_API_KEY": ""}):
            response = self.client.post(
                "/api/v1/intelligence/projects/analyze",
                json=self.payload,
            )
        self.assertEqual(response.status_code, 503)

    def test_invalid_service_key_returns_401(self) -> None:
        response = self.client.post(
            "/api/v1/intelligence/projects/analyze",
            json=self.payload,
            headers={"X-Agent-Service-Key": "wrong-key"},
        )
        self.assertEqual(response.status_code, 401)

    def test_authorised_snapshot_returns_cited_report(self) -> None:
        report = {
            "schema_version": "1.0",
            "project_id": "project-atlas",
            "question": "What is the current project status?",
            "executive_summary": "The supplied report identifies a blocked project awaiting a client decision.",
            "findings": [{
                "category": "blocker",
                "title": "Client approval is blocking progress",
                "summary": "The supplied report and issue indicate unresolved client approval.",
                "confidence": 0.82,
                "evidence": [{
                    "source_type": "projectReport",
                    "source_id": "report-1",
                    "excerpt": "Status: Blocked. Blockers: Waiting for client approval.",
                }],
            }],
            "risks": ["Client approval remains unresolved."],
            "recommendations": ["Schedule the approval call."],
            "confidence": 0.82,
            "coverage": ["projectReport:report-1", "issue:issue-1"],
            "limitations": ["The snapshot may be stale."],
            "generated_at": "2026-12-09T10:00:00Z",
        }
        with patch(
            "app.api.routes.project_intelligence.build_project_intelligence_report",
            new=AsyncMock(return_value=report),
        ):
            response = self.client.post(
                "/api/v1/intelligence/projects/analyze",
                json=self.payload,
                headers={"X-Agent-Service-Key": "test-service-key"},
            )
        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertEqual(report["project_id"], "project-atlas")
        self.assertIn("report-1", report["coverage"][0] + report["coverage"][1])
        self.assertTrue(report["risks"])
        self.assertTrue(report["findings"])

    def test_provider_failure_returns_sanitized_502(self) -> None:
        with patch(
            "app.api.routes.project_intelligence.build_project_intelligence_report",
            new=AsyncMock(side_effect=RuntimeError("private provider detail")),
        ):
            response = self.client.post(
                "/api/v1/intelligence/projects/analyze",
                json=self.payload,
                headers={"X-Agent-Service-Key": "test-service-key"},
            )
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("private provider detail", response.text)

    def test_extra_request_fields_are_rejected(self) -> None:
        payload = {**self.payload, "unexpected": "not accepted"}
        response = self.client.post(
            "/api/v1/intelligence/projects/analyze",
            json=payload,
            headers={"X-Agent-Service-Key": "test-service-key"},
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
