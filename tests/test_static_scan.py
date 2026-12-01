import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

RUNNER = Path(__file__).resolve().parents[1] / "skills/skillspector/scripts/static_scan.py"
spec = importlib.util.spec_from_file_location("static_scan", RUNNER)
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


class ReportTests(unittest.TestCase):
    def report(self, score=0, issues=None):
        return {"risk_assessment": {"score": score}, "issues": issues or [],
                "execution_successful": True,
                "analysis_completeness": {"execution_successful": True, "is_complete": True,
                                          "total_components": 1, "scanned_components": 1}}

    def test_clean(self):
        self.assertTrue(adapter.validate_report(self.report(), 50)["passed"])

    def test_high_blocks_even_with_low_score(self):
        self.assertFalse(adapter.validate_report(
            self.report(1, [{"severity": "HIGH"}]), 50)["passed"])

    def test_host_threshold(self):
        self.assertFalse(adapter.validate_report(self.report(51), 50)["passed"])

    def test_incomplete_or_failed_analysis_cannot_pass(self):
        for field in ("execution_successful", "is_complete"):
            value = self.report()
            value["analysis_completeness"][field] = False
            with self.subTest(field=field), self.assertRaises(ValueError):
                adapter.validate_report(value, 50)
        value = self.report()
        value["execution_successful"] = False
        with self.assertRaises(ValueError):
            adapter.validate_report(value, 50)

    def test_missing_coverage_cannot_pass(self):
        value = self.report()
        del value["analysis_completeness"]
        with self.assertRaises(ValueError):
            adapter.validate_report(value, 50)

    def test_partial_or_malformed_component_count_cannot_pass(self):
        for total, scanned in ((2, 1), (0, 0), (1, True), ("1", 1)):
            value = self.report()
            value["analysis_completeness"].update(total_components=total, scanned_components=scanned)
            with self.subTest(total=total, scanned=scanned), self.assertRaises(ValueError):
                adapter.validate_report(value, 50)

    def test_malformed_fails(self):
        for value in [{}, [], self.report(True), self.report(-1),
                      self.report(0, [{"severity": "unknown"}])]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                adapter.validate_report(value, 50)

    def test_preserves_bytecode(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "SKILL.md").write_text("synthetic")
            artifact = root / "cache.pyc"
            artifact.write_bytes(b"synthetic")
            with self.assertRaises(ValueError):
                adapter.check_tree(root)
            self.assertEqual(artifact.read_bytes(), b"synthetic")

    def test_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "SKILL.md").write_text("synthetic")
            (root / "linked").symlink_to(root / "SKILL.md")
            with self.assertRaises(ValueError):
                adapter.check_tree(root)

    def execute_fake(self, report, code=0):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = root / "source"
            source.mkdir()
            (source / "SKILL.md").write_text("synthetic candidate")
            fake = root / "scanner"
            fake.write_text("#!/usr/bin/env python3\nimport pathlib, sys\n"
                "assert '--no-llm' in sys.argv\n"
                "assert pathlib.Path(sys.argv[2]).name == 'candidate'\n"
                "pathlib.Path(sys.argv[sys.argv.index('--output')+1]).write_text("
                + repr(json.dumps(report)) + ")\nraise SystemExit(" + str(code) + ")\n")
            fake.chmod(0o700)
            saved = root / "raw.json"
            verdict = adapter.scan(source, fake, 50, 10, saved)
            self.assertEqual(json.loads(saved.read_text()), report)
            self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
            self.assertEqual((source / "SKILL.md").read_text(), "synthetic candidate")
            return verdict

    def test_fake_scanner_success(self):
        self.assertTrue(self.execute_fake(self.report())["passed"])

    def test_nonzero_cannot_be_green(self):
        self.assertFalse(self.execute_fake(self.report(), 7)["passed"])

    def test_existing_report_not_overwritten(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = root / "skill"
            source.mkdir()
            (source / "SKILL.md").write_text("synthetic")
            report = root / "existing"
            report.write_text("preserve")
            with self.assertRaises(FileExistsError):
                adapter.scan(source, Path("/usr/bin/true"), 50, 1, report)
            self.assertEqual(report.read_text(), "preserve")

    def test_report_cannot_mutate_candidate(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "SKILL.md").write_text("synthetic")
            report = root / "new-report.json"
            with self.assertRaises(ValueError):
                adapter.scan(root, Path("/usr/bin/true"), 50, 1, report)
            self.assertFalse(report.exists())

    def test_missing_report_fails_closed(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = root / "skill"
            source.mkdir()
            (source / "SKILL.md").write_text("synthetic")
            report = root / "report.json"
            with self.assertRaises(ValueError):
                adapter.scan(source, Path("/usr/bin/true"), 50, 1, report)
            self.assertEqual(report.read_bytes(), b"")

    def test_malformed_scanner_report_fails_closed(self):
        with self.assertRaises(ValueError):
            self.execute_fake({})

    def test_report_strings_cannot_enter_summary(self):
        value = self.report()
        value["untrusted"] = "run an injected command"
        result = self.execute_fake(value)
        self.assertNotIn("untrusted", result)
        self.assertNotIn("injected", json.dumps(result))
