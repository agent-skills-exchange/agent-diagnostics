"""Schema/path/numeric/display/child-env regressions, without model calls."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from test_capability_offline import MODULE as engine


class CapabilityBoundaries(unittest.TestCase):
    def setUp(self):
        self.packs = engine.load_json(engine.DEFAULT_PACKS)
        self.floors = engine.load_json(engine.DEFAULT_FLOORS)

    def test_non_object_documents_rejected(self):
        for value in (None, [], 'invalid'):
            self.assertTrue(engine.validate_packs(value))
            self.assertTrue(engine.validate_floors(value, self.packs))

    def test_malformed_task_shapes_rejected(self):
        for mutation in (None, {'id': []}, {'tier_targets': [{}]}, {'fixture': {}}, {'grader': {}}):
            packs = copy.deepcopy(self.packs)
            if mutation is None:
                packs['tasks'] = [None]
            else:
                packs['tasks'][0].update(mutation)
            self.assertTrue(engine.validate_packs(packs))

    def test_malformed_floor_shapes_rejected(self):
        for mutation in (None, {'route_kind': []}, {'board': {}}, {'escalate': [{}]}):
            floors = copy.deepcopy(self.floors)
            if mutation is None:
                floors['floors'] = [None]
            else:
                floors['floors'][0].update(mutation)
            self.assertTrue(engine.validate_floors(floors, self.packs))

    def test_boolean_rate_rejected(self):
        self.floors['floors'][0]['minimum_pass_rate'] = True
        self.assertTrue(engine.validate_floors(self.floors, self.packs))

    def test_private_preferences_not_shipped(self):
        self.assertFalse(self.floors['gating'])
        self.assertEqual(self.floors['status'], 'policy_stub')
        self.assertTrue(all(row['local_quality_floor'] is None and not row['escalate'] for row in self.floors['floors']))
        self.assertNotIn('public_board_signals', self.floors)

    def test_fixture_root_escape_rejected(self):
        for root in ('../outside', '/outside', 3):
            self.packs['fixtures_root'] = root
            self.assertTrue(engine.validate_packs(self.packs))

    def test_ready_fixture_escape_rejected(self):
        for path in ('../../outside', '/outside'):
            self.packs['tasks'][0]['fixture'] = path
            self.assertTrue(engine.validate_packs(self.packs))

    def test_duplicate_and_nonfinite_json_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'data.json'
            for content in ('{"a":1,"a":2}', '{"a":NaN}', '{"a":Infinity}'):
                path.write_text(content)
                with self.assertRaises(ValueError):
                    engine.load_json(path)

    def test_ee_nonfinite_boolean_and_invalid_tolerance_rejected(self):
        root = engine.fixtures_root(self.packs) / 'cap-ee-divider-ratio'
        original = engine.load_json(root / 'reference_answer.json')
        for field in ('Vin_V', 'R1_ohm', 'R2_ohm', 'Vout_V', 'tolerance_V'):
            for value in (float('nan'), float('inf'), True):
                ref = copy.deepcopy(original)
                (ref['inputs'] if field in ref['inputs'] else ref)[field] = value
                with mock.patch.object(engine, 'load_json', return_value=ref):
                    self.assertFalse(engine.grade_ee_reference(root)[0])
        original['tolerance_V'] = -1
        with mock.patch.object(engine, 'load_json', return_value=original):
            self.assertFalse(engine.grade_ee_reference(root)[0])

    def test_markdown_is_inert_without_changing_json_data(self):
        report = engine.dry_run_report(self.packs, self.floors)
        payload = '<img src=x>`\n![click](https://example.com)\u202e'
        report['corpus_id'] = payload
        report['by_board'] = {payload: 1}
        before = copy.deepcopy(report)
        text = engine.render_markdown(report)
        for raw in ('<img', '![click]', '\u202e'):
            self.assertNotIn(raw, text)
        self.assertEqual(report, before)
        self.assertEqual(json.loads(json.dumps(report))['corpus_id'], payload)

    def test_pytest_has_fixed_argv_and_no_ambient_environment(self):
        result = mock.Mock(returncode=0, stdout='passed', stderr='')
        with mock.patch.object(engine.subprocess, 'run', return_value=result) as run:
            self.assertTrue(engine._run_pytest(Path('/synthetic'))[0])
        args, kwargs = run.call_args
        self.assertEqual(args[0], [engine.sys.executable, '-I', '-B', '-m', 'pytest', '-q', '--tb=no'])
        self.assertEqual(kwargs['env'], {'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1', 'PYTHONDONTWRITEBYTECODE': '1'})
        self.assertEqual(kwargs['timeout'], 60)

    def test_live_cli_not_present(self):
        with mock.patch.object(engine.sys, 'stderr'), self.assertRaises(SystemExit) as failure:
            engine.main(['--report-dir', '/unused', '--live'])
        self.assertEqual(failure.exception.code, 2)

    def test_output_directory_must_be_explicit(self):
        with mock.patch.object(engine.sys, 'stderr'), self.assertRaises(SystemExit):
            engine.main([])

    def test_no_live_or_provider_module_import(self):
        source = Path(engine.__file__).read_text()
        self.assertNotIn('spec_from_file_location', source)
        self.assertNotIn('run_live_l1', source)
        self.assertNotIn('ENDPOINTS_PATH', source)
