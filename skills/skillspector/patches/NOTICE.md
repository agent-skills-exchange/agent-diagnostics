# Reviewed upstream change set

These are small, explicitly modified parts of NVIDIA SkillSpector, not an upstream
skill or a complete scanner implementation. NVIDIA's copyright notices remain in
the pinned upstream files. The changes to EA4 numeric matching and OH1 local-path
provenance, and their additional regressions, were prepared with Briar's assistance;
they are not an upstream release
or an endorsement by NVIDIA. The changes are distributed under Apache-2.0; see
[the licence](LICENSE-APACHE-2.0.txt). First-party integration code elsewhere in
this collection retains its existing GPL-3.0-only licence.
The associated standalone source in `../regressions/` is part of these Apache-2.0
upstream correction regressions, not GPL-licensed host integration code.

The immutable base, patch digest and exact before/after file digests are recorded
in [the overlay manifest](../upstream.overlays.json). This change set is optional,
not applied by loading the skill, and not an installed scanner upgrade.
