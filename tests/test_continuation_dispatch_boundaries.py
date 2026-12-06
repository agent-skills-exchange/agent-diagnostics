"""Explicit injection, malformed protocol and no real connection regressions."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest import mock
import test_continuation_core as fixture

original_path = list(sys.path)
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/harness-gauntlet/scripts'))
    import continuation_client as client
    from continuation_desktop import AppToolError, CodexDesktopController
    from continuation_dispatch import Dispatcher
finally:
    sys.path[:] = original_path


class BoundaryTests(unittest.TestCase):
    def test_explicit_worker_inputs_required_before_thread_start(self):
        with mock.patch('threading.Thread') as thread:
            for kwargs in ({}, {'registry': object(), 'controller': object(), 'lock_directory': Path('/unused')}):
                with self.assertRaises(TypeError):
                    Dispatcher(**kwargs)
            thread.assert_not_called()

    def test_explicit_controller_client_required(self):
        for value in (None, object()):
            with self.assertRaises(TypeError):
                CodexDesktopController(value)
        with self.assertRaises(TypeError):
            CodexDesktopController()

    def test_worker_constructor_and_close_with_only_fake_controller(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = fixture.ContinuationRegistry(Path(directory) / 'state.sqlite')
            controller = mock.Mock()
            worker = Dispatcher(registry=registry, controller=controller, lock_directory=Path(directory))
            try:
                self.assertEqual(worker.submit({'invalid': 'event'})['result'], 'rejected')
                controller.thread_status.assert_not_called()
                controller.resume_thread.assert_not_called()
            finally:
                worker.close()
            self.assertFalse(worker.worker.is_alive())

    def test_writer_identifier_cannot_escape_directory(self):
        worker = Dispatcher.__new__(Dispatcher)
        with mock.patch('os.open') as opened:
            for value in ('../other', '/tmp/other', '', None):
                with self.assertRaises(fixture.ContinuationError):
                    worker._wait_for_writer_release(value)
            opened.assert_not_called()

    def test_client_requires_one_endpoint_before_socket_creation(self):
        with mock.patch.object(client.socket, 'socket') as opened:
            for endpoint in ({'unix_socket': None, 'tcp': None},
                             {'unix_socket': Path('/unused'), 'tcp': ('localhost', 1)}):
                with self.assertRaises(fixture.ContinuationError):
                    client.send_payload({}, **endpoint)
            opened.assert_not_called()

    def test_denied_policy_never_opens_socket(self):
        deny = mock.Mock(side_effect=fixture.ContinuationError('denied'))
        with mock.patch.object(client.socket, 'socket') as opened:
            for function, keyword in ((client.send_event, 'validate_event'),
                                      (client.send_registration, 'validate_registration')):
                with self.assertRaises(fixture.ContinuationError):
                    function({}, unix_socket=Path('/unused'), tcp=None, **{keyword: deny})
            opened.assert_not_called()

    def test_missing_policy_never_opens_socket(self):
        with mock.patch.object(client.socket, 'socket') as opened:
            for function in (client.send_event, client.send_registration):
                with self.assertRaises(TypeError):
                    function({}, unix_socket=Path('/unused'), tcp=None)
            opened.assert_not_called()

    def response(self, value):
        connection = mock.Mock()
        connection.recv.side_effect = [value, b'']
        with mock.patch.object(client.socket, 'socket', return_value=connection):
            try:
                return client.send_payload({}, unix_socket=Path('/unused'), tcp=None)
            finally:
                connection.close.assert_called_once()

    def test_unmatched_reply_is_only_transport_acceptance(self):
        self.assertEqual(self.response(b'{"result":"unmatched"}\n'), {'result': 'unmatched'})

    def test_malformed_and_rejected_replies_fail(self):
        for value in (b'[]', b'{}', b'{"result":[]}', b'{"result":null}', b'bad',
                      b'{"result":"stale"}', b'{"result":"rejected"}', b'\xff'):
            with self.subTest(value=value), self.assertRaises(fixture.ContinuationError):
                self.response(value)

    def test_oversize_response_rejected(self):
        with self.assertRaises(fixture.ContinuationError):
            self.response(b'x' * (client.MAX_RESPONSE_BYTES + 1))

    def test_duplicate_tool_identity_rejected_without_send(self):
        transport = mock.Mock()
        transport.request.return_value = {'tools': [
            {'name': 'read_thread', 'namespace': 'one'},
            {'name': 'read_thread', 'namespace': 'two'},
        ]}
        controller = CodexDesktopController(transport)
        with self.assertRaises(AppToolError):
            controller.thread_status(fixture.THREAD)
        self.assertEqual(transport.request.call_count, 1)

    def test_non_object_status_item_rejected(self):
        transport = mock.Mock()
        transport.request.side_effect = [
            {'tools': [{'name': 'read_thread', 'namespace': 'example'}]},
            {'success': True, 'contentItems': [None]},
        ]
        with self.assertRaises(AppToolError):
            CodexDesktopController(transport).thread_status(fixture.THREAD)

    def test_failed_send_is_not_replayed_through_another_route(self):
        transport = mock.Mock()
        transport.request.side_effect = [
            {'tools': [{'name': 'read_thread', 'namespace': 'example'},
                       {'name': 'send_message_to_thread', 'namespace': 'example'}]},
            {'success': True, 'contentItems': [{'type': 'inputText',
                'text': json.dumps({'thread': {'status': {'type': 'idle'}}})}]},
            {'success': False},
        ]
        with self.assertRaises(AppToolError):
            CodexDesktopController(transport).resume_thread(fixture.THREAD, 'test only')
        sends = [c for c in transport.request.call_args_list
                 if c.args[0] == 'tools/call' and c.args[1]['tool'] == 'send_message_to_thread']
        self.assertEqual(len(sends), 1)
