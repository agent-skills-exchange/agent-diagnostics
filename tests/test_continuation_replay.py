"""Original replay assertions, with test-only sender/receipt policy facade."""
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock
original_path = list(sys.path)
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/harness-gauntlet/scripts'))
    import continuation_replay as runtime
finally:
    sys.path[:] = original_path
replay = SimpleNamespace(EVENT_NAME=runtime.EVENT_NAME, REGISTRATION_NAME=runtime.REGISTRATION_NAME,
                         RECEIPT_NAME='continuation-receipt.json', send_event=None, send_registration=None)

def original_fixture(root, tcp):
    return runtime.replay_once(root,
        send_event=lambda payload: replay.send_event(payload, unix_socket=None, tcp=tcp),
        send_registration=lambda payload: replay.send_registration(payload, unix_socket=None, tcp=tcp),
        read_json=lambda path: json.loads(path.read_text()),
        receipt_is_current=lambda path, payload: path.with_name(replay.RECEIPT_NAME).is_file(),
        record_receipt=lambda path, payload, result: runtime.atomic_receipt(path.with_name(replay.RECEIPT_NAME), result))

replay.replay_once = original_fixture

class ContinuationReplayTests(unittest.TestCase):
    def test_replays_event_and_registration_once(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            event_dir = root / "event"
            registration_dir = root / "registration"
            event_dir.mkdir()
            registration_dir.mkdir()
            (event_dir / replay.EVENT_NAME).write_text(json.dumps({"schema_version": 1}))
            (registration_dir / replay.REGISTRATION_NAME).write_text(json.dumps({
                "kind": "register_wait", "provider": "github", "lane": "android-frdm",
                "correlation_id": "github:example-org/example-repo:123:1",
                "thread_id": "00000000-0000-4000-8000-000000000003",
                "expires_at": int(time.time()) + 3600,
            }))
            with mock.patch.object(replay, "send_event", return_value={"result": "unmatched"}) as event_send, \
                    mock.patch.object(replay, "send_registration", return_value={"result": "registered"}) as registration_send:
                result = replay.replay_once(root, ("127.0.0.1", 3014))
            self.assertEqual(result, {"accepted": 2, "deferred": 0})
            self.assertEqual(event_send.call_count, 1)
            self.assertEqual(registration_send.call_count, 1)
            self.assertTrue((event_dir / replay.RECEIPT_NAME).is_file())
            self.assertTrue((registration_dir / replay.RECEIPT_NAME).is_file())
