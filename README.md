# Agent diagnostics

Three optional, independently loadable skills: log-analysis, token-budget and
skillspector. Nothing here belongs in an always-loaded core by default.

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

Assisted-by: Briar.
