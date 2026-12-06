"""Four original protocol/notification regressions; no real desktop/socket calls."""
from pathlib import Path
import json
import queue
import tempfile
import threading
import time
import unittest
from unittest import mock
import test_continuation_core as fixture
import sys
original_path = list(sys.path)
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/harness-gauntlet/scripts'))
    from continuation_dispatch import Dispatcher
    from continuation_desktop import CodexDesktopController
finally:
    sys.path[:] = original_path
THREAD = fixture.THREAD
event = fixture.event

class CodexDesktopControllerTests(unittest.TestCase):
    def test_active_task_is_queued_through_exact_app_tool(self):
        calls = []

        class Client:
            @staticmethod
            def request(method, params):
                calls.append((method, params))
                if method == "tools/list":
                    return {"tools": [
                        {"name": "read_thread", "namespace": "codex_app"},
                        {"name": "send_message_to_thread", "namespace": "codex_app"},
                    ]}
                if params["tool"] == "read_thread":
                    return {
                        "success": True,
                        "contentItems": [{
                            "type": "inputText",
                            "text": json.dumps({
                                "thread": {"status": {"type": "active"}},
                            }),
                        }],
                    }
                return {"success": True, "contentItems": []}

        controller = CodexDesktopController(Client())
        self.assertEqual(controller.thread_status(THREAD), "active_queueable")
        controller.resume_thread(THREAD, "bounded continuation")
        sends = [params for method, params in calls if method == "tools/call" and params["tool"] == "send_message_to_thread"]
        self.assertEqual(len(sends), 1)
        self.assertEqual(sends[0]["arguments"], {
            "threadId": THREAD, "prompt": "bounded continuation",
        })

class DispatcherNotificationTests(unittest.TestCase):

    def test_event_first_registration_reconciles_without_polling(self):
        with tempfile.TemporaryDirectory() as directory:
            dispatcher = Dispatcher.__new__(Dispatcher)
            dispatcher.registry = fixture.ContinuationRegistry(Path(directory) / "continuations.sqlite")
            dispatcher.work = queue.Queue()
            calls = []

            class Controller:
                @staticmethod
                def thread_status(thread_id):
                    return "idle"

                @staticmethod
                def resume_thread(thread_id, prompt):
                    calls.append((thread_id, prompt))

            dispatcher.controller = Controller()
            dispatcher.lock_directory = Path(directory)
            dispatcher.lock_waiters = set()
            dispatcher.lock_waiters_guard = threading.Lock()
            dispatcher.worker = threading.Thread(target=dispatcher._work_loop, daemon=True)
            dispatcher.worker.start()
            self.assertEqual(dispatcher.submit(event())["result"], "unmatched")
            registration = {
                "kind": "register_wait", "provider": "github", "lane": "android-frdm",
                "correlation_id": event()["correlation_id"], "thread_id": THREAD,
                "expires_at": int(time.time()) + 3_600,
            }
            result = dispatcher.submit(registration)
            self.assertEqual(result["result"], "registered")
            self.assertEqual(result["reconciled"], "1")
            self.assertEqual([call[0] for call in calls], [THREAD])
            self.assertEqual(dispatcher.submit(event())["result"], "duplicate_delivered")
            dispatcher.work.put(("stop", None, None))
            dispatcher.worker.join(1)

    def test_idle_notification_replays_pending_event(self):
        with tempfile.TemporaryDirectory() as directory:
            dispatcher = Dispatcher.__new__(Dispatcher)
            dispatcher.registry = fixture.ContinuationRegistry(Path(directory) / "continuations.sqlite")
            dispatcher.work = queue.Queue()
            calls = []
            resumed = threading.Event()
            status = {"value": "active"}

            class Controller:
                @staticmethod
                def thread_status(thread_id):
                    return status["value"]

                @staticmethod
                def resume_thread(thread_id, prompt):
                    calls.append((thread_id, prompt))
                    resumed.set()

            dispatcher.controller = Controller()
            dispatcher.worker = threading.Thread(target=dispatcher._work_loop, daemon=True)
            dispatcher.worker.start()
            dispatcher.registry.register(
                provider="github", lane="android-frdm",
                correlation_id="github:example-org/example-repo:123:1",
                thread_id=THREAD,
                expires_at=int(time.time()) + 3_600,
            )
            first = dispatcher.submit(event())
            self.assertEqual(first["result"], "pending_active")
            status["value"] = "idle"
            dispatcher._notification("thread/status/changed", {
                "threadId": THREAD, "status": {"type": "idle"},
            })
            self.assertTrue(resumed.wait(1))
            dispatcher.work.put(("stop", None, None))
            dispatcher.worker.join(1)
            self.assertEqual([call[0] for call in calls], [THREAD])

    def test_writer_lock_release_queues_retry_without_polling(self):
        import fcntl
        import os
        import queue

        with tempfile.TemporaryDirectory() as directory:
            lock_directory = Path(directory)
            lock_path = lock_directory / f"{THREAD}.lock"
            lock_path.touch()
            descriptor = os.open(lock_path, os.O_RDONLY)
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            dispatcher = Dispatcher.__new__(Dispatcher)
            dispatcher.lock_directory = lock_directory
            dispatcher.lock_waiters = set()
            dispatcher.lock_waiters_guard = threading.Lock()
            dispatcher.work = queue.Queue()
            dispatcher._wait_for_writer_release(THREAD)
            with self.assertRaises(queue.Empty):
                dispatcher.work.get_nowait()
            os.close(descriptor)
            kind, thread_id, response = dispatcher.work.get(timeout=1)
            self.assertEqual((kind, thread_id, response), ("idle", THREAD, None))
