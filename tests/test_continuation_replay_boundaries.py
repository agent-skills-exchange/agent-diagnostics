"""One-shot replay policy/storage boundaries, without network or process control."""
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest import mock
from test_continuation_replay import runtime


class ReplayBoundaries(unittest.TestCase):
    def setUp(self):
        self.event = Path('/synthetic') / runtime.EVENT_NAME
        self.registration = self.event.with_name(runtime.REGISTRATION_NAME)
        self.paths = [self.event, self.registration]
        self.root = mock.Mock()
        self.root.rglob.side_effect = lambda name: iter(p for p in self.paths if p.name == name)
        self.payload = {'version': 1}
        self.callbacks = {
            'send_event': mock.Mock(return_value={'result': 'unmatched'}),
            'send_registration': mock.Mock(return_value={'result': 'registered'}),
            'read_json': mock.Mock(side_effect=lambda path: dict(self.payload)),
            'receipt_is_current': mock.Mock(return_value=False),
            'record_receipt': mock.Mock(),
        }

    def test_missing_callbacks_do_not_traverse(self):
        with self.assertRaises(TypeError):
            runtime.replay_once(self.root)
        self.root.rglob.assert_not_called()

    def test_noncallable_callbacks_do_not_traverse(self):
        for name in self.callbacks:
            with self.subTest(name=name), self.assertRaises(TypeError):
                runtime.replay_once(self.root, **dict(self.callbacks, **{name: None}))
        self.root.rglob.assert_not_called()

    def test_exact_limit_retains_both_roles(self):
        with mock.patch.object(runtime, 'MAX_REPLAY_FILES', 2):
            self.assertEqual(runtime.replay_once(self.root, **self.callbacks), {'accepted': 2, 'deferred': 0})
        self.callbacks['send_event'].assert_called_once_with({'version': 1})
        self.callbacks['send_registration'].assert_called_once_with({'version': 1})

    def test_over_limit_stops_before_read_or_send(self):
        self.paths.append(Path('/another') / runtime.EVENT_NAME)
        with mock.patch.object(runtime, 'MAX_REPLAY_FILES', 2), self.assertRaises(runtime.ContinuationError):
            runtime.replay_once(self.root, **self.callbacks)
        for callback in self.callbacks.values():
            callback.assert_not_called()

    def test_bounded_collection_stops_consuming_generator(self):
        yielded = []
        def paths(name):
            for index in range(10):
                yielded.append(index)
                yield Path(str(index)) / name
        self.root.rglob.side_effect = paths
        with mock.patch.object(runtime, 'MAX_REPLAY_FILES', 2), self.assertRaises(runtime.ContinuationError):
            runtime.replay_once(self.root, **self.callbacks)
        self.assertEqual(yielded, [0, 1, 2])

    def test_bound_receipts_distinguish_role_and_changed_input(self):
        receipts = {}
        def key(path, payload):
            return (str(path), json.dumps(payload, sort_keys=True))
        self.callbacks['receipt_is_current'] = lambda path, payload: key(path, payload) in receipts
        self.callbacks['record_receipt'] = lambda path, payload, result: receipts.update({key(path, payload): result})
        self.assertEqual(runtime.replay_once(self.root, **self.callbacks)['accepted'], 2)
        self.assertEqual(len(receipts), 2)
        self.assertEqual(runtime.replay_once(self.root, **self.callbacks)['accepted'], 0)
        self.payload['version'] = 2
        self.assertEqual(runtime.replay_once(self.root, **self.callbacks)['accepted'], 2)
        self.assertEqual(len(receipts), 4)

    def test_invalid_receipt_match_does_not_send(self):
        self.callbacks['receipt_is_current'].return_value = 'yes'
        self.assertEqual(runtime.replay_once(self.root, **self.callbacks), {'accepted': 0, 'deferred': 2})
        self.callbacks['send_event'].assert_not_called()
        self.callbacks['send_registration'].assert_not_called()
        self.callbacks['record_receipt'].assert_not_called()

    def test_failed_sender_is_deferred_without_receipt(self):
        for name in ('send_event', 'send_registration'):
            self.callbacks[name].side_effect = runtime.ContinuationError('denied')
        self.assertEqual(runtime.replay_once(self.root, **self.callbacks), {'accepted': 0, 'deferred': 2})
        self.callbacks['record_receipt'].assert_not_called()

    def test_input_failure_does_not_send(self):
        self.callbacks['read_json'].side_effect = OSError('fixture missing')
        self.assertEqual(runtime.replay_once(self.root, **self.callbacks)['deferred'], 2)
        self.callbacks['send_event'].assert_not_called()
        self.callbacks['send_registration'].assert_not_called()

    def test_receipt_write_failure_stops_without_resend(self):
        self.callbacks['record_receipt'].side_effect = OSError('fixture failed')
        with self.assertRaises(OSError):
            runtime.replay_once(self.root, **self.callbacks)
        self.callbacks['send_event'].assert_called_once()
        self.callbacks['send_registration'].assert_not_called()

    def test_original_atomic_writer_replaces_private_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'nested/receipt.json'
            runtime.atomic_receipt(path, {'result': 'unmatched'})
            self.assertEqual(json.loads(path.read_text()), {'result': 'unmatched'})
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            runtime.atomic_receipt(path, {'result': 'registered'})
            self.assertEqual(json.loads(path.read_text()), {'result': 'registered'})
            self.assertEqual(list(path.parent.iterdir()), [path])
