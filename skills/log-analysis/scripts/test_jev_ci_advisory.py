#!/usr/bin/env python3
"""Deterministic tests for the failure-only CI artifact wrapper."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

import jev_ci_advisory as advisory


class JevCIAdvisoryTests(unittest.TestCase):
    def test_skip_mode_writes_bounded_non_authoritative_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / "build.log"
            context = root / "context.json"
            output = root / "out"
            log.write_text(
                "Authorization: Bearer fixture-secret\n"
                "ERROR: chromium-ozone-wayland do_compile failed: gbm.h: No such file\n",
                encoding="utf-8",
            )
            context.write_text(json.dumps({
                "failed_job": "kiosk preflight",
                "failed_step": "bitbake chromium-ozone-wayland",
                "build_system": "yocto",
                "board": "example-arm64-board",
                "build_target": "chromium-ozone-wayland",
                "tuple": "example-arm64-board:kiosk-browser",
            }), encoding="utf-8")
            document = advisory.build_artifacts(
                log, context, output, preloop_bin="unused", timeout_seconds=1,
                skip_preloop=True,
            )
            self.assertEqual(document["status"], "advisory_unavailable")
            self.assertFalse(document["changes_execution"])
            self.assertFalse(document["can_retry_ci"])
            rendered = (output / advisory.ADVISORY_JSON).read_text(encoding="utf-8")
            self.assertNotIn("fixture-secret", rendered)
            self.assertNotIn("raw_log", rendered)
            self.assertIn("chromium-ozone-wayland", rendered)
            self.assertTrue((output / advisory.ADVISORY_MARKDOWN).is_file())

    def test_preloop_result_unwrap_requires_read_only_contract(self):
        report = {
            "report_schema_version": 2,
            "outcomes": {},
            "changes_execution": False,
            "can_authorize": False,
            "can_mark_ci_green": False,
            "can_retry_ci": False,
        }
        wrapped = {"content": [{"type": "text", "text": json.dumps(report)}]}
        self.assertEqual(advisory._find_report(wrapped), report)
        unsafe = dict(report, can_retry_ci=True)
        self.assertIsNotNone(advisory._find_report(unsafe))

    def test_missing_log_yields_need_more_evidence_envelope(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            context = root / "context.json"
            context.write_text(json.dumps({"failed_job": "FRDM image", "failed_step": "build"}), encoding="utf-8")
            document = advisory.build_artifacts(
                root / "missing.log", context, root / "out", preloop_bin="unused",
                timeout_seconds=1, skip_preloop=True,
            )
            self.assertIsNone(document["failure_envelope"]["first_specific_error"])


if __name__ == "__main__":
    unittest.main()
