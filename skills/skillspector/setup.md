# Optional static scanner setup

Guidance needs no service or account. Current operational entrypoints use the
single [managed pipeline](managed.md), which requires Linux/systemd/cgroup-v2,
bubblewrap and the declared shell/runtime dependencies. Python 3.11+ runs the
integration; upstream requires >=3.12,<3.16 with its complete frozen dependency
closure. Use the exact [2.13.9 lock](upstream.lock.json), not a floating install.

Provisioning and installation are separately approved host operations. Verify
the recorded source commit, Git blobs and SHA256 identities before provisioning;
review its uv.lock and separately hash-pinned build requirements. No upstream
source is vendored. Existing optional corrections and the older recovery recipe
remain tied to the historical 2.13.7 lock, not a 2.13.9 patch path.

Supply explicit approved scanner/runtime roots, selected sources, host-approved
threshold/timeout and a new private report/evidence destination. Managed limits,
read-only/no-network namespace, source identity and strict report/coverage gates
remain mandatory. Missing controls or dependencies fail without a broader
privilege/network fallback. --no-llm alone never proves no network access.

The baseline-free facade refuses candidate baselines. Only the multi-target
interface can forward an existing host-approved baseline; neither interface
authorises creating one to clear findings. No source cleanup or model enrichment.
Reports and evidence remain private; the summary is locally constructed.

A successful static scan is not installation permission or proof of safety.
Record exact platform, source/runtime identity, test coverage and unqualified
features. Clean package recovery using an existing scanner is not empty-machine
scanner provisioning, live cutover or active-chat reload. See managed.md for
commands and the exact boundary; historical recovery.md is not the current recipe.
