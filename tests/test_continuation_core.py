"""Original registry/transport regressions with test-only synthetic policy."""
from pathlib import Path
import importlib.util
import json
import queue
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
original_path = list(sys.path)
try:
    sys.path.insert(0,str(ROOT/'skills/harness-gauntlet/scripts'))
    import continuation_store as store
    from continuation_store import ContinuationError
    from continuation_transport import AppServerError, CodexAppServerController, ManagedAppServerSession
    spec = importlib.util.spec_from_file_location('ci_scope_fixture',ROOT/'tests/fixtures/ci_scope_fixture.py')
    policy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(policy)
finally:
    sys.path[:] = original_path
validate_event = policy.validate_event
validate_registration = policy.validate_registration

def ContinuationRegistry(database):
    return store.ContinuationRegistry(database, validate_registration=policy.validate_registration,
        validate_event=policy.validate_event, build_prompt=policy.build_prompt)

THREAD = '00000000-0000-4000-8000-000000000003'

def event(
    status: str = "PASSED",
    event_id: str = "github:example-org/example-repo:123:1",
):
    evidence = {"build_url": "https://github.com/example/repo/actions/runs/123"}
    if status == "FAILED":
        evidence = {
            "advisory_json": "/artifacts/123/jev-ci-advisory.json",
            "first_specific_error": "panel.c:81: error: rotation undeclared",
        }
    return {
        "schema_version": 1,
        "event_id": event_id,
        "provider": "github",
        "lane": "android-frdm",
        "correlation_id": "github:example-org/example-repo:123:1",
        "status": status,
        "evidence": evidence,
    }

class ContinuationRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = Path(self.temp.name) / "continuations.sqlite"
        self.registry = ContinuationRegistry(self.database)
        self.registry.register(
            provider="github", lane="android-frdm",
            correlation_id="github:example-org/example-repo:123:1", thread_id=THREAD,
            expires_at=2_000, now=1_000,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_success_resumes_exact_idle_thread_once(self):
        calls = []
        result = self.registry.deliver(
            event(), thread_status=lambda thread: "idle",
            resume_thread=lambda thread, prompt: calls.append((thread, prompt)), now=1_100,
        )
        self.assertEqual(result["result"], "delivered")
        self.assertEqual(calls[0][0], THREAD)
        self.assertIn("next bounded hardware or runtime test", calls[0][1])
        duplicate = self.registry.deliver(
            event(), thread_status=lambda thread: "idle",
            resume_thread=lambda thread, prompt: calls.append((thread, prompt)), now=1_101,
        )
        self.assertEqual(duplicate["result"], "duplicate_delivered")
        self.assertEqual(len(calls), 1)

    def test_failure_routes_only_bounded_evidence(self):
        prompts = []
        result = self.registry.deliver(
            event("FAILED"), thread_status=lambda thread: "notLoaded",
            resume_thread=lambda thread, prompt: prompts.append(prompt), now=1_100,
        )
        self.assertEqual(result["result"], "delivered")
        self.assertIn("targeted diagnosis", prompts[0])
        self.assertIn("rotation undeclared", prompts[0])
        self.assertNotIn("raw_log", prompts[0])
        self.assertLessEqual(len(prompts[0]), 3_000)

    def test_active_thread_is_not_resumed_and_event_stays_pending(self):
        calls = []
        result = self.registry.deliver(
            event(), thread_status=lambda thread: "active",
            resume_thread=lambda thread, prompt: calls.append(thread), now=1_100,
        )
        self.assertEqual(result["result"], "pending_active")
        self.assertEqual(calls, [])
        # A later event-driven retry after an idle notification can deliver it.
        result = self.registry.deliver(
            event(), thread_status=lambda thread: "idle",
            resume_thread=lambda thread, prompt: calls.append(thread), now=1_101,
        )
        self.assertEqual(result["result"], "delivered")
        self.assertEqual(calls, [THREAD])

    def test_desktop_active_thread_is_queued_once_by_app_serializer(self):
        calls = []
        result = self.registry.deliver(
            event(), thread_status=lambda thread: "active_queueable",
            resume_thread=lambda thread, prompt: calls.append((thread, prompt)), now=1_100,
        )
        self.assertEqual(result["result"], "delivered")
        self.assertEqual([call[0] for call in calls], [THREAD])
        duplicate = self.registry.deliver(
            event(), thread_status=lambda thread: "active_queueable",
            resume_thread=lambda thread, prompt: calls.append((thread, prompt)), now=1_101,
        )
        self.assertEqual(duplicate["result"], "duplicate_delivered")
        self.assertEqual(len(calls), 1)

    def test_missing_and_stale_registration_fail_closed(self):
        missing = event(event_id="github:example-org/example-repo:999:1")
        missing["correlation_id"] = "github:example-org/example-repo:999:1"
        result = self.registry.deliver(
            missing, thread_status=lambda thread: "idle",
            resume_thread=lambda thread, prompt: None, now=1_100,
        )
        self.assertEqual(result["result"], "unmatched")
        result = self.registry.deliver(
            event(), thread_status=lambda thread: "idle",
            resume_thread=lambda thread, prompt: None, now=2_001,
        )
        self.assertEqual(result["result"], "stale")

    def test_restart_recovers_registration_and_delivery_state(self):
        restarted = ContinuationRegistry(self.database)
        calls = []
        result = restarted.deliver(
            event(), thread_status=lambda thread: "idle",
            resume_thread=lambda thread, prompt: calls.append(thread), now=1_100,
        )
        self.assertEqual(result["result"], "delivered")
        restarted_again = ContinuationRegistry(self.database)
        duplicate = restarted_again.deliver(
            event(), thread_status=lambda thread: "idle",
            resume_thread=lambda thread, prompt: calls.append(thread), now=1_101,
        )
        self.assertEqual(duplicate["result"], "duplicate_delivered")
        self.assertEqual(calls, [THREAD])

    def test_resume_failure_releases_claim_for_transport_retry(self):
        result = self.registry.deliver(
            event(), thread_status=lambda thread: "idle",
            resume_thread=lambda thread, prompt: (_ for _ in ()).throw(RuntimeError()), now=1_100,
        )
        self.assertEqual(result["result"], "pending_error")
        calls = []
        result = self.registry.deliver(
            event(), thread_status=lambda thread: "idle",
            resume_thread=lambda thread, prompt: calls.append(thread), now=1_101,
        )
        self.assertEqual(result["result"], "delivered")
        self.assertEqual(calls, [THREAD])

    def test_not_loaded_resume_failure_requests_writer_lock_event(self):
        result = self.registry.deliver(
            event(), thread_status=lambda thread: "notLoaded",
            resume_thread=lambda thread, prompt: (_ for _ in ()).throw(RuntimeError()), now=1_100,
        )
        self.assertEqual(result["result"], "pending_error")
        self.assertEqual(result["wait_for"], "writer_lock")

    def test_rejects_secret_or_raw_log_evidence(self):
        unsafe = event("FAILED")
        unsafe["evidence"] = {"failure_envelope": "Authorization: Bearer fixture"}
        with self.assertRaises(ContinuationError):
            validate_event(unsafe)
        extra = event("FAILED")
        extra["evidence"] = {"raw_log": "must not cross"}
        with self.assertRaises(ContinuationError):
            validate_event(extra)

    def test_rejects_event_id_collision(self):
        first = event()
        self.registry.deliver(
            first, thread_status=lambda thread: "active",
            resume_thread=lambda thread, prompt: None, now=1_100,
        )
        collision = event(status="FAILED")
        with self.assertRaises(ContinuationError):
            self.registry.deliver(
                collision, thread_status=lambda thread: "idle",
                resume_thread=lambda thread, prompt: None, now=1_101,
            )

    def test_rejects_cross_lane_and_inexact_provider_identity(self):
        cross_lane = event()
        cross_lane["lane"] = "kiosk"
        with self.assertRaises(ContinuationError):
            validate_event(cross_lane)
        wrong_repository = event()
        wrong_repository["event_id"] = "github:other/repository:123:1"
        wrong_repository["correlation_id"] = wrong_repository["event_id"]
        with self.assertRaises(ContinuationError):
            validate_event(wrong_repository)

    def test_pending_events_are_exact_and_restart_safe(self):
        self.registry.deliver(
            event(), thread_status=lambda thread: "active",
            resume_thread=lambda thread, prompt: None, now=1_100,
        )
        self.assertEqual(self.registry.pending_events(THREAD, now=1_101), [event()])
        self.assertEqual(self.registry.pending_events("11111111-1111-1111-1111-111111111111", now=1_101), [])

    def test_registration_cannot_reset_an_in_flight_claim(self):
        with self.registry._connect() as connection:
            connection.execute(
                "UPDATE waits SET state='delivering' WHERE provider='github' AND lane='android-frdm'"
            )
        with self.assertRaises(ContinuationError):
            self.registry.register(
                provider="github", lane="android-frdm",
                correlation_id="github:example-org/example-repo:123:1", thread_id=THREAD,
                expires_at=2_100, now=1_100,
            )

    def test_event_first_registration_becomes_restart_safe_pending_work(self):
        late = event(event_id="github:example-org/example-repo:999:1")
        late["correlation_id"] = late["event_id"]
        self.assertEqual(self.registry.deliver(
            late, thread_status=lambda thread: "idle",
            resume_thread=lambda thread, prompt: None, now=1_100,
        )["result"], "unmatched")
        restarted = ContinuationRegistry(self.database)
        restarted.register(
            provider="github", lane="android-frdm",
            correlation_id=late["correlation_id"], thread_id=THREAD,
            expires_at=2_000, now=1_101,
        )
        self.assertEqual(restarted.pending_events(THREAD, now=1_102), [late])

    def test_registration_schema_rejects_inexact_or_stale_waits(self):
        valid = {
            "kind": "register_wait", "provider": "github", "lane": "android-frdm",
            "correlation_id": "github:example-org/example-repo:999:1",
            "thread_id": THREAD, "expires_at": 2_000,
        }
        self.assertEqual(validate_registration(valid, now=1_000), valid)
        frdm_foundries = dict(
            valid, provider="foundries", lane="android-frdm",
            correlation_id="foundries:example-factory:2982",
        )
        self.assertEqual(
            validate_registration(frdm_foundries, now=1_000), frdm_foundries,
        )
        wrong_lane = dict(valid, lane="kiosk")
        with self.assertRaises(ContinuationError):
            validate_registration(wrong_lane, now=1_000)
        with self.assertRaises(ContinuationError):
            validate_registration(dict(valid, expires_at=999), now=1_000)

class FakeSession:
    def __init__(self, responses, calls):
        self.responses = iter(responses)
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        return None

    def request(self, method, params):
        self.calls.append((method, params))
        return next(self.responses)

class AppServerControllerTests(unittest.TestCase):
    def test_not_loaded_thread_is_resumed_then_started(self):
        calls = []
        responses = [
            {"thread": {"status": {"type": "notLoaded"}}},
            {"thread": {"status": {"type": "idle"}}},
            {"turn": {"id": "turn", "status": "inProgress", "items": []}},
        ]
        controller = CodexAppServerController(
            session_factory=lambda: FakeSession(responses, calls)
        )
        controller.resume_thread(THREAD, "bounded prompt")
        self.assertEqual([call[0] for call in calls], ["thread/read", "thread/resume", "turn/start"])
        self.assertEqual(calls[-1][1]["input"][0]["text"], "bounded prompt")

    def test_active_thread_is_rechecked_and_rejected(self):
        calls = []
        controller = CodexAppServerController(
            session_factory=lambda: FakeSession(
                [{"thread": {"status": {"type": "active", "activeFlags": []}}}], calls
            )
        )
        with self.assertRaises(AppServerError):
            controller.resume_thread(THREAD, "bounded prompt")
        self.assertEqual([call[0] for call in calls], ["thread/read"])

class ManagedAppServerSessionTests(unittest.TestCase):
    def test_managed_websocket_routes_response_and_notification(self):
        responses = queue.Queue()

        class Connection:
            def send(self, encoded):
                message = json.loads(encoded)
                if "id" in message:
                    result = {"serverInfo": {"name": "fixture"}}
                    if message["method"] == "thread/read":
                        result = {"thread": {"status": {"type": "idle"}}}
                    responses.put(json.dumps({
                        "jsonrpc": "2.0", "id": message["id"], "result": result,
                    }))
                elif message["method"] == "initialized":
                    responses.put(json.dumps({
                        "jsonrpc": "2.0", "method": "thread/status/changed",
                        "params": {"threadId": THREAD, "status": {"type": "idle"}},
                    }))

            def recv(self):
                value = responses.get()
                if value is None:
                    raise EOFError()
                return value

            def close(self):
                responses.put(None)

        notification = threading.Event()
        session = ManagedAppServerSession(
            lambda method, params: notification.set(),
            Path("/fixture/socket"),
            connection_factory=lambda path: Connection(),
        )
        try:
            result = session.request("thread/read", {"threadId": THREAD})
            self.assertEqual(result["thread"]["status"]["type"], "idle")
            self.assertTrue(notification.wait(1))
        finally:
            session.close()
