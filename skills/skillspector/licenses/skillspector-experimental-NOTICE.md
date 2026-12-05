# SkillSpector host integration reuse

The source-preservation checks in `skillspector_snapshot.py` and stable report
read checks in `skillspector_evidence.py` selectively reuse/adapt checks from
the retained `scanner-split-draft-15` experimental `static_scan.py`. That original
source and its GNU GPL version 3 licence remain preserved locally. The unmodified
licence text is included as `skillspector-experimental-GPL-3.0.txt` beside this
notice. Preserve these notices and the applicable licence when distributing
derived code; this notice does not relicense the entire configuration repository.

The large experimental scanner engine, work-plan and analyzer-inventory machinery
was not adopted. The installed scanner engine remains NVIDIA SkillSpector 2.13.9,
under its own Apache-2.0 licence, at the exact source/dependency identities recorded
in the private runtime pin. These are separate provenance/licensing records.

Synthetic reports/fixtures and first-party regression/archival helpers accompany
the completed host hardening. They are test data and tools, not an installed
experimental engine or permission to execute inspected skill code.

Assisted-by: Briar
