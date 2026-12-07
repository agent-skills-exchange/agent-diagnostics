"""Require the actual fixed dependency and complete declared test-wheel closure."""
import hashlib
import importlib.metadata
import json
from pathlib import Path
import re
import unittest

ROOT=Path(__file__).resolve().parents[1]
SKILL=ROOT/'skills/harness-gauntlet'


class CapabilityDependencyRepairTests(unittest.TestCase):
    def test_one_shared_fixed_pytest_declaration(self):
        manifest=json.loads((SKILL/'dependencies.json').read_text())
        entries=[s for s in manifest['software'] if s['installation']['package']=='pytest']
        self.assertEqual(len(entries),1)
        self.assertEqual(entries[0]['version']['constraint'],'9.1.1')
        self.assertEqual(set(entries[0]['applies_to']),{'submission-checks','offline-capability-fixtures'})

    def test_hashed_complete_requirements_and_actual_test_environment(self):
        raw=(SKILL/'fixture-requirements.txt').read_bytes()
        manifest=json.loads((SKILL/'dependencies.json').read_text())
        locks=[r for r in manifest['lockfiles'] if r['path']=='fixture-requirements.txt']
        self.assertEqual(len(locks),1)
        self.assertEqual(locks[0]['sha256'],hashlib.sha256(raw).hexdigest())
        expected={'pytest':'9.1.1','colorama':'0.4.6','iniconfig':'2.3.0',
                  'packaging':'26.2','pluggy':'1.6.0','pygments':'2.20.0'}
        actual={}
        for line in raw.decode().splitlines():
            match=re.fullmatch(r'([a-z-]+)==([^ ]+) --hash=sha256:([a-f0-9]{64})',line)
            self.assertIsNotNone(match)
            self.assertNotIn(match[1],actual)
            actual[match[1]]=match[2]
            self.assertEqual(importlib.metadata.version(match[1]),match[2])
        self.assertEqual(actual,expected)

    def test_ci_uses_same_hash_pinned_requirements(self):
        text=(ROOT/'.github/workflows/validate.yml').read_text()
        self.assertNotIn('pytest==8.3.5',text)
        self.assertIn('--require-hashes --no-deps --only-binary=:all:',text)
        self.assertIn('skills/harness-gauntlet/fixture-requirements.txt',text)
