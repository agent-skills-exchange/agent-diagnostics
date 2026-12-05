import json, os, tempfile, unittest
from pathlib import Path
from unittest import mock
import skillspector_evidence as custody
import skillspector_snapshot as snapshot
import skillspector_run as runner

ROOT=Path(__file__).resolve().parent

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=os.environ['TEST_SOURCE_ROOT'])
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.source=self.root/'skill';self.source.mkdir()
        (self.source/'SKILL.md').write_text('Synthetic custody test')
        self.report=self.root/'legacy.json'

    def run_scan(self,mode='valid',limits=runner.Limits(seconds=8)):
        (self.source/'fixture-mode').write_text(mode)
        before=snapshot.inventory(self.source)
        result=runner.run_job(self.source,ROOT/'execution_scanner.py',self.report,50,limits=limits)
        self.assertEqual(snapshot.inventory(self.source),before)
        return result,Path(result['evidence'])

    def test_retained_success_survives_original_removal_and_export_change(self):
        result,bundle=self.run_scan();self.assertEqual(result['returncode'],0,result)
        raw=(bundle/'report.json').read_bytes()
        self.report.write_text('untrusted changed compatibility export')
        self.tmp.cleanup()
        self.assertTrue(custody.verify_bundle(bundle,snapshot)['accepted'])
        self.assertEqual((bundle/'report.json').read_bytes(),raw)
        worker=json.loads((bundle/'inspection.json').read_bytes())
        self.assertEqual(worker['report_sha256'],custody.digest(raw))
        self.assertEqual(worker['report_bytes'],len(raw))
        for name in ('run.json','report.json','inspection.json','decision.json','source-manifest.json'):
            self.assertEqual((bundle/name).stat().st_mode & 0o777,0o600)

    def test_failed_scanner_has_retained_nonaccepted_verdict(self):
        result,bundle=self.run_scan('exit-error')
        self.assertNotEqual(result['returncode'],0)
        self.assertFalse(custody.verify_bundle(bundle,snapshot)['accepted'])
        self.assertEqual(json.loads((bundle/'inspection.json').read_bytes())['scanner_exit'],7)

    def test_invalid_missing_partial_and_caveated_reports_retained(self):
        for mode in ('malformed','bad-json','empty','missing','partial','caveats','high'):
            with self.subTest(mode=mode):
                (self.source/'fixture-mode').write_text(mode)
                result=runner.run_job(self.source,ROOT/'fake_scanner.py',self.report,50)
                bundle=Path(result['evidence'])
                self.assertNotEqual(result['returncode'],0,result)
                self.assertFalse(custody.verify_bundle(bundle,snapshot)['accepted'])
                self.assertTrue((bundle/'source/SKILL.md').exists())
                if mode!='missing':self.assertTrue((bundle/'report.json').exists())

    def test_manifest_includes_baseline_and_original_identity(self):
        (self.source/'.skillspector-baseline.yaml').write_text('synthetic baseline bytes')
        before=snapshot.inventory(self.source)
        _,bundle=self.run_scan()
        manifest=json.loads((bundle/'source-manifest.json').read_bytes())
        # fixture-mode is added by run_scan; the baseline is copied byte-for-byte.
        self.assertEqual((bundle/'source/.skillspector-baseline.yaml').read_bytes(),b'synthetic baseline bytes')
        self.assertEqual(manifest['original_identity']['.skillspector-baseline.yaml'],list(before[1]['.skillspector-baseline.yaml']))
        self.assertEqual(manifest['scanner_mount'],'/mnt')

    def test_parse_uses_the_canonical_raw_buffer_once(self):
        import skillspector_report as validator
        bundle=Path(os.environ['SKILLSPECTOR_EVIDENCE_ROOT'])/'direct-buffer-test'
        bundle.mkdir(mode=0o700);(bundle/'scanner-output').mkdir(mode=0o700)
        custody.write_new(bundle/'run.json',b'{}')
        original=validator.parse_report;seen=[]
        def parse(text):
            seen.append(text)
            self.report.write_text('mutated legacy export before parse')
            return original(text)
        (self.source/'fixture-mode').write_text('valid')
        with mock.patch.object(validator,'parse_report',side_effect=parse):
            code=custody.inspect(self.source,ROOT/'execution_scanner.py',self.report,50,False,bundle,snapshot)
        self.assertEqual(code,0);self.assertEqual(len(seen),1)
        self.assertEqual(seen[0].encode(),(bundle/'report.json').read_bytes())

    def test_timeout_and_oom_retain_partial_nonaccepted_evidence(self):
        for mode,limits in [('hang',runner.Limits(seconds=1)),('memory',runner.Limits(seconds=8,memory=64*1024*1024))]:
            with self.subTest(mode=mode):
                result,bundle=self.run_scan(mode,limits)
                self.assertNotEqual(result['returncode'],0)
                self.assertTrue((bundle/'source/SKILL.md').exists())
                self.assertTrue((bundle/'scanner-output/report.json').exists())
                self.assertFalse(custody.verify_bundle(bundle,snapshot)['accepted'])

    def test_tampering_each_link_is_detected(self):
        _,bundle=self.run_scan()
        for name in ('run.json','inspection.json','source-manifest.json','report.json','source/SKILL.md'):
            path=bundle/name;raw=path.read_bytes()
            with self.subTest(name=name):
                path.write_bytes(raw+b' ')
                with self.assertRaises((ValueError,OSError)):custody.verify_bundle(bundle,snapshot)
                path.write_bytes(raw)
        (bundle/'report.json').rename(bundle/'missing-report')
        with self.assertRaises(OSError):custody.verify_bundle(bundle,snapshot)

    def test_new_only_and_private_directories(self):
        path=self.root/'private';custody.private_directory(path)
        custody.write_new(path/'record',b'one')
        with self.assertRaises(FileExistsError):custody.write_new(path/'record',b'two')
        path.chmod(0o755)
        with self.assertRaises(custody.EvidenceError):custody.private_directory(path)
        link=self.root/'link';link.symlink_to(path)
        with self.assertRaises(custody.EvidenceError):custody.private_directory(link)

    def test_special_and_linked_reports_rejected(self):
        regular=self.root/'regular';regular.write_bytes(b'{}')
        link=self.root/'symlink';link.symlink_to(regular)
        with self.assertRaises(OSError):custody.stable_read(link)
        hard=self.root/'hard';os.link(regular,hard)
        with self.assertRaises(custody.EvidenceError):custody.stable_read(regular)
        fifo=self.root/'fifo';os.mkfifo(fifo)
        with self.assertRaises(custody.EvidenceError):custody.stable_read(fifo)

    def test_changed_report_identity_rejected(self):
        path=self.root/'report';path.write_bytes(b'{}')
        original=os.fstat;calls=[]
        def changed(fd):
            result=original(fd);calls.append(fd)
            if len(calls)==1:path.write_bytes(b'changed')
            return result
        with mock.patch.object(custody.os,'fstat',side_effect=changed):
            with self.assertRaises(custody.EvidenceError):custody.stable_read(path)

    def test_evidence_inside_source_rejected_before_creation(self):
        path=self.source/'evidence'
        with mock.patch.dict(os.environ,{'SKILLSPECTOR_EVIDENCE_ROOT':str(path)}):
            with self.assertRaises(custody.EvidenceError):
                runner.run_job(self.source,ROOT/'execution_scanner.py',self.report,50)
        self.assertFalse(path.exists())

    def test_persistence_failure_never_passes(self):
        original=custody.finish
        with mock.patch.object(custody,'finish',side_effect=custody.EvidenceError('test persistence failure')):
            result,bundle=self.run_scan()
        self.assertNotEqual(result['returncode'],0)
        self.assertFalse((bundle/'decision.json').exists())
        with self.assertRaises(OSError):custody.verify_bundle(bundle,snapshot)
