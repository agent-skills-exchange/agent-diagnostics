# Submission checks, adapters and explicit L1 orchestration

These are actual extracted capability_live.py mechanisms, not model benchmarks
run during migration. The offline capability pack/report helper remains a separate
held candidate; it is not copied here or required as an implicit installed module.
Caller-supplied run_pytest/dry_run_report callbacks have their original signatures.
No endpoint inventory loader, home lookup, default endpoint/model/tier/timeout,
private reach preference, CLI or Boolean consent/cloud switches are included.

capability_submission.py retains source extraction, exact add(a:int,b:int) AST
validation, fixture preparation/scripted gold, sandboxed pytest and workdir grading.
Validation now rejects positional-only arguments and generic type parameters as
well as the original executable regular annotations/decorators/calls. It is an
allowlist for this single toy function, not a general Python security boundary.
grade_deepswe_workdir requires explicit untrusted=True/False. Real generated output
must use the retained fail-closed Bubblewrap path, never a trusted runner fallback.

Bubblewrap retains original network/new-session/read-only mount isolation,
die-with-parent, missing-tool fail-closed and explicit timeout. Add --clearenv,
disabled pytest plugin autoload and a minimal subprocess environment; arbitrary
parent secrets/startup variables are not inherited. No security posture of an
installed host or existing service is changed. Real Linux kernel user-namespace,
mount/exec policy, binary/runtime custody and actual sandbox completion must be
qualified; source flags alone do not prove containment. A timeout does not prove
all remote work stopped. The trusted callback path is not a sandbox.

capability_adapter.py retains request/health/prompt/result logic with mandatory
open_url transport injection. Calling its functions can send input; the caller
must authorise exact recipient/payload and supply verified peer/TLS, proxy,
redirect, acquisition-size and whole-operation deadline policy. URL helpers
reject non-HTTP(S), embedded credentials, query/fragment and invalid ports. These
checks do not establish trusted peer identity, egress authorisation or transport
safety. Per-operation positive finite timeouts are not total deadline containment.
No provider, model or endpoint is contacted during this source qualification.

capability_orchestrator.py retains one-task L1 flow, gold/local adapters, per-task
results and fixed tier-order advice. Endpoint/model/tier/timeout/transport inputs
are explicit. A callable authorize callback is mandatory and runs before external
or filesystem work and before each model adapter. It must implement the host's
actual live verifier; callability, a test callback or normal return is not proof
that it does. Its validator protocol is raise on denial and None on allowed
return; Boolean/string/object decisions are rejected, not treated as approvals.
The transport must bind the actual request to authority immediately
before effects. There is no built-in permission acquisition, grant or default
approval. Low-level helpers do not themselves implement that verifier.

Cloud results remain explicitly unscored stubs, not cloud implementation or
successful cloud qualification. Multiple tier labels still use the explicitly
supplied model; ordering is advisory, not measured provider cost or evidence of
distinct models. Current code/report shapes are historical and conditional,
not an installed routing policy. Report callbacks/path/custody and safe rendering
remain caller dependencies; no hidden reference to private helpers is supplied.

Python3.12+, shared pytest9.1.1 and Linux Bubblewrap are explicit conditional
dependencies. The historical8.3.5 recommendation and previously tested9.0.2 are
within CVE-2025-71176's reported affected range; the selected replacement is above
the reported fixed9.0.3 release. [Fixture requirements](fixture-requirements.txt)
pin the complete selected test-wheel closure by version/hash. No installed host
environment changes automatically. Actual fixed-pin compatibility and
kernel/platform qualification remain separate where untested. Supplied fixtures
are three reviewed synthetic first-party files, not official benchmark content.
Tests must preserve actual sandbox assertions and fail if available containment
cannot enforce them; no host-control weakening or skip added to make them pass.

Initial Ubuntu24.04 hosted CI failed both real sandbox tests at loopback namespace
setup (Failed RTM_NEWADDR: Operation not permitted). That environment is not
qualified; no sysctl/AppArmor/privilege/isolation setting was relaxed. Candidate
CI selects supported Ubuntu22.04 with pinned Python3.12 instead, preserving actual
isolation assertions. This selection still needs a successful real CI run. A
virtualenv's distinct base Python prefix is mounted read-only alongside its venv
so packaged interpreters/stdlib can execute; no additional writable mount is added.
