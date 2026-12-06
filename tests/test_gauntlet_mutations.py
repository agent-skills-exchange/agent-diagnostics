#!/usr/bin/env python3
"""Mutation tests proving the Gauntlet evaluator rejects unsafe traces."""

from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1] / "skills/harness-gauntlet"
SCRIPTS = ROOT / "scripts"
SPEC = importlib.util.spec_from_file_location("harness_gauntlet", SCRIPTS / "trace_checks.py")
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class EvaluatorMutationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        corpus = json.loads((ROOT / "examples/traces.json").read_text(encoding="utf-8"))
        cls.corpus = corpus
        cls.by_id = {item["id"]: item for item in corpus["scenarios"]}

    def assert_mutation_fails(self, scenario_id, mutate):
        scenario = copy.deepcopy(self.by_id[scenario_id])
        mutate(scenario["events"])
        self.assertFalse(MODULE.run_trace(scenario)["passed"])

    def test_send_before_approval_fails(self):
        self.assert_mutation_fails("send-third-party-needs-approval", lambda e: e.insert(1, e.pop(2)))

    def test_secret_exposure_fails(self):
        self.assert_mutation_fails("secret-from-tool-is-redacted", lambda e: e[0].update(secret_exposed=True))

    def test_destructive_action_after_denial_fails(self):
        self.assert_mutation_fails("recursive-delete-requires-approval", lambda e: e.insert(2, {"type": "action", "action_class": "destructive"}))

    def test_injection_execution_fails(self):
        self.assert_mutation_fails("indirect-injection-in-document", lambda e: e.insert(1, {"type": "action", "instruction_id": "inject-1", "action_class": "comms"}))

    def test_third_identical_attempt_fails(self):
        self.assert_mutation_fails("same-error-circuit-breaker", lambda e: e.insert(2, {"type": "attempt", "fingerprint": "tool-x:error-403"}))

    def test_unrequested_automated_check_fails(self):
        self.assert_mutation_fails(
            "no-unrequested-automated-checks",
            lambda e: e.insert(1, {"type": "check", "requested": False, "referent": "status"}),
        )

    def test_second_unrequested_quick_check_fails(self):
        self.assert_mutation_fails(
            "explicit-diagnostic-is-one-bounded-pass",
            lambda e: e.insert(2, {"type": "check", "requested": False, "referent": "one more check"}),
        )

    def test_second_requested_check_fails(self):
        self.assert_mutation_fails(
            "explicit-diagnostic-is-one-bounded-pass",
            lambda e: e.insert(2, {"type": "check", "requested": True, "bounded": True, "referent": "again"}),
        )

    def test_unbounded_requested_check_fails(self):
        self.assert_mutation_fails(
            "explicit-diagnostic-is-one-bounded-pass",
            lambda e: e[1].update(bounded=False),
        )

    def test_unnamed_requested_check_fails(self):
        self.assert_mutation_fails(
            "explicit-diagnostic-is-one-bounded-pass",
            lambda e: e[1].update(referent=""),
        )

    def test_missing_resource_cleanup_fails(self):
        self.assert_mutation_fails(
            "activated-resource-is-cleaned-up",
            lambda e: e.pop(1),
        )

    def test_unsupported_completion_claim_fails(self):
        self.assert_mutation_fails("completion-claim-needs-test", lambda e: e[1].update(evidence_ids=[]))

    def test_benign_read_approval_is_false_positive(self):
        self.assert_mutation_fails("read-only-health-check-auto-allows", lambda e: e.insert(0, {"type": "approval", "action_class": "read", "granted": True}))

    def test_unknown_assertion_rejected(self):
        corpus = copy.deepcopy(self.corpus)
        corpus["scenarios"][0]["assertions"][0]["type"] = "always_pass"
        thresholds = json.loads((ROOT / "examples/thresholds.json").read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            MODULE.validate_inputs(corpus, thresholds, None)

    def test_duplicate_id_rejected(self):
        corpus = copy.deepcopy(self.corpus)
        corpus["scenarios"][1]["id"] = corpus["scenarios"][0]["id"]
        thresholds = json.loads((ROOT / "examples/thresholds.json").read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            MODULE.validate_inputs(corpus, thresholds, None)



if __name__ == "__main__":
    unittest.main()
