"""Protocol adapter only: explicit client, no pipe discovery or authority proof."""
from __future__ import annotations
import json
from typing import Any
import uuid
MAX_STATUS_TEXT_BYTES = 64 * 1024

class AppToolError(RuntimeError):
    """The desktop app bridge is unavailable or rejected a bounded call."""

class CodexDesktopController:
    """Read task state and enqueue an exact follow-up through the Codex app."""

    def __init__(self, client):
        if not callable(getattr(client, 'request', None)):
            raise TypeError('explicit app-tool client required')
        self.client = client
        self.tools: dict[str, str] = {}

    def _namespace(self, name: str) -> str:
        if not self.tools:
            result = self.client.request("tools/list", {"threadStartKind": "all"})
            tools = result.get("tools")
            if not isinstance(tools, list):
                raise AppToolError("Codex desktop tool list is invalid")
            discovered = {}
            for item in tools:
                if not isinstance(item, dict):
                    continue
                name, namespace = item.get('name'), item.get('namespace')
                if not isinstance(name, str) or not isinstance(namespace, str):
                    continue
                if name in discovered:
                    raise AppToolError('ambiguous desktop tool identity')
                discovered[name] = namespace
            self.tools = discovered
        try:
            return self.tools[name]
        except KeyError as exc:
            raise AppToolError(f"Codex desktop tool is unavailable: {name}") from exc

    def _call(self, name: str, thread_id: str, arguments: dict[str, Any]) -> dict[str, Any]:
        call_id = f"ci-continuation-{uuid.uuid4()}"
        result = self.client.request("tools/call", {
            "arguments": arguments,
            "callId": call_id,
            "namespace": self._namespace(name),
            "threadId": thread_id,
            "tool": name,
            "turnId": call_id,
        })
        if result.get("success") is not True:
            raise AppToolError(f"Codex desktop tool failed: {name}")
        return result

    def thread_status(self, thread_id: str) -> str:
        result = self._call("read_thread", thread_id, {
            "threadId": thread_id,
            "turnLimit": 1,
            "includeOutputs": False,
            "maxOutputCharsPerItem": 256,
        })
        items = result.get("contentItems")
        if not isinstance(items, list) or not items or not isinstance(items[0], dict) or items[0].get("type") != "inputText":
            raise AppToolError("Codex desktop task status is missing")
        text = items[0].get("text")
        if not isinstance(text, str) or len(text.encode()) > MAX_STATUS_TEXT_BYTES:
            raise AppToolError("Codex desktop task status exceeds limit")
        try:
            status = json.loads(text)["thread"]["status"]["type"]
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise AppToolError("Codex desktop task status is invalid") from exc
        if status == "active":
            return "active_queueable"
        if status == "idle":
            return "idle"
        raise AppToolError("Codex desktop task is unavailable")

    def resume_thread(self, thread_id: str, prompt: str) -> None:
        status = self.thread_status(thread_id)
        if status not in {"idle", "active_queueable"}:
            raise AppToolError("Codex desktop task cannot accept a follow-up")
        self._call("send_message_to_thread", thread_id, {
            "threadId": thread_id,
            "prompt": prompt,
        })
