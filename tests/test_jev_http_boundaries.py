"""Independent fake-opener HTTP transport tests; no SDK or provider call."""
import hashlib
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
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/harness-gauntlet/scripts'))
    import jev_http as transport
finally:
    sys.path[:] = previous_path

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
        for raw in (b'[]', b'not-json-secret', b'{"x":1,"x":2}', b'{"x":NaN}',
                    b'{"x":1e9999}', b'{"x":-1e9999}', b'\xff'):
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
