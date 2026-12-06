#!/usr/bin/env python3
"""Complete one previously unavailable Jev advisory after an explicit event."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any

from jev_ci_advisory import build_document_from_mcp_envelope, render_markdown, selected_environment
from ci_failure_envelope import EnvelopeError


MARKER = "jev-advisory-completed.json"
MAX_ARTIFACT_BYTES = 128 * 1024


class DeferredAdvisoryError(ValueError):
    """The deferred advisory artifact violated its bounded contract."""


def _read_json(path: Path) -> dict[str, Any]:
    with path.open('rb') as source:
        data = source.read(MAX_ARTIFACT_BYTES + 1)
    if len(data) > MAX_ARTIFACT_BYTES:
        raise DeferredAdvisoryError("advisory artifact exceeds bounded size")
    try:
        value = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DeferredAdvisoryError("advisory artifact is invalid JSON") from exc
    if not isinstance(value, dict):
        raise DeferredAdvisoryError("advisory artifact is not an object")
    return value


def _write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def complete_once(
    artifact: Path, *, preloop_bin: str, timeout_seconds: int,
    environment: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Make at most one Jev call while holding a per-artifact process lock."""
    lock_path = artifact.parent / ".jev-advisory-completion.lock"
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        outer = _read_json(artifact)
        is_android = artifact.name == "response.json"
        document = outer.get("advisory") if is_android else outer
        if not isinstance(document, dict):
            raise DeferredAdvisoryError("artifact omitted its advisory document")
        if document.get("status") == "advisory_available":
            return {"result": "already_complete", "marker": MARKER}
        if document.get("status") != "advisory_unavailable":
            raise DeferredAdvisoryError("artifact is not eligible for deferred completion")
        envelope = document.get("failure_envelope")
        if not isinstance(envelope, dict):
            raise DeferredAdvisoryError("artifact omitted its bounded failure envelope")
        completed = build_document_from_mcp_envelope(
            envelope, preloop_bin=preloop_bin, timeout_seconds=timeout_seconds,
            environment=environment,
        )
        if completed["status"] != "advisory_available":
            return {"result": "still_unavailable", "safe_error": completed["safe_error"]}
        if is_android:
            outer["advisory"] = completed
            _write_json_atomic(artifact, outer)
        else:
            _write_json_atomic(artifact, completed)
            markdown = artifact.parent / "jev-ci-advisory.md"
            descriptor, temporary = tempfile.mkstemp(prefix=f".{markdown.name}.", dir=markdown.parent)
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                    stream.write(render_markdown(completed))
                os.replace(temporary, markdown)
            finally:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass
        marker = {
            "schema_version": 1,
            "result": "advisory_available",
            "trigger": "explicit_one_shot_event",
            "changes_execution": False,
        }
        _write_json_atomic(artifact.parent / MARKER, marker)
        return {"result": "completed", "marker": MARKER}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--preloop-bin", default="preloop")
    parser.add_argument("--timeout-seconds", type=int, default=60)
    parser.add_argument('--pass-env', action='append', default=[], metavar='NAME',
                        help='forward only this explicitly approved environment variable; repeat as needed')
    args = parser.parse_args()
    try:
        result = complete_once(
            args.artifact, preloop_bin=args.preloop_bin,
            timeout_seconds=args.timeout_seconds, environment=selected_environment(args.pass_env),
        )
    except (DeferredAdvisoryError, EnvelopeError, OSError) as exc:
        print(json.dumps({"result": "rejected", "error": type(exc).__name__}), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["result"] in {"completed", "already_complete"} else 75


if __name__ == "__main__":
    raise SystemExit(main())
