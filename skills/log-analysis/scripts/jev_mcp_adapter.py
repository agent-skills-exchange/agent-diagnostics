"""Explicit in-memory MCP construction; no listener, SDK import or provider default."""
from __future__ import annotations
from ci_failure_envelope import EnvelopeError, render_jev_text
from jev_mcp_envelope import validate_mcp_envelope


def triage_ci_failure(envelope, *, advisor):
    """Send only a validated envelope to an explicitly commissioned advisor."""
    clean = validate_mcp_envelope(envelope)
    state = dict(kind='ci_failure', origin='mcp_sanitized_ci_envelope',
                 text=render_jev_text(clean))
    report = advisor(state)
    required_false = ('changes_execution', 'can_authorize', 'can_mark_ci_green', 'can_retry_ci')
    if not isinstance(report, dict) or any(report.get(key) is not False for key in required_false):
        raise EnvelopeError('advisor omitted observe-only guarantees')
    if report.get('report_schema_version') != 2 or not isinstance(report.get('outcomes'), dict):
        raise EnvelopeError('advisor returned invalid report')
    return dict(report, transport='mcp_advisory')


def create_server(*, advisor, server_factory, tool_error):
    """Register the original one-tool contract with an explicit SDK/lifecycle."""
    if not callable(advisor) or not callable(server_factory):
        raise ValueError('explicit advisor and server factory required')
    if not isinstance(tool_error, type) or not issubclass(tool_error, Exception):
        raise ValueError('explicit SDK error type required')
    server = server_factory('Jev CI Triage', version='1.0.0', instructions=(
        'Observe-only triage for a pre-sanitized CI envelope. Classification sends '
        'data to the explicitly configured advisor; it grants no authority and '
        'cannot retry jobs, change repositories, operate hardware, or mark CI green.'))

    @server.tool()
    def jev_ci_triage(envelope: dict) -> dict:
        """Classify one pre-sanitized CI failure and suggest the cheapest next proof."""
        try:
            return triage_ci_failure(envelope, advisor=advisor)
        except Exception as exc:
            # Arbitrary advisor failures can contain credentials or response bodies.
            raise tool_error('CI advisory unavailable (' + type(exc).__name__ + ')') from None

    return server
