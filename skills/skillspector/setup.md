# Optional static scanner setup

Guidance has no runtime dependency. The runner needs Python 3.11+; the pinned
upstream scanner needs Python >=3.12,<3.16 and the full dependencies recorded in
its upstream pyproject.toml and uv.lock. See [lock](upstream.lock.json).
No provider account or credential is needed. The pinned scanner can attempt
public advisory lookups for dependency manifests; an enforced offline run then
reports incomplete coverage. Do not equate --no-llm with no network, enable
egress to clear the failure, or interpret a failed lookup as clean evidence.

Do not use a floating uv tool install command. Under the host's actual permission,
retrieve exactly the recorded upstream commit into an isolated environment and
verify the recorded Git blobs and SHA-256 digests before setup. Review its
transitive lock and build requirements before installation. Use a frozen lock;
stop on resolution drift rather than silently updating. Scanner provisioning is
not performed by this package. No automatic fallback or network enablement.

Use the absolute executable from that environment, the host's explicit score
threshold and workload timeout, and a new private report filename. See SKILL.md.
The report is private mode 0600 and never overwritten. Raw scanner output is not
sent to the model. The JSON summary contains counts/score only. A timeout or
malformed/missing report is failure; a reserved report may remain empty on error.
Do not treat an empty artifact as a successful scan.

The temporary copy is not a hostile-code sandbox. The approved scanner must run
inside host-enforced filesystem/network/privacy controls; --no-llm alone does not
prove it never accesses a network. Keep the candidate stable during acquisition;
a hostile concurrent writer or compromised kernel is outside this adapter's
same-user snapshot guarantee. The runner does not attest installed executable
identity; the host must verify its environment/pin before use.

See [frozen recovery](recovery.md) for the validated Linux/Python3.13 recipe,
locked build dependencies, synthetic fixture and exact limits. Packaging/fake
tests alone still prove no upstream integration; the separate isolated real scan
provides that bounded evidence. Applicable release review, finding triage and
host compatibility remain required under the host's actual controls. Synthetic
recovery does not itself authorize enabling the feature or waive any gate.
