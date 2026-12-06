#!/usr/bin/env python3
"""Measure one exact CI continuation wake from local Codex rollout counters."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys
from typing import Any


UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.I,
)
EVENT_ID_RE = re.compile(
    r"^(?:foundries:[a-z0-9-]+:[1-9][0-9]{0,19}|"
    r"github:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+:[1-9][0-9]{0,19}:[1-9][0-9]{0,5})$"
)
TOKEN_KEYS = (
    "input_tokens", "cached_input_tokens", "cache_write_input_tokens",
    "output_tokens", "reasoning_output_tokens", "total_tokens",
)
MAX_CONTINUATION_OUTPUT = 4_096


class UsageError(RuntimeError):
    """Expected failure to establish exact continuation usage."""


def _session_id(path: Path) -> str | None:
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict) or not isinstance(event.get("payload"), dict):
                continue
            if event.get("type") == "session_meta":
                payload = event.get("payload") or {}
                value = payload.get("id") or payload.get("session_id")
                return value if isinstance(value, str) else None
    return None


def resolve_rollout(codex_home: Path, thread_id: str | None, explicit: Path | None) -> tuple[Path, str]:
    if explicit is not None:
        path = explicit.expanduser().resolve()
        if not path.is_file():
            raise UsageError(f"rollout does not exist: {path}")
        found = _session_id(path)
        if not found or (thread_id and found != thread_id):
            raise UsageError("rollout does not match the requested thread")
        return path, found
    if not thread_id or not UUID_RE.fullmatch(thread_id):
        raise UsageError("a valid --thread or --rollout is required")
    candidates = list((codex_home / "sessions").glob(f"**/*{thread_id}*.jsonl"))
    candidates += list((codex_home / "archived_sessions").glob(f"*{thread_id}*.jsonl"))
    exact = [path for path in candidates if _session_id(path) == thread_id]
    if not exact:
        raise UsageError(f"no local rollout found for thread {thread_id}")
    return max(exact, key=lambda path: path.stat().st_mtime_ns), thread_id


def _usage(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        raise UsageError("continuation turn has no structured usage")
    result: dict[str, int] = {}
    for key in TOKEN_KEYS:
        item = value.get(key, 0)
        if type(item) is not int or item < 0:
            raise UsageError(f"invalid continuation {key}")
        result[key] = item
    if result["cached_input_tokens"] > result["input_tokens"]:
        raise UsageError("cached input exceeds total input")
    if not result["total_tokens"]:
        result["total_tokens"] = result["input_tokens"] + result["output_tokens"]
    return result


def _milliseconds(started_at: str, completed_at: str) -> int:
    try:
        started = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
        completed = datetime.fromisoformat(completed_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise UsageError("invalid continuation timestamps") from exc
    if started.tzinfo is None or completed.tzinfo is None:
        raise UsageError("continuation timestamps require timezones")
    duration = int((completed - started).total_seconds() * 1_000)
    if duration < 0:
        raise UsageError("continuation completed before it started")
    return duration


def measure_rollout(path: Path, event_id: str) -> dict[str, Any]:
    if not EVENT_ID_RE.fullmatch(event_id):
        raise UsageError("invalid provider event ID")
    # Event IDs are data, not authorization. Do not match a prefix of another ID.
    marker = re.compile(re.escape(f"Provider event: {event_id}") + r"(?![A-Za-z0-9:/_.-])")
    thread_id = None
    wake_turns: list[str] = []
    started: dict[str, str] = {}
    completed: dict[str, str] = {}
    usage_by_turn: dict[str, dict[str, int]] = {}
    responses_by_turn: dict[str, int] = {}
    malformed = 0

    with path.open(encoding="utf-8") as stream:
        for line in stream:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                malformed += 1
                continue
            if not isinstance(event, dict) or not isinstance(event.get("payload"), dict):
                malformed += 1
                continue
            payload = event.get("payload") or {}
            if event.get("type") == "session_meta":
                observed = payload.get("id") or payload.get("session_id")
                if observed and thread_id and observed != thread_id:
                    raise UsageError("conflicting rollout thread identities")
                thread_id = observed or thread_id
            if (
                event.get("type") == "response_item"
                and payload.get("type") == "function_call_output"
                and payload.get("namespace") == "codex_app"
                and payload.get("name") == "send_message_to_thread"
            ):
                output = payload.get("output")
                metadata = payload.get("internal_chat_message_metadata_passthrough") or {}
                turn_id = metadata.get("turn_id")
                if (
                    isinstance(output, str) and len(output) <= MAX_CONTINUATION_OUTPUT
                    and marker.search(output) and isinstance(turn_id, str) and UUID_RE.fullmatch(turn_id)
                ):
                    wake_turns.append(turn_id)
            if event.get("type") == "event_msg":
                turn_id = payload.get("turn_id")
                timestamp = event.get("timestamp")
                if isinstance(turn_id, str) and isinstance(timestamp, str):
                    if payload.get("type") == "task_started":
                        started[turn_id] = timestamp
                    elif payload.get("type") == "task_complete":
                        completed[turn_id] = timestamp
            elif event.get("type") == "token_usage_record":
                turn_id = payload.get("turn_id")
                if isinstance(turn_id, str):
                    usage_by_turn[turn_id] = _usage(payload.get("turn_token_usage"))
                    responses_by_turn[turn_id] = responses_by_turn.get(turn_id, 0) + 1

    if not isinstance(thread_id, str) or not UUID_RE.fullmatch(thread_id):
        raise UsageError("rollout has no valid thread identity")
    if len(wake_turns) != 1:
        raise UsageError(f"expected one exact continuation wake, found {len(wake_turns)}")
    turn_id = wake_turns[0]
    if turn_id not in started or turn_id not in completed:
        raise UsageError("continuation turn is not complete")
    usage = usage_by_turn.get(turn_id)
    if usage is None:
        raise UsageError("continuation turn has no token record")
    input_tokens = usage["input_tokens"]
    cached_tokens = usage["cached_input_tokens"]
    return {
        "schema_version": 1,
        "event_id": event_id,
        "thread_id": thread_id,
        "turn_id": turn_id,
        "wake_records": 1,
        "started_at": started[turn_id],
        "completed_at": completed[turn_id],
        "duration_ms": _milliseconds(started[turn_id], completed[turn_id]),
        "responses_recorded": responses_by_turn.get(turn_id, 0),
        "usage": {
            **usage,
            "uncached_input_tokens": max(0, input_tokens - cached_tokens),
            "cached_input_percent": round(100.0 * cached_tokens / input_tokens, 1) if input_tokens else 0.0,
        },
        "malformed_lines_skipped": malformed,
        "cost": {
            "status": "unavailable",
            "reason": "local Codex rollout counters are not billing or cost-equivalent usage",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event-id", required=True)
    parser.add_argument("--thread", required=True)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--rollout", type=Path)
    selection.add_argument("--codex-home", type=Path)
    args = parser.parse_args()
    try:
        rollout, thread_id = resolve_rollout(args.codex_home, args.thread, args.rollout)
        report = measure_rollout(rollout, args.event_id)
        if report["thread_id"] != thread_id:
            raise UsageError("measured rollout thread identity changed")
    except (OSError, UsageError) as exc:
        print(f"FAIL ci-continuation-usage: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
