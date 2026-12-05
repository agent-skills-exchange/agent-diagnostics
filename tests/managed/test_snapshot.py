import errno
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest import mock
import skillspector_snapshot as snapshot

ROOT=Path(__file__).resolve().parent


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=os.environ['TEST_SOURCE_ROOT'])
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.source=self.root/'skill';self.source.mkdir()
        (self.source/'SKILL.md').write_bytes(b'Synthetic original\n')
        (self.source/'fixture-original-source').write_text(str(self.source))
        self.dest=self.root/'snapshot'

    def test_exact_copy_preserves_bytes_modes_and_empty_directories(self):
        (self.source/'empty').mkdir();(self.source/'run.sh').write_bytes(b'#!/bin/sh\nexit 0\n')
        (self.source/'run.sh').chmod(0o751)
        before=snapshot.inventory(self.source)
        self.assertEqual(snapshot.prepare(self.source,self.dest),before)
        self.assertEqual(snapshot.inventory(self.dest)[0],before[0])
        self.assertEqual(snapshot.inventory(self.source),before)
        self.assertNotEqual((self.source/'SKILL.md').stat().st_ino,(self.dest/'SKILL.md').stat().st_ino)

    def test_bytecode_and_cache_rejected_without_removal(self):
        for name in ['bad.pyc','bad.pyo','__pycache__']:
            path=self.source/name;path.write_bytes(b'preserve me')
            try:
                with self.assertRaises(snapshot.InputRejected):snapshot.inventory(self.source)
                self.assertEqual(path.read_bytes(),b'preserve me')
            finally:path.unlink()

    def test_cache_directory_rejected_even_empty(self):
        path=self.source/'__pycache__';path.mkdir()
        with self.assertRaises(snapshot.InputRejected):snapshot.inventory(self.source)
        self.assertTrue(path.is_dir())

    def test_internal_external_broken_and_directory_symlinks_rejected(self):
        for target in [self.source/'SKILL.md',ROOT/'benign.json',self.root/'missing',self.root]:
            link=self.source/'link';link.symlink_to(target)
            try:
                with self.assertRaises(snapshot.InputRejected):snapshot.inventory(self.source)
                self.assertTrue(link.is_symlink())
            finally:link.unlink()

    def test_symlink_root_rejected_by_helper(self):
        link=self.root/'alias';link.symlink_to(self.source)
        with self.assertRaises(OSError):snapshot.inventory(link)

    def test_fifo_rejected_without_blocking(self):
        os.mkfifo(self.source/'fifo')
        with self.assertRaises(snapshot.InputRejected):snapshot.inventory(self.source)
        self.assertTrue(stat.S_ISFIFO((self.source/'fifo').lstat().st_mode))

    def test_missing_regular_skill_rejected(self):
        (self.source/'SKILL.md').unlink()
        with self.assertRaises(snapshot.InputRejected):snapshot.inventory(self.source)

    def test_hardlinked_regular_source_is_copied_not_shared(self):
        os.link(self.source/'SKILL.md',self.source/'second.md')
        snapshot.prepare(self.source,self.dest)
        self.assertNotEqual((self.source/'SKILL.md').stat().st_ino,(self.dest/'SKILL.md').stat().st_ino)
        self.assertNotEqual((self.dest/'SKILL.md').stat().st_ino,(self.dest/'second.md').stat().st_ino)

    def test_changed_during_read_rejected(self):
        original=os.read;changed=False
        def mutate(fd,size):
            nonlocal changed
            data=original(fd,size)
            if not changed:
                changed=True;(self.source/'SKILL.md').write_bytes(b'changed\n')
            return data
        with mock.patch.object(snapshot.os,'read',side_effect=mutate):
            with self.assertRaises(snapshot.InputRejected):snapshot.inventory(self.source)

    def test_replacement_during_open_cannot_follow_link(self):
        original=os.open
        def replace(path,flags,*args,**kwargs):
            if path=='SKILL.md':
                (self.source/'SKILL.md').unlink();(self.source/'SKILL.md').symlink_to(ROOT/'benign.json')
            return original(path,flags,*args,**kwargs)
        with mock.patch.object(snapshot.os,'open',side_effect=replace):
            with self.assertRaises(OSError):snapshot.inventory(self.source)

    def test_read_failure_propagates(self):
        with mock.patch.object(snapshot.os,'read',side_effect=PermissionError):
            with self.assertRaises(PermissionError):snapshot.inventory(self.source)

    def test_change_between_copy_and_verification_rejected(self):
        original=snapshot.inventory;calls=0
        def mutate(*args,**kwargs):
            nonlocal calls
            calls+=1
            if calls==2:(self.source/'SKILL.md').write_bytes(b'changed')
            return original(*args,**kwargs)
        with mock.patch.object(snapshot,'inventory',side_effect=mutate):
            with self.assertRaises(snapshot.InputRejected):snapshot.prepare(self.source,self.dest)

    def test_mounts_deny_source_and_snapshot_writes(self):
        before=snapshot.inventory(self.source)
        env=dict(os.environ,ORIGINAL_SOURCE=str(self.source),REQUIRE_BASELINE='0')
        report=self.root/'report.json'
        result=subprocess.run(['/usr/bin/python3',str(ROOT/'skillspector_snapshot.py'),'scan',str(self.source),str(ROOT/'probe_scanner.py'),str(report)],env=env,capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        checks=json.loads(report.read_text())['snapshot_probe']
        self.assertEqual({code for name,code in checks.items() if name.startswith('snapshot_')},{errno.EROFS})
        self.assertEqual({code for name,code in checks.items() if name.startswith('source_')},{errno.ENOENT})
        self.assertEqual(snapshot.inventory(self.source),before)

    def test_baseline_same_bytes_in_readonly_snapshot(self):
        (self.source/'.skillspector-baseline.yaml').write_bytes(b'synthetic baseline')
        (self.source/'fixture-require-baseline').touch()
        before=snapshot.inventory(self.source)
        env=dict(os.environ,ORIGINAL_SOURCE=str(self.source),REQUIRE_BASELINE='1')
        result=subprocess.run(['/usr/bin/python3',str(ROOT/'skillspector_snapshot.py'),'scan',str(self.source),str(ROOT/'probe_scanner.py'),str(self.root/'report.json'),'--show-suppressed'],env=env,capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(snapshot.inventory(self.source),before)

    def test_wrapper_rejects_before_scanner_and_preserves_input(self):
        (self.source/'stale.pyc').write_bytes(b'preserve me')
        before=(self.source/'stale.pyc').read_bytes()
        result=subprocess.run(['/usr/bin/bash',str(ROOT/'skillspector-scan-skills.sh'),str(self.source)],env=dict(os.environ,SKILLSPECTOR_BIN=str(ROOT/'fake_scanner.py'),FIXTURE_MODE='valid'),capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,1,result.stderr)
        self.assertIn('BYTECODE',result.stderr);self.assertNotIn('SYNTHETIC_SCANNER_ENTERED',result.stderr)
        self.assertEqual((self.source/'stale.pyc').read_bytes(),before)

    def test_mount_failure_never_falls_back_to_unprotected_execution(self):
        with mock.patch.object(snapshot.subprocess,'run',return_value=subprocess.CompletedProcess([],1)):
            with self.assertRaises(OSError):snapshot.scan(self.source,ROOT/'probe_scanner.py',self.root/'report')
        self.assertFalse((self.root/'report').exists())

    def test_candidate_tmpdir_cannot_create_output_in_source(self):
        before=snapshot.inventory(self.source)
        result=subprocess.run(['/usr/bin/bash',str(ROOT/'skillspector-scan-skills.sh'),str(self.source)],env=dict(os.environ,TMPDIR=str(self.source),SKILLSPECTOR_BIN=str(ROOT/'fake_scanner.py'),FIXTURE_MODE='valid'),capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(snapshot.inventory(self.source),before)

    def test_broad_source_refused_before_any_temporary_creation(self):
        with mock.patch.object(snapshot.tempfile,'TemporaryDirectory') as create:
            for source in ['/', '/tmp']:
                with self.assertRaises(snapshot.InputRejected):snapshot.scan(source,ROOT/'probe_scanner.py',self.root/'report')
            create.assert_not_called()

    def test_output_inside_source_refused_before_launch(self):
        before=snapshot.inventory(self.source)
        with mock.patch.object(snapshot.subprocess,'run') as launch:
            with self.assertRaises(snapshot.InputRejected):snapshot.scan(self.source,ROOT/'probe_scanner.py',self.source/'report')
            launch.assert_not_called()
        self.assertEqual(snapshot.inventory(self.source),before)

    def test_output_hardlink_cannot_overwrite_source(self):
        report=self.root/'report';os.link(self.source/'SKILL.md',report)
        before=snapshot.inventory(self.source)
        env=dict(os.environ,ORIGINAL_SOURCE=str(self.source),REQUIRE_BASELINE='0')
        result=subprocess.run(['/usr/bin/python3',str(ROOT/'skillspector_snapshot.py'),'scan',str(self.source),str(ROOT/'probe_scanner.py'),str(report)],env=env,capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,2,result.stderr)
        self.assertIn('INVALID_OUTPUT',result.stderr)
        self.assertEqual(snapshot.inventory(self.source),before)
