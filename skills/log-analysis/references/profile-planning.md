# Profile planning

Create one profile per grammar; keep common acquisition/privacy rules in the skill.
Record: question, source/run identity, time/byte/timeout bounds, record format,
event-start and continuation rules, correlation keys, ordering, native severities,
wrapper/detail association, noise suppression, redaction, output schema, fallback
and labelled fixtures. Budgets are chosen for the question, not universal policy.

| Source | Causal selection |
| --- | --- |
| Build tools | Earliest concrete failure in the failed action; join wrapper and diagnostic by task/action identity. Later parallel successes do not supersede it. |
| CI | Failed job/step metadata first, then its concrete diagnostic; suppress setup and progress output. |
| Journal | Bind boot, unit, interval and invocation/PID; retain the transition immediately before failure. |
| Kernel | Preserve boot identity and monotonic order; group oops/call-trace blocks. |
| Device logs | Bind buffer, interval, process and tag; group fatal exception frames and report buffer loss. |
| Test results | Parse XML/JSON case objects; return failed assertion and a bounded relevant diff. |
| Service JSON | Parse fields; join request/trace identity and causal exception chains. |

Do not assume line adjacency means causality. If two causes remain plausible,
return bounded alternatives and uncertainty. Redaction must preserve the identity
needed for correlation through stable synthetic labels, not raw private values.
No executable parsers are bundled or claimed tested here.
