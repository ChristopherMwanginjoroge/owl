import asyncio
import json
import os
import sqlite3
import threading
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langgraph.store.base import (
    BaseStore,
    GetOp,
    Item,
    ListNamespacesOp,
    MatchCondition,
    Op,
    PutOp,
    Result,
    SearchItem,
    SearchOp,
)


class SQLiteStore(BaseStore):
    """File-backed LangGraph store for structured, cross-thread application memory."""

    SCHEMA_VERSION = 1

    def __init__(self, path: Path) -> None:
        self.path = path.expanduser().resolve()
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(
            self.path, check_same_thread=False, isolation_level=None
        )
        os.chmod(self.path, 0o600)
        version = self._connection.execute("PRAGMA user_version").fetchone()[0]
        if version > self.SCHEMA_VERSION:
            self._connection.close()
            raise RuntimeError("Memory database schema is newer than this application supports.")
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA foreign_keys=ON")
        self._connection.execute(
            """CREATE TABLE IF NOT EXISTS store_items (
                namespace TEXT NOT NULL,
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (namespace, key)
            )"""
        )
        self._connection.execute(
            "CREATE INDEX IF NOT EXISTS store_items_namespace ON store_items(namespace)"
        )
        self._connection.execute(f"PRAGMA user_version = {self.SCHEMA_VERSION}")

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def batch(self, ops: Iterable[Op]) -> list[Result]:
        with self._lock:
            connection = self._connection
            connection.execute("BEGIN IMMEDIATE")
            try:
                results = [self._apply_op(op) for op in ops]
                connection.execute("COMMIT")
                return results
            except Exception:
                connection.execute("ROLLBACK")
                raise

    async def abatch(self, ops: Iterable[Op]) -> list[Result]:
        return await asyncio.to_thread(self.batch, list(ops))

    def atomic_update(
        self,
        namespace: tuple[str, ...],
        key: str,
        update: Callable[[dict[str, Any] | None], dict[str, Any] | None],
    ) -> dict[str, Any] | None:
        """Atomically transform one JSON item under a SQLite write transaction."""
        with self._lock:
            connection = self._connection
            connection.execute("BEGIN IMMEDIATE")
            try:
                current = self._get_item(namespace, key)
                next_value = update(dict(current.value) if current is not None else None)
                self._put_item(PutOp(namespace, key, next_value))
                connection.execute("COMMIT")
                return dict(next_value) if next_value is not None else None
            except Exception:
                connection.execute("ROLLBACK")
                raise

    def _apply_op(self, op: Op) -> Result:
        if isinstance(op, GetOp):
            return self._get_item(op.namespace, op.key)
        if isinstance(op, PutOp):
            self._put_item(op)
            return None
        if isinstance(op, SearchOp):
            if op.query is not None:
                raise NotImplementedError("SQLiteStore supports structured search only.")
            return self._search_items(op)
        if isinstance(op, ListNamespacesOp):
            return self._list_namespaces(op)
        raise ValueError(f"Unsupported LangGraph Store operation: {type(op).__name__}")

    def _get_item(self, namespace: tuple[str, ...], key: str) -> Item | None:
        row = self._connection.execute(
            "SELECT value, created_at, updated_at FROM store_items WHERE namespace = ? AND key = ?",
            (self._namespace_key(namespace), key),
        ).fetchone()
        if row is None:
            return None
        value, created_at, updated_at = row
        return Item(
            namespace=namespace,
            key=key,
            value=json.loads(value),
            created_at=datetime.fromisoformat(created_at),
            updated_at=datetime.fromisoformat(updated_at),
        )

    def _put_item(self, op: PutOp) -> None:
        namespace_key = self._namespace_key(op.namespace)
        if op.value is None:
            self._connection.execute(
                "DELETE FROM store_items WHERE namespace = ? AND key = ?",
                (namespace_key, op.key),
            )
            return

        now = datetime.now(timezone.utc).isoformat()
        value = json.dumps(dict(op.value), ensure_ascii=False, allow_nan=False)
        self._connection.execute(
            """INSERT INTO store_items(namespace, key, value, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(namespace, key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at""",
            (namespace_key, op.key, value, now, now),
        )

    def _search_items(self, op: SearchOp) -> list[SearchItem]:
        rows = self._connection.execute(
            "SELECT namespace, key, value, created_at, updated_at FROM store_items ORDER BY updated_at DESC, key ASC"
        ).fetchall()
        matches: list[SearchItem] = []
        for namespace_json, key, value_json, created_at, updated_at in rows:
            namespace = tuple(json.loads(namespace_json))
            if namespace[: len(op.namespace_prefix)] != op.namespace_prefix:
                continue
            value = json.loads(value_json)
            if not self._matches_filter(value, op.filter):
                continue
            matches.append(
                SearchItem(
                    namespace=namespace,
                    key=key,
                    value=value,
                    created_at=datetime.fromisoformat(created_at),
                    updated_at=datetime.fromisoformat(updated_at),
                )
            )
        return matches[op.offset : op.offset + op.limit]

    def _list_namespaces(self, op: ListNamespacesOp) -> list[tuple[str, ...]]:
        rows = self._connection.execute(
            "SELECT DISTINCT namespace FROM store_items ORDER BY namespace"
        ).fetchall()
        namespaces = [tuple(json.loads(row[0])) for row in rows]
        if op.match_conditions:
            namespaces = [
                namespace
                for namespace in namespaces
                if all(self._matches_namespace(condition, namespace) for condition in op.match_conditions)
            ]
        if op.max_depth is not None:
            namespaces = sorted({namespace[: op.max_depth] for namespace in namespaces})
        return namespaces[op.offset : op.offset + op.limit]

    @staticmethod
    def _namespace_key(namespace: tuple[str, ...]) -> str:
        return json.dumps(namespace, ensure_ascii=True, separators=(",", ":"))

    @classmethod
    def _matches_filter(cls, value: dict[str, Any], filters: dict[str, Any] | None) -> bool:
        if not filters:
            return True
        return all(cls._matches_value(value.get(key), expected) for key, expected in filters.items())

    @classmethod
    def _matches_value(cls, actual: Any, expected: Any) -> bool:
        if isinstance(expected, dict) and any(key.startswith("$") for key in expected):
            comparisons = {
                "$eq": lambda left, right: left == right,
                "$ne": lambda left, right: left != right,
                "$gt": lambda left, right: left > right,
                "$gte": lambda left, right: left >= right,
                "$lt": lambda left, right: left < right,
                "$lte": lambda left, right: left <= right,
            }
            for operator, operand in expected.items():
                compare = comparisons.get(operator)
                if compare is None:
                    raise ValueError(f"Unsupported Store filter operator: {operator}")
                try:
                    if not compare(actual, operand):
                        return False
                except TypeError:
                    return False
            return True
        if isinstance(expected, dict):
            if not isinstance(actual, dict):
                return False
            return all(cls._matches_value(actual.get(key), item) for key, item in expected.items())
        return actual == expected

    @staticmethod
    def _matches_namespace(condition: MatchCondition, namespace: tuple[str, ...]) -> bool:
        pattern = condition.path
        if len(namespace) < len(pattern):
            return False
        values = namespace if condition.match_type == "prefix" else tuple(reversed(namespace))
        expected = pattern if condition.match_type == "prefix" else tuple(reversed(pattern))
        return all(wanted == "*" or value == wanted for value, wanted in zip(values, expected))