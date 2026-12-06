#!/usr/bin/env python3
"""Create a bounded Jev/Preloop CI advisory artifact without changing CI."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any

from ci_failure_envelope import EnvelopeError, MAX_LOG_CHARS, extract_envelope, sanitize_text


ADVISORY_JSON = "jev-ci-advisory.json"
ADVISORY_MARKDOWN = "jev-ci-advisory.md"


def selected_environment(names: list[str]) -> dict[str, str]:
    """Forward named caller-approved variables only, never the ambient map."""
    result = {}
    for name in names:
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name):
            raise EnvelopeError('invalid selected environment variable name')
        if name not in os.environ:
            raise EnvelopeError(f'selected environment variable is unavailable: {name}')
        result[name] = os.environ[name]
    return result


def _read_context(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise EnvelopeError("context JSON must be an object")
    return value


def _find_report(value: Any) -> dict[str, Any] | None:
    """Unwrap direct and MCP-text Preloop JSON without accepting prose."""
    if isinstance(value, dict):
        if value.get("report_schema_version") == 2 and isinstance(value.get("outcomes"), dict):
            return value
        for key in ("result", "data", "output", "text"):
            report = _find_report(value.get(key))
            if report is not None:
                return report
        report = _find_report(value.get("content"))
        if report is not None:
            return report
    elif isinstance(value, list):
        for item in value:
            report = _find_report(item)
            if report is not None:
                return report
    elif isinstance(value, str):
        try:
            return _find_report(json.loads(value))
        except json.JSONDecodeError:
            return None
    return None


def invoke_preloop(
    mcp_envelope: dict[str, Any], *, preloop_bin: str, timeout_seconds: int,
    environment: dict[str, str] | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Invoke the configured interface; host must verify its actual read-only scope."""
    if type(timeout_seconds) is not int or timeout_seconds <= 0:
        return None, "Advisory timeout must be a positive integer"
    arguments = {"envelope": mcp_envelope}
    with tempfile.TemporaryDirectory(prefix="jev-preloop-") as directory:
        args_path = Path(directory) / "arguments.json"
        args_path.write_text(json.dumps(arguments), encoding="utf-8")
        try:
            result = subprocess.run(
                [preloop_bin, "tools", "exec", "jev_ci_triage", "--args-file", str(args_path),
                 "--format", "json", "--timeout", f"{timeout_seconds}s"],
                capture_output=True, text=True, check=False, timeout=timeout_seconds + 5,
                env={} if environment is None else environment,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return None, f"Preloop invocation unavailable ({type(exc).__name__})"
    if result.returncode:
        cleaned, _ = sanitize_text(result.stderr or result.stdout or "Preloop tool returned an error")
        summary = " ".join(cleaned.split())[:300]
        return None, summary or f"Preloop tool exited {result.returncode}"
    try:
        decoded = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None, "Preloop tool returned invalid JSON"
    report = _find_report(decoded)
    if report is None:
        return None, "Preloop result omitted the Jev advisory envelope"
    required_false = ("changes_execution", "can_authorize", "can_mark_ci_green", "can_retry_ci")
    if any(report.get(name) is not False for name in required_false):
        return None, "Preloop result violated the read-only advisory contract"
    return report, None


def _display_text(value: Any) -> str:
    """Render evidence as inert single-line text; complete source stays in JSON."""
    text = str(value)
    unsafe = set("\\`[]()!*_#|<>&")
    bidi = set("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
    return "".join(f"U+{ord(char):04X}" if ord(char) < 32 or ord(char) == 127
                   or char in unsafe or char in bidi else char for char in text)


def _finite_number(value: Any) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def render_markdown(document: dict[str, Any]) -> str:
    envelope = document["failure_envelope"]
    report = document.get("jev_advisory")
    lines = [
        "# Jev CI advisory", "",
        "**Observe only:** this artifact cannot change execution, authorize work, retry CI, or mark CI green.", "",
        f"- Status: `{_display_text(document['status'])}`",
        f"- Failed job: `{_display_text(envelope.get('failed_job') or 'unknown')}`",
        f"- Failed step: `{_display_text(envelope.get('failed_step') or 'unknown')}`",
        f"- First specific error: `{_display_text(envelope.get('first_specific_error') or 'not found')}`",
    ]
    target = envelope.get("target") or {}
    if target:
        lines.append("- Target: " + ", ".join(f"`{_display_text(key)}={_display_text(value)}`" for key, value in sorted(target.items())))
    if report:
        outcomes = report.get("outcomes", {})
        lines.extend(["", "## Advisory", "", f"Recommendation: `{_display_text(report.get('shadow_recommendation', 'unknown'))}`"])
        for name in ("ci_failure_lane", "first_error_actionable", "cheapest_next_proof"):
            outcome = outcomes.get(name, {})
            if not isinstance(outcome, dict):
                outcome = {}
            observed = outcome.get("observed")
            confidence = outcome.get("confidence", outcome.get("probability"))
            suffix = f" at {confidence:.3f}" if _finite_number(confidence) else ""
            lines.append(f"- {name}: `{_display_text(observed)}`{suffix}; ambiguous=`{bool(outcome.get('ambiguous'))}`")
        latency = report.get('latency_ms')
        rendered_latency = f'{latency:.1f}' if _finite_number(latency) else 'unknown'
        lines.append(f"- Jev latency: `{rendered_latency} ms`")
    else:
        lines.extend(["", "## Advisory unavailable", "", _display_text(document.get("safe_error") or "No advisory was returned.")])
    lines.extend(["", "The compiler, parser, test, artifact hash, or board evidence remains authoritative.", ""])
    return "\n".join(lines)


def build_document_from_mcp_envelope(
    mcp_envelope: dict[str, Any], *, preloop_bin: str, timeout_seconds: int,
    environment: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run one call; the caller owns envelope validation and release authority."""
    report, error = invoke_preloop(
        mcp_envelope, preloop_bin=preloop_bin,
        timeout_seconds=timeout_seconds, environment=environment,
    )
    return build_unavailable_document(mcp_envelope, error) if report is None else {
        "artifact_schema_version": 1,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "mode": "failure_only_non_required_advisory",
        "status": "advisory_available",
        "changes_execution": False,
        "can_authorize": False,
        "can_mark_ci_green": False,
        "can_retry_ci": False,
        "failure_envelope": mcp_envelope,
        "jev_advisory": report,
        "safe_error": None,
    }


def build_unavailable_document(
    mcp_envelope: dict[str, Any], safe_error: str,
) -> dict[str, Any]:
    """Build a deterministic, non-authoritative artifact when Jev is unavailable."""
    return {
        "artifact_schema_version": 1,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "mode": "failure_only_non_required_advisory",
        "status": "advisory_unavailable",
        "changes_execution": False,
        "can_authorize": False,
        "can_mark_ci_green": False,
        "can_retry_ci": False,
        "failure_envelope": mcp_envelope,
        "jev_advisory": None,
        "safe_error": safe_error,
    }


def build_artifacts(
    log_path: Path, context_path: Path, output_dir: Path, *, preloop_bin: str,
    timeout_seconds: int, skip_preloop: bool = False,
    environment: dict[str, str] | None = None,
) -> dict[str, Any]:
    context = _read_context(context_path)
    if log_path.is_file():
        with log_path.open(encoding="utf-8", errors="replace") as source:
            log = source.read(MAX_LOG_CHARS + 1)
    else:
        log = "CI log unavailable; only the failed job context was retained."
    envelope = extract_envelope(log, context, origin="ci_failure_only_advisory")
    if skip_preloop:
        document = build_unavailable_document(
            envelope["mcp_envelope"], "Preloop call deferred until after continuation routing",
        )
    else:
        document = build_document_from_mcp_envelope(
            envelope["mcp_envelope"], preloop_bin=preloop_bin,
            timeout_seconds=timeout_seconds, environment=environment,
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / ADVISORY_JSON).write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    (output_dir / ADVISORY_MARKDOWN).write_text(render_markdown(document), encoding="utf-8")
    return document


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--context", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--preloop-bin", default="preloop")
    parser.add_argument("--timeout-seconds", type=int, default=60)
    parser.add_argument("--skip-preloop", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument('--pass-env', action='append', default=[], metavar='NAME',
                        help='forward only this explicitly approved environment variable; repeat as needed')
    args = parser.parse_args()
    try:
        document = build_artifacts(
            args.log, args.context, args.output_dir, preloop_bin=args.preloop_bin,
            timeout_seconds=args.timeout_seconds, skip_preloop=args.skip_preloop,
            environment=selected_environment(args.pass_env),
        )
    except (EnvelopeError, OSError, json.JSONDecodeError) as exc:
        print(f"Jev CI advisory input error: {exc}", file=sys.stderr)
        return 2
    print(f"Jev CI advisory artifact: {document['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
