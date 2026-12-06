"""Event-driven worker; explicit trusted policy/controller required before construction."""
from __future__ import annotations
import fcntl
import os
from pathlib import Path
from queue import Queue
import sqlite3
import threading
from typing import Any
from continuation_store import ContinuationError
from continuation_transport import AppServerError
from continuation_desktop import AppToolError

class Dispatcher:
    def __init__(self, *, registry, controller, lock_directory: Path):
        for owner, names in ((registry, ('register', 'deliver', 'pending_events', 'validate_registration')),
                             (controller, ('thread_status', 'resume_thread'))):
            if not all(callable(getattr(owner, name, None)) for name in names):
                raise TypeError('explicit registry policy and controller callbacks required')
        self.registry = registry
        self.controller = controller
        self.work: Queue[tuple[str, Any, Queue[dict[str, str]] | None]] = Queue()
        self.lock_directory = lock_directory
        self.lock_waiters: set[str] = set()
        self.lock_waiters_guard = threading.Lock()
        self.worker = threading.Thread(target=self._work_loop, name='ci-continuation', daemon=True)
        self.worker.start()

    def _notification(self, method: str, params: dict[str, Any]) -> None:
        if method != "thread/status/changed":
            return
        status = params.get("status")
        thread_id = params.get("threadId")
        if isinstance(status, dict) and status.get("type") == "idle" and isinstance(thread_id, str):
            self.work.put(("idle", thread_id, None))

    def submit(self, event: Any) -> dict[str, str]:
        response: Queue[dict[str, str]] = Queue(maxsize=1)
        kind = "register" if isinstance(event, dict) and event.get("kind") == "register_wait" else "event"
        self.work.put((kind, event, response))
        return response.get()

    def startup_recovery(self) -> None:
        self.work.put(("recovery", None, None))

    def _work_loop(self) -> None:
        while True:
            kind, payload, response = self.work.get()
            if kind == "stop":
                return
            try:
                if kind == "event":
                    result = self._deliver(payload)
                elif kind == "register":
                    result = self._register(payload)
                elif kind == "idle":
                    result = self._retry_pending(payload)
                else:
                    result = self._retry_pending(None)
            except (ContinuationError, AppServerError, AppToolError, OSError, sqlite3.Error) as exc:
                result = {"result": "rejected", "error": type(exc).__name__}
            if response is not None:
                response.put(result)

    def _deliver(self, event: Any) -> dict[str, str]:
        result = self.registry.deliver(
            event,
            thread_status=self.controller.thread_status,
            resume_thread=self.controller.resume_thread,
        )
        if result.get("wait_for") == "writer_lock" and "thread_id" in result:
            self._wait_for_writer_release(result["thread_id"])
        return result

    def _register(self, value: Any) -> dict[str, str]:
        registration = self.registry.validate_registration(value)
        self.registry.register(
            provider=registration["provider"], lane=registration["lane"],
            correlation_id=registration["correlation_id"],
            thread_id=registration["thread_id"], expires_at=registration["expires_at"],
        )
        reconciliation = self._retry_pending(registration["thread_id"])
        return {
            "result": "registered",
            "thread_id": registration["thread_id"],
            "reconciled": reconciliation["delivered"],
        }

    def _wait_for_writer_release(self, thread_id: str) -> None:
        if not isinstance(thread_id, str) or not thread_id or any(
                character not in '0123456789abcdefABCDEF-' for character in thread_id):
            raise ContinuationError('invalid writer-lock thread identifier')
        with self.lock_waiters_guard:
            if thread_id in self.lock_waiters:
                return
            self.lock_waiters.add(thread_id)

        def wait() -> None:
            try:
                descriptor = os.open(
                    self.lock_directory / f"{thread_id}.lock", os.O_RDONLY,
                )
            except FileNotFoundError:
                with self.lock_waiters_guard:
                    self.lock_waiters.discard(thread_id)
                self.work.put(("idle", thread_id, None))
                return
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX)
            finally:
                os.close(descriptor)
                with self.lock_waiters_guard:
                    self.lock_waiters.discard(thread_id)
            self.work.put(("idle", thread_id, None))

        threading.Thread(
            target=wait, name=f"ci-writer-lock-{thread_id}", daemon=True,
        ).start()

    def _retry_pending(self, thread_id: str | None) -> dict[str, str]:
        events = self.registry.pending_events(thread_id)
        delivered = 0
        for event in events:
            if self._deliver(event).get("result") == "delivered":
                delivered += 1
        return {"result": "recovery_complete", "delivered": str(delivered)}

    def close(self) -> None:
        self.work.put(("stop", None, None))
        self.worker.join(timeout=5)

