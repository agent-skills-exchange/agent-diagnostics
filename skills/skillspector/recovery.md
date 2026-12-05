# Historical 2.13.7 upstream recovery

This retained recipe applies only to [the historical 2.13.7 lock](upstream.2.13.7.lock.json),
not the current managed 2.13.9 entrypoints. Use [managed scanning](managed.md)
for the current feature. Neither the old recipe nor optional overlay metadata
authorises activation. Version-specific observations below are retained as history.

Validated on Linux x86_64, CPython 3.13.9, uv 0.9.10 and bubblewrap 0.11.1.
This is a same-laptop isolated recovery test, not a second-machine/headless
commissioning result or an independent security approval.

## Inputs and bounds

Retrieve the exact commit in upstream.2.13.7.lock.json into a fresh isolated checkout.
Verify its commit, clean tracked tree and all three recorded Git blobs/SHA-256
identities. The upstream lock contains 166 package records; all external records
have PyPI sources and artifact hashes. Its non-development runtime selected 73
packages. This proves provenance/integrity referents, not absence of defects.

Use the host-approved runtime, package installer and execution boundary. Fetching
from GitHub/PyPI is needed during provisioning. The simple static fixture needs
no network or credentials, but dependency-manifest analysis can attempt public
advisory lookups and remain incomplete offline. No advisory egress is authorized
by this recipe. Do not copy upstream sources into maintained packages.
Keep ambient credentials and configuration out of the provisioning process.

## Provisioning sequence

Choose explicit task-owned paths scan_source, scan_env, scan_cache and
scan_artifacts, an approved Python 3.13 executable scan_python, and the installed
skill path scan_skill. Do not repurpose the home directory or existing tool env.
From the verified upstream source directory, with a clean environment:

```sh
uv --no-config sync --frozen --no-dev --no-editable --no-install-project --no-build --python "$scan_python"
uv --no-config pip install --no-build --no-deps --require-hashes --python "$scan_env/bin/python" -r "$scan_skill/build-requirements.txt"
```

Set UV_PROJECT_ENVIRONMENT to scan_env, UV_CACHE_DIR to scan_cache, and
UV_PYTHON_DOWNLOADS=never for the sync. Keep the upstream lock unchanged. The
first command installs only runtime wheels; the second adds the exact locked
build backend and its complete four-dependency closure from build-requirements.
No unconstrained build environment, dependency source build or system install.

Python 3.14 failed this binary-only recipe because yara-python4.5.4 had no
compatible wheel. The check was corrected by selecting the existing Python3.13
runtime, not dropping --no-build. Other runtimes/platforms remain unvalidated.

Build only the exact reviewed upstream project using the locked backend:
`python -I -B -m hatchling build -t wheel -d /results`.
The inspected pyproject uses hatchling and has no custom build hook. Run this
inside the isolated boundary below with source read-only and output at /results,
SOURCE_DATE_EPOCH=315532800 and PYTHONDONTWRITEBYTECODE=1. The source root is
never installed as an editable package. Verify wheel paths and compare all
157 Python source files against the verified checkout before installation.

Then install only that generated wheel, without dependency resolution/network:

```sh
uv --no-config pip install --no-build --no-deps --no-index --offline --python "$scan_env/bin/python" "$scan_artifacts/skillspector-2.13.7-py3-none-any.whl"
```

Observed deterministic-input wheel SHA-256:
`dbcb641f15d0cdbbbbc99f82fc89e688df3f31fcbc4c06b9b55d68f1bb06a355`.
One build was tested; this is not a repeated-build reproducibility measurement.

## Isolated scan

The validated Linux boundary uses bubblewrap with --unshare-all,
--die-with-parent, --new-session and --cap-drop ALL. Bind system libraries,
the managed interpreter and scanner environment read-only; bind only the
synthetic fixture and adapter read-only plus a task-owned writable result folder.
Provide private /proc, /dev and /tmp. Clear the environment; expose no private
home, credential files, API keys, host services or network namespace. Set
LANGSMITH_TRACING=false, LANGCHAIN_TRACING_V2=false and
PYTHONDONTWRITEBYTECODE=1. Failure to establish the boundary stops the test;
do not relax namespaces, privileges or network controls to continue.

The fixture is tests/fixtures/minimal-skill at the repository root. Direct
upstream scan: `skillspector scan /fixture --no-llm --format json --output /results/upstream-clean.json`.
Then run the packaged adapter with the exact installed scanner, threshold50,
45-second inner timeout and a new private report path. The whole sandbox has a
60-second cutoff; the fixture workload completed within it. These are fixture
workload bounds, not universal policy or a new grant lifetime.

Both scans completed successfully with score0, zero issues, execution_successful
true and complete component coverage. The corrected adapter checks the pinned
report's completion fields and emits only validated numeric counts/score and
boolean results. Failed/missing/incomplete execution cannot become a green score.
An attempted --source-local-only flag failed at CLI parsing; it is not exposed
by this pinned CLI and is not part of this recipe. Network isolation remains
the actual boundary. No paid/LLM analysis, baseline or suppression was used.

Scanning the adapter package itself was correctly denied: it has three code/
permission findings, and its requirements-file analyzer attempted OSV lookup.
With egress blocked this produced SC4/LOW plus incomplete coverage; the optional
host site-file reference was also recorded as partial. Four other candidate
packages completed with zero findings. Keep these limitations visible rather
than treating fixture success as acceptance of the adapter package.

## Release limits

Recorded findings and offline coverage limits need triage under the host's
applicable release rules; this public recipe grants no review exception.
This fixture does not establish safety on hostile corpora, optional providers,
other architectures or a live harness. Reuse unchanged dependency recovery proof;
changes to source, lock, backend, interpreter or boundary invalidate affected
checks. Do not publish/install or retire the private wrapper merely because this
synthetic integration passed.
