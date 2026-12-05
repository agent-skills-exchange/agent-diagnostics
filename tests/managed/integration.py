"""Finite synthetic command integration; requires explicit host authorisation."""
import argparse,hashlib,json,os,stat,subprocess,sys,tempfile
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--wrapper',type=Path,required=True);p.add_argument('--evidence-root',type=Path,required=True);p.add_argument('--upstream',action='store_true');a=p.parse_args();a.installed=True
root=Path(__file__).resolve().parent;command=a.wrapper.resolve();owner=command.parent
assert command.is_absolute() and os.access(command,os.X_OK)
sys.path.insert(0,str(owner))
import skillspector_evidence as custody
import skillspector_snapshot as snapshot
names=('skillspector-scan-skills.sh','skillspector_evidence.py','skillspector_findings.py','skillspector_snapshot.py','skillspector_run.py','skillspector_report.py')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
candidate={n:sha(owner/n) for n in names}
for name in ('fake_scanner.py','probe_scanner.py','execution_scanner.py'):(root/name).chmod(0o755)
stem='integration';evidence=a.evidence_root
assert evidence.is_absolute() and not evidence.is_symlink()
evidence.mkdir(mode=0o700)
receipt={'candidate_sha256':candidate,'checks':[],'status':'running','synthetic_only':True,'reused_controls':'No resource/isolation changes or repeated OOM stimulus.'}

def state(base):
    rows={}
    for folder,dirs,files in os.walk(base,followlinks=False):
        for name in dirs+files:
            path=Path(folder)/name;info=path.lstat();relative=str(path.relative_to(base))
            rows[relative]=(info.st_mode,os.readlink(path) if path.is_symlink() else sha(path) if stat.S_ISREG(info.st_mode) else None)
    return rows

def skill(parent,name='skill',mode='valid'):
    source=parent/name;source.mkdir()
    (source/'SKILL.md').write_bytes(b'Synthetic original\n')
    (source/'fixture-mode').write_text(mode)
    return source

def check(label,base,args,expected,origins=(),root_override=None,scanner='fake_scanner.py',options=(),recommendations=None,default_evidence=False):
    before=state(base)
    env={'PATH':'/usr/bin','HOME':os.environ['HOME'],'PYTHONDONTWRITEBYTECODE':'1',
         'SKILLSPECTOR_BIN':str(root/scanner) if scanner!='upstream' else os.environ['SKILLSPECTOR_TEST_UPSTREAM'],
         'SKILLSPECTOR_SKILLS_ROOT':str(root_override or base), 'TMPDIR':str(base),
         'SYNTHETIC_SECRET':'not-a-real-credential'}
    if scanner == 'upstream':
        for key in ('SKILLSPECTOR_RUNTIME_ROOTS', 'SKILLSPECTOR_RUNTIME_PIN'):
            if key in os.environ: env[key] = os.environ[key]
    if not default_evidence:env['SKILLSPECTOR_EVIDENCE_ROOT']=str(evidence)
    invocation=[str(command)] if a.installed else ['/usr/bin/bash',str(command)]
    result=subprocess.run([*invocation,*options,*map(str,args)],cwd=base,env=env,capture_output=True,text=True,timeout=140)
    prefix='skillspector evidence: ';bundles=[Path(line[len(prefix):]) for line in result.stderr.splitlines() if line.startswith(prefix)]
    row={'case':label,'returncode':result.returncode,'expected':expected,'stdout':result.stdout,'stderr':result.stderr,
         'source_preserved':state(base)==before,'bundles':[]}
    receipt['checks'].append(row)
    def require(ok,message):
        if not ok:raise AssertionError(label+': '+message)
    require(result.returncode==expected,'unexpected command exit')
    require(row['source_preserved'],'fixture/source changed')
    require(len(bundles)==len(origins),'wrong number of scanned targets')
    actual=[];outcomes=[]
    for bundle in bundles:
        run=json.loads((bundle/'run.json').read_bytes());decision=json.loads((bundle/'decision.json').read_bytes())
        actual.append(run['source_origin']);outcomes.append(decision['recommendation'])
        verified=custody.verify_bundle(bundle,snapshot)
        require(decision['job']['stopped'] and decision['job']['runtime_removed'],'job cleanup unconfirmed')
        require(not (Path('/run/user')/str(os.getuid())/run['unit'].removesuffix('.service')).exists(),'runtime scratch remains')
        require(bundle.stat().st_mode & 0o777==0o700,'nonprivate bundle')
        row['bundles'].append({'path':str(bundle),'source':run['source_origin'],'recommendation':decision['recommendation'],'verification':verified})
    require(sorted(actual)==sorted(str(Path(s).resolve()) for s in origins),'scan target identity mismatch')
    if recommendations is not None:require(sorted(outcomes)==sorted(recommendations),'wrong final recommendations')
    if not origins:require('all clear' not in result.stdout,'zero-target success')
    else:require(('all clear' in result.stdout)==(expected==0),'aggregate summary mismatch')
    return row

try:
    with tempfile.TemporaryDirectory(prefix='synthetic-integration-',dir=root) as work:
        base=Path(work)
        def case(name):
            path=base/name;path.mkdir();return path
        b=case('direct');s=skill(b);check('direct-skill',b,[s],0,[s],recommendations=['passed-static-checks'])
        b=case('explicit-root');s=skill(b);check('explicit-root',b,[b],0,[s])
        b=case('default-root');s=skill(b);check('default-root',b,[],0,[s])
        b=case('alias');s=skill(b);alias=b/'alias';alias.symlink_to(s);check('root-skill-alias',b,[alias],0,[s])
        b=case('directory-alias');container=b/'container';container.mkdir();s=skill(container);alias=b/'alias';alias.symlink_to(container)
        check('root-directory-alias',b,[alias],0,[s])
        b=case('default-alias');s=skill(b);(b/'alias').symlink_to(s);check('default-deduplicates-aliases',b,[],0,[s])
        b=case('explicit-dedupe');s=skill(b);alias=b/'alias';alias.symlink_to(s)
        check('explicit-deduplicates-alias-and-root',b,[s,alias,b,s],0,[s])
        b=case('multiple');one=skill(b,'one');two=skill(b,'two');check('multiple-successes',b,[one,two],0,[one,two])
        b=case('mixed');one=skill(b,'one','high');two=skill(b,'two')
        check('mixed-failure-continues-next-target',b,[one,two],1,[one,two],recommendations=['blocked','passed-static-checks'])
        b=case('empty');check('explicit-empty-root',b,[b],2)
        b=case('default-empty');check('default-empty-root',b,[],2)
        b=case('empty-and-valid');s=skill(b);empty=b/'empty';empty.mkdir();check('empty-plus-valid-is-not-partial-success',b,[s,empty],2)
        b=case('missing');check('missing-root',b,[b/'missing'],2)
        b=case('plain-file');f=b/'not-a-directory';f.write_text('data');check('plain-file',b,[f],2)
        for label,name in [('spaces','skill with spaces'),('embedded-newline','skill\nembedded'),('trailing-newline','skill\n'),('shell-literal','skill [a] $literal; (x)'),('unicode','skill-é')]:
            b=case(label);s=skill(b,name)
            if label=='trailing-newline':skill(b,'skill','high')
            check(label+'-direct',b,[s],0,[s])
            # Only the trailing-newline case has a deliberate second skill.
            expected=[s,b/'skill'] if label=='trailing-newline' else [s]
            check(label+'-discovery',b,[b],1 if label=='trailing-newline' else 0,expected)
        b=case('dash');s=skill(b,'-skill');check('leading-dash-after-double-dash',b,['-skill'],0,[s],options=['--'])
        b=case('newline-default-root');nested=b/'root\n';nested.mkdir();s=skill(nested)
        check('trailing-newline-default-root',b,[],0,[s],root_override=nested)
        b=case('baseline');s=skill(b,mode='suppressed');(s/'.skillspector-baseline.yaml').write_bytes(b'synthetic baseline');(s/'fixture-require-baseline').touch()
        check('baseline-forwarded-unchanged',b,[s],0,[s],recommendations=['needs-review'])
        (s/'fixture-require-show').touch();check('show-suppressed-forwarded',b,[s],0,[s],options=['--show-suppressed'],recommendations=['needs-review'])
        b=case('probe');s=skill(b);(s/'fixture-original-source').write_text(str(s));check('readonly-clean-environment',b,[s],0,[s],scanner='probe_scanner.py')
        for mode,reason in [('malformed','INVALID'),('partial','INCOMPLETE'),('caveats','CAVEATS'),('failed','EXECUTION_FAILED'),('exit-error','SCANNER_EXIT')]:
            b=case(mode);s=skill(b,mode=mode);row=check(mode,b,[s],1,[s],recommendations=['needs-review' if mode=='caveats' else 'blocked'])
            assert reason in row['stdout'],mode+': reason not visible'
        b=case('bytecode');s=skill(b);(s/'keep.pyc').write_bytes(b'preserve this')
        check('bytecode-preserved-rejected',b,[s],1,[s],recommendations=['blocked'])
        b=case('threshold');s=skill(b,mode='score');check('configured-threshold-forwarded',b,[s],1,[s],options=['--max-score','0'])
        b=case('internal-link');s=skill(b);(s/'linked').symlink_to(s/'SKILL.md')
        check('internal-link-preserved-rejected',b,[s],1,[s],recommendations=['blocked'])
        if a.upstream:
            b=case('upstream-default');s=skill(b);(s/'fixture-mode').unlink()
            (s/'SKILL.md').write_text('---\nname: synthetic-command-integration\ndescription: Synthetic static inspection fixture.\n---\n\n# Synthetic fixture\nRead [the example](example.py) as text. Do not execute it.\n')
            (s/'example.py').write_text('value = 1\n')
            check('pinned-upstream-default-discovery-private-retention',b,[],0,[s],scanner='upstream',default_evidence=True,recommendations=['passed-static-checks'])
    receipt['status']='passed'
finally:
    receipt['candidate_unchanged']=candidate=={n:sha(owner/n) for n in names}
    with (root/(stem+'.json')).open('x') as out:json.dump(receipt,out,indent=2)
    print(json.dumps({'status':receipt['status'],'checks':len(receipt['checks']),'candidate_unchanged':receipt['candidate_unchanged'],'receipt':str(root/(stem+'.json'))}))
assert receipt['candidate_unchanged']
