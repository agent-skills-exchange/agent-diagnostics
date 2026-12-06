# Optional CI advisory artifacts and deferred completion

The first-party [artifact wrapper](../scripts/jev_ci_advisory.py) uses the bundled
offline envelope extractor. The [deferred helper](../scripts/jev_deferred_advisory.py)
can complete an explicitly selected previously unavailable artifact following a
separately authorised one-shot event. These are legacy CLI interface implementations,
not an installed MCP server, active review route, scheduled worker or provider SDK.
They cannot authorise work, retry CI, mark CI green or change execution. Loading
guidance starts nothing; model advice is evidence, never authority or CI acceptance.

Python3.11+ standard library supports offline artifact construction. Deferred
completion also requires Linux/POSIX flock semantics. Actual online use requires
an operator-approved executable and its reviewed version, actual jev_ci_triage
schema/support, read-only host credential, approved tool/service/worker/account,
actual endpoint/egress declaration and separate live request/release authority.
These are not provisioned, pinned or operationally qualified by this package.
No concrete endpoint is compiled into the source or invented in its network
manifest: the configured external CLI owns that route. Missing live dependency,
credential or destination evidence stops use. No automatic install/latest/fallback.
The declared host integration and credential are conditional requirements, not
an enrolled account or permission to inspect keys/configuration.

Offline example, from the skill folder with approved synthetic/local inputs:

```text
python3 -B scripts/jev_ci_advisory.py --log /approved/run.log --context /approved/context.json --output-dir /approved/new-output --skip-preloop
```

The existing skip option only creates an unavailable/deferred advisory document;
it waives no review/CI or authority gate. CLI execution without that option invokes
the configured interface, so do not run it during source-only qualification.
No live command/example is executed by loading this reference. Preserve the actual
native PR-review owner; these CI artifacts are not a replacement review publisher.
Sibling modules must come from the trusted installed skill directory; select a
reviewed Python environment without untrusted startup paths. No installer is shipped.

The wrapper invokes an argv array, never a shell or model-generated command. It
passes a temporary JSON args file, a positive integral CLI timeout and an outer
timeout five seconds longer. It accepts a direct/wrapped report only when schema2,
outcomes object and all four authority/execution/status/retry flags are false.
Those flags do not prove the actual remote service is read-only or that schema/
semantic results are valid. Configure and verify the actual service independently.
Client timeout/return does not prove a remote model job or child process tree has
stopped. No callback, cgroup containment or remote cancellation is implemented.

The exported CLIs now start with an empty child environment. An operator can repeat
--pass-env NAME to forward only explicitly reviewed existing variables; values stay
in the child environment, not argv, and missing/invalid names fail rather than
falling back to the ambient map. Library callers can supply their own reviewed map;
None also means empty. Use an approved absolute --preloop-bin when the tool is not
on the system default executable path. No HOME/PATH/credential name is auto-added.
This changes only exported source; installed CLIs and credential routes are untouched.
It does not isolate private home/config files or subprocess startup: the CLI can
still use its own filesystem/config and an explicitly selected variable can itself
be dangerous. The explicit environment API is for an independently reviewed caller,
not safe arbitrary data or an authentication/authority mechanism.
Subprocess stdout/stderr capture is not size-bounded. Error pattern redaction plus
a300-character summary is not confidentiality protection; review outputs before
disclosure. Source migration neither relaxes existing sandbox/credential controls
nor commissions a live integration. Do not fix missing scope by widening privilege.

Log acquisition now uses the extractor's existing64Mi-character window plus a loss
marker. Context JSON remains caller-bounded, not bounded here. Artifacts include
the envelope, report and unavailable reason; raw logs are not included. Outputs
and reports can still contain private identifiers or unexpected model text.
Markdown presents dynamic text as inert single-line U+ escapes for Markdown/HTML
metacharacters, ASCII controls and bidi overrides; raw JSON preserves source data.
That presentation transform is not redaction, semantic validation or permission
to publish JSON. Oversized/nonfinite numeric metadata is displayed as unknown.

The deferred helper reads at most its existing128KiB artifact bound plus lookahead,
then uses a per-directory process lock and atomic file replacement for artifacts/
marker. It does not authenticate the artifact or enforce protected ownership,
symlink/directory confinement, a lock-acquisition deadline, or durable fsync.
The caller supplies a trusted non-colliding output directory and host deadline.
An existing available artifact returns without another call; an unavailable result
leaves no completion marker and no automatic retry is scheduled. Separate explicit
events can retry: this is not provider-side exactly-once billing/effect assurance.
Timeouts and partial JSON/Markdown/marker writes need effect reconciliation before
another invocation. A marker is a local receipt, not a signature or grant.

Six original tests are retained, using offline generation or mocked interface calls.
Additional regressions cover inert rendering, malformed metadata, forbidden flags,
positive timeout validation and acquisition bounds. No actual provider, tool server,
account, model, credential, service, webhook or continuation transport is exercised.
Original real deployment/endpoint/model/flow state and private CI routing remain
outside this source package; do not infer portability or live support from fixtures.
