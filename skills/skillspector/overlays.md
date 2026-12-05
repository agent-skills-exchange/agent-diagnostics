# Optional reviewed upstream corrections

[The overlay manifest](upstream.overlays.json) records small reproducible changes
against the historical [2.13.7 upstream lock](upstream.2.13.7.lock.json). It does not replace that
lock, bundle a complete scanner or enable anything automatically. Each patch
includes its regression changes, either in the diff or as declared standalone
Python test sources. Retained upstream copyright/licensing and
modification attribution are in [the notice](patches/NOTICE.md).

The numeric-token correction prevents EA4 matching `timeout=0` inside
`timeout=0.2`. Genuine zero and non-finite findings remain; API-specific semantics
such as nonblocking `Popen.wait(timeout=0)` still need review. Generic execution,
data-flow and undeclared-capability findings are not suppressed. This correction
does not establish that any particular skill passes its host's release gate.

The OH1 correction distinguishes a narrowly traced local pathname from a
model-output-like variable name. It requires an immediately preceding single
assignment and unique syntactic bindings. Supported origins are literal strings
and a fixed child of an enclosing fresh standard-library temporary directory;
only direct non-executable argv values or an unshadowed string conversion qualify.
Unknown roots, model-input values, executable/input sinks, readers and visible
rebinding/reflection stay flagged. This is limited static provenance, not full
Python effect analysis, filesystem-content taint tracking or proof a command is
safe. Dynamic behavior and other capability findings still require source review.

## Explicit preparation, never automatic installation

In a separately authorised isolated workspace, recover the exact upstream commit
and locked dependencies using [the existing recovery procedure](recovery.md).
Verify the base commit and every before-image digest in the overlay manifest.
For an explicitly added file, verify that it does not exist; its before-image is
null, not a hash of an invented empty upstream file.
Check the patch's own digest, then use the host-approved Git command's
`apply --check` followed by `apply` against that disposable checkout, with the
explicit patch path. Git is a required tool for this optional preparation step.
Verify every after-image digest and that the change set touches only the listed
paths. For each declared `test_sources` entry, verify its source digest and that
its destination is absent, then copy those exact bytes to the declared path
inside the disposable upstream checkout. Never overwrite an existing test or
copy an undeclared file. These sources remain ordinary inspectable Python, not
encoded patch payloads; do not omit them from review or scanning.
Run the patched upstream regressions and affected source/coverage tests
inside the host's approved execution boundary. Preserve failures and raw results.
Regression execution requires pytest9.1.1 and its dependencies from the exact
upstream development lock. Recover that frozen closure separately; do not install
a floating pytest version or treat package metadata checks as upstream execution.

Package tests check metadata, not upstream execution. Existing development tests
are not clean-checkout recovery or installed adoption evidence. Do not add a
suppression baseline or change a threshold, severity or completeness requirement
to obtain acceptance. Actual scanner installation/pin/wrapper changes retain
their own exact-source review, approval, supported-host checks and rollback.
