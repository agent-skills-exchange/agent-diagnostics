"""Offline overlay metadata checks, not upstream execution/adoption evidence."""
import hashlib
import ast
import json
from pathlib import Path
import re
import unittest

ROOT=Path(__file__).resolve().parents[1]/'skills/skillspector'


class OverlayTests(unittest.TestCase):
    def test_historical_lock_declares_actual_overlay_feature_only(self):
        manifest=json.loads((ROOT/'dependencies.json').read_text())
        overlay=json.loads((ROOT/'upstream.overlays.json').read_text())
        historical=[row for row in manifest['lockfiles']
                    if row['path']==overlay['base_lock']]
        self.assertEqual(len(historical),1)
        self.assertEqual(historical[0]['format'],'reviewed-upstream-source')
        self.assertEqual(historical[0]['applies_to'],['reviewed-source-changes'])
        self.assertIs(overlay['automatic_application'],False)
        runtime=json.loads((ROOT/'upstream.lock.json').read_text())
        self.assertNotEqual(runtime['commit'],overlay['commit'])
        self.assertEqual(runtime['commit'],'9af01233e8f77a83c230829787e243e56d5c24e7')

    def test_all_lock_declarations_have_scope_format_and_exact_bytes(self):
        manifest=json.loads((ROOT/'dependencies.json').read_text())
        for row in manifest['lockfiles']:
            with self.subTest(path=row['path']):
                self.assertTrue(row['format'])
                self.assertTrue(row['applies_to'])
                self.assertLessEqual(set(row['applies_to']),set(manifest['features']))
                self.assertEqual(hashlib.sha256((ROOT/row['path']).read_bytes()).hexdigest(),
                                 row['sha256'])

    def test_exact_pinned_base_and_explicit_nonactivation(self):
        overlay=json.loads((ROOT/'upstream.overlays.json').read_text())
        lock=json.loads((ROOT/overlay['base_lock']).read_text())
        self.assertEqual(overlay['commit'],lock['commit'])
        self.assertEqual(overlay['repository'],lock['repository'])
        self.assertIs(overlay['automatic_application'],False)
        self.assertEqual(overlay['status'],'development-reviewed-not-adopted')

    def test_patch_identity_paths_and_license_are_complete(self):
        overlay=json.loads((ROOT/'upstream.overlays.json').read_text())
        for change in overlay['changes']:
            path=(ROOT/change['patch']).resolve()
            self.assertTrue(path.is_relative_to(ROOT))
            self.assertFalse(path.is_symlink())
            data=path.read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(),change['sha256'])
            targets=re.findall(r'^diff --git a/(\S+) b/(\S+)$',data.decode(),re.MULTILINE)
            expected={row['path'] for row in change['files']}
            self.assertEqual(len(targets),len(expected))
            self.assertEqual({a for a,b in targets},expected)
            self.assertTrue(all(a==b and '..' not in Path(a).parts and not Path(a).is_absolute() for a,b in targets))
            for row in change['files']:
                self.assertIn(row.get('operation','modify'),('modify','add'))
                if row.get('operation')=='add':
                    self.assertIsNone(row['before_sha256'])
                    self.assertIn('--- /dev/null\n+++ b/'+row['path'],data.decode())
                else:
                    self.assertRegex(row['before_sha256'],r'^[0-9a-f]{64}$')
                self.assertRegex(row['after_sha256'],r'^[0-9a-f]{64}$')
            self.assertEqual(change['license'],'Apache-2.0')
            licence=(ROOT/change['license_file']).resolve()
            self.assertTrue(licence.is_relative_to(ROOT))
            self.assertIn('Apache License',licence.read_text())
            test_targets=set()
            for row in change.get('test_sources',[]):
                source=(ROOT/row['source']).resolve()
                self.assertTrue(source.is_relative_to(ROOT))
                self.assertFalse((ROOT/row['source']).is_symlink())
                self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),row['sha256'])
                ast.parse(source.read_text())
                target=Path(row['path'])
                self.assertFalse(target.is_absolute())
                self.assertNotIn('..',target.parts)
                self.assertIs(row['destination_must_be_absent'],True)
                self.assertEqual(row['license'],'Apache-2.0')
                self.assertNotIn(row['path'],expected|test_targets)
                test_targets.add(row['path'])
            self.assertIn(change['regression_file'],expected|test_targets)


if __name__=='__main__':
    unittest.main()
