"""Explicit-socket managed transport; never a grant or admission verifier."""
from __future__ import annotations
import json
from pathlib import Path
from queue import Empty, Queue
import threading
from typing import Any, Callable

class AppServerError(RuntimeError):
    """Codex app-server is unavailable or rejected a guarded resume."""

class ManagedAppServerSession:
    """Thread-safe JSON-RPC client over the managed daemon WebSocket socket."""

    def __init__(
        self,
        notification_handler: Callable[[str, dict[str, Any]], None],
        socket_path: Path,
        request_timeout: float = 20.0,
        connection_factory: Callable[[Path], Any] | None = None,
    ):
        if connection_factory is None:
            try:
                from websockets.sync.client import unix_connect
            except ImportError as exc:
                raise AppServerError("Python websockets dependency is unavailable") from exc
            connection_factory = lambda path: unix_connect(str(path), uri="ws://localhost/")
        self.connection = connection_factory(socket_path)
        self.notification_handler = notification_handler
        self.request_timeout = request_timeout
        self.next_id = 1
        self.write_lock = threading.Lock()
        self.pending_lock = threading.Lock()
        self.pending: dict[int, Queue[Any]] = {}
        self.reader = threading.Thread(target=self._read_loop, name="codex-managed-app-server", daemon=True)
        self.reader.start()
        self.request("initialize", {
            "clientInfo": {"name": "ci-continuation-dispatcher", "version": "1"},
            "capabilities": None,
        })
        self.notify("initialized", {})

    def __enter__(self) -> "ManagedAppServerSession":
        return self

    def __exit__(self, *unused: Any) -> None:
        self.close()

    def _read_loop(self) -> None:
        try:
            while True:
                message = json.loads(self.connection.recv())
                request_id = message.get("id")
                if isinstance(request_id, int):
                    with self.pending_lock:
                        response_queue = self.pending.get(request_id)
                    if response_queue is not None:
                        response_queue.put(message)
                    continue
                method = message.get("method")
                params = message.get("params")
                if isinstance(method, str) and isinstance(params, dict):
                    self.notification_handler(method, params)
        except Exception as exc:
            error = AppServerError(f"managed app-server connection closed: {type(exc).__name__}")
            with self.pending_lock:
                queues = list(self.pending.values())
            for response_queue in queues:
                response_queue.put(error)

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._write({"jsonrpc": "2.0", "method": method, "params": params})

    def _write(self, message: dict[str, Any]) -> None:
        with self.write_lock:
            self.connection.send(json.dumps(message, separators=(",", ":")))

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        with self.pending_lock:
            request_id = self.next_id
            self.next_id += 1
            response_queue: Queue[Any] = Queue(maxsize=1)
            self.pending[request_id] = response_queue
        try:
            self._write({
                "jsonrpc": "2.0", "id": request_id, "method": method, "params": params,
            })
            try:
                message = response_queue.get(timeout=self.request_timeout)
            except Empty as exc:
                raise AppServerError("managed app-server response timed out") from exc
            if isinstance(message, Exception):
                raise message
            if "error" in message:
                raise AppServerError("managed app-server rejected request")
            result = message.get("result")
            if not isinstance(result, dict):
                raise AppServerError("managed app-server returned invalid result")
            return result
        finally:
            with self.pending_lock:
                self.pending.pop(request_id, None)

    def close(self) -> None:
        self.connection.close()
        self.reader.join(timeout=2)

class BorrowedSession:
    """Context-manager view that does not close a persistent session."""

    def __init__(self, session: Any):
        self.session = session

    def __enter__(self) -> Any:
        return self.session

    def __exit__(self, *unused: Any) -> None:
        return None

class CodexAppServerController:
    """Read authoritative thread state and start a turn only on an idle thread."""

    def __init__(self, session_factory: Callable[[], Any]):
        self.session_factory = session_factory

    @staticmethod
    def _status(result: dict[str, Any]) -> str:
        try:
            status = result["thread"]["status"]["type"]
        except (KeyError, TypeError) as exc:
            raise AppServerError("thread status missing") from exc
        if status not in {"idle", "active", "notLoaded", "systemError"}:
            raise AppServerError("unknown thread status")
        return status

    def thread_status(self, thread_id: str) -> str:
        with self.session_factory() as session:
            return self._status(session.request("thread/read", {
                "threadId": thread_id, "includeTurns": False,
            }))

    def resume_thread(self, thread_id: str, prompt: str) -> None:
        with self.session_factory() as session:
            status = self._status(session.request("thread/read", {
                "threadId": thread_id, "includeTurns": False,
            }))
            if status == "active":
                raise AppServerError("thread became active before resume")
            if status == "systemError":
                raise AppServerError("thread is in system error")
            if status == "notLoaded":
                status = self._status(session.request("thread/resume", {
                    "threadId": thread_id, "excludeTurns": True,
                }))
            if status != "idle":
                raise AppServerError("thread did not become idle")
            session.request("turn/start", {
                "threadId": thread_id,
                "input": [{"type": "text", "text": prompt, "text_elements": []}],
                "turnTrigger": "ciContinuation",
            })
