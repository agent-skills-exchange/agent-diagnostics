#!/usr/bin/env python3
"""Tests for tool-io-guard bulk-I/O denials and measurement."""

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "skills/token-budget/scripts/tool_io_guard.py"
SPEC = importlib.util.spec_from_file_location("tool_io_guard", SCRIPT)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
guard = None

class ToolIoGuardTests(unittest.TestCase):
    def setUp(self):
        global guard
        self.private_store = tempfile.TemporaryDirectory()
        self.addCleanup(self.private_store.cleanup)
        guard = module.ToolIoGuard(state_dir=Path(self.private_store.name), thresholds={'WARN_RESULT_BYTES': 32768, 'HARD_RESULT_BYTES': 131072, 'WARN_GENERATION_BYTES': 65536, 'HARD_GENERATION_BYTES': 262144, 'WARN_INPUT_BYTES': 16384, 'HARD_INPUT_BYTES': 131072, 'HARD_HEREDOC_BYTES': 65536, 'READ_HARD_BYTES': 131072, 'STATUS_READ_MAX_BYTES': 4096, 'MIN_INPUT_SAMPLE_BYTES': 512})

    def test_allows_compact_status(self):
        out = guard.handle_pre(
            {"tool_name": "Shell", "tool_input": {"command": "git status -sb -- exact/path"}}
        )
        self.assertEqual(out.get("permission"), "allow")

    def test_codex_native_shell_shapes(self):
        from unittest.mock import patch
        with patch.object(guard, "_meter_shell_input"):
            for name in ("exec_command", "functions.exec_command"):
                denied = guard.handle_pre({"tool_name": name, "tool_input": {"cmd": "git status --short"}})
                self.assertEqual(denied["permission"], "deny")
                allowed = guard.handle_pre({"tool_name": name, "tool_input": {"cmd": "git status --short -- exact/path"}})
                self.assertEqual(allowed["permission"], "allow")
                watched = guard.handle_pre({"tool_name": name, "tool_input": {"cmd": "gh run watch 1"}})
                self.assertEqual(watched["permission"], "deny")

    def test_repository_status_requires_byte_cap_or_path(self):
        for command in ("git status --short", "git -C /repo status --porcelain",
                        "git status --short | head -n 100", "git status --short | head -c 9999"):
            self.assertIsNotNone(guard._check_shell(command), command)
        for command in ("git status --short -- exact/path", "git status --short | head -c 4096"):
            self.assertIsNone(guard._check_shell(command), command)

    def test_denies_serial_console(self):
        out = guard.handle_pre(
            {
                "tool_name": "Shell",
                "tool_input": {"command": "picocom -b 115200 /dev/ttyACM0"},
            }
        )
        self.assertEqual(out.get("permission"), "deny")

    def test_denies_unbounded_journalctl(self):
        out = guard.handle_pre(
            {"tool_name": "Shell", "tool_input": {"command": "journalctl -u foo"}}
        )
        self.assertEqual(out.get("permission"), "deny")

    def test_allows_bounded_journalctl(self):
        out = guard.handle_pre(
            {
                "tool_name": "Shell",
                "tool_input": {"command": "journalctl -u foo -n 50"},
            }
        )
        self.assertEqual(out.get("permission"), "allow")

    def test_denies_json_stdout_scan(self):
        out = guard.handle_pre(
            {
                "tool_name": "Shell",
                "tool_input": {
                    "command": "python3 /example/bin/mega-chat-check.py --scan --json --stdout"
                },
            }
        )
        self.assertEqual(out.get("permission"), "deny")

    def test_denies_gh_run_watch(self):
        for cmd in (
            "gh run watch 123456",
            "gh run watch --exit-status",
            "timeout 600 gh run watch 123456",
            "gh run watch 123456 > /tmp/watch.log",
            "gh run wa''tch 123456",
            "gh run wat''ch'' 123456",
        ):
            out = guard.handle_pre(
                {"tool_name": "Shell", "tool_input": {"command": cmd}}
            )
            self.assertEqual(out.get("permission"), "deny", cmd)

    def test_allows_sparse_gh_run_view_json(self):
        out = guard.handle_pre(
            {
                "tool_name": "Shell",
                "tool_input": {
                    "command": "gh run view 123456 --json status,conclusion,url,jobs"
                },
            }
        )
        self.assertEqual(out.get("permission"), "allow")

    def test_denies_unfiltered_gh_run_log_failed(self):
        out = guard.handle_pre(
            {
                "tool_name": "Shell",
                "tool_input": {"command": "gh run view 123456 --log-failed"},
            }
        )
        self.assertEqual(out.get("permission"), "deny")
        for cmd in (
            "gh run view 123456 --l''og-failed",
            "gh run view 123456 --'log'-failed",
            "gh run view 123456 --log-failed > /dev/stdout",
            "gh run view 123456 --log-failed > /dev/fd/1",
            "gh run view 123456 --log-failed > /proc/self/fd/1",
            "gh run view 123456 --log-failed > /dev/tty",
            "gh run view 123456 --log-failed >> /dev/stdout",
            "gh run view 123456 --log-failed 2>/tmp/ci.err",
            "gh run view 123456 --log-failed # | head -20",
            "gh run view 123456 --log-failed # > /tmp/ci.log",
            "gh run view 123456 --log-failed; gh run view 123456 --log-failed > /tmp/ci.log",
        ):
            with self.subTest(cmd=cmd):
                out = guard.handle_pre({"tool_name": "Shell", "tool_input": {"command": cmd}})
                self.assertEqual(out.get("permission"), "deny", cmd)
        for cmd in (
            "gh run view 123456 --log-failed 2>&1",
            "gh run view 123456 --log-failed 2>&1 | tee /tmp/ci.log",
        ):
            out = guard.handle_pre(
                {"tool_name": "Shell", "tool_input": {"command": cmd}}
            )
            self.assertEqual(out.get("permission"), "deny", cmd)
        out = guard.handle_pre(
            {
                "tool_name": "Shell",
                "tool_input": {
                    "command": "gh run view 123456 --log-failed --repo acme/head"
                },
            }
        )
        self.assertEqual(out.get("permission"), "deny")

    def test_allows_filtered_gh_run_log_failed(self):
        out = guard.handle_pre(
            {
                "tool_name": "Shell",
                "tool_input": {
                    "command": (
                        "gh run view 123456 --log-failed > /tmp/ci.log "
                        "&& rg -n 'error:|FAILED' /tmp/ci.log | head -40"
                    )
                },
            }
        )
        self.assertEqual(out.get("permission"), "allow")
        for cmd in (
            "gh run view 123456 --log-failed > 'ci.log'",
            "gh run view 123456 --log-failed >> /tmp/ci.log",
            "gh run view 123456 --log-failed 1>/tmp/ci.log",
            "gh run view 123456 --log-failed | head -20",
        ):
            with self.subTest(cmd=cmd):
                out = guard.handle_pre({"tool_name": "Shell", "tool_input": {"command": cmd}})
                self.assertEqual(out.get("permission"), "allow", cmd)

    def test_allows_gh_run_watch_in_quoted_prose(self):
        """PR titles / echo prose mentioning the ban must not trip the deny."""
        out = guard.handle_pre(
            {
                "tool_name": "Shell",
                "tool_input": {
                    "command": (
                        'gh pr create --title "Hard-deny in-agent gh run watch" '
                        "--body-file /tmp/pr.md"
                    )
                },
            }
        )
        self.assertEqual(out.get("permission"), "allow")
        out2 = guard.handle_pre(
            {
                "tool_name": "Shell",
                "tool_input": {
                    "command": 'echo "do not use gh run watch in agents"'
                },
            }
        )
        self.assertEqual(out2.get("permission"), "allow")

    def test_denies_quoted_shell_code(self):
        for cmd in (
            'bash -c "gh run watch 123456"',
            "sh -c 'gh run view 123456 --log-failed'",
            'eval "gh run watch 123456"',
            'echo "$(gh run watch 123456)"',
            'gh pr create --title "$(gh run watch 123456)"',
            'echo "gh run watch 123456" | bash',
            'python -m "gh run watch 123456"',
            'bash -c "git commit -m \'gh run watch 123456\'"',
            'gh pr create --title "safe"; python -m "gh run watch 123456"',
        ):
            with self.subTest(cmd=cmd):
                out = guard.handle_pre(
                    {"tool_name": "Shell", "tool_input": {"command": cmd}}
                )
                self.assertEqual(out.get("permission"), "deny", cmd)

    def test_rejects_nonregular_log_redirects(self):
        with tempfile.TemporaryDirectory() as temp:
            fifo = Path(temp) / "ci.fifo"
            symlink = Path(temp) / "ci.link"
            directory_link = Path(temp) / "dir.link"
            os.mkfifo(fifo)
            symlink.symlink_to("/dev/stdout")
            directory_link.symlink_to(Path(temp), target_is_directory=True)
            for target in (fifo, symlink):
                with self.subTest(target=target):
                    out = guard.handle_pre({
                        "tool_name": "Shell",
                        "tool_input": {"command": f"gh run view 123 --log-failed > {target}"},
                    })
                    self.assertEqual(out.get("permission"), "deny")
            out = guard.handle_pre({
                "tool_name": "Shell",
                "tool_input": {"command": f"gh run view 123 --log-failed > {directory_link}/ci.log"},
            })
            self.assertEqual(out.get("permission"), "allow")

    def test_allows_inert_quoted_search_and_single_quoted_prose(self):
        for cmd in (
            "rg 'gh run watch' scripts/tool-io-guard.py",
            "grep 'gh run watch' /tmp/notes.txt",
            "rg 'gh run watch' scripts | head -20",
            "git log --grep='gh run watch'",
            "git commit -am 'fix gh run watch'",
            "git commit --message='gh run watch'",
            "git add -A && git commit -m 'fix gh run watch'",
            "gh pr create --body 'use $(gh run watch) in an example'",
            'gh pr create --title="gh run watch example"',
            "printf 'cat foo.log'",
            "echo 'gh run watch'; ls",
        ):
            with self.subTest(cmd=cmd):
                out = guard.handle_pre(
                    {"tool_name": "Shell", "tool_input": {"command": cmd}}
                )
                self.assertEqual(out.get("permission"), "allow", cmd)

    def test_allows_heredoc_mentioning_git_show(self):
        out = guard.handle_pre(
            {
                "tool_name": "Shell",
                "tool_input": {
                    "command": (
                        "git commit -m \"$(cat <<'EOF'\n"
                        "Note about fat git show/diff into chat.\n"
                        "EOF\n)\""
                    )
                },
            }
        )
        self.assertEqual(out.get("permission"), "allow")

    def test_classifies_git_commit_heredoc(self):
        cmd = (
            "git commit -m \"$(cat <<'EOF'\n"
            "Short subject line\n\n"
            "Body mentioning git show is fine.\n"
            "EOF\n)\""
        )
        nbytes, tags, heredoc_max = guard._classify_shell_input(cmd)
        self.assertIn("git_commit_heredoc", tags)
        self.assertIn("heredoc", tags)
        self.assertGreater(nbytes, 0)
        self.assertGreater(heredoc_max, 0)

    def test_classifies_gh_pr_body_file(self):
        cmd = "gh pr create --title 'x' --body-file /tmp/pr.md"
        _, tags, _ = guard._classify_shell_input(cmd)
        self.assertIn("gh_pr_body_file", tags)
        self.assertNotIn("gh_pr_body", tags)

    def test_denies_extreme_heredoc(self):
        body = "x" * (guard.HARD_HEREDOC_BYTES + 10)
        cmd = f"gh pr create --title t --body \"$(cat <<'EOF'\n{body}\nEOF\n)\""
        out = guard.handle_pre(
            {"tool_name": "Shell", "tool_input": {"command": cmd}}
        )
        self.assertEqual(out.get("permission"), "deny")

    def test_pre_records_input_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original_events = guard.EVENTS_PATH
            original_hourly = guard.HOURLY_PATH
            original_state = guard.STATE_DIR
            guard.STATE_DIR = root
            guard.EVENTS_PATH = root / "events.jsonl"
            guard.HOURLY_PATH = root / "hourly.json"
            try:
                cmd = (
                    "git commit -m \"$(cat <<'EOF'\n"
                    + ("body line\n" * 200)
                    + "EOF\n)\""
                )
                out = guard.handle_pre(
                    {
                        "tool_name": "Shell",
                        "conversation_id": "chat-in",
                        "tool_input": {"command": cmd},
                    }
                )
                self.assertEqual(out.get("permission"), "allow")
                rows = [
                    json.loads(line)
                    for line in guard.EVENTS_PATH.read_text().splitlines()
                    if line.strip()
                ]
                self.assertTrue(rows)
                self.assertGreater(rows[-1].get("input_bytes", 0), 0)
                self.assertIn("git_commit_heredoc", rows[-1].get("input_class") or [])
            finally:
                guard.STATE_DIR = original_state
                guard.EVENTS_PATH = original_events
                guard.HOURLY_PATH = original_hourly

    def test_allows_redirected_and_bounded(self):
        out = guard.handle_pre(
            {
                "tool_name": "Shell",
                "tool_input": {
                    "command": "journalctl -u foo > /tmp/j.log && rg -n Error /tmp/j.log | head"
                },
            }
        )
        self.assertEqual(out.get("permission"), "allow")

    def test_denies_large_unbounded_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "big.txt"
            path.write_bytes(b"x" * (guard.READ_HARD_BYTES + 10))
            out = guard.handle_pre(
                {"tool_name": "Read", "tool_input": {"path": str(path)}}
            )
            self.assertEqual(out.get("permission"), "deny")
            out2 = guard.handle_pre(
                {
                    "tool_name": "Read",
                    "tool_input": {"path": str(path), "offset": 1, "limit": 40},
                }
            )
            self.assertEqual(out2.get("permission"), "allow")

    def test_post_records_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original_events = guard.EVENTS_PATH
            original_hourly = guard.HOURLY_PATH
            original_state = guard.STATE_DIR
            guard.STATE_DIR = root
            guard.EVENTS_PATH = root / "events.jsonl"
            guard.HOURLY_PATH = root / "hourly.json"
            try:
                guard.handle_post(
                    {
                        "tool_name": "Shell",
                        "conversation_id": "chat-1",
                        "tool_output": "a" * 1000,
                    }
                )
                rows = [
                    json.loads(line)
                    for line in guard.EVENTS_PATH.read_text().splitlines()
                    if line.strip()
                ]
                self.assertEqual(rows[-1]["output_bytes"], 1000)
                hourly = json.loads(guard.HOURLY_PATH.read_text())
                hour = rows[-1]["hour"]
                self.assertEqual(hourly[hour]["bytes"], 1000)
            finally:
                guard.STATE_DIR = original_state
                guard.EVENTS_PATH = original_events
                guard.HOURLY_PATH = original_hourly


if __name__ == "__main__":
    unittest.main()
