"""Preserve the SDK root and the complete advisory-fixed Linux test closure."""
import hashlib
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills/log-analysis'


class MCPDependencyLockTests(unittest.TestCase):
    def test_fixed_complete_lock_and_root(self):
        root = (SKILL / 'requirements-jev-mcp.txt').read_text()
        self.assertIn('mcp==2.2.0', root)
        rows = {}
        for line in (SKILL / 'requirements-jev-mcp-linux.txt').read_text().splitlines():
            match = re.fullmatch(r'([a-z0-9-]+)==([^ ]+)((?: --hash=sha256:[a-f0-9]{64})+)', line)
            self.assertIsNotNone(match)
            self.assertNotIn(match[1], rows)
            rows[match[1]] = match[2]
        self.assertEqual(len(rows), 28)
        for name, version in {'mcp': '2.2.0', 'mcp-types': '2.2.0', 'anyio': '4.14.2',
                              'httpcore2': '2.12.0', 'httpx2': '2.12.0',
                              'opentelemetry-api': '1.45.2', 'pyjwt': '2.15.0'}.items():
            self.assertEqual(rows[name], version)
        self.assertTrue({'importlib-metadata', 'sniffio', 'zipp'}.isdisjoint(rows))

    def test_manifest_binds_both_locks_and_ci_keeps_fixture_pin(self):
        manifest = json.loads((SKILL / 'dependencies.json').read_text())
        self.assertIn('mcp-advisory', manifest['features'])
        locks = {row['path']: row for row in manifest['lockfiles']}
        for name in ('requirements-jev-mcp.txt', 'requirements-jev-mcp-linux.txt'):
            self.assertEqual(locks[name]['sha256'], hashlib.sha256((SKILL / name).read_bytes()).hexdigest())
            self.assertEqual(locks[name]['applies_to'], ['mcp-advisory'])
        workflow = (ROOT / '.github/workflows/validate.yml').read_text()
        self.assertIn('--require-hashes --no-deps --only-binary=:all:', workflow)
        self.assertIn('-r skills/harness-gauntlet/fixture-requirements.txt -r skills/log-analysis/requirements-jev-mcp-linux.txt', workflow)
        self.assertIn('unittest discover -s tests/protocol -v', workflow)
        self.assertNotIn('pytest==8.3.5', workflow)
