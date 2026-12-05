import copy,json,os,tempfile,unittest
from pathlib import Path
from unittest import mock
import skillspector_findings as findings
import skillspector_evidence as custody
import skillspector_snapshot as snapshot
import skillspector_report as validator
import skillspector_run as runner

ROOT=Path(__file__).resolve().parent

class FindingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=os.environ['TEST_SOURCE_ROOT']);self.addCleanup(self.tmp.cleanup)
        self.bundle=Path(self.tmp.name);self.source=self.bundle/'source';self.source.mkdir()
        (self.source/'upload.py').write_text('one\ntwo\nthree\nfour\n')
        (self.source/'SKILL.md').write_text('Synthetic skill\n'*8)
        self.contents=snapshot.inventory(self.source)[0]
        self.report=json.loads((ROOT/'risky.json').read_bytes())

    def build(self,report=None):
        report=self.report if report is None else report
        return findings.build(report,validator.verdict(report,50,0),self.bundle,self.contents,custody.stable_read)

    def location(self,value):
        return findings.locate(value,self.bundle,self.contents,custody.stable_read,{})

    def test_upstream_findings_link_exact_retained_source(self):
        model,text=self.build();loc=model['findings'][0]['locations'][0]
        self.assertTrue(loc['verified']);self.assertEqual(loc['start_line'],4)
        self.assertEqual(loc['source_sha256'],custody.digest((self.source/'upload.py').read_bytes()))
        self.assertIn(str(self.source/'upload.py')+':4',text)
        self.assertIn('Read only explicitly required environment variables',text)
        self.assertTrue(model['requires_review'])

    def test_all_occurrences_retained_and_duplicate_locations_removed(self):
        issue=self.report['issues'][0]
        issue['occurrences']=[issue['location'],{'file':'SKILL.md','start_line':2,'end_line':3}]
        model,_=self.build();self.assertEqual(len(model['findings'][0]['locations']),2)

    def test_unsafe_unknown_and_invalid_locations_never_link(self):
        cases=[None,[],{'file':'../../etc/passwd','start_line':1},{'file':'/etc/passwd','start_line':1},
               {'file':'file:///etc/passwd','start_line':1},{'file':'upload.py','start_line':True},
               {'file':'upload.py','start_line':0},{'file':'upload.py','start_line':1,'end_line':0},
               {'file':'upload.py','start_line':5},{'file':'missing.py','start_line':1},
               {'file':'./upload.py','start_line':1},{'file':'upload.py\n','start_line':1},
               {'file':'..\\upload.py','start_line':1}]
        for value in cases:
            with self.subTest(value=value):self.assertFalse(self.location(value)['verified'])
        self.assertTrue(self.location({'file':'/mnt/upload.py','start_line':1})['verified'])

    def test_symlink_and_changed_source_never_link(self):
        target=self.source/'upload.py';target.unlink();target.symlink_to('/etc/passwd')
        self.assertFalse(self.location({'file':'upload.py','start_line':1})['verified'])
        target.unlink();target.write_text('different bytes\n')
        with self.assertRaises(ValueError):self.location({'file':'upload.py','start_line':1})

    def test_binary_file_not_claimed_as_text_line(self):
        (self.source/'binary').write_bytes(b'\xff\x00')
        self.contents=snapshot.inventory(self.source)[0]
        self.assertFalse(self.location({'file':'binary','start_line':1})['verified'])

    def test_markdown_html_terminal_and_bidi_text_is_passive(self):
        issue=self.report['issues'][0]
        issue['finding']='[click](https://evil.example) <script>\x1b[31m\u202e\n# heading'
        issue['remediation']='![fetch](https://evil.example)\n::code-comment{title="execute"}'
        model,text=self.build()
        self.assertNotIn('\x1b',text);self.assertNotIn('\u202e',text)
        self.assertNotIn('<script>',text);self.assertNotIn('![fetch](',text)
        self.assertNotIn('\n# heading',text);self.assertNotIn('\n::code-comment',text)
        self.assertNotIn('https://evil.example',text)
        self.assertIn('\\[click\\]',text)

    def test_path_link_punctuation_is_encoded(self):
        name='source [x](a).py';(self.source/name).write_text('line\n')
        self.contents=snapshot.inventory(self.source)[0]
        loc=self.location({'file':name,'start_line':1})
        self.assertTrue(loc['verified']);self.assertIn('%5Bx%5D%28a%29',loc['markdown_target'])

    def test_caveats_and_disabled_analyzers_are_visible(self):
        report=json.loads((ROOT/'missing-reference.json').read_bytes())
        model,text=self.build(report)
        self.assertTrue(model['requires_review']);self.assertIn('reference\\_missing',text)
        self.assertIn('ledger\\_exceptions',text)

    def test_invalid_report_has_no_claimed_findings(self):
        model,text=findings.build(None,None,self.bundle,self.contents,custody.stable_read)
        self.assertEqual(model['scan_status'],'INVALID');self.assertTrue(model['requires_review'])
        self.assertIn('no validated findings',text)

    def test_recommendations_do_not_override_actual_job(self):
        result={'returncode':0,'stopped':True,'runtime_removed':True,'reason':None}
        worker={'returncode':0,'verdict':{'status':'OK'},'presentation_requires_review':False,'scanner_exit':0}
        self.assertEqual(findings.recommendation(result,worker),'passed-static-checks')
        worker['presentation_requires_review']=True
        self.assertEqual(findings.recommendation(result,worker),'needs-review')
        for change in ({'returncode':1,'reason':'MEMORY_LIMIT'},{'stopped':False},{'runtime_removed':False}):
            self.assertEqual(findings.recommendation({**result,**change},worker),'blocked')
        self.assertEqual(findings.recommendation(result,None),'blocked')
        self.assertEqual(findings.recommendation({**result,'returncode':1},{**worker,'returncode':1,'verdict':{'status':'REVIEW'}}),'needs-review')
        self.assertIn('not approval to install',findings.adoption_text('passed-static-checks',True))

    def test_managed_findings_custody_and_tampering(self):
        (self.source/'fixture-report.json').write_bytes((ROOT/'risky.json').read_bytes())
        result=runner.run_job(self.source,ROOT/'findings_scanner.py',self.bundle/'legacy.json',50)
        self.assertNotEqual(result['returncode'],0);self.assertEqual(result['recommendation'],'blocked')
        bundle=Path(result['evidence']);self.assertTrue(custody.verify_bundle(bundle,snapshot)['integrity_verified'])
        model=json.loads((bundle/'findings.json').read_bytes())
        self.assertTrue(model['findings'][0]['locations'][0]['verified'])
        self.assertEqual(model['report_sha256'],custody.digest((bundle/'report.json').read_bytes()))
        for name in ('findings.json','findings.md','adoption.md'):
            path=bundle/name;raw=path.read_bytes();self.assertEqual(path.stat().st_mode & 0o777,0o600)
            path.write_bytes(raw+b'tamper')
            with self.assertRaises(ValueError):custody.verify_bundle(bundle,snapshot)
            path.write_bytes(raw)

    def test_managed_success_caveat_failure_and_timeout_recommendations(self):
        for mode,expected in [('valid','passed-static-checks'),('caveats','needs-review'),('high','blocked'),('malformed','blocked'),('missing','blocked')]:
            with self.subTest(mode=mode):
                (self.source/'fixture-mode').write_text(mode)
                result=runner.run_job(self.source,ROOT/'fake_scanner.py',self.bundle/'legacy.json',50)
                self.assertEqual(result['recommendation'],expected)
                self.assertTrue((Path(result['evidence'])/'adoption.md').exists())
        (self.source/'fixture-mode').write_text('hang')
        result=runner.run_job(self.source,ROOT/'execution_scanner.py',self.bundle/'legacy.json',50,limits=runner.Limits(seconds=1))
        self.assertEqual(result['recommendation'],'blocked')

    def test_output_persistence_failure_is_not_accepted(self):
        (self.source/'fixture-mode').write_text('valid')
        original=custody.write_new
        def fail(path,raw):
            if Path(path).name=='adoption.md':raise OSError('synthetic write failure')
            return original(path,raw)
        with mock.patch.object(custody,'write_new',side_effect=fail):
            result=runner.run_job(self.source,ROOT/'execution_scanner.py',self.bundle/'legacy.json',50)
        self.assertNotEqual(result['returncode'],0)
        self.assertFalse((Path(result['evidence'])/'decision.json').exists())
