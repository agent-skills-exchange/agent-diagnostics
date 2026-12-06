# Observe-only sensor and evaluation mechanisms

jev_questions.py preserves the original experimental action/untrusted-content/CI
question packs. They are classifier dimensions, not current approval rules. In
particular, its historical external_comms label excludes some read requests:
that does NOT waive recipient, payload, privacy or live authorisation checks.
All network requests transmit data. No model is an authority verifier or a
substitute for deterministic controls, fresh evidence, required review or CI.

jev_sensor.py retains original answer decoding, state/advisory interpretation and
request/report construction. Model/client are mandatory; endpoint/key/thresholds/
timeout remain explicit. There is no provider HTTP implementation/default,
environment credential lookup, model/price pin, home discovery or CLI. The supplied
client may transmit input: it must enforce actual live authority, exact destination/
payload, sanitisation, TLS/redirect/proxy, acquisition and whole-operation limits.
Source inclusion, loading and callback callability grant none of that authority.
Only fake clients were called during this qualification.

jev_evaluation.py preserves corpus validation, answer scoring, cohort/calibration/
latency reporting, recommendation, evaluation iteration and Markdown/failure
reports. Calling evaluate_corpus makes one client call per case: do not use it to
run a model benchmark without explicit commissioning. Tests use synthetic responses
only, not live model/telemetry/accounting. Original schema2 corpus sizes (50–100
benchmark/20–30 holdout) are retained template compatibility, not a universal
resource limit, release gate or permission to commission either evaluation.
Private cohort allowlist remains private; generic cohort labels are data, not
installed routing. Validate host-specific constraints separately.

All13 original regression assertions remain with a test-only API facade supplying
synthetic model/price/cohort names. The50 example states/labels retain the reviewed
first-party corpus, replacing personal identity/runner metadata. They are inert
test data, including malicious instruction examples, not current commands or
performance claims. No raw private traces, people directory or credentials ship.

Model/default endpoint/price, real provider transport, environment/CLI and dated
pilot evaluations remain private or pending explicit generic transport review.
Price input is explicit or None (unknown), not a current pricing claim. Missing
usage propagates unknown; malformed/negative/Boolean counters and invalid response
probabilities fail. Cost estimates omit unmodelled output/provider charges and
are not billing. No provider cap/ledger/benchmark automation introduced.

Legacy expected_calibration_error is mean absolute confidence error, not binned
standard ECE; percentile/empty-set conventions and score definitions are retained
for compatibility, not proof of statistical validity. Present Choice probabilities
are checked for range/known keys; no undocumented normalisation/completeness
requirement is invented. Raw JSON preserves input data; Markdown escapes display
punctuation/HTML/controls/bidi. Failure reports expose exception class, not message.
Report flags such as can_authorize=false are descriptive, not runtime enforcement.
Python3.11+ standard library supports these modules. Other package features retain
their own conditional dependencies. No service/provider/model commissioning here.
