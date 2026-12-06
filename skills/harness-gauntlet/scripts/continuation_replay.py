"""One-shot replay with explicit host policy, sender and receipt custody."""
from __future__ import annotations
import json
import os
from pathlib import Path
import tempfile
from continuation_store import ContinuationError
EVENT_NAME = 'ci-continuation.json'
REGISTRATION_NAME = 'ci-wait-registration.json'
MAX_REPLAY_FILES = 1_000

def atomic_receipt(path: Path, result: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(result, stream, sort_keys=True)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass

def replay_once(artifact_root: Path, *, send_event, send_registration, read_json, receipt_is_current, record_receipt) -> dict[str, int]:
    for callback in (send_event, send_registration, read_json, receipt_is_current, record_receipt):
        if not callable(callback):
            raise TypeError('explicit send, input and receipt callbacks required')
    candidates = []
    for basename in (EVENT_NAME, REGISTRATION_NAME):
        group = []
        for path in artifact_root.rglob(basename):
            if len(candidates) + len(group) >= MAX_REPLAY_FILES:
                raise ContinuationError('continuation outbox exceeds bounded replay limit')
            group.append(path)
        candidates.extend(sorted(group))
    accepted = 0
    deferred = 0
    for event_path in candidates:
        try:
            payload = read_json(event_path)
            current = receipt_is_current(event_path, payload)
            if type(current) is not bool:
                raise ContinuationError('receipt matcher must return an explicit Boolean')
            if current:
                continue
            result = (
                send_registration(payload)
                if event_path.name == REGISTRATION_NAME
                else send_event(payload)
            )
        except (ContinuationError, OSError):
            deferred += 1
            continue
        record_receipt(event_path, payload, result)
        accepted += 1
    return {"accepted": accepted, "deferred": deferred}
