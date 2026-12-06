"""Load complete original advisory suites with mocked provider interfaces only."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/log-analysis/scripts'
original_path = list(sys.path)
try:
    sys.path.insert(0,str(SCRIPTS))
    import jev_ci_advisory as advisory
    import jev_deferred_advisory as deferred
finally:
    sys.path[:] = original_path


class AdvisoryBoundaries(unittest.TestCase):
    def test_default_child_environment_is_empty_not_inherited(self):
        import json
        report = {'report_schema_version':2,'outcomes':{},'changes_execution':False,
                  'can_authorize':False,'can_mark_ci_green':False,'can_retry_ci':False}
        result = SimpleNamespace(returncode=0,stdout=json.dumps(report),stderr='')
        with patch.dict('os.environ',{'UNRELATED_SECRET':'synthetic-not-real'},clear=True), \
             patch.object(advisory.subprocess,'run',return_value=result) as invoke:
            returned,error = advisory.invoke_preloop({},preloop_bin='/approved/preloop',timeout_seconds=1)
        self.assertIsNone(error)
        self.assertEqual(returned,report)
        self.assertEqual(invoke.call_args.kwargs['env'],{})

    def test_explicit_selected_authentication_survives_without_unrelated_environment(self):
        with patch.dict('os.environ',{'FIXTURE_AUTH':'synthetic-not-real',
                        'UNRELATED_SECRET':'not-forwarded','PYTHONPATH':'not-forwarded'},clear=True):
            selected = advisory.selected_environment(['FIXTURE_AUTH'])
        self.assertEqual(selected,{'FIXTURE_AUTH':'synthetic-not-real'})
        result = SimpleNamespace(returncode=1,stdout='',stderr='unavailable')
        with patch.object(advisory.subprocess,'run',return_value=result) as invoke:
            advisory.invoke_preloop({},preloop_bin='/approved/preloop',timeout_seconds=1,environment=selected)
        self.assertEqual(invoke.call_args.kwargs['env'],selected)

    def test_missing_or_invalid_selected_name_does_not_fall_back_to_ambient(self):
        with patch.dict('os.environ',{},clear=True):
            for names in (['UNAVAILABLE'],['INVALID=NAME'],[''],['BAD\x00NAME']):
                with self.subTest(names=names), self.assertRaises(advisory.EnvelopeError):
                    advisory.selected_environment(names)

    def test_untrusted_fields_cannot_inject_markdown_or_controls(self):
        payload = '`\n![link](https://example.invalid)\u202e<script>&'
        document = advisory.build_unavailable_document({'first_specific_error':payload},payload)
        rendered = advisory.render_markdown(document)
        for token in ('![link]', '<script>', '\u202e', '`\n!'):
            self.assertNotIn(token,rendered)
        self.assertIn('U+0060',rendered)
        self.assertIn('U+000A',rendered)
        self.assertEqual(document['failure_envelope']['first_specific_error'],payload)

    def test_non_numeric_latency_and_malformed_outcome_do_not_crash_display(self):
        document = advisory.build_unavailable_document({},'unavailable')
        for value in ('untrusted', 10**1000, float('nan'), True):
            document['jev_advisory'] = {'latency_ms':value, 'outcomes':{'ci_failure_lane':[]}}
            self.assertIn('unknown ms',advisory.render_markdown(document))

    def test_timeout_validation_precedes_any_cli_invocation(self):
        for value in (0,-1,True,'60'):
            with self.subTest(value=value), patch.object(advisory.subprocess,'run') as invoke:
                report,error = advisory.invoke_preloop({},preloop_bin='not-run',timeout_seconds=value)
                self.assertIsNone(report)
                self.assertIn('positive integer',error)
                invoke.assert_not_called()

    def test_report_flags_are_verified_at_actual_interface(self):
        import json
        report = {'report_schema_version':2,'outcomes':{},'changes_execution':False,
                  'can_authorize':False,'can_mark_ci_green':False,'can_retry_ci':False}
        for name in ('changes_execution','can_authorize','can_mark_ci_green','can_retry_ci'):
            unsafe = dict(report,**{name:True})
            result = SimpleNamespace(returncode=0,stdout=json.dumps(unsafe),stderr='')
            with self.subTest(name=name), patch.object(advisory.subprocess,'run',return_value=result):
                returned,error = advisory.invoke_preloop({},preloop_bin='mock-only',timeout_seconds=1,environment={'PATH':'/usr/bin'})
                self.assertIsNone(returned)
                self.assertIn('read-only',error)

    def test_log_bound_is_applied_before_artifact_generation(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log,context = root/'log.txt',root/'context.json'
            log.write_text('noise\n'*100+'error: outside acquired window')
            context.write_text('{}')
            with patch.object(advisory,'MAX_LOG_CHARS',16), \
                 patch.object(advisory,'extract_envelope',wraps=advisory.extract_envelope) as extract:
                advisory.build_artifacts(log,context,root/'out',preloop_bin='unused',timeout_seconds=1,skip_preloop=True)
            self.assertEqual(len(extract.call_args.args[0]),17)
            self.assertNotIn('outside acquired window',extract.call_args.args[0])

    def test_deferred_artifact_bound_is_read_with_lookahead(self):
        from io import BytesIO
        source = BytesIO(b'x'*100)
        path = unittest.mock.MagicMock()
        path.open.return_value.__enter__.return_value = source
        with patch.object(deferred,'MAX_ARTIFACT_BYTES',8):
            with self.assertRaises(deferred.DeferredAdvisoryError):
                deferred._read_json(path)
        self.assertEqual(source.tell(),9)


def load_tests(loader,standard_tests,pattern):
    original_path = list(sys.path)
    try:
        sys.path.insert(0,str(SCRIPTS))
        for filename,classname in (('test_jev_ci_advisory.py','JevCIAdvisoryTests'),
                                   ('test_jev_deferred_advisory.py','DeferredAdvisoryTests')):
            spec = importlib.util.spec_from_file_location('public_'+filename.removesuffix('.py'),SCRIPTS/filename)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            standard_tests.addTests(loader.loadTestsFromTestCase(getattr(module,classname)))
    finally:
        sys.path[:] = original_path
    return standard_tests
