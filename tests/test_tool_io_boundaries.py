"""Explicit policy/storage and byte correctness, beyond original regression tests."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'skills/token-budget/scripts/tool_io_guard.py'
spec = importlib.util.spec_from_file_location('tool_io_boundaries', SOURCE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

# Fixture values are not product defaults or host policy recommendations.
THRESHOLDS = dict(WARN_RESULT_BYTES=32768, HARD_RESULT_BYTES=131072,
                  WARN_GENERATION_BYTES=65536, HARD_GENERATION_BYTES=262144,
                  WARN_INPUT_BYTES=16384, HARD_INPUT_BYTES=131072,
                  HARD_HEREDOC_BYTES=65536, READ_HARD_BYTES=131072,
                  STATUS_READ_MAX_BYTES=4096, MIN_INPUT_SAMPLE_BYTES=512)


class ToolIoBoundaries(unittest.TestCase):
    def setUp(self):
        self.store = tempfile.TemporaryDirectory()
        self.addCleanup(self.store.cleanup)
        self.root = Path(self.store.name)
        self.guard = module.ToolIoGuard(state_dir=self.root, thresholds=THRESHOLDS)

    def test_construct_does_not_create_state(self):
        self.assertEqual(list(self.root.iterdir()), [])

    def test_thresholds_are_required(self):
        with self.assertRaises(TypeError):
            module.ToolIoGuard(state_dir=self.root)
        for values in ({}, dict(THRESHOLDS, unknown=1)):
            with self.assertRaises(ValueError):
                module.ToolIoGuard(state_dir=self.root, thresholds=values)

    def test_thresholds_are_positive_integer_bytes(self):
        for value in (0, -1, True, 1.5, '4096', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                module.ToolIoGuard(state_dir=self.root, thresholds=dict(
                    THRESHOLDS, STATUS_READ_MAX_BYTES=value))

    def test_policy_is_copied(self):
        values = dict(THRESHOLDS)
        guard = module.ToolIoGuard(state_dir=self.root, thresholds=values)
        values['STATUS_READ_MAX_BYTES'] = 1
        self.assertEqual(guard.STATUS_READ_MAX_BYTES, 4096)

    def test_root_must_be_explicit_existing_absolute_private_directory(self):
        regular = self.root / 'file'
        regular.write_text('fixture')
        link = self.root / 'link'
        link.symlink_to(self.root, target_is_directory=True)
        public = self.root / 'shared'
        public.mkdir(mode=0o755)
        public.chmod(0o755)
        for root in (Path('relative'), self.root / 'missing', regular, link, public):
            with self.subTest(root=root), self.assertRaises(ValueError):
                module.ToolIoGuard(state_dir=root, thresholds=THRESHOLDS)

    def test_wrong_owner_rejected(self):
        with patch.object(module.os, 'getuid', return_value=self.root.stat().st_uid + 1):
            with self.assertRaises(ValueError):
                module.ToolIoGuard(state_dir=self.root, thresholds=THRESHOLDS)

    def test_status_cap_is_explicit_and_reported(self):
        guard = module.ToolIoGuard(state_dir=self.root, thresholds=dict(
            THRESHOLDS, STATUS_READ_MAX_BYTES=17))
        self.assertIsNone(guard._check_shell('git status --short | head -c 17'))
        rejection = guard._check_shell('git status --short | head -c 18')
        self.assertIsNotNone(rejection)
        self.assertIn('head -c 17', rejection[1])

    def test_read_cap_is_explicit(self):
        guard = module.ToolIoGuard(state_dir=self.root, thresholds=dict(
            THRESHOLDS, READ_HARD_BYTES=5))
        path = self.root / 'read-fixture'
        path.write_text('12345')
        self.assertIsNotNone(guard._check_read({'path': str(path)}))

    def test_unicode_output_is_utf8_bytes_not_character_count(self):
        self.guard.handle_post({'tool_name': 'fixture', 'tool_output': 'é🌿'})
        row = json.loads(self.guard.EVENTS_PATH.read_text())
        self.assertEqual(row['output_bytes'], 6)
        self.assertNotIn('é', self.guard.EVENTS_PATH.read_text())
        self.assertNotIn('🌿', self.guard.EVENTS_PATH.read_text())

    def test_null_zero_and_json_output_measurements(self):
        for value in (None, 0, {'message': 'é'}):
            self.guard.handle_post({'tool_output': value})
        rows = [json.loads(row) for row in self.guard.EVENTS_PATH.read_text().splitlines()]
        self.assertEqual([row['output_bytes'] for row in rows],
                         [0, 1, len(json.dumps({'message': 'é'}).encode('utf-8'))])

    def test_explicit_epoch_zero_is_not_replaced_by_current_time(self):
        with patch.object(self.guard, '_now', return_value=1700000000):
            self.assertEqual(self.guard._hour_key(0), '19700101T00')

    def test_summary_is_explicit_local_read(self):
        self.guard.handle_post({'tool_name': 'fixture', 'tool_output': 'abc'})
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            self.assertEqual(self.guard.handle_summary(hours=1), 0)
        self.assertIn('out_bytes=3', stream.getvalue())

    def test_instances_do_not_share_policy_or_storage(self):
        with tempfile.TemporaryDirectory() as second:
            other = module.ToolIoGuard(state_dir=Path(second), thresholds=dict(
                THRESHOLDS, STATUS_READ_MAX_BYTES=1))
            self.assertNotEqual(other.EVENTS_PATH, self.guard.EVENTS_PATH)
            self.assertEqual(self.guard.STATUS_READ_MAX_BYTES, 4096)
            self.assertEqual(other.STATUS_READ_MAX_BYTES, 1)

    def test_import_never_resolves_home_or_creates_state(self):
        fresh_spec = importlib.util.spec_from_file_location('fresh_tool_io', SOURCE)
        fresh = importlib.util.module_from_spec(fresh_spec)
        with (patch.object(Path, 'home', side_effect=AssertionError('ambient home')),
              patch.object(Path, 'mkdir', side_effect=AssertionError('state write'))):
            fresh_spec.loader.exec_module(fresh)
