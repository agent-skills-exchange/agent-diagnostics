"""Explicit endpoint/policy transport; replies are not authority or delivery proof."""
from __future__ import annotations
import json
from pathlib import Path
import socket
from continuation_store import ContinuationError
MAX_RESPONSE_BYTES = 8 * 1024

def send_payload(payload_value: dict, *, unix_socket: Path | None, tcp: tuple[str, int] | None) -> dict[str, str]:
    if (unix_socket is None) == (tcp is None):
        raise ContinuationError('exactly one explicit endpoint is required')
    payload = json.dumps(payload_value, sort_keys=True, separators=(",", ":")).encode()
    connection = (
        socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        if unix_socket is not None else socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    )
    connection.settimeout(28)
    try:
        connection.connect(str(unix_socket) if unix_socket is not None else tcp)
        connection.sendall(payload)
        connection.shutdown(socket.SHUT_WR)
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = connection.recv(min(4096, MAX_RESPONSE_BYTES + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > MAX_RESPONSE_BYTES or b"\n" in chunk:
                break
        response = b"".join(chunks)
    finally:
        connection.close()
    if len(response) > MAX_RESPONSE_BYTES:
        raise ContinuationError("dispatcher response exceeds limit")
    try:
        result = json.loads(response)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContinuationError("invalid dispatcher response") from exc
    if not isinstance(result, dict) or not isinstance(result.get('result'), str):
        raise ContinuationError('invalid dispatcher response shape')
    if result['result'] in {'rejected', 'stale'}:
        raise ContinuationError("dispatcher rejected event")
    return result

def send_event(event: dict, *, unix_socket: Path | None, tcp: tuple[str, int] | None, validate_event) -> dict[str, str]:
    return send_payload(validate_event(event), unix_socket=unix_socket, tcp=tcp)

def send_registration(
    registration: dict, *, unix_socket: Path | None, tcp: tuple[str, int] | None, validate_registration,
) -> dict[str, str]:
    return send_payload(
        validate_registration(registration), unix_socket=unix_socket, tcp=tcp,
    )
