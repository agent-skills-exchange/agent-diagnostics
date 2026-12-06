"""Explicit host policy, adapter separation and source coverage boundaries."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'skills/token-budget/scripts/large_chat.py'
spec = importlib.util.spec_from_file_location('large_chat_boundary', SOURCE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class LargeChatBoundaries(unittest.TestCase):
    def setUp(self):
        self.store = tempfile.TemporaryDirectory()
        self.addCleanup(self.store.cleanup)
        self.root = Path(self.store.name)
        self.options = dict(state_dir=self.root, projects_dir=self.root,
            warn_usd=5, critical_usd=10, cache_ttl_seconds=300, realert_seconds=86400,
            page_size=500, max_pages=40, notable_context_percent=50)

    def make(self, **changes):
        return module.LargeChatDiagnostics(**dict(self.options, **changes))

    def test_explicit_complete_policy_is_required(self):
        for name in self.options:
            values = dict(self.options)
            del values[name]
            with self.subTest(name=name), self.assertRaises(TypeError):
                module.LargeChatDiagnostics(**values)

    def test_policy_numbers_are_finite_nonnegative_not_boolean(self):
        for name in ('warn_usd', 'critical_usd', 'cache_ttl_seconds',
                     'realert_seconds', 'notable_context_percent'):
            for value in (float('nan'), float('inf'), -1, True, '5'):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    self.make(**{name: value})
        with self.assertRaises(ValueError):
            self.make(warn_usd=11, critical_usd=10)

    def test_page_counts_are_positive_integer_choices(self):
        for name in ('page_size', 'max_pages'):
            for value in (0, -1, True, 1.5):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    self.make(**{name: value})

    def test_construction_has_no_side_effects_or_native_adapter(self):
        calls = []
        checker = self.make(auth_token=lambda: calls.append('auth'),
                            dashboard=lambda *args: calls.append('dashboard'))
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(calls, [])
        self.assertEqual(checker.last_fetch_status, 'not-requested')
        self.assertFalse(hasattr(checker, '_send_briar'))
        self.assertFalse(hasattr(checker, '_load_composers'))

    def test_offline_is_default_and_never_asks_for_credentials(self):
        def forbidden(*args):
            self.fail('unexpected adapter execution')
        checker = self.make(auth_token=forbidden, dashboard=forbidden)
        self.assertEqual(checker._fetch_usage_by_conv(), {})
        self.assertEqual(checker.last_fetch_status, 'offline-cache')

    def test_missing_auth_is_explicit_unavailable_cache(self):
        checker = self.make()
        self.assertEqual(checker._fetch_usage_by_conv(offline=False), {})
        self.assertEqual(checker.last_fetch_status, 'no-auth-cache')

    def test_default_evaluation_has_no_personal_or_notification_message(self):
        checker = self.make()
        with patch.object(checker, '_transcript_stats', return_value={}), \
             patch.object(checker, '_worker_ids', return_value=[]):
            action = checker.evaluate_one({'composerId': 'example'},
                                         {'example': {'token_cost_usd': 20}}, {})
        self.assertEqual(action['tier'], 'critical')
        self.assertEqual(action['wa_message'], '')
        self.assertEqual(action['followup_message'], '')

    def test_message_builders_are_explicit_and_no_sender_is_called(self):
        checker = self.make(message_builder=lambda *args: 'synthetic message',
                            followup_builder=lambda *args: 'synthetic followup')
        with patch.object(checker, '_transcript_stats', return_value={}), \
             patch.object(checker, '_worker_ids', return_value=[]):
            action = checker.evaluate_one({'composerId': 'example'},
                                         {'example': {'token_cost_usd': 20}}, {})
        self.assertEqual(action['wa_message'], 'synthetic message')
        self.assertEqual(action['followup_message'], 'synthetic followup')

    def test_adapter_configuration_is_typed(self):
        for name in ('auth_token', 'dashboard', 'message_builder', 'followup_builder'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.make(**{name: 'not callable'})

    def test_policy_is_not_shared_between_instances(self):
        one = self.make(warn_usd=1, critical_usd=2)
        two = self.make(warn_usd=3, critical_usd=4)
        self.assertEqual(one._tier(None, {'charged_usd': 2}), 'critical')
        self.assertEqual(two._tier(None, {'charged_usd': 2}), 'none')

    def test_partial_last_page_never_advances_cache_watermark(self):
        def dashboard(token, endpoint, payload):
            if endpoint.endswith('GetCurrentPeriodUsage'):
                return {'billingCycleStart': 'start', 'billingCycleEnd': 'end'}
            return {'usageEventsDisplay': [{'conversationId': 'example', 'chargedCents': 100}]}
        checker = self.make(page_size=1, max_pages=1, auth_token=lambda: 'fixture', dashboard=dashboard)
        self.assertEqual(checker._fetch_usage_by_conv(force=True, offline=False), {})
        self.assertEqual(checker.last_fetch_status, 'page-limit-incomplete-cache')
        self.assertFalse(checker.USAGE_CACHE_PATH.exists())
        self.assertFalse(checker.TOKEN_COST_CACHE_PATH.exists())

    def test_explicit_refresh_uses_supplied_adapter_and_retains_source_status(self):
        calls = []
        def dashboard(token, endpoint, payload):
            calls.append((endpoint, payload))
            if endpoint.endswith('GetCurrentPeriodUsage'):
                return {'billingCycleStart': 'start', 'billingCycleEnd': 'end'}
            return {'usageEventsDisplay': [{'conversationId': 'example', 'chargedCents': 100}]}
        checker = self.make(page_size=2, max_pages=1, auth_token=lambda: 'fixture', dashboard=dashboard)
        self.assertEqual(checker._fetch_usage_by_conv(force=True, offline=False)['example']['charged_usd'], 1)
        self.assertEqual(checker.last_fetch_status, 'refreshed')
        self.assertEqual(calls[1][1]['pageSize'], 2)
        self.assertEqual(calls[1][1]['startDate'], 'start')
        self.assertNotIn('fixture', checker.USAGE_CACHE_PATH.read_text())

    def test_missing_usage_is_visible_and_duplicate_ids_not_double_counted(self):
        row = self.make()._sum_usage(['example', 'example', 'missing'],
                                     {'example': {'charged_usd': 1}})
        self.assertEqual(row['charged_usd'], 1)
        self.assertEqual(row['missing_usage_ids'], ['missing'])

    def test_no_import_home_or_filesystem_write(self):
        fresh_spec = importlib.util.spec_from_file_location('large_chat_fresh', SOURCE)
        fresh = importlib.util.module_from_spec(fresh_spec)
        with (patch.object(Path, 'home', side_effect=AssertionError('ambient home')),
              patch.object(Path, 'mkdir', side_effect=AssertionError('state write'))):
            fresh_spec.loader.exec_module(fresh)

    def test_partial_transcripts_are_not_claimed_complete(self):
        checker = self.make()
        self.assertEqual(checker._transcript_stats('example')['read_status'], 'not-found')
        transcript = self.root / 'project/agent-transcripts/example/example.jsonl'
        transcript.parent.mkdir(parents=True)
        transcript.write_text('{"role":"assistant"}\ninvalid\n')
        partial = checker._transcript_stats('example')
        self.assertEqual(partial['read_status'], 'partial')
        self.assertEqual(partial['assistant_messages'], 1)
        transcript.write_text('{"role":"assistant"}\n')
        self.assertEqual(checker._transcript_stats('example')['read_status'], 'parsed')

    def test_exhausted_refresh_preserves_existing_cache_exactly(self):
        def dashboard(token, endpoint, payload):
            if endpoint.endswith('GetCurrentPeriodUsage'):
                return {'billingCycleStart': 'start', 'billingCycleEnd': 'end'}
            return {'usageEventsDisplay': [{'conversationId': 'example', 'chargedCents': 100}]}
        checker = self.make(page_size=1, max_pages=1, auth_token=lambda: 'fixture', dashboard=dashboard)
        old = json.dumps({'fetched_at': 1, 'by_conv': {'example': {'charged_usd': 9}}})
        checker.USAGE_CACHE_PATH.write_text(old)
        result = checker._fetch_usage_by_conv(force=True, offline=False)
        self.assertEqual(result['example']['charged_usd'], 9)
        self.assertEqual(checker.USAGE_CACHE_PATH.read_text(), old)
        self.assertEqual(checker.last_fetch_status, 'page-limit-incomplete-cache')

    def test_adapter_failure_returns_unverified_cache_without_error_text(self):
        def broken(*args):
            raise RuntimeError('private callback detail')
        checker = self.make(auth_token=lambda: 'fixture', dashboard=broken)
        self.assertEqual(checker._fetch_usage_by_conv(force=True, offline=False), {})
        self.assertEqual(checker.last_fetch_status, 'refresh-failed-cache')
        self.assertEqual(list(self.root.iterdir()), [])

    def test_roots_and_private_storage_are_explicit(self):
        link = self.root / 'link'
        link.symlink_to(self.root, target_is_directory=True)
        for root in (Path('relative'), self.root / 'missing', link):
            for name in ('state_dir', 'projects_dir'):
                with self.subTest(root=root, name=name), self.assertRaises(ValueError):
                    self.make(**{name: root})
        self.root.chmod(0o755)
        with self.assertRaises(ValueError):
            self.make()
        self.root.chmod(0o700)
