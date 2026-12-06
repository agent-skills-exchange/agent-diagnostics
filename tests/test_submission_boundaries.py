"""Corrected AST/environment and explicit transport/authority boundaries."""
import copy
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from test_capability_submission import LIVE, MODULE, adapter, orchestration, trusted_runner


class SubmissionBoundaries(unittest.TestCase):
    def test_positional_only_executable_annotation_rejected(self):
        with self.assertRaises(ValueError):
            LIVE.validate_deepswe_source('def add(extra: print("inert"), /, a:int, b:int)->int:\n    return a+b\n')

    def test_generic_parameter_rejected(self):
        with self.assertRaises(ValueError):
            LIVE.validate_deepswe_source('def add[T](a:int,b:int)->int:\n    return a+b\n')

    def test_submission_trust_mode_must_be_explicit(self):
        with self.assertRaises(TypeError):
            LIVE.grade_deepswe_workdir(Path('/unused'), trusted_runner)

    def test_sandbox_clears_ambient_environment(self):
        result = mock.Mock(returncode=0, stdout='passed', stderr='')
        with mock.patch.object(LIVE.shutil, 'which', return_value='/synthetic/bwrap'), \
             mock.patch.object(LIVE.subprocess, 'run', return_value=result) as run:
            self.assertTrue(LIVE.sandboxed_pytest(Path('/synthetic/work'))[0])
        args, kwargs = run.call_args
        self.assertIn('--clearenv', args[0])
        self.assertIn('--unshare-all', args[0])
        self.assertIn('--die-with-parent', args[0])
        self.assertIn('PYTEST_DISABLE_PLUGIN_AUTOLOAD', args[0])
        self.assertEqual(kwargs['env'], {'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1'})

    def test_url_credentials_schemes_and_ambiguous_suffixes_rejected(self):
        for value in ('file:///etc/passwd', 'https://user:pass@example.com',
                      'https://example.com?token=redacted', 'https://example.com#fragment',
                      'https://example.com:999999'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                adapter.openai_base(value)

    def test_virtualenv_base_runtime_is_bound_read_only(self):
        result = mock.Mock(returncode=0, stdout='passed', stderr='')
        with mock.patch.object(LIVE.shutil, 'which', return_value='/synthetic/bwrap'), \
             mock.patch.object(LIVE.sys, 'base_prefix', '/synthetic/base-python'), \
             mock.patch.object(LIVE.subprocess, 'run', return_value=result) as run:
            self.assertTrue(LIVE.sandboxed_pytest(Path('/synthetic/work'))[0])
        command = run.call_args.args[0]
        index = command.index('/synthetic/base-python')
        self.assertEqual(command[index-1:index+2], ['--ro-bind', '/synthetic/base-python', '/synthetic/base-python'])

    def test_explicit_transport_receives_original_request_shape(self):
        opener = mock.Mock(return_value=io.BytesIO(b'{"choices":[]}'))
        response = adapter.chat_completion(base_url='https://example.invalid', model='synthetic-model',
            messages=[{'role': 'user', 'content': 'fixture only'}], timeout_s=1, open_url=opener)
        self.assertEqual(response, {'choices': []})
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, 'https://example.invalid/v1/chat/completions')
        self.assertEqual(json.loads(request.data)['model'], 'synthetic-model')

    def test_transport_dependency_cannot_be_omitted(self):
        with self.assertRaises(TypeError):
            adapter.chat_completion(base_url='https://example.invalid', model='fixture', messages=[], timeout_s=1)

    def test_bad_timeout_cannot_reach_transport(self):
        opener = mock.Mock()
        for timeout in (0, -1, True, float('inf'), float('nan')):
            with self.assertRaises(ValueError):
                adapter.chat_completion(base_url='https://example.invalid', model='fixture', messages=[], timeout_s=timeout, open_url=opener)
        opener.assert_not_called()

    def inputs(self, root):
        return {'packs': {'tasks': [{'id': orchestration.L1_TASK_ID, 'fixture': 'cap-deepswe-one-line-fix', 'effort': 'high', 'route_kind': 'agent'}]},
            'floors': {}, 'fixtures_root': root, 'run_pytest': trusted_runner,
            'dry_run_report': lambda packs, floors: {'mode': 'fixture'},
            'endpoint_id': 'synthetic', 'endpoint': {}, 'model': '', 'timeout_s': 2,
            'authorize': mock.Mock(return_value=None), 'open_url': None, 'tiers': ['local_mid'], 'adapter': 'scripted_gold'}

    def test_missing_authority_callback_fails_before_filesystem(self):
        args = self.inputs(Path('/unused'))
        del args['authorize']
        with self.assertRaises(TypeError):
            orchestration.run_live_l1(**args)

    def test_denied_authority_fails_before_fixture_access(self):
        args = self.inputs(Path('/unused'))
        args['authorize'].side_effect = PermissionError('denied')
        with mock.patch.object(Path, 'is_dir') as accessed, self.assertRaises(PermissionError):
            orchestration.run_live_l1(**args)
        accessed.assert_not_called()

    def test_boolean_and_arbitrary_authority_returns_are_rejected(self):
        args = self.inputs(Path('/unused'))
        for value in (True, False, {}, 'approved'):
            args['authorize'].return_value = value
            with mock.patch.object(Path, 'is_dir') as accessed, self.assertRaises(PermissionError):
                orchestration.run_live_l1(**args)
            accessed.assert_not_called()

    def test_real_sandbox_does_not_inherit_synthetic_secret(self):
        fixture = MODULE.fixtures_root({}) / 'cap-deepswe-one-line-fix'
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            LIVE.prepare_deepswe_work(fixture, work)
            LIVE.adapter_scripted_gold(fixture, work)
            (work / 'test_environment.py').write_text('''import os
def test_environment():
    assert 'BRIAR_SYNTHETIC_SECRET' not in os.environ
    assert 'PYTHONPATH' not in os.environ
    assert os.environ.get('PYTEST_DISABLE_PLUGIN_AUTOLOAD') == '1'
''')
            with mock.patch.dict(os.environ, {'BRIAR_SYNTHETIC_SECRET': 'fixture-only', 'PYTHONPATH': '/synthetic'}):
                ok, detail = LIVE.grade_deepswe_workdir(work, trusted_runner, untrusted=True)
            self.assertTrue(ok, detail)

    def test_scripted_gold_uses_no_endpoint_or_transport(self):
        args = self.inputs(MODULE.fixtures_root({}))
        args['open_url'] = mock.Mock(side_effect=AssertionError('no network'))
        report = orchestration.run_live_l1(**args)
        self.assertTrue(report['results'][0]['passed'])
        args['authorize'].assert_called_once()
        args['open_url'].assert_not_called()

    def test_cloud_rows_are_unscored_not_successful_cloud_execution(self):
        args = self.inputs(MODULE.fixtures_root({}))
        args['tiers'] = ['cloud_price_perf']
        report = orchestration.run_live_l1(**args)
        self.assertFalse(report['results'][0]['scored'])
        self.assertFalse(report['results'][0]['passed'])

    def test_private_endpoint_discovery_is_absent(self):
        source = Path(orchestration.__file__).read_text() + Path(adapter.__file__).read_text()
        for marker in ('ENDPOINTS_PATH', 'load_endpoint(', 'Path.home'):
            self.assertNotIn(marker, source)

    def test_invalid_generated_source_never_writes_workfile(self):
        fixture = MODULE.fixtures_root({}) / 'cap-deepswe-one-line-fix'
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            LIVE.prepare_deepswe_work(fixture, work)
            original = (work / 'mathlib.py').read_bytes()
            body = json.dumps({'choices': [{'message': {'content': '```python\nimport os\n```'}}]}).encode()
            opener = mock.Mock(return_value=io.BytesIO(body))
            with self.assertRaises(ValueError):
                adapter.adapter_local_openai(fixture_dir=fixture, work=work,
                    endpoint={'url': 'https://example.invalid'}, model='fixture', timeout_s=1, open_url=opener)
            self.assertEqual((work / 'mathlib.py').read_bytes(), original)
