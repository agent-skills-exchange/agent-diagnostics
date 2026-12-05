# Managed static scanning

This optional Linux integration is the operational owner for snapshot acquisition,
strict report validation, bounded execution, evidence custody and passive findings.
The static_scan.py compatibility interface delegates to it rather than maintaining
another report gate. Guidance remains optional and task-loaded.

## Explicit inputs and dependencies

Use the separately reviewed [2.13.9 upstream lock](upstream.lock.json). The scanner
needs its complete pinned uv.lock dependencies; its Python requirement is
>=3.12,<3.16. The integration itself needs Python 3.11+, Bash with nameref and
associative arrays, GNU coreutils, bubblewrap, a working systemd user manager/bus
and delegated cgroup-v2 resource controls. Missing controls fail; no privilege,
namespace or network fallback. No scanner package or interpreter is installed
by these entrypoints.

Supply an approved absolute scanner executable in SKILLSPECTOR_BIN, explicit
target paths (or SKILLSPECTOR_SKILLS_ROOT), the host-approved score threshold,
and an owner-only SKILLSPECTOR_EVIDENCE_ROOT outside the target. An omitted
threshold retains compatibility default50, not permission to change host policy.
No Cursor layout, author-specific directory or installed scanner alias is assumed.

For a scanner in a dedicated virtual environment, SKILLSPECTOR_RUNTIME_ROOTS is
a JSON array of canonical absolute read-only roots: only that environment and
the actual interpreter installation named by its absolute shebang are accepted.
The environment must contain pyvenv.cfg. Roots must be owned by root/the caller,
not group/world writable, not HOME/an ancestor or overlapping the candidate.
Arbitrary dependencies, broad host roots, symlink roots, omitted scanner mounts
and ambiguous shebangs fail. With no roots only the scanner file is exposed,
in addition to the existing system runtime mounts; a broken runtime fails closed.
Review these exact dedicated roots before use; these checks do not attest their
whole transitive contents or protect against a hostile kernel/same-user race.

SKILLSPECTOR_RUNTIME_PIN optionally identifies a stable regular source-pin file
retained privately with the evidence; it is recorded, not silently trusted as
runtime attestation. Only these two explicit runtime inputs join the worker's
otherwise empty environment. They never enter the scanner's cleared environment.

Example with substituted approved paths:

```sh
SKILLSPECTOR_BIN="$approved_scanner" \
SKILLSPECTOR_RUNTIME_ROOTS="$approved_runtime_roots_json" \
SKILLSPECTOR_EVIDENCE_ROOT="$new_private_evidence_root" \
bash scripts/skillspector-scan-skills.sh --max-score 50 "$selected_skill"
```

The baseline-free interface remains:

```sh
python3 -I -B scripts/static_scan.py --scanner "$approved_scanner" \
  --max-score 50 --timeout-seconds 120 --report "$new_private_report" "$selected_skill"
```

It refuses a candidate baseline rather than silently reading it. The multi-target
wrapper can forward a host-approved existing baseline without changing it.
Use the documented entrypoints, not the snapshot helper's low-level scan command.
That command supports namespace regression tests; its raw scanner exit is not
a managed acceptance verdict and it does not independently supply cgroup limits.
The supported wrapper, compatibility facade and managed worker use -I -B so
imports do not create bytecode in the implementation source directory.
Baseline generation is a separate consequential operation, not qualified by
this migration and never a way to clear a failing gate.

## Boundary and results

One unique transient user service contains preparation, scanning and validation.
Compatibility maximums: 120 seconds work, 10 seconds cleanup verification,
1 GiB memory/no swap, one CPU quota, 32 tasks and 64 MiB per file. Smaller limits
are allowed for synthetic tests. No automatic raising. The cgroup covers detached
children; its deadline survives launcher failure. Unknown cleanup rejects success.

Source bytes/modes/membership are verified; bytecode, internal links and special
files are rejected without cleaning. A verified copy, not the live source, is
mounted read-only. The namespace has no network and no private home contents,
ambient credential environment or desktop sockets; only explicit runtime roots,
system files, private scratch and result output are visible. Original HOME is
an environment string, not a home-tree mount. Root target aliases are resolved
and duplicate canonical targets scanned once. Empty roots fail before scanning.

Require actual scanner exit0, valid complete execution/coverage and the existing
score/HIGH/CRITICAL gate. Caveats, declared exclusions/limitations or incomplete
analyzers remain nonaccepted REVIEW/FAIL. No automatic baseline or suppressions.
Every attempt retains owner-only source/report/identity/decision custody. Raw
findings remain visible; only verified source ranges get passive links. Final
adoption text is blocked, needs-review or passed-static-checks, never authority.
No upload, deletion, model enrichment or automatic installation follows.

## Recovery and qualification

Retrieve exactly the locked upstream commit into a clean approved checkout;
verify commit, recorded Git blobs and SHA256 identities for pyproject, uv.lock
and LICENSE. Provision its full frozen dependencies and a separately hash-pinned
hatchling build backend in an isolated environment; do not install a floating
branch, run unconstrained source builds or copy an author's environment.
The existing [build requirements](build-requirements.txt) pin the backend closure;
verify compatibility with the chosen lock/platform before provisioning. They
are not a complete runtime dependency lock. Keep bootstrap network separate
from the scanner's offline execution boundary.

The older [2.13.7 recipe](recovery.md) documents a version-specific past recovery,
not proof a new 2.13.9 environment was provisioned. Migration tests may use an
explicitly supplied already-provisioned 2.13.9 runtime; say so in evidence.
Clean package checkout and synthetic tests are separate from empty-machine
scanner provisioning and live host cutover. Windows/macOS/headless commissioning
are not claimed. Optional [old corrections](overlays.md) remain bound to their
own historical lock; no patches are applied to 2.13.9 by this integration.

Run offline packaging tests from the repository root. Additional qualification
is explicit, synthetic-only, and never starts from the real skill catalogue:

```sh
python3 -I -B tests/managed/run_tests.py --mode unit --evidence-root "$new_unit_evidence"
python3 -I -B tests/managed/run_tests.py --mode managed --evidence-root "$new_managed_evidence"
python3 -I -B tests/managed/run_tests.py --mode integration --upstream --evidence-root "$new_integration_evidence"
```

The last command needs SKILLSPECTOR_TEST_UPSTREAM and, for an external virtual
environment, the reviewed runtime roots. Fixtures are synthetic data; unused
provider metadata/observation timestamps are not distributed. Unit tests do not
prove real scanner/namespace operation. Record actual test counts, platform,
real-scanner outcome and limits in [migration qualification](../../docs/managed-scanner-migration.md)
only after those checks pass. No OOM workload is repeated by default; excluded
stress tests are explicit rather than called a new pass.

First-party integration is GPL-3.0-only; retained reuse notices and licence are
under licenses/. NVIDIA remains separate Apache-2.0 software, not vendored here.
