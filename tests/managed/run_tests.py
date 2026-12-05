#!/usr/bin/env python3
"""Explicit synthetic qualification; never scan the real skills catalogue."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=['unit','managed','integration','all'],default='unit')
    p.add_argument('--evidence-root',type=Path,required=True,help='New private directory; retained, never automatically deleted')
    p.add_argument('--upstream',action='store_true',help='Also qualify the approved installed upstream in integration mode')
    a=p.parse_args();os.umask(0o077)
    if not a.evidence_root.is_absolute():p.error('evidence root must be absolute')
    root=a.evidence_root
    for ancestor in [root,*root.parents]:
        if ancestor.is_symlink():p.error('symlinked evidence path')
    root.mkdir(mode=0o700)  # exclusive; never overwrite another qualification
    tests=Path(__file__).resolve().parent;repo=tests.parents[1];scripts=repo/'skills/skillspector/scripts'
    worker=root/'runner';worker.mkdir(mode=0o700);sources=root/'sources';sources.mkdir(mode=0o700)
    identities={}
    for path in [*tests.glob('test_*.py'),*tests.joinpath('fixtures').iterdir(),tests/'integration.py']:
        shutil.copy2(path,worker/path.name);identities[str(path.relative_to(repo))]=sha(path)
    modules=['skillspector_report.py','skillspector_snapshot.py','skillspector_run.py','skillspector_evidence.py','skillspector_findings.py','skillspector-scan-skills.sh','skillspector_runtime.py']
    for name in modules:
        shutil.copy2(scripts/name,worker/name);identities['skills/skillspector/scripts/'+name]=sha(scripts/name)
    for path in worker.glob('*scanner.py'):path.chmod(0o755)
    (worker/'skillspector-scan-skills.sh').chmod(0o755)
    env={'PATH':'/usr/bin','HOME':os.environ['HOME'],'PYTHONDONTWRITEBYTECODE':'1',
         'TEST_SOURCE_ROOT':str(sources),'SKILLSPECTOR_SKILLS_ROOT':str(sources),
         'TMPDIR':str(sources),'TEST_ATTEMPT':'publication','SKILLSPECTOR_EVIDENCE_ROOT':str(root/'scans')}
    (root/'scans').mkdir(mode=0o700)
    receipt={'mode':a.mode,'synthetic_only':True,'source_sha256':identities,'checks':[],
             'oom_controls':'Excluded by default; unchanged prior exact-source OOM evidence retained privately.'}
    if a.mode in {'unit','managed','all'}:
        code='''import sys,unittest
sys.path.insert(0,sys.argv[1])
unit=sys.argv[2]=='unit'
names=['test_report','test_findings','test_runtime'] if unit else ['test_report','test_snapshot','test_execution','test_evidence','test_findings','test_runtime']
excluded={'test_cgroup_memory_limit_rejects_early_valid_report','test_timeout_and_oom_retain_partial_nonaccepted_evidence'}
if unit:excluded.update({'test_managed_findings_custody_and_tampering','test_managed_success_caveat_failure_and_timeout_recommendations','test_output_persistence_failure_is_not_accepted'})
def flatten(suite):
 for item in suite:
  if isinstance(item,unittest.TestSuite):yield from flatten(item)
  else:yield item
suite=unittest.TestLoader().loadTestsFromNames(names)
selected=[t for t in flatten(suite) if t._testMethodName not in excluded
          and not (unit and isinstance(t,sys.modules['test_report'].WrapperTests))]
if unit:
 # Offline qualification must never enter the host's managed command wrapper.
 assert selected and not any(isinstance(t,sys.modules['test_report'].WrapperTests) for t in selected)
suite=unittest.TestSuite(selected)
raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
'''
        with (root/'unit.log').open('xb') as log:
            result=subprocess.run(['/usr/bin/python3','-I','-B','-c',code,str(worker),'unit' if a.mode=='unit' else 'managed'],env=env,cwd=worker,stdout=log,stderr=subprocess.STDOUT,timeout=180)
        receipt['checks'].append({'phase':'unit' if a.mode=='unit' else 'managed-regression','returncode':result.returncode,'log_sha256':sha(root/'unit.log')})
    if a.mode in {'integration','all'} and all(row['returncode']==0 for row in receipt['checks']):
        # Real-runtime inputs belong only to the explicit upstream integration;
        # synthetic managed fixtures must not inherit unrelated mount roots.
        for key in ('SKILLSPECTOR_RUNTIME_ROOTS', 'SKILLSPECTOR_RUNTIME_PIN', 'SKILLSPECTOR_TEST_UPSTREAM'):
            if key in os.environ: env[key] = os.environ[key]
        argv=['/usr/bin/python3','-I','-B',str(worker/'integration.py'),'--wrapper',str(worker/'skillspector-scan-skills.sh'),'--evidence-root',str(root/'integration-scans')]
        if a.upstream:argv+=['--upstream']
        with (root/'integration.log').open('xb') as log:
            result=subprocess.run(argv,env=env,cwd=worker,stdout=log,stderr=subprocess.STDOUT,timeout=180)
        receipt['checks'].append({'phase':'command-integration','returncode':result.returncode,'log_sha256':sha(root/'integration.log')})
    receipt['passed']=bool(receipt['checks']) and all(row['returncode']==0 for row in receipt['checks'])
    with (root/'receipt.json').open('x') as out:json.dump(receipt,out,indent=2)
    print(json.dumps({'passed':receipt['passed'],'mode':a.mode,'receipt':str(root/'receipt.json')}))
    return 0 if receipt['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
