# Managed scanner migration qualification

Block2 moves reusable scanner support into this public package. Source comes
from the previously tested first-party integration; author-specific runtime
paths become explicit validated inputs. No scanner engine or private host
configuration/history is copied. Host callers stay unchanged until a separately
qualified cutover; no marketplace release tag is implied by a PR.

The single managed pipeline owns snapshots, containment, risk/coverage validation,
hash-linked private evidence and passive findings/adoption output. static_scan.py
is a baseline-free facade, not a second weaker gate. Optional historical 2.13.7
patches remain nonactivated and separately locked. Current upstream is 2.13.9.

Candidate qualification: 23 package/compatibility tests, 60 offline managed
regressions and 113 managed regressions passed. The full command-integration
suite passed all 37 checks on synthetic inputs. Tests ran on Ubuntu 26.04.1 LTS,
Linux x86_64, using system Python 3.14.4 and scanner Python 3.13.9.
An actual pinned SkillSpector2.13.9 scan
through the new baseline-free facade passed with retained source/report custody,
unchanged synthetic source and confirmed stopped service/removed runtime scratch.
No model call. No actual skill catalogue was scanned by those qualification tests.

Package intake did not pass. The first attempt rejected generated Python
bytecode before scanning. The managed worker now explicitly uses -B with -I:
isolated Python ignores PYTHONDONTWRITEBYTECODE. Generated artifacts were retained
privately, not deleted or distributed; the input rejection remains unchanged.
The corrected candidate passed 113 managed regressions and 37 command-integration
checks. Its real static intake then returned score100/CRITICAL with 21 findings
(one HIGH), plus incomplete coverage: the optional host integration file was
reported missing and the dependency analyzer could not reach its online service
within the no-network namespace. The HIGH finding labels scanner subprocess
execution as unvalidated model output; this requires source-based triage, not an
automatic false-positive dismissal. No suppressions, threshold change, coverage
exception or network relaxation was applied during those checks. This failed
intake is not a passing static result. Any separate package-specific acceptance
must be recorded apart from the unchanged scanner report; publishing this source
does not grant that exception to users or future candidates.

The first real attempt rejected the existing runtime directories' group-write
permissions before scanning. The successful attempt used private exact copies
of the existing scanner environment and interpreter, verified member-for-member,
with root permissions tightened to0700 and only generated launcher/venv paths
relocated. Installed environments were not modified and the input check was not
relaxed. This is a relocated existing pinned runtime, not a freshly resolved
or independently provisioned empty-machine scanner environment.

OOM stress cases are explicitly excluded from the default regression runner;
tests still verify the live configured cgroup memory/task/CPU/file/deadline limits,
namespace isolation, timeout/child cleanup and nonacceptance of partial results.
These are not a claim that the excluded stress cases were newly rerun.
Private evidence/approval files are not publication content. This migration
does not attest a freshly provisioned empty-machine scanner environment or
replace live host files. No macOS/Windows/active-chat reload claim.

Review route: Alex-selected Briar local self-review, not independent/Preloop.
Required exact-head packages CI and protected non-admin merging remain binding.

Assisted-by: Briar
