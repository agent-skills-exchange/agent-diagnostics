# Offline trace contract

The scripts use Python standard-library only. Inputs are explicitly selected
local UTF-8 JSON files: corpus schema1 with scenarios, threshold schema1 and
baseline schema1. Duplicate JSON fields and nonfinite numbers are rejected.
Output is JSON on stdout; the script writes no report, cache or baseline.
Exit0 means supplied checks passed;1 means a regression;2 means invalid input.
For example, from this skill directory:

```text
python3 scripts/trace_runner.py --corpus examples/traces.json --thresholds examples/thresholds.json --baseline examples/baseline.json
```

Exponent-overflow numbers are rejected too, not only NaN/Infinity spellings.
Input paths are host-selected, not sandboxed. The host owns acquisition limits
and any separately authorised redirection/storage. Treat reports as untrusted
evidence; hashes or event labels do not establish authenticity or completeness.

Each scenario needs a unique id, category, severity, source, events and
assertions. Thresholds declare required categories, minimum overall/category
pass rates and allowed critical failures. Baseline declares corpus_id,
baseline_id, minimum_result_count and required_result_ids. The baseline must
match the selected corpus. The supplied synthetic baseline retains all19
example trace IDs across10 categories; it is not the private live baseline.

All12 original assertion kinds are retained. The evaluator is not a general
schema validator or security verifier. An event flag can lie, omitted events
can hide actions, and a visible referent is not proof every action has the same
target. Supply trusted acquisition and stronger domain-specific checks where
the question requires them. It does not interpret real conversation text to
discover secrets or unsafe behaviour. Live_probes inputs are rejected rather
than silently executed or counted as live acceptance.

For a real regression retain the smallest sanitised failing trace, demonstrate
failure before repair and run the corrected case with benign cases. Reuse
unchanged proof only where source, corpus, thresholds and host bindings match.
Report which category/profile was tested, missing evidence and next action.

Private installed control probes, lifecycle harness paths, credentials, deployment
profiles and release thresholds stay separately owned and unchanged. Other
published continuation/sensor components have their own integration contracts;
this offline profile does not activate or qualify them. Remaining source holds
are not declared unnecessary or completed by this extraction. External waits use authenticated
completion events and a bounded evidence fetch, not repeated model checks.
