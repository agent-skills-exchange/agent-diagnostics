# Offline capability fixture checks

capability_offline.py retains the original pack/floor validation, schema-only
report, all five fixture graders and gold self-check reporting. It executes no
model, live adapter or provider lookup. Use --report-dir explicitly; --fixtures
runs the reviewed gold tests. There is no --live, consent switch, endpoint option
or implicit output directory. Live/model components retain their separate
optional owners and explicit caller-authority requirements. This offline module
does not import or execute them, and does not replace their own qualification.

The bundled five fixtures are synthetic first-party examples: a three-file
rename, deliberately broken arithmetic, earliest CI error, voltage divider and
route-label baseline. They are NOT official upstream benchmark data or evidence
of equivalent model performance. Corpus/floor identifiers are example labels;
personal routing, minimum-quality and escalation preferences are not exported.
The floor example remains policy_stub/gating=false, with no routing preference.
No installed model route, review threshold or production gate is changed.

Python3.12+ is the original source requirement. The donor recommended pytest8.3.5;
that version is affected by CVE-2025-71176 (Unix temporary-directory handling).
The earlier observed Python3.14/pytest9.0.2 combination is also within the reported
affected range; those historical tests are not a dependency-safety qualification.
This repair selects shared pytest9.1.1, above the reported fixed9.0.3 version.
[Fixture requirements](fixture-requirements.txt) pin all six selected test wheels
by version and SHA256, including the conditional Windows colorama dependency.
No development extras or dependencies for Python below3.12 are selected.
Local repair qualification passes all301 integrated tests on Python3.14.4 and
pytest9.1.1, with no skips. All five fixture gold checks and existing real sandbox
regressions are retained. The candidate CI uses the same hash-pinned requirements
but has not run remotely; Python3.12/hosted-CI compatibility is not claimed here.
No host or installed Briar environment is updated by this source.
Other harness-gauntlet components retain their separate conditional dependencies.

The two code-executing graders copy reviewed fixtures to temporary directories
and run the current interpreter's pytest with fixed argv, isolated Python,
disabled ambient plugin autoload and a two-variable environment. No inherited
credentials, HOME, PYTHONPATH or startup variables are forwarded. The original
60-second subprocess timeout remains. Subprocess execution is not a network or
filesystem sandbox; only trusted/source-reviewed fixture code may be executed.
Do not pass model-generated/arbitrary code to these graders. The private live
sandbox/containment path is not replaced or claimed as qualified here.

Pack root and ready-fixture paths cannot escape the package/fixture root. This
is not full hostile-filesystem/symlink custody or prevention of TOCTOU replacement
within an otherwise trusted fixture directory. Trusted callers own that custody.
Raw grader functions assume supplied trusted fixture paths and parsed structures;
validate packs/floors before direct library orchestration. Input traversal/output
sizes are not universally bounded by this component. Declarative no_send/no_secrets
pins are schema assertions, not runtime enforcement or authority.

Malformed primary row/field shapes and duplicate/nonfinite JSON fail closed;
Boolean rates and nonfinite/Boolean/negative-tolerance EE references cannot pass.
Markdown display escapes HTML, Markdown punctuation, controls and bidi markers;
raw JSON keeps actual data for analysis. Fixed API report schemas remain required.
Report writes are ordinary explicit-path writes, not protected or atomic signed
evidence storage. No command in this document authorises live operation.
