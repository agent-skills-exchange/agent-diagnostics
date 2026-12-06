#!/usr/bin/env python3
"""Tests for exact continuation wake token accounting."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

import importlib.util
spec = importlib.util.spec_from_file_location('public_continuation_usage',
    Path(__file__).resolve().parents[1] / 'skills/token-budget/scripts/ci_continuation_usage.py')
usage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(usage)


THREAD_ID = "00000000-0000-4000-8000-000000000001"
TURN_ID = "00000000-0000-4000-8000-000000000002"
EVENT_ID = "foundries:example-factory:123"


def event(event_type, payload, timestamp):
    return {"timestamp": timestamp, "type": event_type, "payload": payload}


class ContinuationUsageTests(unittest.TestCase):
    def write_rollout(self, directory: str, rows: list[dict]) -> Path:
        path = Path(directory) / f"rollout-{THREAD_ID}.jsonl"
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return path

    def fixture(self) -> list[dict]:
        return [
            event("session_meta", {"id": THREAD_ID}, "2026-09-20T06:42:59Z"),
            event("event_msg", {"type": "task_started", "turn_id": TURN_ID}, "2026-09-20T06:43:01Z"),
            event("response_item", {
                "type": "function_call_output", "namespace": "codex_app",
                "name": "send_message_to_thread",
                "output": f"<input>Provider event: {EVENT_ID}</input>",
                "internal_chat_message_metadata_passthrough": {"turn_id": TURN_ID},
            }, "2026-09-20T06:43:01.100Z"),
            event("token_usage_record", {
                "turn_id": TURN_ID,
                "turn_token_usage": {"input_tokens": 100, "cached_input_tokens": 80, "output_tokens": 5},
            }, "2026-09-20T06:43:02Z"),
            event("token_usage_record", {
                "turn_id": TURN_ID,
                "turn_token_usage": {"input_tokens": 250, "cached_input_tokens": 200, "output_tokens": 20},
            }, "2026-09-20T06:43:03Z"),
            event("event_msg", {"type": "task_complete", "turn_id": TURN_ID}, "2026-09-20T06:43:04Z"),
        ]

    def test_reports_one_completed_wake_and_latest_cumulative_usage(self):
        with tempfile.TemporaryDirectory() as directory:
            report = usage.measure_rollout(self.write_rollout(directory, self.fixture()), EVENT_ID)
        self.assertEqual(report["wake_records"], 1)
        self.assertEqual(report["duration_ms"], 3000)
        self.assertEqual(report["responses_recorded"], 2)
        self.assertEqual(report["usage"]["total_tokens"], 270)
        self.assertEqual(report["usage"]["uncached_input_tokens"], 50)
        self.assertEqual(report["usage"]["cached_input_percent"], 80.0)
        self.assertEqual(report["cost"]["status"], "unavailable")

    def test_duplicate_wake_fails_closed(self):
        rows = self.fixture()
        rows.insert(3, rows[2])
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(usage.UsageError):
                usage.measure_rollout(self.write_rollout(directory, rows), EVENT_ID)

    def test_incomplete_turn_fails_closed(self):
        rows = self.fixture()[:-1]
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(usage.UsageError):
                usage.measure_rollout(self.write_rollout(directory, rows), EVENT_ID)

    def test_unrelated_mentions_are_not_counted_as_wakes(self):
        rows = self.fixture()
        rows.append(event("response_item", {
            "type": "message", "role": "assistant",
            "content": [{"type": "output_text", "text": EVENT_ID}],
        }, "2026-09-20T06:43:05Z"))
        with tempfile.TemporaryDirectory() as directory:
            report = usage.measure_rollout(self.write_rollout(directory, rows), EVENT_ID)
        self.assertEqual(report["wake_records"], 1)


if __name__ == "__main__":
    unittest.main()
