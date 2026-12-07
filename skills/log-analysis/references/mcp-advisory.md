# Explicit MCP advisory integration

scripts/jev_mcp_envelope.py retains the strict pre-sanitized envelope validator:
exact fields, supported target/artifact keys, bounded paths/strings, SHA256 shape,
Boolean truncation and rejection of values that need redaction. It uses this
package's canonical ci_failure_envelope sanitizer/renderer, not a copied sanitizer.

scripts/jev_mcp_adapter.py provides triage_ci_failure(envelope, advisor=...) and
create_server(advisor=..., server_factory=..., tool_error=...). The advisor is
mandatory, explicitly commissioned by the host. A call transmits rendered data
to that advisor: observe-only CI capability does not mean no external effects or
automatic recipient/privacy/authority approval. Loading a callback is not proof
of a verifier. Bind actual destination/payload, credentials and execution limits.

create_server registers exactly jev_ci_triage with an envelope argument and the
original pre-sanitized/cheapest-next-proof description. No SDK import, credentials,
ambient provider/model lookup, server creation at import, listener CLI or run()
call. Hosts supply MCPServer and ToolError from the separately provisioned official
mcp==2.2.0 SDK; the exact original requirement is retained. The isolated protocol
test uses mcp.Client(server) in memory, not a listening HTTP service or provider.

The original requirements-jev-mcp.txt records the exact SDK root requirement;
it is not a complete installation lock. For Linux x86_64 the separate
[hash-pinned runtime closure](../requirements-jev-mcp-linux.txt) contains all28
selected packages. It preserves MCP/mcp-types2.2.0 but replaces five affected
upstream-lock versions: anyio4.14.2, httpcore2/httpx2 2.12.0,
opentelemetry-api1.45.2 and PyJWT2.15.0. Saved public advisory checks returned no
matches for the selected versions; this is not a vulnerability-free guarantee.
Unused importlib-metadata, sniffio and zipp are not installed. External wheels
and licences are not vendored into this package.

Provision reviewed dependencies only in a host-approved isolated environment;
the Linux lock supports hash-required/no-dependency-resolution wheel installation.
Do not install from the root-only requirements file and infer a safe closure.
The Linux lock includes declared CPython3.12 and3.14 wheel hashes. The actual
original protocol test passed on Python3.14.4/MCP2.2.0 with network unshared,
source/environment read-only, cleared environment and no provider/listener.
Python3.12 CI is prepared but not yet executed. Other platforms require their
own complete reviewed SDK environment and qualification; the generic adapter
and original protocol assertions are preserved, not certified cross-platform.
No installed harness, account, credential or service is changed automatically.

Wire an explicitly configured advisor (for example a partial of the separately
optional harness-gauntlet run_advisory) and SDK factory only during authorised
commissioning. No cross-package import/path discovery is required by this package.
Returned reports must retain false can_authorize/changes_execution/can_mark_ci_green/
can_retry_ci flags and a schema2 outcomes object. Those flags are descriptive,
not enforcement. Provider/validation errors become class-only tool errors to avoid
leaking raw exception text. The advisor owns the report content/privacy contract.

Original policy YAML, BWS/startup wrapper, listener host/port/limits/defaults and
pilot metrics remain private historical deployment material. They are neither
public defaults nor proof of current admission/enforcement/performance. No service
commissioning, policy installation or private credential resolution occurs here.
