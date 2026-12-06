"""Reject exponent overflow as well as named nonfinite JSON constants."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'skills/harness-gauntlet/scripts/trace_runner.py'
spec = importlib.util.spec_from_file_location('trace_json_boundaries', SCRIPT)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class TraceJsonBoundaries(unittest.TestCase):
    def test_numeric_overflow_is_rejected_at_every_json_location(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'fixture.json'
            for value in ('1e9999', '-1e9999', 'NaN', 'Infinity', '-Infinity'):
                path.write_text('{"nested":{"value":' + value + '}}')
                with self.subTest(value=value), self.assertRaises(ValueError):
                    runner.load(path)
            path.write_text('{"value":1e308,"zero":0}')
            self.assertEqual(runner.load(path), {'value': 1e308, 'zero': 0})

    def test_cli_overflow_returns_invalid_input_without_acceptance(self):
        examples = SCRIPT.parents[1] / 'examples'
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'fixture.json'
            path.write_text('{"nested":1e9999}')
            result = subprocess.run([sys.executable, '-I', '-B', str(SCRIPT),
                '--corpus', str(path), '--thresholds', str(examples / 'thresholds.json'),
                '--baseline', str(examples / 'baseline.json')], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, '')
            self.assertEqual(result.stderr.strip(), 'Invalid or unreadable trace inputs; no acceptance result')
