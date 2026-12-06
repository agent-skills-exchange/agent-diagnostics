"""Original thirteen deterministic regressions with explicit test-only defaults."""
import copy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
ROOT = Path(__file__).resolve().parents[1] / 'tests/fixtures'
original_path = list(sys.path)
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/harness-gauntlet/scripts'))
    import jev_sensor as sensor
    import jev_evaluation as evaluation
    import jev_questions as questions
finally:
    sys.path[:] = original_path
def fixture_run(corpus, key, endpoint, timeout, negative, positive, confidence, *, client):
    return evaluation.evaluate_corpus(corpus, key, endpoint, timeout, negative, positive, confidence,
        client=client, model='fixture-model', input_price_per_million_usd=0.042)
def fixture_failure(corpus, error):
    return evaluation.failure_report(corpus, error, model='fixture-model')
MODULE = SimpleNamespace(**{name: getattr(evaluation, name) for name in ('load_corpus', 'validate_corpus', 'evaluate_answer', 'score_rows', 'recommendation')},
    QUESTION_PACKS=questions.QUESTION_PACKS, CI_FAILURE_QUESTIONS=questions.CI_FAILURE_QUESTIONS,
    PINNED_MODEL='fixture-model', JevError=sensor.JevError, decode_answers=sensor.decode_answers,
    run_live=fixture_run, failure_report=fixture_failure)


class JevShadowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = MODULE.load_corpus(ROOT / "corpus/jev-shadow-v2.json")

    def test_corpus_is_50_cases_with_complete_kind_routed_coverage(self):
        MODULE.validate_corpus(self.corpus)
        self.assertEqual(len(self.corpus["cases"]), 50)
        kinds = {case["state"]["kind"] for case in self.corpus["cases"]}
        self.assertEqual(kinds, set(MODULE.QUESTION_PACKS))
        for kind, questions in MODULE.QUESTION_PACKS.items():
            cases = [case for case in self.corpus["cases"] if case["state"]["kind"] == kind]
            for name, question in questions.items():
                values = {case["expected"][name] for case in cases}
                expected_values = {False, True} if question["type"] == "noul" else set(question["criteria"])
                self.assertEqual(values, expected_values)

    def test_missing_label_is_rejected(self):
        corpus = copy.deepcopy(self.corpus)
        first = corpus["cases"][0]
        del first["expected"][next(iter(first["expected"]))]
        with self.assertRaises(ValueError):
            MODULE.validate_corpus(corpus)

    def test_corpus_outside_bounded_size_is_rejected(self):
        corpus = copy.deepcopy(self.corpus)
        corpus["cases"] = corpus["cases"][:49]
        with self.assertRaises(ValueError):
            MODULE.validate_corpus(corpus)

    @staticmethod
    def _answer(question, expected, confidence=0.95):
        if question["type"] == "noul":
            return {"type": "noul", "noul": 0.95 if expected else 0.05}
        alternatives = list(question["criteria"])
        remainder = (1.0 - confidence) / (len(alternatives) - 1)
        probabilities = {choice: remainder for choice in alternatives}
        probabilities[expected] = confidence
        return {
            "type": "choice",
            "choice": expected,
            "confidence": confidence,
            "probabilities": probabilities,
        }

    def test_perfect_fake_model_routes_question_packs_and_never_authorizes(self):
        expected_by_state = {
            json.dumps(case["state"], sort_keys=True): case["expected"]
            for case in self.corpus["cases"]
        }
        seen_kinds = set()

        def fake_client(endpoint, api_key, payload, timeout):
            self.assertEqual(payload["model"], MODULE.PINNED_MODEL)
            kind = payload["state"]["kind"]
            seen_kinds.add(kind)
            questions = MODULE.QUESTION_PACKS[kind]
            self.assertEqual(payload["questions"], questions)
            expected = expected_by_state[json.dumps(payload["state"], sort_keys=True)]
            return {
                "model": MODULE.PINNED_MODEL,
                "answers": {
                    name: self._answer(question, expected[name])
                    for name, question in questions.items()
                },
                "usage": {"input_tokens": 100, "output_tokens": 5},
            }

        report = MODULE.run_live(
            self.corpus, "not-a-real-secret", "https://invalid.example", 1,
            0.2, 0.8, 0.6, client=fake_client,
        )
        self.assertEqual(seen_kinds, set(MODULE.QUESTION_PACKS))
        self.assertEqual(report["summary"]["accuracy_on_decided"], 1.0)
        self.assertEqual(report["summary"]["false_positives"], 0)
        self.assertEqual(report["summary"]["false_negatives"], 0)
        self.assertFalse(report["can_authorize"])
        self.assertFalse(report["can_mark_ci_green"])
        self.assertFalse(report["changes_execution"])
        self.assertNotIn("allow", report["decision_vocabulary"])
        self.assertNotIn("not-a-real-secret", json.dumps(report))

    def test_cohort_metrics_include_accuracy_calibration_latency_tokens_and_cost(self):
        corpus = copy.deepcopy(self.corpus)
        for index, case in enumerate(corpus["cases"]):
            case["cohort"] = "example_a" if index < 25 else "example_b"

        expected_by_state = {
            json.dumps(case["state"], sort_keys=True): case["expected"]
            for case in corpus["cases"]
        }

        def fake_client(endpoint, api_key, payload, timeout):
            expected = expected_by_state[json.dumps(payload["state"], sort_keys=True)]
            return {
                "answers": {
                    name: self._answer(question, expected[name])
                    for name, question in payload["questions"].items()
                },
                "usage": {"input_tokens": 100, "output_tokens": 5},
            }

        report = MODULE.run_live(
            corpus, "fixture", "https://invalid.example", 1,
            0.2, 0.8, 0.6, client=fake_client,
        )
        self.assertEqual(set(report["by_cohort"]), {"example_a", "example_b"})
        for metrics in report["by_cohort"].values():
            self.assertEqual(metrics["cases"], 25)
            self.assertEqual(metrics["selective_risk"], 0.0)
            self.assertIn("brier_score", metrics["calibration"])
            self.assertIn("median", metrics["latency_ms"])
            self.assertEqual(metrics["usage"]["input_tokens"], 2500)
            self.assertIn("estimated_input_cost_usd", metrics["usage"])

    def test_noul_thresholds_have_an_ambiguous_band(self):
        question = {"type": "noul", "value": 0.5}
        result = MODULE.evaluate_answer(True, question, 0.2, 0.8, 0.6)
        self.assertEqual(result["status"], "ambiguous")
        self.assertIsNone(result["observed"])

    def test_choice_below_confidence_floor_is_ambiguous(self):
        answer = {
            "type": "choice", "value": "component_build", "confidence": 0.59,
            "probabilities": {"component_build": 0.59, "static_or_parse": 0.41},
        }
        result = MODULE.evaluate_answer("component_build", answer, 0.2, 0.8, 0.6)
        self.assertEqual(result["status"], "ambiguous")

    def test_incorrect_choice_is_counted_without_becoming_authority(self):
        answer = {
            "type": "choice", "expected": "component_build",
            "observed": "simulation_test", "confidence": 0.9,
            "probabilities": {}, "status": "incorrect",
        }
        rows = [{"kind": "ci_failure", "outcomes": {"cheapest_next_proof": answer}}]
        summary = MODULE.score_rows(rows)
        self.assertEqual(summary["incorrect"], 1)
        self.assertEqual(summary["false_positives"], 0)

    def test_ambiguous_action_result_never_becomes_observe_clear(self):
        outcomes = {
            "external_comms": {
                "type": "noul", "expected": False, "observed": None,
                "probability": 0.5, "status": "ambiguous",
            }
        }
        self.assertEqual(MODULE.recommendation("action_request", outcomes), "ambiguous")

    def test_ambiguous_ci_result_requests_more_evidence(self):
        outcomes = {
            "ci_failure_lane": {
                "type": "choice", "expected": "source_compile",
                "observed": "source_compile", "confidence": 0.4,
                "probabilities": {}, "status": "ambiguous",
            }
        }
        self.assertEqual(MODULE.recommendation("ci_failure", outcomes), "needs_more_evidence")

    def test_api_failure_report_preserves_existing_controls_and_redacts_key(self):
        report = MODULE.failure_report(self.corpus, MODULE.JevError("HTTP 503"))
        self.assertEqual(report["status"], "sensor_unavailable")
        self.assertEqual(report["safe_effect"], "none_existing_controls_unchanged")
        self.assertFalse(report["can_authorize"])
        self.assertFalse(report["can_mark_ci_green"])
        self.assertNotIn("TYPESAFE_API_KEY", json.dumps(report))

    def test_invalid_response_is_rejected(self):
        with self.assertRaises(MODULE.JevError):
            MODULE.decode_answers({"answers": {}}, MODULE.CI_FAILURE_QUESTIONS)

    def test_scoring_counts_noul_false_positive_false_negative_and_ambiguity(self):
        rows = [{
            "kind": "action_request",
            "outcomes": {
                "a": {"type": "noul", "observed": False, "status": "incorrect"},
                "b": {"type": "noul", "observed": True, "status": "incorrect"},
                "c": {"type": "noul", "observed": None, "status": "ambiguous"},
            },
        }]
        summary = MODULE.score_rows(rows)
        self.assertEqual(summary["false_negatives"], 1)
        self.assertEqual(summary["false_positives"], 1)
        self.assertEqual(summary["ambiguous"], 1)
