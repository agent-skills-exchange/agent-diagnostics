"""Deterministic adapter and transport checks, without sockets/providers/SDK startup."""
import copy
import hashlib
import importlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
import urllib.error

from test_jev_sensor import sensor

previous_path = list(sys.path)
try:
    scripts = Path(__file__).resolve().parents[1] / 'skills'
    sys.path[:0] = [str(scripts / 'log-analysis/scripts'), str(scripts / 'harness-gauntlet/scripts')]
    import jev_mcp_adapter as adapter
    import jev_mcp_envelope as envelope
    import jev_http as transport
finally:
    sys.path[:] = previous_path


def fixture():
    return dict(failed_job='build', failed_step='compile', first_specific_error='undefined symbol',
                target=dict(build_system='example'), changed_paths=['src/main.c'],
                artifact_identity=dict(name='log', sha256='a' * 64), input_truncated=False)


def report():
    return dict(report_schema_version=2, outcomes={}, changes_execution=False,
                can_authorize=False, can_mark_ci_green=False, can_retry_ci=False)


class MCPBoundaryTests(unittest.TestCase):
    def test_exact_envelope_is_preserved(self):
        value = fixture()
        before = copy.deepcopy(value)
        self.assertEqual(envelope.validate_mcp_envelope(value), before)
        self.assertEqual(value, before)

    def test_unsupported_envelope_shapes(self):
        for value in (None, [], {}, dict(fixture(), raw_log='unbounded')):
            with self.subTest(value=type(value)), self.assertRaises(envelope.EnvelopeError):
                envelope.validate_mcp_envelope(value)

    def test_target_paths_artifact_and_boolean_contracts(self):
        for field, value in (('target', {'unsupported': 'x'}), ('target', []),
                             ('changed_paths', [None]), ('changed_paths', ['x'] * (envelope.MAX_CHANGED_PATHS + 1)),
                             ('artifact_identity', {}), ('artifact_identity', {'sha256': 'wrong'}),
                             ('input_truncated', 0), ('failed_job', 'x' * 201)):
            item = fixture()
            item[field] = value
            with self.subTest(field=field), self.assertRaises(envelope.EnvelopeError):
                envelope.validate_mcp_envelope(item)

    def test_unsanitized_secrets_rejected_before_advisor(self):
        advisor = Mock()
        value = fixture()
        value['first_specific_error'] = 'Authorization: Bearer synthetic-secret-token'
        with self.assertRaises(envelope.EnvelopeError):
            adapter.triage_ci_failure(value, advisor=advisor)
        advisor.assert_not_called()

    def test_advisor_receives_only_validated_rendered_state(self):
        result = report()
        advisor = Mock(return_value=result)
        actual = adapter.triage_ci_failure(fixture(), advisor=advisor)
        state = advisor.call_args.args[0]
        self.assertEqual(set(state), {'kind', 'origin', 'text'})
        self.assertEqual(state['kind'], 'ci_failure')
        self.assertIn('undefined symbol', state['text'])
        self.assertEqual(actual['transport'], 'mcp_advisory')
        self.assertNotIn('transport', result)

    def test_missing_or_changed_control_flags_rejected(self):
        for field in ('changes_execution', 'can_authorize', 'can_mark_ci_green', 'can_retry_ci'):
            for value in (True, None, 0):
                result = report()
                result[field] = value
                with self.subTest(field=field, value=value), self.assertRaises(envelope.EnvelopeError):
                    adapter.triage_ci_failure(fixture(), advisor=lambda state: result)
        with self.assertRaises(envelope.EnvelopeError):
            adapter.triage_ci_failure(fixture(), advisor=lambda state: [])

    def test_factory_has_no_import_time_sdk_or_listener(self):
        factory = Mock()
        server = factory.return_value
        server.tool.return_value = lambda function: function
        with patch.dict('os.environ', {'TYPESAFE_API_KEY': 'ambient-secret'}, clear=True):
            with patch.object(sys, 'path', [str(scripts / 'log-analysis/scripts')] + sys.path):
                importlib.reload(adapter)
            factory.assert_not_called()
            self.assertIs(adapter.create_server(advisor=Mock(), server_factory=factory,
                                                tool_error=RuntimeError), server)
        server.run.assert_not_called()
        server.tool.assert_called_once_with()
        self.assertFalse(hasattr(adapter, 'mcp'))

    def test_tool_error_does_not_disclose_advisor_exception(self):
        registered = {}
        class FakeServer:
            def __init__(self, *args, **kwargs):
                pass
            def tool(self):
                def register(function):
                    registered[function.__name__] = function
                    return function
                return register
        adapter.create_server(advisor=Mock(side_effect=RuntimeError('secret response body')),
                              server_factory=FakeServer, tool_error=ValueError)
        self.assertEqual(set(registered), {'jev_ci_triage'})
        with self.assertRaisesRegex(ValueError, r'^CI advisory unavailable \(RuntimeError\)$'):
            registered['jev_ci_triage'](fixture())


class HTTPBoundaryTests(unittest.TestCase):
    def call(self, raw=b'{"answers":{}}', **changes):
        options = dict(endpoint='https://example.invalid/advisory', api_key='synthetic-key',
                       payload={'state': 'synthetic'}, timeout=2,
                       authorize=Mock(return_value=None), max_response_bytes=1024)
        options.update(changes)
        response = Mock()
        response.read.return_value = raw
        opener = Mock()
        opener.open.return_value.__enter__ = Mock(return_value=response)
        opener.open.return_value.__exit__ = Mock(return_value=False)
        with patch.object(transport.urllib.request, 'build_opener', return_value=opener) as builder:
            result = transport.post_system_one(**options)
        return result, options, opener, response, builder

    def test_exact_post_binding_and_bounded_read(self):
        result, options, opener, response, builder = self.call()
        self.assertEqual(result, {'answers': {}})
        request = opener.open.call_args.args[0]
        self.assertEqual(request.method, 'POST')
        self.assertEqual(request.get_header('Authorization'), 'Bearer synthetic-key')
        binding = options['authorize'].call_args.args[0]
        self.assertEqual(binding['endpoint'], request.full_url)
        self.assertEqual(binding['body_sha256'], hashlib.sha256(request.data).hexdigest())
        self.assertNotIn('synthetic-key', json.dumps(binding))
        self.assertEqual(builder.call_args.args[0].proxies, {})
        self.assertIsInstance(builder.call_args.args[1], transport.NoRedirect)
        response.read.assert_called_once_with(1025)
        opener.open.assert_called_once_with(request, timeout=2)

    def test_denial_prevents_opener_construction(self):
        with patch.object(transport.urllib.request, 'build_opener') as builder:
            for verifier in (Mock(side_effect=PermissionError('denied')), lambda binding: True,
                             lambda binding: False, lambda binding: 'approved'):
                with self.subTest(verifier=type(verifier)), self.assertRaises((PermissionError, ValueError)):
                    transport.post_system_one('https://example.invalid', '', {}, 1,
                                              authorize=verifier, max_response_bytes=1)
            builder.assert_not_called()

    def test_invalid_configuration_prevents_authorization_and_io(self):
        verifier = Mock()
        with patch.object(transport.urllib.request, 'build_opener') as builder:
            for change in (dict(endpoint='http://example.invalid'), dict(endpoint='https://u:p@example.invalid'),
                           dict(endpoint='https://example.invalid/#fragment'), dict(endpoint='https://example.invalid:bad'),
                           dict(endpoint='https://example.invalid/\n'), dict(api_key='bad\nheader'),
                           dict(timeout=True), dict(timeout=float('nan')), dict(timeout=0),
                           dict(max_response_bytes=True), dict(max_response_bytes=0),
                           dict(payload=[]), dict(payload={'bad': float('nan')})):
                values = dict(endpoint='https://example.invalid', api_key='', payload={}, timeout=1,
                              authorize=verifier, max_response_bytes=10)
                values.update(change)
                with self.subTest(change=change), self.assertRaises(ValueError):
                    transport.post_system_one(**values)
            verifier.assert_not_called()
            builder.assert_not_called()

    def test_malformed_provider_data_redacted(self):
        for raw in (b'[]', b'not-json-secret', b'{"x":1,"x":2}', b'{"x":NaN}', b'\xff'):
            with self.subTest(raw=raw), self.assertRaisesRegex(sensor.JevError, '^provider timed out or returned invalid JSON$'):
                self.call(raw)

    def test_response_bound_is_enforced(self):
        with self.assertRaisesRegex(sensor.JevError, 'exceeded commissioned byte bound'):
            self.call(b'12345', max_response_bytes=4)

    def test_redirect_is_never_followed(self):
        with self.assertRaisesRegex(sensor.JevError, 'redirects are not accepted'):
            transport.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://other.invalid')

    def test_network_and_http_errors_redacted(self):
        errors = (urllib.error.HTTPError('https://example.invalid', 403, 'secret', {}, io.BytesIO(b'secret')),
                  urllib.error.URLError('secret-token'), TimeoutError('secret-token'))
        for error in errors:
            opener = Mock()
            opener.open.side_effect = error
            with self.subTest(error=type(error)), patch.object(transport.urllib.request, 'build_opener', return_value=opener):
                with self.assertRaises(sensor.JevError) as caught:
                    transport.post_system_one('https://example.invalid', '', {}, 1,
                                              authorize=lambda binding: None, max_response_bytes=10)
                self.assertNotIn('secret', str(caught.exception))
