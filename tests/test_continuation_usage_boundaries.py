"""Synthetic reader boundaries only; never inspect a real chat or usage file."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_ci_continuation_usage as fixtures
from test_ci_continuation_usage import EVENT_ID, THREAD_ID, event, usage


class UsageBoundaries(unittest.TestCase):
    def fixture(self):
        return fixtures.ContinuationUsageTests().fixture()

    def measure(self, rows, requested=EVENT_ID):
        with tempfile.TemporaryDirectory() as directory:
            path = fixtures.ContinuationUsageTests().write_rollout(directory, rows)
            return usage.measure_rollout(path, requested)

    def test_longer_event_with_requested_prefix_is_not_a_wake(self):
        rows = self.fixture()
        rows[2]['payload']['output'] = f'<input>Provider event: {EVENT_ID}0</input>'
        with self.assertRaisesRegex(usage.UsageError, 'found 0'):
            self.measure(rows)

    def test_generic_github_event_is_data_not_private_repo_admission(self):
        rows = self.fixture()
        identifier = 'github:example-org/example-repo:123:1'
        rows[2]['payload']['output'] = f'<input>Provider event: {identifier}</input>'
        self.assertEqual(self.measure(rows, identifier)['event_id'], identifier)

    def test_malformed_record_shapes_are_counted(self):
        result = self.measure(self.fixture() + [None, [], {'type':'event_msg','payload':[]}])
        self.assertEqual(result['malformed_lines_skipped'], 3)

    def test_boolean_negative_and_impossible_cache_counters_are_rejected(self):
        for update in ({'input_tokens':True},{'output_tokens':-1},{'cached_input_tokens':251}):
            rows = self.fixture()
            rows[4]['payload']['turn_token_usage'].update(update)
            with self.subTest(update=update), self.assertRaises(usage.UsageError):
                self.measure(rows)

    def test_naive_or_mixed_timestamps_fail_as_usage_errors(self):
        for index in (1,5):
            rows = self.fixture()
            rows[index]['timestamp'] = rows[index]['timestamp'].removesuffix('Z')
            with self.subTest(index=index), self.assertRaisesRegex(usage.UsageError,'timezones'):
                self.measure(rows)

    def test_conflicting_thread_metadata_is_not_last_record_wins(self):
        rows = self.fixture()
        rows.append(event('session_meta',{'id':'00000000-0000-4000-8000-000000000099'},'2026-09-20T06:43:05Z'))
        with self.assertRaisesRegex(usage.UsageError,'conflicting'):
            self.measure(rows)

    def test_cli_requires_explicit_input_and_expected_thread(self):
        with patch('sys.argv',['usage','--event-id',EVENT_ID]), redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as failure:
                usage.main()
        self.assertEqual(failure.exception.code, 2)

    def test_cli_reports_selected_fixture_without_ambient_home(self):
        with tempfile.TemporaryDirectory() as directory:
            path = fixtures.ContinuationUsageTests().write_rollout(directory,self.fixture())
            output = StringIO()
            with patch('sys.argv',['usage','--event-id',EVENT_ID,'--thread',THREAD_ID,'--rollout',str(path)]), \
                 patch.dict('os.environ',{'CODEX_HOME':'/nonexistent'},clear=True), \
                 redirect_stdout(output):
                self.assertEqual(usage.main(),0)
            self.assertEqual(json.loads(output.getvalue())['thread_id'],THREAD_ID)
