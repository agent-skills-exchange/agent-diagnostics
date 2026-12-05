import contextlib
import copy
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import skillspector_report as validator

ROOT=Path(__file__).resolve().parent


class SchemaTests(unittest.TestCase):
    def report(self):return json.loads((ROOT/'benign.json').read_text())
    def test_real_2139_reports(self):
        for name in ['benign','risky','incomplete','missing-reference','nonexecution']:
            with self.subTest(name=name):
                validator.validate_report(validator.load_report(ROOT/(name+'.json')))
    def test_extra_metadata_allowed(self):
        value=self.report();value['future_metadata']={'format_revision':99}
        validator.validate_report(value)
    def test_top_level_object_required(self):
        for value in [None,False,[],1,'report',{}]:
            with self.subTest(value=value),self.assertRaises(ValueError):validator.validate_report(value)
    def test_required_fields(self):
        for key in ['execution_successful','analysis_completeness','risk_assessment','issues','suppressed_count','suppressed']:
            value=self.report();del value[key]
            with self.subTest(key=key),self.assertRaises(ValueError):validator.validate_report(value)
    def test_score_types_and_range(self):
        for score in [True,False,-1,101,0.0,'0',None,{},float('nan'),float('inf')]:
            value=self.report();value['risk_assessment']['score']=score
            with self.subTest(score=score),self.assertRaises(ValueError):validator.validate_report(value)
    def test_score_endpoints(self):
        for score in [0,100]:
            value=self.report();value['risk_assessment']['score']=score;validator.validate_report(value)
    def test_issue_shape_and_severity(self):
        for issues in [None,{},'issues',[None],[{}],[{'severity':True}],[{'severity':[]}],[{'severity':'unknown'}]]:
            value=self.report();value['issues']=issues
            with self.subTest(issues=issues),self.assertRaises(ValueError):validator.validate_report(value)
    def test_assessment_shape_and_severity(self):
        for assessment in [None,[],{'score':0},{'score':0,'severity':'unknown'},{'score':0,'severity':[]}]:
            value=self.report();value['risk_assessment']=assessment
            with self.subTest(assessment=assessment),self.assertRaises(ValueError):validator.validate_report(value)
    def test_collection_fields(self):
        for key in ['ledger_exceptions','scope_exclusions','limitations','analyzer_statuses']:
            value=self.report();value['analysis_completeness'][key]={}
            with self.subTest(key=key),self.assertRaises(ValueError):validator.validate_report(value)
    def test_flags_are_booleans(self):
        for key in ['execution_successful','is_complete']:
            for flag in [0,1,'true',None]:
                value=self.report();value['analysis_completeness'][key]=flag
                with self.subTest(key=key,flag=flag),self.assertRaises(ValueError):validator.validate_report(value)
    def test_execution_flags_agree(self):
        value=self.report();value['execution_successful']=False
        with self.assertRaises(ValueError):validator.validate_report(value)
    def test_status_and_complete_flag_agree(self):
        for status,flag in [('partial',True),('complete',False),('failed',True),('complete_with_caveats',False),('unknown',True)]:
            value=self.report();value['analysis_completeness'].update(status=status,is_complete=flag)
            with self.subTest(status=status),self.assertRaises(ValueError):validator.validate_report(value)
    def test_failed_status_requires_failed_execution(self):
        value=self.report();value['analysis_completeness'].update(status='failed',is_complete=False)
        with self.assertRaises(ValueError):validator.validate_report(value)
    def test_counts_are_nonnegative_integers(self):
        for key in ['total_components','scanned_components','fully_inspected_files','partially_inspected_files','entirely_uninspected_files']:
            for number in [-1,True,'2',2.0,None]:
                value=self.report();value['analysis_completeness'][key]=number
                with self.subTest(key=key,number=number),self.assertRaises(ValueError):validator.validate_report(value)
    def test_contradictory_counts(self):
        for change in [{'total_components':0},{'scanned_components':1},{'fully_inspected_files':1},{'partially_inspected_files':1},{'entirely_uninspected_files':1}]:
            value=self.report();value['analysis_completeness'].update(change)
            with self.subTest(change=change),self.assertRaises(ValueError):validator.validate_report(value)
    def test_well_formed_partial_and_failed_are_schema_not_policy(self):
        value=json.loads((ROOT/'incomplete.json').read_text());validator.validate_report(value)
        value['execution_successful']=False
        value['analysis_completeness'].update(status='failed',execution_successful=False)
        validator.validate_report(value)
    def test_suppression_shape(self):
        for count,items in [(True,[]),(-1,[]),('0',[]),(0,{})]:
            value=self.report();value.update(suppressed_count=count,suppressed=items)
            with self.subTest(count=count),self.assertRaises(ValueError):validator.validate_report(value)
    def test_high_blocks_even_with_low_score(self):
        for severity in ['HIGH','CRITICAL']:
            value=self.report();value['issues']=[{'severity':severity}]
            self.assertFalse(validator.verdict(value,50,0)['passed'])
    def test_overall_medium_with_high_finding_is_legitimate(self):
        value=json.loads((ROOT/'risky.json').read_text())
        self.assertEqual(value['risk_assessment']['severity'],'MEDIUM')
        self.assertFalse(validator.verdict(value,50,0)['passed'])
    def test_existing_score_threshold(self):
        value=self.report();value['risk_assessment']['score']=50
        self.assertTrue(validator.verdict(value,50,0)['passed'])
        value['risk_assessment']['score']=51;self.assertFalse(validator.verdict(value,50,0)['passed'])
    def test_suppressed_findings_remain_suppressed(self):
        value=self.report();value.update(suppressed_count=1,suppressed=[{'severity':'HIGH'}])
        self.assertTrue(validator.verdict(value,50,0)['passed'])


class ParsingTests(unittest.TestCase):
    def test_duplicate_keys_at_any_depth(self):
        for text in ['{"x":1,"x":2}','{"outer":{"x":1,"x":2}}']:
            with self.subTest(text=text),self.assertRaises(ValueError):validator.parse_report(text)
    def test_nonfinite_json_numbers(self):
        for text in ['NaN','Infinity','-Infinity','{"x":1e9999}']:
            with self.subTest(text=text),self.assertRaises(ValueError):validator.parse_report(text)
    def test_invalid_empty_and_trailing_json(self):
        for text in ['', ' ', 'not JSON', '{} {}', '{']:
            with self.subTest(text=text),self.assertRaises(ValueError):validator.parse_report(text)
    def test_missing_empty_directory_and_symlink(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work);(root/'empty').touch();(root/'link').symlink_to(ROOT/'benign.json')
            for path in [root/'missing',root/'empty',root,root/'link']:
                with self.subTest(path=path),self.assertRaises((ValueError,OSError)):validator.load_report(path)
    def test_invalid_utf8_returns_fixed_error(self):
        with tempfile.TemporaryDirectory() as work:
            path=Path(work)/'report';path.write_bytes(b'\xff');output=io.StringIO()
            with contextlib.redirect_stdout(output):code=validator.main([str(path),'/synthetic','50','0'])
            self.assertEqual(code,2);self.assertIn('INVALID',output.getvalue())
    def test_report_content_not_returned_as_error(self):
        with tempfile.TemporaryDirectory() as work:
            path=Path(work)/'report';path.write_text('{"injected-secret":"do not display"}')
            output=io.StringIO()
            with contextlib.redirect_stdout(output):code=validator.main([str(path),'/synthetic','50','0'])
            self.assertEqual(code,2);self.assertNotIn('injected',output.getvalue());self.assertNotIn('display',output.getvalue())


class WrapperTests(unittest.TestCase):
    def execute(self,mode,baseline=False,symlink=False):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work);skill=root/'skill';skill.mkdir();(skill/'SKILL.md').write_text('Synthetic only')
            (skill/'fixture-mode').write_text(mode)
            if baseline:
                (skill/'.skillspector-baseline.yaml').write_text('synthetic baseline')
                (skill/'fixture-require-baseline').touch()
            entry=ROOT/'skillspector-scan-skills.sh'
            if symlink:
                (root/'entry').symlink_to(entry);entry=root/'entry'
            env=dict(os.environ,SKILLSPECTOR_BIN=str(ROOT/'fake_scanner.py'),FIXTURE_MODE=mode,REQUIRE_BASELINE='1' if baseline else '0')
            result=subprocess.run(['/usr/bin/bash',str(entry),str(skill)],env=env,capture_output=True,text=True,timeout=10)
            if mode in ['missing','empty']:
                self.assertIn('SYNTHETIC_SCANNER_ENTERED',result.stderr)
            if mode not in ['missing','empty']:
                self.assertIn('score=',result.stdout,result.stderr)
            if mode in ['malformed','bad-json']:
                self.assertIn('INVALID',result.stdout,result.stderr)
            return result,baseline and result.returncode==0
    def test_valid(self):self.assertEqual(self.execute('valid')[0].returncode,0)
    def test_invalid_missing_empty_and_malformed(self):
        for mode in ['missing','empty','malformed','bad-json']:
            with self.subTest(mode=mode):self.assertNotEqual(self.execute(mode)[0].returncode,0)
    def test_existing_risk_gate(self):
        for mode in ['high','score']:
            with self.subTest(mode=mode):self.assertNotEqual(self.execute(mode)[0].returncode,0)
    def test_baseline_forwarded(self):
        result,witness=self.execute('suppressed',baseline=True)
        self.assertEqual(result.returncode,0);self.assertTrue(witness)
    def test_symlink_entrypoint(self):self.assertEqual(self.execute('valid',symlink=True)[0].returncode,0)
    def test_coverage_and_execution_policy(self):
        for mode,reason in [('partial','INCOMPLETE'),('failed','EXECUTION_FAILED'),('caveats','CAVEATS'),('exit-error','SCANNER_EXIT'),('analyzer-gap','ANALYZER_GAPS')]:
            with self.subTest(mode=mode):
                result,_=self.execute(mode)
                self.assertEqual(result.returncode,1,result.stderr)
                self.assertIn(reason,result.stdout)
                if mode=='caveats':self.assertIn('REVIEW',result.stdout)


class CoveragePolicyTests(unittest.TestCase):
    def report(self,name='benign'):return json.loads((ROOT/(name+'.json')).read_text())
    def test_complete_zero_risk_passes(self):
        self.assertTrue(validator.verdict(self.report(),50,0)['passed'])
    def test_low_score_partial_cannot_pass_even_when_process_succeeds(self):
        value=self.report('incomplete');value['issues']=[];value['risk_assessment']['score']=0
        result=validator.verdict(value,50,0)
        self.assertFalse(result['passed']);self.assertEqual(result['status'],'FAIL');self.assertIn('INCOMPLETE',result['reason'])
    def test_reported_execution_failure_cannot_pass(self):
        value=self.report();value['execution_successful']=False
        value['analysis_completeness'].update(execution_successful=False,is_complete=False,status='failed')
        result=validator.verdict(value,50,0)
        self.assertFalse(result['passed']);self.assertIn('EXECUTION_FAILED',result['reason'])
    def test_actual_process_failure_cannot_pass_complete_clean_report(self):
        for code in [1,2,7,-9]:
            with self.subTest(code=code):
                result=validator.verdict(self.report(),50,code)
                self.assertFalse(result['passed']);self.assertIn('SCANNER_EXIT',result['reason'])
    def test_missing_or_boolean_process_status_is_not_assumed_success(self):
        with self.assertRaises(ValueError):validator.verdict(self.report(),50,True)
        self.assertEqual(validator.main(['/unused','/synthetic','50']),2)
    def test_missing_reference_requires_review_despite_complete_true(self):
        value=self.report('missing-reference')
        self.assertTrue(value['analysis_completeness']['is_complete'])
        result=validator.verdict(value,50,0)
        self.assertFalse(result['passed']);self.assertEqual(result['status'],'REVIEW');self.assertIn('CAVEATS',result['reason'])
    def test_caveats_do_not_hide_high_findings(self):
        value=self.report('missing-reference');value['issues']=[{'severity':'HIGH'}]
        result=validator.verdict(value,50,0)
        self.assertEqual(result['status'],'FAIL');self.assertIn('RISK',result['reason'])
    def test_declared_gaps_block_automatic_acceptance(self):
        for field in ['ledger_exceptions','scope_exclusions','limitations']:
            value=self.report();value['analysis_completeness'][field]=['declared gap']
            with self.subTest(field=field):
                result=validator.verdict(value,50,0)
                self.assertFalse(result['passed']);self.assertEqual(result['status'],'REVIEW')
    def test_failed_skipped_unaccounted_or_partial_analyzer_work_blocks(self):
        for field in ['partial','skipped','failed','unaccounted']:
            value=self.report();value['analysis_completeness']['analyzer_statuses'][0][field]=1
            with self.subTest(field=field):self.assertFalse(validator.verdict(value,50,0)['passed'])
    def test_malformed_or_empty_declared_analyzers_do_not_pass(self):
        for rows in [[],[None],[{}]]:
            value=self.report();value['analysis_completeness']['analyzer_statuses']=rows
            with self.subTest(rows=rows):self.assertFalse(validator.verdict(value,50,0)['passed'])
    def test_duplicate_analyzer_ids_do_not_pass(self):
        value=self.report();rows=value['analysis_completeness']['analyzer_statuses'];rows.append(copy.deepcopy(rows[0]))
        self.assertFalse(validator.verdict(value,50,0)['passed'])
    def test_analyzer_work_counts_must_be_accounted_for(self):
        for field,number in [('planned_work',999),('completed',True),('failed',-1)]:
            value=self.report();value['analysis_completeness']['analyzer_statuses'][0][field]=number
            with self.subTest(field=field):self.assertFalse(validator.verdict(value,50,0)['passed'])
    def test_disabled_or_not_applicable_requires_explicit_zero_work_reason(self):
        value=self.report();rows=value['analysis_completeness']['analyzer_statuses']
        for row in rows:
            if row['status']=='disabled':row['reason_code']='unexplained'
        self.assertFalse(validator.verdict(value,50,0)['passed'])
    def test_no_hardcoded_analyzer_inventory(self):
        value=self.report();value['analysis_completeness']['analyzer_statuses'].append({'analyzer_id':'future_supported_analyzer','status':'completed','planned_work':1,'completed':1,'partial':0,'skipped':0,'failed':0,'unaccounted':0})
        self.assertTrue(validator.verdict(value,50,0)['passed'])
    def test_gap_content_is_not_injected_into_summary(self):
        with tempfile.TemporaryDirectory() as work:
            value=self.report();value['analysis_completeness']['limitations']=['PRIVATE-INJECTED-CONTENT']
            path=Path(work)/'report';path.write_text(json.dumps(value));output=io.StringIO()
            with contextlib.redirect_stdout(output):code=validator.main([str(path),'/synthetic','50','0'])
            self.assertEqual(code,1);self.assertIn('REVIEW',output.getvalue());self.assertNotIn('PRIVATE-INJECTED',output.getvalue())


if __name__=='__main__':unittest.main()
