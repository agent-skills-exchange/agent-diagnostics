"""Routing state only; caller-supplied policy and action authority are mandatory."""
from __future__ import annotations
import json
from pathlib import Path
import sqlite3
import time
from typing import Any, Callable

class ContinuationError(ValueError):
    """Invalid registration or event that must fail closed."""

class ContinuationRegistry:
    def __init__(self, database: Path, *,
                 validate_registration: Callable[..., Any],
                 validate_event: Callable[[Any], dict[str, Any]],
                 build_prompt: Callable[[dict[str, Any]], str]):
        for hook in (validate_registration, validate_event, build_prompt):
            if not callable(hook):
                raise TypeError('explicit validation and prompt callbacks are required')
        self.validate_registration = validate_registration
        self.validate_event = validate_event
        self.build_prompt = build_prompt
        self.database = database
        database.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS waits (
                    provider TEXT NOT NULL,
                    lane TEXT NOT NULL,
                    correlation_id TEXT NOT NULL,
                    thread_id TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    state TEXT NOT NULL DEFAULT 'waiting',
                    created_at INTEGER NOT NULL,
                    delivered_event_id TEXT,
                    PRIMARY KEY (provider, lane, correlation_id)
                );
                CREATE TABLE IF NOT EXISTS deliveries (
                    event_id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    lane TEXT NOT NULL,
                    correlation_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    event_json TEXT NOT NULL,
                    state TEXT NOT NULL,
                    detail TEXT,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                );
                """
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        return connection

    def register(
        self, *, provider: str, lane: str, correlation_id: str,
        thread_id: str, expires_at: int, now: int | None = None,
    ) -> None:
        now = int(time.time()) if now is None else now
        self.validate_registration({
            'kind': 'register_wait', 'provider': provider, 'lane': lane,
            'correlation_id': correlation_id, 'thread_id': thread_id,
            'expires_at': expires_at,
        }, now=now)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT thread_id, state FROM waits WHERE provider=? AND lane=? AND correlation_id=?",
                (provider, lane, correlation_id),
            ).fetchone()
            if existing and (
                existing["thread_id"] != thread_id
                or existing["state"] not in {"waiting", "pending"}
            ):
                connection.rollback()
                raise ContinuationError("correlation is already registered")
            connection.execute(
                """INSERT INTO waits(provider,lane,correlation_id,thread_id,expires_at,state,created_at)
                   VALUES(?,?,?,?,?,'waiting',?)
                   ON CONFLICT(provider,lane,correlation_id) DO UPDATE SET
                     expires_at=excluded.expires_at, state='waiting'""",
                (provider, lane, correlation_id, thread_id, expires_at, now),
            )
            connection.commit()

    def pending_events(self, thread_id: str | None = None, now: int | None = None) -> list[dict[str, Any]]:
        """Return restart-safe pending events; this is called only at startup or an idle notification."""
        now = int(time.time()) if now is None else now
        query = """
            SELECT d.event_json
              FROM deliveries d
              JOIN waits w USING(provider,lane,correlation_id)
             WHERE d.state IN ('unmatched','received','pending_active','pending_unavailable','pending_error')
               AND w.state IN ('waiting','pending') AND w.expires_at >= ?
        """
        parameters: list[Any] = [now]
        if thread_id is not None:
            query += " AND w.thread_id = ?"
            parameters.append(thread_id)
        query += " ORDER BY d.created_at, d.event_id"
        with self._connect() as connection:
            return [json.loads(row["event_json"]) for row in connection.execute(query, parameters)]

    def deliver(
        self, event_value: Any, *,
        thread_status: Callable[[str], str],
        resume_thread: Callable[[str, str], None],
        now: int | None = None,
    ) -> dict[str, str]:
        event = self.validate_event(event_value)
        now = int(time.time()) if now is None else now
        encoded = json.dumps(event, sort_keys=True, separators=(",", ":"))
        key = (event["provider"], event["lane"], event["correlation_id"])
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            delivery = connection.execute(
                "SELECT state,event_json FROM deliveries WHERE event_id=?", (event["event_id"],)
            ).fetchone()
            if delivery and delivery["event_json"] != encoded:
                connection.rollback()
                raise ContinuationError("event_id payload collision")
            if delivery and delivery["state"] == "delivered":
                connection.commit()
                return {"result": "duplicate_delivered"}
            connection.execute(
                """INSERT INTO deliveries(event_id,provider,lane,correlation_id,status,event_json,state,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,'received',?,?)
                   ON CONFLICT(event_id) DO UPDATE SET updated_at=excluded.updated_at""",
                (event["event_id"], *key, event["status"], encoded, now, now),
            )
            wait = connection.execute(
                "SELECT thread_id,expires_at,state FROM waits WHERE provider=? AND lane=? AND correlation_id=?",
                key,
            ).fetchone()
            if wait is None:
                connection.execute(
                    "UPDATE deliveries SET state='unmatched',detail='no exact wait',updated_at=? WHERE event_id=?",
                    (now, event["event_id"]),
                )
                connection.commit()
                return {"result": "unmatched"}
            if wait["expires_at"] < now:
                connection.execute(
                    "UPDATE waits SET state='stale' WHERE provider=? AND lane=? AND correlation_id=?", key
                )
                connection.execute(
                    "UPDATE deliveries SET state='stale',detail='registration expired',updated_at=? WHERE event_id=?",
                    (now, event["event_id"]),
                )
                connection.commit()
                return {"result": "stale"}
            if wait["state"] == "delivered":
                connection.execute(
                    "UPDATE deliveries SET state='duplicate',detail='wait already delivered',updated_at=? WHERE event_id=?",
                    (now, event["event_id"]),
                )
                connection.commit()
                return {"result": "duplicate_wait"}
            thread_id = wait["thread_id"]
            connection.commit()

        status = thread_status(thread_id)
        if status == "active":
            with self._connect() as connection:
                connection.execute(
                    "UPDATE deliveries SET state='pending_active',detail='thread active',updated_at=? WHERE event_id=?",
                    (now, event["event_id"]),
                )
            return {"result": "pending_active", "thread_id": thread_id}
        if status not in {"idle", "notLoaded", "active_queueable"}:
            with self._connect() as connection:
                connection.execute(
                    "UPDATE deliveries SET state='pending_unavailable',detail=?,updated_at=? WHERE event_id=?",
                    (status, now, event["event_id"]),
                )
            return {"result": "pending_unavailable", "thread_id": thread_id}

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            claimed = connection.execute(
                """UPDATE waits SET state='delivering' WHERE provider=? AND lane=? AND correlation_id=?
                   AND state IN ('waiting','pending')""", key
            ).rowcount
            if claimed != 1:
                connection.commit()
                return {"result": "already_claimed", "thread_id": thread_id}
            connection.execute(
                "UPDATE deliveries SET state='delivering',updated_at=? WHERE event_id=?",
                (now, event["event_id"]),
            )
            connection.commit()
        try:
            resume_thread(thread_id, self.build_prompt(event))
        except Exception as exc:
            with self._connect() as connection:
                connection.execute(
                    "UPDATE waits SET state='pending' WHERE provider=? AND lane=? AND correlation_id=?", key
                )
                connection.execute(
                    "UPDATE deliveries SET state='pending_error',detail=?,updated_at=? WHERE event_id=?",
                    (type(exc).__name__, now, event["event_id"]),
                )
            result = {"result": "pending_error", "thread_id": thread_id}
            if status == "notLoaded":
                result["wait_for"] = "writer_lock"
            return result
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """UPDATE waits SET state='delivered',delivered_event_id=?
                   WHERE provider=? AND lane=? AND correlation_id=?""",
                (event["event_id"], *key),
            )
            connection.execute(
                "UPDATE deliveries SET state='delivered',detail=NULL,updated_at=? WHERE event_id=?",
                (now, event["event_id"]),
            )
            connection.commit()
        return {"result": "delivered", "thread_id": thread_id}
