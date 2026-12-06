"""Explicit-policy extraction boundaries; actual SQLite, fake external effects."""
from pathlib import Path
import tempfile
import threading
import unittest

import test_continuation_core as fixtures


class CoreBoundaries(unittest.TestCase):
    def test_missing_callbacks_never_create_a_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'not-created'/'state.db'
            with self.assertRaises(TypeError):
                fixtures.store.ContinuationRegistry(path)
            self.assertFalse(path.parent.exists())

    def test_non_callable_callback_never_creates_a_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'not-created'/'state.db'
            with self.assertRaises(TypeError):
                fixtures.store.ContinuationRegistry(path,validate_registration=None,
                    validate_event=fixtures.policy.validate_event,build_prompt=fixtures.policy.build_prompt)
            self.assertFalse(path.parent.exists())

    def test_registration_denial_precedes_persistence(self):
        def deny(*args,**kwargs):
            raise fixtures.ContinuationError('synthetic denial')
        with tempfile.TemporaryDirectory() as directory:
            registry = fixtures.store.ContinuationRegistry(Path(directory)/'state.db',
                validate_registration=deny,validate_event=fixtures.policy.validate_event,
                build_prompt=fixtures.policy.build_prompt)
            with self.assertRaises(fixtures.ContinuationError):
                registry.register(provider='github',lane='android-frdm',correlation_id='synthetic',
                    thread_id=fixtures.THREAD,expires_at=2000,now=1000)
            with registry._connect() as connection:
                self.assertEqual(connection.execute('SELECT count(*) FROM waits').fetchone()[0],0)

    def test_event_denial_precedes_persistence_and_external_callbacks(self):
        calls=[]
        def deny(value):
            raise fixtures.ContinuationError('synthetic denial')
        with tempfile.TemporaryDirectory() as directory:
            registry = fixtures.store.ContinuationRegistry(Path(directory)/'state.db',
                validate_registration=fixtures.policy.validate_registration,validate_event=deny,
                build_prompt=fixtures.policy.build_prompt)
            with self.assertRaises(fixtures.ContinuationError):
                registry.deliver(fixtures.event(),thread_status=lambda thread:calls.append(thread),
                    resume_thread=lambda *args:calls.append(args),now=1000)
            self.assertEqual(calls,[])
            with registry._connect() as connection:
                self.assertEqual(connection.execute('SELECT count(*) FROM deliveries').fetchone()[0],0)

    def test_concurrent_local_claims_do_not_both_invoke_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = fixtures.ContinuationRegistry(Path(directory)/'state.db')
            registry.register(provider='github',lane='android-frdm',
                correlation_id=fixtures.event()['correlation_id'],thread_id=fixtures.THREAD,
                expires_at=2000,now=1000)
            barrier=threading.Barrier(2)
            calls,results,errors=[],[],[]
            def status(thread):
                barrier.wait(timeout=5)
                return 'idle'
            def deliver():
                try:
                    results.append(registry.deliver(fixtures.event(),thread_status=status,
                        resume_thread=lambda *args:calls.append(args),now=1100)['result'])
                except Exception as error:
                    errors.append(error)
            workers=[threading.Thread(target=deliver) for _ in range(2)]
            for worker in workers:worker.start()
            for worker in workers:worker.join(timeout=10)
            self.assertFalse(any(worker.is_alive() for worker in workers))
            self.assertEqual(errors,[])
            self.assertEqual(len(calls),1)
            self.assertCountEqual(results,['delivered','already_claimed'])
