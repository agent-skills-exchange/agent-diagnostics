"""Seven original offline schema/report/five-grader regressions."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
ROOT = Path(__file__).resolve().parents[1] / 'skills/harness-gauntlet'
SPEC = importlib.util.spec_from_file_location('capability_offline', ROOT / 'scripts/capability_offline.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

class CapabilityRingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packs = json.loads((ROOT / "corpus/capability-packs-v1.json").read_text(encoding="utf-8"))
        cls.floors = json.loads((ROOT / "corpus/capability-floors-v1.json").read_text(encoding="utf-8"))

    def test_shipped_corpus_validates(self):
        self.assertEqual(MODULE.validate_packs(self.packs), [])
        self.assertEqual(MODULE.validate_floors(self.floors, self.packs), [])

    def test_missing_harness_pin_fails(self):
        packs = copy.deepcopy(self.packs)
        packs["harness_pin"]["no_send"] = False
        errs = MODULE.validate_packs(packs)
        self.assertTrue(any("no_send" in e for e in errs))

    def test_unknown_route_kind_fails(self):
        packs = copy.deepcopy(self.packs)
        packs["tasks"][0]["route_kind"] = "not-a-kind"
        errs = MODULE.validate_packs(packs)
        self.assertTrue(any("unknown route_kind" in e for e in errs))

    def test_gating_stub_floors_rejected(self):
        floors = copy.deepcopy(self.floors)
        floors["gating"] = True
        errs = MODULE.validate_floors(floors, self.packs)
        self.assertTrue(any("gating" in e for e in errs))

    def test_ready_without_fixture_fails(self):
        packs = copy.deepcopy(self.packs)
        packs["tasks"][0]["fixture"] = "does-not-exist"
        errs = MODULE.validate_packs(packs)
        self.assertTrue(any("missing fixture" in e for e in errs))

    def test_dry_run_main_writes_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            code = MODULE.main(["--report-dir", str(out)])
            self.assertEqual(code, 0)
            report = json.loads((out / "capability-latest.json").read_text(encoding="utf-8"))
            self.assertEqual(report["ring"], "B")
            self.assertEqual(report["mode"], "dry_run")
            self.assertFalse(report["live_scoring"])
            self.assertGreaterEqual(report["ready_count"], 1)

    def test_fixtures_self_check_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            code = MODULE.main(["--fixtures", "--report-dir", str(out)])
            self.assertEqual(code, 0)
            report = json.loads((out / "capability-latest.json").read_text(encoding="utf-8"))
            self.assertEqual(report["mode"], "fixtures")
            self.assertTrue(report["fixture_check"]["all_passed"])
