import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


class MemoryApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.environment = patch.dict(
            os.environ,
            {
                "APP_ENV": "test",
                "PERSONAL_MEMORY_USER_ID": "memory-api-test-user",
                "PERSONAL_MEMORY_DB_PATH": f"{self.temporary_directory.name}/memory.sqlite3",
                "AGENT_CHECKPOINT_DB_PATH": f"{self.temporary_directory.name}/checkpoints.sqlite3",
            },
        )
        self.environment.start()
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.environment.stop()
        self.temporary_directory.cleanup()

    def test_candidate_approval_correction_and_deletion_workflow(self) -> None:
        created = self.client.post(
            "/api/v1/memory/pending",
            json={
                "category": "PREFERENCE",
                "content": "Focus reports on outcomes, not hours.",
            },
        )
        self.assertEqual(created.status_code, 201)
        memory_id = created.json()["id"]

        self.assertEqual(self.client.get("/api/v1/memory").json(), {"memories": []})
        pending = self.client.get("/api/v1/memory/pending")
        self.assertEqual(pending.status_code, 200)
        self.assertEqual(pending.json()["candidates"][0]["id"], memory_id)

        approved = self.client.post(f"/api/v1/memory/{memory_id}/approve")
        self.assertEqual(approved.status_code, 200)
        self.assertTrue(approved.json()["approved"])
        self.assertEqual(
            self.client.get("/api/v1/memory").json()["memories"][0]["content"],
            "Focus reports on outcomes, not hours.",
        )

        corrected = self.client.patch(
            f"/api/v1/memory/{memory_id}",
            json={"content": "Focus reports on outcomes rather than hours."},
        )
        self.assertEqual(corrected.status_code, 200)
        self.assertEqual(corrected.json()["source"], "user_correction")

        deleted = self.client.delete(f"/api/v1/memory/{memory_id}")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.client.get("/api/v1/memory").json(), {"memories": []})

    def test_rejection_and_clear_all_remove_persistent_records(self) -> None:
        candidate = self.client.post(
            "/api/v1/memory/pending",
            json={"category": "GOAL", "content": "Build useful products."},
        ).json()
        rejected = self.client.delete(f"/api/v1/memory/{candidate['id']}/pending")
        self.assertEqual(rejected.status_code, 204)
        self.assertEqual(self.client.get("/api/v1/memory/pending").json(), {"candidates": []})
        self.assertEqual(
            self.client.post(f"/api/v1/memory/{candidate['id']}/approve").status_code,
            404,
        )

        second_candidate = self.client.post(
            "/api/v1/memory/pending",
            json={"category": "GOAL", "content": "Learn biology."},
        ).json()
        self.client.post(f"/api/v1/memory/{second_candidate['id']}/approve")
        self.client.post(
            "/api/v1/memory/pending",
            json={"category": "CONTEXT", "content": "Works remotely."},
        )
        cleared = self.client.delete("/api/v1/memory")
        self.assertEqual(cleared.status_code, 204)
        self.assertEqual(self.client.get("/api/v1/memory").json(), {"memories": []})
        self.assertEqual(self.client.get("/api/v1/memory/pending").json(), {"candidates": []})

    def test_request_cannot_supply_trusted_user_identity_and_invalid_updates_fail(self) -> None:
        forged_identity = self.client.post(
            "/api/v1/memory/pending",
            json={
                "category": "GOAL",
                "content": "Build useful products.",
                "user_id": "another-user",
            },
        )
        self.assertEqual(forged_identity.status_code, 422)
        self.assertEqual(
            self.client.patch(
                "/api/v1/memory/../another-user",
                json={"content": "Cross-user update"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post("/api/v1/memory/not-a-memory-id/approve").status_code,
            422,
        )

    def test_candidate_submission_never_implies_approval(self) -> None:
        response = self.client.post(
            "/api/v1/memory/pending",
            json={
                "category": "PREFERENCE",
                "content": "Prefer concise report summaries.",
            },
        )
        self.assertEqual(response.status_code, 201)
        pending = self.client.get("/api/v1/memory/pending").json()["candidates"][0]
        self.assertFalse(pending["approved"])
        self.assertEqual(pending["source"], "explicit_user_statement")
        self.assertEqual(self.client.get("/api/v1/memory").json(), {"memories": []})

        spoofed_source = self.client.post(
            "/api/v1/memory/pending",
            json={
                "category": "PREFERENCE",
                "content": "Attempt to claim approval provenance.",
                "source": "user_approved_proposal",
            },
        )
        self.assertEqual(spoofed_source.status_code, 422)

    def test_approved_memory_survives_application_lifespan_restart(self) -> None:
        candidate = self.client.post(
            "/api/v1/memory/pending",
            json={"category": "GOAL", "content": "Build useful products."},
        ).json()
        approved = self.client.post(
            f"/api/v1/memory/{candidate['id']}/approve"
        )
        self.assertEqual(approved.status_code, 200)

        self.client.__exit__(None, None, None)
        self.client = TestClient(app)
        self.client.__enter__()

        restored = self.client.get("/api/v1/memory")
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(
            restored.json()["memories"][0]["content"], "Build useful products."
        )


if __name__ == "__main__":
    unittest.main()
