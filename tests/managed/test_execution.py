import json,os,signal,subprocess,tempfile,threading,unittest,uuid
from pathlib import Path
from unittest import mock
import skillspector_run as runner
import skillspector_snapshot as snapshot

ROOT=Path(__file__).resolve().parent
OBSERVATIONS=[]


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=os.environ['TEST_SOURCE_ROOT'])
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.source=self.root/'skill';self.source.mkdir()
        (self.source/'SKILL.md').write_text('Synthetic only')
        self.report=self.root/'report.json'

    def execute(self,mode,limits=runner.Limits(seconds=8)):
        (self.source/'fixture-mode').write_text(mode)
        before=snapshot.inventory(self.source)
        result=runner.run_job(self.source,ROOT/'execution_scanner.py',self.report,50,limits=limits)
        OBSERVATIONS.append({'case':mode,'reason':result['reason'],'returncode':result['returncode'],'stopped':result['stopped'],'unit':result['unit'],'terminal':result['terminal']})
        self.assertTrue(result['stopped'],result)
        self.assertTrue(result['runtime_removed'],result)
        self.assertEqual(snapshot.inventory(self.source),before)
        return result

    def test_valid_job(self):self.assertEqual(self.execute('valid')['returncode'],0)

    def test_scanner_has_no_network_route(self):self.assertEqual(self.execute('network')['returncode'],0)

    def test_selected_cgroup_limits_are_live_properties(self):
        result=self.execute('exit-error',runner.Limits())
        self.assertNotEqual(result['returncode'],0)
        self.assertIn('SCANNER_EXIT',result['stdout'])
        properties=result['terminal']
        self.assertEqual(properties['MemoryMax'],'1073741824')
        self.assertEqual(properties['MemorySwapMax'],'0')
        self.assertEqual(properties['TasksMax'],'32')
        self.assertEqual(properties['CPUQuotaPerSecUSec'],'1s')
        self.assertEqual(properties['RuntimeMaxUSec'],'2min')
        self.assertEqual(properties['LimitFSIZE'],'67108864')
        self.assertEqual(properties['KillMode'],'control-group')
        self.assertEqual(properties['OOMPolicy'],'kill')

    def test_valid_report_before_hang_cannot_pass(self):
        result=self.execute('hang',runner.Limits(seconds=1))
        self.assertEqual(result['returncode'],1);self.assertEqual(result['reason'],'DEADLINE')

    def test_setsid_child_cannot_survive_timeout(self):
        result=self.execute('daemon',runner.Limits(seconds=1))
        self.assertEqual(result['returncode'],1);self.assertEqual(result['reason'],'DEADLINE')

    def test_cgroup_memory_limit_rejects_early_valid_report(self):
        result=self.execute('memory',runner.Limits(seconds=8,memory=64*1024*1024))
        self.assertEqual(result['returncode'],1);self.assertEqual(result['reason'],'MEMORY_LIMIT')

    def test_caught_task_limit_does_not_pass(self):
        result=self.execute('tasks',runner.Limits(seconds=8,tasks=8))
        self.assertNotEqual(result['returncode'],0);self.assertIn('RESOURCE_LIMIT',result['stdout'])

    def test_caught_file_limit_does_not_pass(self):
        result=self.execute('file',runner.Limits(seconds=8,file_bytes=1024*1024))
        self.assertNotEqual(result['returncode'],0);self.assertIn('FILE_LIMIT',result['stdout'])

    def test_cancellation_stops_only_the_named_job(self):
        (self.source/'fixture-mode').write_text('daemon')
        unit='briar-skillspector-'+uuid.uuid4().hex+'.service'
        code='import skillspector_run as r;raise SystemExit(r.main('+repr([str(self.source),str(ROOT/'execution_scanner.py'),str(self.report),'50'])+',limits=r.Limits(seconds=8),unit='+repr(unit)+'))'
        child=subprocess.Popen(['/usr/bin/python3','-c',code],cwd=ROOT,env=dict(os.environ),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        timer=threading.Timer(1,child.send_signal,args=(signal.SIGTERM,));timer.start()
        try:output,errors=child.communicate(timeout=18)
        finally:
            timer.cancel()
            if child.poll() is None:child.kill();child.wait()
        self.assertEqual(child.returncode,1,errors);self.assertIn('CANCELLED',output)
        state,stopped=runner.terminal(unit,runner.broker_environment(),__import__('time').monotonic()+10)
        self.assertTrue(stopped,state)

    def test_manager_failure_has_no_unmanaged_fallback(self):
        original=runner.subprocess.Popen
        def fail_launch(command,*args,**kwargs):
            if command[0]=='/usr/bin/systemd-run':
                index = command.index('/usr/bin/python3')
                self.assertEqual(command[index+1:index+3], ['-I', '-B'])
                raise OSError('synthetic admission failure')
            return original(command,*args,**kwargs)
        with mock.patch.object(runner.subprocess,'Popen',side_effect=fail_launch):
            result=runner.run_job(self.source,ROOT/'execution_scanner.py',self.report,50,limits=runner.Limits(seconds=1))
        self.assertEqual(result['returncode'],1);self.assertEqual(result['reason'],'JOB_START_FAILURE')
        self.assertFalse(self.report.exists());self.assertTrue(result['stopped'])

    def test_independent_deadline_survives_killed_launcher(self):
        (self.source/'fixture-mode').write_text('hang')
        unit='briar-skillspector-'+uuid.uuid4().hex+'.service'
        code='import skillspector_run as r;raise SystemExit(r.main('+repr([str(self.source),str(ROOT/'execution_scanner.py'),str(self.report),'50'])+',limits=r.Limits(seconds=3),unit='+repr(unit)+'))'
        child=subprocess.Popen(['/usr/bin/python3','-c',code],cwd=ROOT,env=dict(os.environ),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            threading.Event().wait(0.5)  # finite test stimulus, not status polling
            data,_=runner.terminal(unit,runner.broker_environment(),__import__('time').monotonic()+10)
            self.assertEqual(data.get('ActiveState'),'active',data)
            child.kill()
            child.communicate(timeout=13)  # inherited stderr closes at job completion
            data,stopped=runner.terminal(unit,runner.broker_environment(),__import__('time').monotonic()+10)
            self.assertTrue(stopped,data);self.assertEqual(data['Result'],'timeout',data)
            self.assertFalse((Path('/run/user')/str(os.getuid())/unit.removesuffix('.service')).exists())
            bundle=Path(os.environ['SKILLSPECTOR_EVIDENCE_ROOT'])/unit.removesuffix('.service')
            self.assertEqual(json.loads((bundle/'run.json').read_bytes())['state'],'pending-not-accepted')
            self.assertFalse((bundle/'decision.json').exists())
            OBSERVATIONS.append({'case':'killed-launcher-backstop','unit':unit,'stopped':stopped,'terminal':data})
        finally:
            if child.poll() is None:child.kill();child.wait()
            runner.stop(unit,runner.broker_environment(),__import__('time').monotonic()+10)
            runner.control(['reset-failed',unit],runner.broker_environment(),__import__('time').monotonic()+10)

    def test_unavailable_cleanup_check_cannot_be_claimed_stopped(self):
        with mock.patch.object(runner.subprocess,'Popen',side_effect=OSError):
            result=runner.run_job(self.source,ROOT/'execution_scanner.py',self.report,50,limits=runner.Limits(seconds=1))
        self.assertEqual(result['returncode'],1);self.assertEqual(result['reason'],'CLEANUP_UNCONFIRMED')
        self.assertFalse(result['stopped']);self.assertFalse(self.report.exists())

    def test_environment_and_python_startup_are_not_inherited(self):
        (self.source/'fixture-mode').write_text('valid')
        (self.root/'sitecustomize.py').write_text('from pathlib import Path\nPath('+repr(str(self.root/'startup-executed'))+').touch()\n')
        result=subprocess.run(['/usr/bin/bash',str(ROOT/'skillspector-scan-skills.sh'),str(self.source)],env=dict(os.environ,SKILLSPECTOR_BIN=str(ROOT/'execution_scanner.py'),PYTHONPATH=str(self.root),SYNTHETIC_SECRET='not-a-real-credential'),capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertFalse((self.root/'startup-executed').exists())

    def test_tests_cannot_raise_the_approved_caps(self):
        for limits in [runner.Limits(seconds=121),runner.Limits(memory=1073741825),runner.Limits(tasks=33),runner.Limits(file_bytes=67108865),runner.Limits(cpu=101)]:
            with self.assertRaises(ValueError):limits.validate()


def tearDownModule():
    path=Path(os.environ['TEST_SOURCE_ROOT']).parent/('execution-observations-'+os.environ['TEST_ATTEMPT']+'.json')
    with path.open('x') as saved:saved.write(json.dumps(OBSERVATIONS,indent=2)+'\n')
