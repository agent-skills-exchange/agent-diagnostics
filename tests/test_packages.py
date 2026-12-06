"""Offline packaging checks; never read host state or execute skill instructions."""
import hashlib
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = ["log-analysis","token-budget","skillspector","harness-gauntlet"]
LINK = re.compile(r"\[[^\]]*\]\(([^\s)]+)\)")


class PackageTests(unittest.TestCase):
    def test_collection_and_manifests(self):
        index = json.loads((ROOT / "dependencies.json").read_text())
        self.assertEqual(set(index["skills"]), set(EXPECTED))
        self.assertEqual({p.name for p in (ROOT / "skills").iterdir()}, set(EXPECTED))
        for name in EXPECTED:
            package = ROOT / "skills" / name
            manifest = json.loads((package / "dependencies.json").read_text())
            self.assertEqual(manifest["schema_version"], 1)
            self.assertIn("guidance", manifest["features"])
            if name == 'log-analysis':
                self.assertEqual(len(manifest['credentials']), 1)
                credential = manifest['credentials'][0]
                self.assertEqual(credential['id'], 'preloop-advisory-credential')
                self.assertEqual(credential['applies_to'], ['live-advisory-interface'])
                self.assertTrue(credential['required'])
                self.assertEqual(credential['provisioning'], 'references/ci-advisory.md')
                self.assertEqual(credential['permissions'],
                    ['Host-verified read-only jev_ci_triage interface; no CI writes, retries or authority issuance'])
                self.assertNotIn('value', credential)
            else:
                self.assertEqual(manifest["credentials"], [])
            entry = (package / "SKILL.md").read_text()
            self.assertTrue(entry.startswith("---\nname: " + name + "\ndescription: "))
            self.assertIn("agent-skills-exchange-dependencies: dependencies.json", entry)
            self.assertEqual(index["skills"][name]["manifest"], "skills/" + name + "/dependencies.json")

    def test_local_references_complete(self):
        for path in ROOT.rglob("*.md"):
            for target in LINK.findall(path.read_text()):
                if "://" in target or target.startswith("#"):
                    continue
                actual = (path.parent / target.split("#")[0]).resolve()
                self.assertTrue(actual.is_relative_to(ROOT))
                self.assertTrue(actual.is_file(), str(path.relative_to(ROOT)) + ": " + target)

    def test_no_private_host_paths(self):
        # Equivalent patterns avoid matching the detector's own source literals.
        forbidden = re.compile(r"/(?:home|Users)/[^/\s]+/|/data[_]drive/|BWS[_]ACCESS[_]TOKEN|TELEGRAM[_]BOT[_]TOKEN")
        for path in ROOT.rglob("*"):
            if path.is_file() and path.suffix in {".md", ".json", ".yml", ".yaml", ".py", ".sh", ".toml"}:
                self.assertIsNone(forbidden.search(path.read_text()), str(path.relative_to(ROOT)))

    def test_source_has_no_discovery_aliases(self):
        for path in (ROOT / "skills").rglob("*"):
            self.assertFalse(path.is_symlink())

    def test_declared_setup_and_lockfiles(self):
        for name in EXPECTED:
            package = ROOT / "skills" / name
            manifest = json.loads((package / "dependencies.json").read_text())
            for software in manifest["software"]:
                instructions = (package / software["installation"]["instructions"]).resolve()
                self.assertTrue(instructions.is_relative_to(package))
                self.assertTrue(instructions.is_file())
            for lock in manifest["lockfiles"]:
                path = (package / lock["path"]).resolve()
                self.assertTrue(path.is_relative_to(package))
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), lock["sha256"])
