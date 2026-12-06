#!/usr/bin/env python3
"""Deterministic tests for event-triggered deferred Jev advisory completion."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from jev_deferred_advisory import MARKER, complete_once


REPORT = {
    "report_schema_version": 2,
    "outcomes": {},
    "shadow_recommendation": "triage_candidate",
    "latency_ms": 4,
    "changes_execution": False,
    "can_authorize": False,
    "can_mark_ci_green": False,
    "can_retry_ci": False,
}


def unavailable() -> dict:
    return {
        "status": "advisory_unavailable",
        "failure_envelope": {"failed_job": "compile", "first_specific_error": "ERROR: failed"},
        "jev_advisory": None,
        "safe_error": "Preloop unavailable",
    }


class DeferredAdvisoryTests(unittest.TestCase):
    @mock.patch("jev_ci_advisory.invoke_preloop", return_value=(REPORT, None))
    def test_completes_foundries_artifact_once(self, invoke):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            artifact = directory / "jev-ci-advisory.json"
            artifact.write_text(json.dumps(unavailable()))
            first = complete_once(artifact, preloop_bin="preloop", timeout_seconds=1)
            second = complete_once(artifact, preloop_bin="preloop", timeout_seconds=1)
            document = json.loads(artifact.read_text())
            marker = json.loads((directory / MARKER).read_text())
        self.assertEqual(first["result"], "completed")
        self.assertEqual(second["result"], "already_complete")
        self.assertEqual(document["status"], "advisory_available")
        self.assertEqual(marker["trigger"], "explicit_one_shot_event")
        self.assertEqual(invoke.call_count, 1)

    @mock.patch("jev_ci_advisory.invoke_preloop", return_value=(REPORT, None))
    def test_preserves_android_response_wrapper(self, _invoke):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            artifact = directory / "response.json"
            artifact.write_text(json.dumps({"result": "accepted", "advisory": unavailable()}))
            result = complete_once(artifact, preloop_bin="preloop", timeout_seconds=1)
            outer = json.loads(artifact.read_text())
        self.assertEqual(result["result"], "completed")
        self.assertEqual(outer["result"], "accepted")
        self.assertEqual(outer["advisory"]["status"], "advisory_available")

    @mock.patch("jev_ci_advisory.invoke_preloop", return_value=(None, "still unavailable"))
    def test_unavailable_event_is_bounded_and_unmarked(self, invoke):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            artifact = directory / "jev-ci-advisory.json"
            artifact.write_text(json.dumps(unavailable()))
            result = complete_once(artifact, preloop_bin="preloop", timeout_seconds=1)
            self.assertFalse((directory / MARKER).exists())
        self.assertEqual(result["result"], "still_unavailable")
        self.assertEqual(invoke.call_count, 1)


if __name__ == "__main__":
    unittest.main()
