import tempfile
import unittest
import stat
from pathlib import Path

from app.core.sqlite_store import SQLiteStore
from langgraph.store.base import GetOp, ListNamespacesOp, MatchCondition, PutOp, SearchOp


class SQLiteStoreTests(unittest.TestCase):
    def test_records_persist_across_store_reopen_and_remain_namespaced(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "memory.sqlite3"
            first_store = SQLiteStore(database_path)
            self.assertEqual(stat.S_IMODE(database_path.stat().st_mode), 0o600)
            first_store.put(
                ("personal-signal-agent", "user-a", "memories"),
                "memory-1",
                {"category": "PREFERENCE", "content": "Focus on outcomes."},
            )
            first_store.put(
                ("personal-signal-agent", "user-b", "memories"),
                "memory-2",
                {"category": "GOAL", "content": "Learn gardening."},
            )
            first_store.close()

            reopened_store = SQLiteStore(database_path)
            user_a_item = reopened_store.get(
                ("personal-signal-agent", "user-a", "memories"), "memory-1"
            )
            user_b_search = reopened_store.search(
                ("personal-signal-agent", "user-b", "memories"), limit=10
            )

            self.assertIsNotNone(user_a_item)
            self.assertEqual(user_a_item.value["content"], "Focus on outcomes.")
            self.assertEqual([item.key for item in user_b_search], ["memory-2"])
            self.assertEqual(
                reopened_store.search(
                    ("personal-signal-agent", "user-a", "memories"), limit=10
                )[0].key,
                "memory-1",
            )
            reopened_store.close()

    def test_batch_supports_get_search_delete_and_namespace_listing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = SQLiteStore(Path(temporary_directory) / "memory.sqlite3")
            namespace = ("personal-signal-agent", "local-user", "memories")
            results = store.batch(
                [
                    PutOp(namespace, "one", {"category": "GOAL", "approved": True}),
                    PutOp(namespace, "two", {"category": "PREFERENCE", "approved": False}),
                ]
            )
            self.assertEqual(results, [None, None])
            self.assertEqual(store.get(namespace, "one").value["category"], "GOAL")
            approved = store.search(namespace, filter={"approved": True}, limit=10)
            self.assertEqual([item.key for item in approved], ["one"])
            listed = store.batch(
                [
                    ListNamespacesOp(
                        match_conditions=(
                            MatchCondition(
                                match_type="prefix", path=("personal-signal-agent",)
                            ),
                        ),
                        limit=10,
                    )
                ]
            )
            self.assertEqual(listed, [[namespace]])
            store.delete(namespace, "one")
            self.assertIsNone(store.get(namespace, "one"))
            store.close()

    def test_async_store_operations_use_the_same_persistent_data(self) -> None:
        import asyncio

        async def run() -> None:
            with tempfile.TemporaryDirectory() as temporary_directory:
                store = SQLiteStore(Path(temporary_directory) / "memory.sqlite3")
                namespace = ("personal-signal-agent", "local-user", "memories")
                await store.aput(namespace, "async-one", {"content": "approved"})
                item = await store.aget(namespace, "async-one")
                self.assertIsNotNone(item)
                self.assertEqual(item.value["content"], "approved")
                found = await store.asearch(namespace, limit=10)
                self.assertEqual([entry.key for entry in found], ["async-one"])
                await store.adelete(namespace, "async-one")
                self.assertIsNone(await store.aget(namespace, "async-one"))
                store.close()

        asyncio.run(run())

    def test_in_memory_store_does_not_persist_between_instances(self) -> None:
        from langgraph.store.memory import InMemoryStore

        first_store = InMemoryStore()
        first_store.put(("personal-signal-agent", "user-a"), "memory", {"content": "temporary"})
        second_store = InMemoryStore()

        self.assertIsNone(second_store.get(("personal-signal-agent", "user-a"), "memory"))


if __name__ == "__main__":
    unittest.main()
