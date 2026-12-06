"""Independent donor reducer regressions; provider/corpus suites remain pending."""
import importlib.util
from pathlib import Path
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/log-analysis/scripts'
spec = importlib.util.spec_from_file_location('ci_failure_envelope', SCRIPTS / 'ci_failure_envelope.py')
ENVELOPE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ENVELOPE)

class CIFailureEnvelopeTests(unittest.TestCase):
    def test_redaction_covers_tokens_passwords_email_private_key_and_workspace(self):
        raw = (
            "Authorization: Bearer not-a-real-token\n"
            "api_key=not-a-real-key password=not-a-real-password owner@example.invalid\n"
            "-----BEGIN PRIVATE KEY-----\nfixture\n-----END PRIVATE KEY-----\n"
            "fatal error: /github/workspace/src/private.c: No such file"
        )
        cleaned, count = ENVELOPE.sanitize_text(raw)
        self.assertGreaterEqual(count, 5)
        for secret in ("not-a-real-token", "not-a-real-key", "not-a-real-password", "fixture", "owner@example.invalid"):
            self.assertNotIn(secret, cleaned)
        self.assertIn("<workspace>", cleaned)

    def test_log_and_changed_paths_are_bounded(self):
        log = "noise\n" * 40_000 + "error: late error is still scanned locally"
        paths = [f"src/file-{index}.c" for index in range(20)]
        envelope = ENVELOPE.extract_envelope(log, {"changed_paths": paths})
        # Only the changed-path list is truncated; the late log error is still
        # found because the complete bounded log was scanned.
        self.assertTrue(envelope["input_truncated"])
        self.assertIn("late error", envelope["first_specific_error"])
        self.assertEqual(len(envelope["changed_paths"]), ENVELOPE.MAX_CHANGED_PATHS)
        self.assertLessEqual(len(envelope["jev_state"]["text"]), ENVELOPE.MAX_TEXT_CHARS)

    def test_first_specific_error_ignores_generic_terminal_lines(self):
        log = "Error: Process completed with exit code 1.\nmain.c:8:4: error: sensor_id undeclared\n"
        self.assertIn("sensor_id undeclared", ENVELOPE.first_specific_error(log))
        generic = "ninja: build stopped: subcommand failed.\nError: Process completed with exit code 1."
        self.assertIsNone(ENVELOPE.first_specific_error(generic))

    def test_bitbake_wrapper_yields_to_specific_compiler_error(self):
        log = (
            "ERROR: nodejs-native-22.11.0-r0 do_compile: oe_runmake failed\n"
            "ERROR: nodejs-native-22.11.0-r0 do_compile: ExecutionError('/tmp/run', 1)\n"
            "| g++: error: unrecognized command line option '-std=gnu++20'\n"
            "ERROR: Task (nodejs.bb:do_compile) failed with exit code '1'\n"
        )
        self.assertIn("unrecognized command line option", ENVELOPE.first_specific_error(log))

    def test_bitbake_earliest_error_wins_even_when_other_tasks_continue(self):
        log = (
            "NOTE: Running task 91 of 100\n"
            "ERROR: Layer 'meta-partner' depends on layer 'fsl-sdk-release', but this layer is not enabled\n"
            "NOTE: recipe unrelated-1.0: task do_compile: Succeeded\n"
            "ERROR: later-1.0 do_compile: oe_runmake failed\n"
            "| later.c:44:9: error: unrelated later failure\n"
            "NOTE: Tasks Summary: Attempted 100 tasks\n"
        )
        error = ENVELOPE.first_specific_error(log)
        self.assertIn("Layer 'meta-partner' depends", error)
        self.assertNotIn("later.c", error)

    def test_bitbake_wrapper_keeps_diagnostic_when_tasks_finish_after_failure(self):
        log = (
            "ERROR: panel-demo-1.0 do_compile: oe_runmake failed\n"
            "ERROR: panel-demo-1.0 do_compile: ExecutionError('/tmp/run', 1)\n"
            "| panel.c:81:12: error: 'rotation' undeclared\n"
            "NOTE: recipe other-1.0: task do_package: Succeeded\n"
            "NOTE: recipe another-1.0: task do_rootfs: Succeeded\n"
            "ERROR: Task (panel-demo.bb:do_compile) failed with exit code '1'\n"
        )
        error = ENVELOPE.first_specific_error(log)
        self.assertIn("do_compile: oe_runmake failed", error)
        self.assertIn("'rotation' undeclared", error)

    def test_android_repo_and_runner_failures_are_specific(self):
        repo = "Repository for example_board_arm64 not found in the LineageOS repository list."
        shutdown = "The runner has received a shutdown signal. This can happen when the runner service is stopped."
        self.assertEqual(ENVELOPE.first_specific_error(repo), repo)
        self.assertEqual(ENVELOPE.first_specific_error(shutdown), shutdown)

    def test_changed_dot_github_path_is_preserved(self):
        envelope = ENVELOPE.extract_envelope(
            "Invalid workflow file: yaml syntax error", {"changed_paths": [".github/workflows/ci.yml"]}
        )
        self.assertEqual(envelope["changed_paths"], [".github/workflows/ci.yml"])
