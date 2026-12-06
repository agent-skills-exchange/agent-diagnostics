"""Five original AST/sandbox/tier regressions; no endpoint/model operation."""
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
original_path = list(sys.path)
try:
    sys.path.insert(0, str(ROOT / 'skills/harness-gauntlet/scripts'))
    import capability_submission as LIVE
    import capability_adapter as adapter
    import capability_orchestrator as orchestration
finally:
    sys.path[:] = original_path
def trusted_runner(path):
    result = LIVE.subprocess.run([sys.executable, '-I', '-B', '-m', 'pytest', '-q', '--tb=no'],
        cwd=str(path), capture_output=True, text=True, timeout=60,
        env={'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1'})
    return result.returncode == 0, (result.stdout or result.stderr).strip()
MODULE = SimpleNamespace(fixtures_root=lambda packs: ROOT / 'tests/fixtures/capability-v1', _run_pytest=trusted_runner)

class CapabilitySubmissionTests(unittest.TestCase):
    packs = {}
    def test_deepswe_source_contract_rejects_side_effects(self):
        with self.assertRaises(ValueError):
            LIVE.validate_deepswe_source(
                "import os\nos.system('touch /tmp/not-allowed')\n"
            )
        LIVE.validate_deepswe_source(
            "def add(a: int, b: int) -> int:\n    return a + b\n"
        )

    def test_deepswe_source_contract_rejects_executable_annotations(self):
        with self.assertRaises(ValueError):
            LIVE.validate_deepswe_source(
                "def add(a: __import__('os').system('false'), b: int) -> int:\n"
                "    return a + b\n"
            )
        with self.assertRaises(ValueError):
            LIVE.validate_deepswe_source(
                "def add(a: int, b: int) -> print('not-allowed'):\n"
                "    return a + b\n"
            )

    @unittest.skipUnless(shutil.which("bwrap"), "bubblewrap not installed")
    def test_untrusted_gold_grades_in_networkless_sandbox(self):
        fixture = (
            MODULE.fixtures_root(self.packs) / "cap-deepswe-one-line-fix"
        )
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            LIVE.prepare_deepswe_work(fixture, work)
            LIVE.adapter_scripted_gold(fixture, work)
            (work / "test_sandbox_boundary.py").write_text(
                """\
import socket
from pathlib import Path

import pytest


def test_sandbox_boundary():
    assert not Path('/etc/passwd').exists()
    with pytest.raises(OSError):
        Path('sandbox-must-be-read-only').write_text('no')
    sock = socket.socket()
    sock.settimeout(0.1)
    with pytest.raises(OSError):
        sock.connect(('127.0.0.1', 9))
""",
                encoding="utf-8",
            )
            ok, detail = LIVE.grade_deepswe_workdir(
                work,
                MODULE._run_pytest,
                untrusted=True,
            )
        self.assertTrue(ok, detail)

    def test_untrusted_grading_fails_closed_without_bwrap(self):
        fixture = (
            MODULE.fixtures_root(self.packs) / "cap-deepswe-one-line-fix"
        )
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            LIVE.prepare_deepswe_work(fixture, work)
            LIVE.adapter_scripted_gold(fixture, work)
            with mock.patch.object(LIVE.shutil, "which", return_value=None):
                ok, detail = LIVE.grade_deepswe_workdir(
                    work,
                    MODULE._run_pytest,
                    untrusted=True,
                )
        self.assertFalse(ok)
        self.assertIn("fails closed", detail)

    def test_cheapest_clearing_tier_ignores_cli_order_and_stubs(self):
        rows = [
            {"tier": "cloud_price_perf", "scored": False, "passed": False},
            {"tier": "local_mid", "scored": True, "passed": True},
            {"tier": "slm", "scored": True, "passed": True},
        ]
        self.assertEqual(orchestration.cheapest_clearing_tier(rows), "slm")
