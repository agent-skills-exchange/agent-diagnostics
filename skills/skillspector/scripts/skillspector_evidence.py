"""Private hash-linked scan custody, not immutable storage or authority proof.

Stable-read checks selectively reuse the retained GPLv3 scanner-split-draft-15
_read_report approach. Original source/licence remain preserved. No old engine,
work-plan inventory or report-worker subsystem is adopted.
"""
import datetime
import hashlib
import json
import os
from pathlib import Path
import resource
import stat
import subprocess


class EvidenceError(ValueError):
    pass


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True) + '\n').encode('utf-8')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def write_new(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as saved:
        saved.write(raw)
        saved.flush()
        os.fsync(saved.fileno())
    fd = os.open(Path(path).parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return digest(raw)


def stable_read(path):
    """One read buffer; reject observed changes or path replacement, not retry."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as incoming:
        before = os.fstat(incoming.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise EvidenceError('NONREGULAR_OR_LINKED_REPORT')
        raw = incoming.read(before.st_size + 1)
        after = os.fstat(incoming.fileno())
        current = Path(path).lstat()
        identity = lambda value: (value.st_dev, value.st_ino, value.st_mode,
                                  value.st_size, value.st_mtime_ns, value.st_ctime_ns, value.st_nlink)
        if len(raw) != before.st_size or identity(before) != identity(after) or identity(before) != identity(current):
            raise EvidenceError('REPORT_CHANGED')
    return raw


def private_directory(path):
    path = Path(os.path.abspath(path))
    for ancestor in reversed([path, *path.parents]):
        if not ancestor.exists() and not ancestor.is_symlink():
            ancestor.mkdir(mode=0o700, exist_ok=True)
        info = ancestor.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise EvidenceError('UNSAFE_EVIDENCE_DIRECTORY')
    info = path.lstat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise EvidenceError('EVIDENCE_DIRECTORY_NOT_PRIVATE')
    return path


def begin(source, scanner, maximum, limits, unit):
    base = Path(os.environ.get('SKILLSPECTOR_EVIDENCE_ROOT', str(Path.home() / '.local/state/skillspector/evidence')))
    # Refuse before creating anything inside a candidate.
    if Path(os.path.abspath(base)).is_relative_to(Path(source).resolve()):
        raise EvidenceError('EVIDENCE_INSIDE_SOURCE')
    base = private_directory(base)
    bundle = base / unit.removesuffix('.service')
    bundle.mkdir(mode=0o700)  # exclusive: never reuse a previous attempt
    (bundle / 'scanner-output').mkdir(mode=0o700)
    owner = Path(__file__).resolve().parent
    integration = {name: digest((owner / name).read_bytes()) for name in
                   ('skillspector_evidence.py', 'skillspector_snapshot.py', 'skillspector_run.py', 'skillspector_report.py', 'skillspector_findings.py', 'skillspector_runtime.py')}
    executable = Path(scanner).resolve()
    run = {'format': 'skillspector-custody-v1', 'state': 'pending-not-accepted',
           'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
           'source_origin': str(Path(source).resolve()), 'unit': unit,
           'scanner_executable': str(executable),
           'scanner_executable_sha256': digest(executable.read_bytes()) if executable.is_file() else None,
           'integration_sha256': integration, 'maximum_score': int(maximum), 'limits': vars(limits)}
    pin_input = os.environ.get('SKILLSPECTOR_RUNTIME_PIN')
    if pin_input:
        pin = Path(pin_input)
        raw = stable_read(pin)
        write_new(bundle / 'scanner-pin.json', raw)
        run['scanner_pin_sha256'] = digest(raw)
        run['scanner_pin_limit'] = 'Recorded installation pin; not fresh attestation of every engine/dependency byte.'
    write_new(bundle / 'run.json', encoded(run))
    return bundle


def summary(result, source, validator):
    skill = validator.display_path(str(source))
    name = validator.display_path(Path(source).name)
    return f"{result['status']}\t{result['score']}\t{result['severity']}\t{result['issues']}\t{result['suppressed']}\t{name}\t{skill}\t{result['reason']}\n"


def inspect(source, scanner, report, maximum, show, bundle, snapshot):
    """All source/report reading and parsing remains inside the managed job."""
    import skillspector_report as validator
    import skillspector_findings as presentation
    source, bundle = Path(source), Path(bundle)
    if source.resolve() in {Path('/'), Path('/tmp')} or bundle.resolve().is_relative_to(source.resolve()):
        raise EvidenceError('EVIDENCE_INSIDE_SOURCE')
    if Path(report).resolve().is_relative_to(source.resolve()):
        raise EvidenceError('OUTPUT_INSIDE_SOURCE')
    original = snapshot.prepare(source, bundle / 'source')
    # Flush copied source bytes and their directory entries before advertising
    # a manifest. This is custody of the copy, never a write to the original.
    for path in [*(bundle / 'source').rglob('*'), bundle / 'source']:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    manifest_raw = encoded({'format': 'skillspector-source-v1', 'contents': original[0],
                            'original_identity': original[1], 'scanner_mount': '/mnt'})
    manifest_sha = write_new(bundle / 'source-manifest.json', manifest_raw)
    result = subprocess.run(snapshot.command(scanner, bundle / 'source', bundle / 'scanner-output', show),
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=False)
    limit = resource.getrlimit(resource.RLIMIT_FSIZE)[0]
    if limit != resource.RLIM_INFINITY:
        for path in (bundle / 'scanner-output').rglob('*'):
            info = path.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_size >= limit:
                raise EvidenceError('FILE_LIMIT')
    if snapshot.inventory(source) != original or snapshot.inventory(bundle / 'source')[0] != original[0]:
        raise EvidenceError('INPUT_CHANGED')
    raw = stable_read(bundle / 'scanner-output/report.json')
    report_sha = write_new(bundle / 'report.json', raw)
    # Compatibility export for the wrapper's existing temporary report path.
    # It is never reread for the verdict and is not the custody artifact.
    fd = os.open(report, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, 'wb') as exported:
        info = os.fstat(exported.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or (info.st_dev, info.st_ino) in {value[:2] for value in original[1].values()}:
            raise EvidenceError('UNSAFE_EXPORT')
        exported.truncate(0);exported.write(raw);exported.flush();os.fsync(exported.fileno())
    if snapshot.resource_events():
        raise EvidenceError('RESOURCE_LIMIT')
    scanner_exit = result.returncode if result.returncode >= 0 else 128 - result.returncode
    parsed = None
    try:
        parsed = validator.parse_report(raw.decode('utf-8'))
        verdict = validator.verdict(parsed, int(maximum), scanner_exit)
        text = summary(verdict, source, validator)
        code = 0 if verdict['passed'] else 1
    except (ValueError, TypeError, RecursionError):
        verdict = None
        text = 'FAIL\t-\tINVALID\t-\t-\t' + validator.display_path(source.name) + '\t' + validator.display_path(str(source)) + '\tINVALID\n'
        code = 2
    try:
        model, markdown = presentation.build(parsed, verdict, bundle, original[0], stable_read)
        model.update(report_sha256=report_sha, source_manifest_sha256=manifest_sha)
        artifacts = {}
        for name, body in [('findings.json', encoded(model)), ('findings.md', markdown.encode('utf-8'))]:
            artifacts[name] = {'sha256': write_new(bundle / name, body), 'bytes': len(body)}
    except (ValueError, TypeError, RecursionError) as error:
        raise EvidenceError('FINDINGS_PRESENTATION_FAILURE') from error
    if snapshot.inventory(source) != original or snapshot.inventory(bundle / 'source')[0] != original[0]:
        raise EvidenceError('INPUT_CHANGED')
    if snapshot.resource_events():
        raise EvidenceError('RESOURCE_LIMIT')
    worker = {'format': 'skillspector-inspection-v1', 'run_sha256': digest(stable_read(bundle / 'run.json')),
              'source_manifest_sha256': manifest_sha, 'report_sha256': report_sha,
              'report_bytes': len(raw), 'scanner_exit': scanner_exit, 'returncode': code,
              'verdict': verdict, 'summary': text, 'presentation_artifacts': artifacts,
              'presentation_requires_review': model['requires_review']}
    write_new(bundle / 'inspection.json', encoded(worker))
    print(text, end='')
    return code


def finish(bundle, result):
    """A worker OK is provisional until the manager's actual result is known."""
    bundle = Path(bundle)
    import skillspector_findings as presentation
    worker, worker_raw = None, None
    if (bundle / 'inspection.json').exists():
        worker_raw = stable_read(bundle / 'inspection.json')
        worker = json.loads(worker_raw)
        if worker['run_sha256'] != digest(stable_read(bundle / 'run.json')):
            raise EvidenceError('RUN_IDENTITY_CHANGED')
    if result['returncode'] == 0:
        if (not worker or worker.get('returncode') != 0 or worker.get('summary') != result['stdout'] or
                not worker.get('verdict', {}).get('passed') or not result['stopped'] or not result['runtime_removed'] or
                set(worker.get('presentation_artifacts', {})) != {'findings.json', 'findings.md'}):
            raise EvidenceError('INCOMPLETE_ACCEPTANCE_EVIDENCE')
    outcome = presentation.recommendation(result, worker)
    adoption_raw = presentation.adoption_text(outcome, bool(worker and worker.get('presentation_artifacts'))).encode('utf-8')
    adoption_sha = write_new(bundle / 'adoption.md', adoption_raw)
    record = {'format': 'skillspector-decision-v1', 'accepted': result['returncode'] == 0,
              'run_sha256': digest(stable_read(bundle / 'run.json')),
              'inspection_sha256': digest(worker_raw) if worker_raw is not None else None,
              'evidence_state': 'validated-report' if worker else 'partial-or-unvalidated',
              'job': result, 'recommendation': outcome, 'not_installation_approval': True,
              'adoption_sha256': adoption_sha, 'adoption_bytes': len(adoption_raw)}
    write_new(bundle / 'decision.json', encoded(record))
    return {**result, 'evidence': str(bundle), 'recommendation': outcome}


def verify_bundle(bundle, snapshot):
    """Read-only integrity check; hashes are not signatures or safety proof."""
    bundle = Path(bundle)
    if bundle.is_symlink() or stat.S_IMODE(bundle.stat().st_mode) != 0o700 or bundle.stat().st_uid != os.getuid():
        raise EvidenceError('UNSAFE_BUNDLE')
    decision = json.loads(stable_read(bundle / 'decision.json'))
    run_raw = stable_read(bundle / 'run.json')
    if decision['run_sha256'] != digest(run_raw):
        raise EvidenceError('RUN_IDENTITY_CHANGED')
    run = json.loads(run_raw)
    if 'scanner_pin_sha256' in run and run['scanner_pin_sha256'] != digest(stable_read(bundle / 'scanner-pin.json')):
        raise EvidenceError('SCANNER_PIN_CHANGED')
    if 'adoption_sha256' in decision:
        adoption_raw = stable_read(bundle / 'adoption.md')
        if digest(adoption_raw) != decision['adoption_sha256'] or len(adoption_raw) != decision['adoption_bytes']:
            raise EvidenceError('ADOPTION_CHANGED')
    if not decision['inspection_sha256']:
        return {'accepted': False, 'integrity_verified': False, 'state': 'partial-or-unvalidated'}
    worker_raw = stable_read(bundle / 'inspection.json')
    if decision['inspection_sha256'] != digest(worker_raw):
        raise EvidenceError('INSPECTION_CHANGED')
    worker = json.loads(worker_raw)
    if 'adoption_sha256' in decision:
        import skillspector_findings as presentation
        if decision['recommendation'] != presentation.recommendation(decision['job'], worker):
            raise EvidenceError('RECOMMENDATION_CHANGED')
    for name, identity in worker.get('presentation_artifacts', {}).items():
        if name not in {'findings.json', 'findings.md'}:
            raise EvidenceError('UNSAFE_ARTIFACT_NAME')
        body = stable_read(bundle / name)
        if digest(body) != identity['sha256'] or len(body) != identity['bytes']:
            raise EvidenceError('FINDINGS_CHANGED')
    if worker['run_sha256'] != decision['run_sha256']:
        raise EvidenceError('RUN_IDENTITY_CHANGED')
    manifest_raw = stable_read(bundle / 'source-manifest.json')
    if worker['source_manifest_sha256'] != digest(manifest_raw):
        raise EvidenceError('MANIFEST_CHANGED')
    contents = json.loads(manifest_raw)['contents']
    if encoded(snapshot.inventory(bundle / 'source')[0]) != encoded(contents):
        raise EvidenceError('SOURCE_CHANGED')
    raw = stable_read(bundle / 'report.json')
    if worker['report_sha256'] != digest(raw) or worker['report_bytes'] != len(raw):
        raise EvidenceError('REPORT_CHANGED')
    if decision['accepted'] and (worker['returncode'] != 0 or not worker['verdict']['passed'] or
                                 decision['job']['returncode'] != 0 or not decision['job']['stopped'] or
                                 not decision['job']['runtime_removed'] or worker['summary'] != decision['job']['stdout']):
        raise EvidenceError('CONTRADICTORY_ACCEPTANCE')
    return {'accepted': decision['accepted'], 'integrity_verified': True,
            'report_sha256': worker['report_sha256'], 'source_manifest_sha256': worker['source_manifest_sha256']}
