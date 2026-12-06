# Agent diagnostics

Four optional, independently loadable skills: log-analysis, token-budget,
skillspector and harness-gauntlet. Nothing here belongs in an always-loaded core
by default. Harness-gauntlet supplies explicit-policy continuation state and
explicit-socket transport source, not a deployed service or authority verifier.

Use a skill directory as the installation unit. Guidance requires no service,
account or network access. The optional scanner integration has its own upstream
lock and must be approved and provisioned separately. No complete upstream scanner
or skill is vendored; optional, explicitly reviewed small change sets retain their
upstream licence and exact source identities. No private harness paths, baselines,
catalogues or transcripts ship here.

Run packaging tests with Python 3.11+: `python3 -I -m unittest discover -s tests -v`.
First-party code is GPL-3.0-only; NVIDIA SkillSpector retains Apache-2.0.
Release acceptance: see docs/release-checklist.md. Source availability alone
is not proof of installation or runtime adoption.

Current scanner support targets separately provisioned NVIDIA SkillSpector2.13.9.
The optional Linux/systemd managed pipeline provides read-only/no-network
snapshots, bounded jobs, strict report/coverage/risk validation, private evidence
and passive findings. The static-scan CLI is a baseline-free facade over that
same implementation. See [managed scanning](skills/skillspector/managed.md).
Older2.13.7 correction metadata remains historical and nonactivated; no patch
is applied to the current runtime. Private host settings/callers remain outside
this package and are not switched merely by publishing source.

Assisted-by: Briar.
