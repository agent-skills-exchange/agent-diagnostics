"""Strict pre-sanitized envelope boundary extracted from the original adapter."""
from __future__ import annotations
from typing import Any
from ci_failure_envelope import MAX_CHANGED_PATHS, MAX_ERROR_CHARS, EnvelopeError, sanitize_text

ALLOWED_FIELDS = {
    "failed_job", "failed_step", "first_specific_error", "target",
    "changed_paths", "artifact_identity", "input_truncated",
}

ALLOWED_TARGET_FIELDS = {"build_system", "board", "build_target", "tuple"}

ALLOWED_ARTIFACT_FIELDS = {"name", "sha256"}

def _safe_string(value: Any, field: str, limit: int, required: bool = False) -> str | None:
    if value is None and not required:
        return None
    if not isinstance(value, str) or (required and not value.strip()):
        raise EnvelopeError(f"{field} must be a{' non-empty' if required else ''} string")
    value = value.strip()
    sanitized, redactions = sanitize_text(value)
    if redactions or sanitized != value:
        raise EnvelopeError(f"{field} was not sanitized before the Preloop boundary")
    if len(value) > limit:
        raise EnvelopeError(f"{field} exceeds the bounded envelope limit")
    return value

def validate_mcp_envelope(envelope: dict[str, Any]) -> dict[str, Any]:
    """Fail closed on raw logs, extra fields, secrets, or oversized values."""
    if not isinstance(envelope, dict) or set(envelope) != ALLOWED_FIELDS:
        raise EnvelopeError("MCP envelope fields do not match the read-only CI triage contract")
    target = envelope["target"]
    if not isinstance(target, dict) or not set(target).issubset(ALLOWED_TARGET_FIELDS):
        raise EnvelopeError("target contains unsupported fields")
    clean_target = {
        key: _safe_string(value, f"target.{key}", 200, required=True)
        for key, value in target.items()
    }
    paths = envelope["changed_paths"]
    if not isinstance(paths, list) or len(paths) > MAX_CHANGED_PATHS:
        raise EnvelopeError("changed_paths exceeds the bounded envelope limit")
    clean_paths = [_safe_string(path, "changed_paths[]", 300, required=True) for path in paths]
    artifact = envelope["artifact_identity"]
    clean_artifact = None
    if artifact is not None:
        if not isinstance(artifact, dict) or not artifact or not set(artifact).issubset(ALLOWED_ARTIFACT_FIELDS):
            raise EnvelopeError("artifact_identity contains unsupported fields")
        clean_artifact = {
            key: _safe_string(value, f"artifact_identity.{key}", 200, required=True)
            for key, value in artifact.items()
        }
        sha = clean_artifact.get("sha256")
        if sha and (len(sha) != 64 or any(char not in "0123456789abcdefABCDEF" for char in sha)):
            raise EnvelopeError("artifact_identity.sha256 must be a hexadecimal SHA-256")
    if type(envelope["input_truncated"]) is not bool:
        raise EnvelopeError("input_truncated must be boolean")
    return {
        "failed_job": _safe_string(envelope["failed_job"], "failed_job", 200),
        "failed_step": _safe_string(envelope["failed_step"], "failed_step", 200),
        "first_specific_error": _safe_string(
            envelope["first_specific_error"], "first_specific_error", MAX_ERROR_CHARS
        ),
        "target": clean_target,
        "changed_paths": clean_paths,
        "artifact_identity": clean_artifact,
        "input_truncated": envelope["input_truncated"],
    }
