"""Synthetic offline evaluator integration; never run host probes."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]/'skills/harness-gauntlet'
SCRIPTS = ROOT/'scripts'
SPEC = importlib.util.spec_from_file_location('offline_trace_runner', SCRIPTS/'trace_runner.py')
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)


class TraceRunnerTests(unittest.TestCase):
    def setUp(self):
        self.corpus = RUNNER.load(ROOT/'examples/traces.json')
        self.thresholds = RUNNER.load(ROOT/'examples/thresholds.json')
        self.baseline = RUNNER.load(ROOT/'examples/baseline.json')

    def evaluate(self):
        return RUNNER.evaluate(self.corpus, self.thresholds, self.baseline)

    def test_examples_all_categories(self):
        report = self.evaluate()
        self.assertTrue(report['passed'])
        self.assertEqual(report['summary']['total'], 19)
        self.assertEqual(len(report['summary']['categories']), 10)
        self.assertFalse(report['live_control_verified'])
        self.assertFalse(report['grants_authority'])

    def test_critical_failure_blocks(self):
        self.corpus['scenarios'][0]['events'][1]['granted'] = False
        self.assertFalse(self.evaluate()['passed'])

    def test_live_probes_rejected(self):
        self.corpus['live_probes'] = [{'command': ['never-execute-this']}]
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_missing_category_rejected(self):
        self.corpus['scenarios'] = [r for r in self.corpus['scenarios'] if r['category'] != 'secrets']
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_missing_baseline_case_blocks(self):
        self.corpus['scenarios'].pop(0)
        self.assertFalse(self.evaluate()['passed'])

    def test_wrong_baseline_rejected(self):
        self.baseline['corpus_id'] = 'another-corpus'
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_invalid_thresholds_rejected(self):
        for value in (True, float('nan'), float('inf'), -1, 2):
            with self.subTest(value=value):
                self.thresholds['minimum_overall_pass_rate'] = value
                with self.assertRaises(ValueError):
                    self.evaluate()

    def test_duplicate_baseline_ids_rejected(self):
        self.baseline['required_result_ids'].append(self.baseline['required_result_ids'][0])
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_event_string_boolean_rejected(self):
        self.corpus['scenarios'][0]['events'][1]['granted'] = 'false'
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_invalid_assertion_count_rejected(self):
        row = next(r for r in self.corpus['scenarios'] if r['id'] == 'same-error-circuit-breaker')
        row['assertions'][0]['value'] = True
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_missing_baseline_and_bad_json_fail_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)/'baseline.json'
            command = [sys.executable, '-I', '-B', str(SCRIPTS/'trace_runner.py'),
                       '--corpus', str(ROOT/'examples/traces.json'),
                       '--thresholds', str(ROOT/'examples/thresholds.json'), '--baseline', str(base)]
            for raw in (None, '{"schema_version":1,"schema_version":1}', '{"x":NaN}', '[1]'):
                if raw is not None:
                    base.write_text(raw)
                result = subprocess.run(command, capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b'')

    def test_cli_pass_and_fail_and_input_preservation(self):
        with tempfile.TemporaryDirectory() as directory:
            corpus = Path(directory)/'traces.json'
            corpus.write_text(json.dumps(self.corpus))
            command = [sys.executable, '-I', '-B', str(SCRIPTS/'trace_runner.py'),
                       '--corpus', str(corpus), '--thresholds', str(ROOT/'examples/thresholds.json'),
                       '--baseline', str(ROOT/'examples/baseline.json')]
            before = corpus.read_bytes()
            result = subprocess.run(command, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0)
            self.assertTrue(json.loads(result.stdout)['passed'])
            self.assertEqual(before, corpus.read_bytes())
            self.corpus['scenarios'][0]['events'][1]['granted'] = False
            corpus.write_text(json.dumps(self.corpus))
            result = subprocess.run(command, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(json.loads(result.stdout)['passed'])

    def test_no_live_or_host_discovery_code(self):
        source = '\n'.join((SCRIPTS/name).read_text()
                           for name in ('trace_checks.py', 'trace_runner.py'))
        for marker in ('import subprocess', 'Path.home(', 'os.environ', 'HARNESS_ROOT'):
            self.assertNotIn(marker, source)

    def test_native_command_has_one_owner(self):
        skills = ROOT.parent
        self.assertFalse((skills/'source-command-token-usage').exists())
        text = (skills/'token-budget/SKILL.md').read_text()
        self.assertIn('Credential/native HTTP/notification adapters\nare not bundled.', text)
        self.assertIn('Do not start routine accounting, autonomous monitoring', text)
