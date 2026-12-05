"""Per-skill managed execution under the declared host-approved limits.

No polling, privilege fallback, global manager changes or automatic limit raises.
Only this invocation's uniquely named transient service may be stopped/reset.
"""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import time
import uuid


@dataclass(frozen=True)
class Limits:
    seconds: float = 120
    memory: int = 1073741824
    cpu: int = 100
    tasks: int = 32
    file_bytes: int = 67108864

    def validate(self):
        caps = Limits()
        for key in ('seconds', 'memory', 'cpu', 'tasks', 'file_bytes'):
            value = getattr(self, key)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 < value <= getattr(caps, key):
                raise ValueError('invalid execution limits')


class Cancelled(Exception):
    pass


def broker_environment():
    runtime = Path('/run/user') / str(os.getuid())
    info = (runtime / 'bus').lstat()
    if info.st_uid != os.getuid() or not stat.S_ISSOCK(info.st_mode):
        raise ValueError('unverified local user bus')
    return {'PATH': '/usr/bin', 'LANG': 'C.UTF-8', 'XDG_RUNTIME_DIR': str(runtime),
            'DBUS_SESSION_BUS_ADDRESS': 'unix:path=' + str(runtime / 'bus')}


def remaining(deadline):
    value = deadline - time.monotonic()
    if value <= 0:
        raise TimeoutError('cleanup deadline')
    return value


def control(arguments, env, deadline):
    return subprocess.run(['/usr/bin/systemctl', '--user', '--no-ask-password', *arguments],
                          env=env, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=remaining(deadline), check=False)


def terminal(unit, env, deadline):
    keys = ('LoadState', 'ActiveState', 'SubState', 'Result', 'ExecMainCode',
            'ExecMainStatus', 'ControlGroup', 'MemoryMax', 'MemorySwapMax',
            'TasksMax', 'CPUQuotaPerSecUSec', 'RuntimeMaxUSec', 'KillMode',
            'OOMPolicy', 'LimitFSIZE')
    result = control(['show', unit, '--property=' + ','.join(keys)], env, deadline)
    data = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
    stopped = data.get('ActiveState') in {'inactive', 'failed'}
    group = data.get('ControlGroup')
    if group:
        events = Path('/sys/fs/cgroup') / group.lstrip('/') / 'cgroup.events'
        try:
            populated = dict(line.split() for line in events.read_text().splitlines())['populated']
            stopped = stopped and populated == '0'
        except FileNotFoundError:
            pass
    return data, stopped


def stop(unit, env, deadline):
    # Force the exact cgroup, not just its launcher or Unix process group.
    control(['kill', '--kill-whom=all', '--signal=KILL', unit], env, deadline)
    control(['stop', unit], env, deadline)


def failure(reason, source):
    def clean(value):
        return ''.join(char if char.isprintable() else '?' for char in str(value))
    return 'FAIL\t-\tEXECUTION\t-\t-\t' + clean(Path(source).name) + '\t' + clean(source) + '\t' + reason + '\n'


def run_job(source, scanner, report, maximum, show=False, limits=Limits(), unit=None):
    limits.validate()
    unit = unit or 'briar-skillspector-' + uuid.uuid4().hex + '.service'
    if not re.fullmatch(r'briar-skillspector-[0-9a-f]{32}\.service', unit):
        raise ValueError('invalid unit identity')
    helper = Path(__file__).resolve().with_name('skillspector_snapshot.py')
    work_root = Path('/run/user') / str(os.getuid()) / unit.removesuffix('.service')
    if work_root.exists() or work_root.is_relative_to(Path(source).resolve()):
        raise ValueError('runtime directory exists or is inside source')
    home = os.environ.get('HOME')
    if not home:
        raise ValueError('missing original HOME')
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import skillspector_evidence as custody
    import skillspector_runtime as runtime_inputs
    runtime_inputs.bindings(scanner, source)
    bundle = custody.begin(source, scanner, maximum, limits, unit)
    try:
        env = broker_environment()
    except (OSError, ValueError):
        result = {'returncode': 1, 'stdout': failure('JOB_START_FAILURE', source),
                  'reason': 'JOB_START_FAILURE', 'unit': unit, 'terminal': {},
                  'stopped': True, 'runtime_removed': True}
        return custody.finish(bundle, result)
    properties = {'RuntimeMaxSec': str(limits.seconds), 'TimeoutStartSec': '10',
                  'TimeoutStopSec': '5', 'KillMode': 'control-group',
                  'SendSIGKILL': 'yes', 'OOMPolicy': 'kill',
                  'MemoryMax': str(limits.memory), 'MemorySwapMax': '0',
                  'CPUQuota': str(limits.cpu) + '%', 'TasksMax': str(limits.tasks),
                  'LimitFSIZE': str(limits.file_bytes), 'LimitCORE': '0',
                  'RuntimeDirectory': unit.removesuffix('.service'),
                  'RuntimeDirectoryMode': '0700', 'RuntimeDirectoryPreserve': 'no'}
    command = ['/usr/bin/systemd-run', '--user', '--quiet', '--wait', '--pipe',
               '--service-type=exec', '--expand-environment=no', '--unit=' + unit]
    command += ['--property=' + key + '=' + value for key, value in properties.items()]
    command += ['/usr/bin/env', '-i', 'PATH=/usr/bin', 'HOME=' + home,
                'PYTHONDONTWRITEBYTECODE=1', 'SKILLSPECTOR_WORK_ROOT=' + str(work_root),
                'SKILLSPECTOR_EVIDENCE_BUNDLE=' + str(bundle),
                '/usr/bin/python3', '-I', '-B', str(helper),
                'gate', str(source), str(scanner), str(report), str(maximum)]
    # Forward only explicit public runtime inputs, never ambient credentials.
    for key in ('SKILLSPECTOR_RUNTIME_ROOTS', 'SKILLSPECTOR_RUNTIME_PIN'):
        if key in os.environ:
            index = command.index('/usr/bin/python3')
            command.insert(index, key + '=' + os.environ[key])
    if show:
        command.append('--show-suppressed')
    deadline = time.monotonic() + limits.seconds
    child, output, reason, code = None, '', None, 1
    previous = {}
    def cancelled(_signum, _frame):
        raise Cancelled()
    try:
        for signum in (signal.SIGTERM, signal.SIGINT):
            previous[signum] = signal.signal(signum, cancelled)
        try:
            child = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, text=True, start_new_session=True)
            output, _ = child.communicate(timeout=remaining(deadline))
            code = child.returncode
        except (subprocess.TimeoutExpired, TimeoutError):
            reason = 'DEADLINE'
        except Cancelled:
            reason = 'CANCELLED'
        except (OSError, subprocess.SubprocessError):
            reason = 'JOB_START_FAILURE'
        cleanup_deadline = time.monotonic() + 10
        # A second signal must not interrupt already-started containment cleanup.
        for signum in previous:
            signal.signal(signum, signal.SIG_IGN)
        try:
            if reason:
                stop(unit, env, cleanup_deadline)
                if child is not None:
                    if child.poll() is None:
                        child.kill()
                    child.communicate(timeout=remaining(cleanup_deadline))
            data, stopped = terminal(unit, env, cleanup_deadline)
            if not stopped or work_root.exists():
                stop(unit, env, cleanup_deadline)
                data, stopped = terminal(unit, env, cleanup_deadline)
            if not stopped or work_root.exists():
                reason = 'CLEANUP_UNCONFIRMED'
            elif data.get('Result') == 'oom-kill':
                reason = 'MEMORY_LIMIT'
            elif data.get('Result') == 'timeout':
                reason = reason or 'DEADLINE'
            elif data.get('Result') not in {None, 'success', 'exit-code'}:
                reason = reason or 'RESOURCE_OR_JOB_FAILURE'
            if not reason and (code not in {0, 1, 2} or not output.startswith(('OK\t', 'FAIL\t', 'REVIEW\t'))):
                reason = 'JOB_FAILURE'
            if not reason and code == 0 and not output.startswith('OK\t'):
                reason = 'JOB_FAILURE'
            if not reason and code != 0 and output.startswith('OK\t'):
                reason = 'RESOURCE_OR_JOB_FAILURE'
            if stopped and data.get('LoadState') != 'not-found':
                control(['reset-failed', unit], env, cleanup_deadline)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError, TimeoutError):
            reason = 'CLEANUP_UNCONFIRMED'
            data, stopped = {}, False
        result = {'returncode': 1 if reason else code,
                  'stdout': failure(reason, source) if reason else output,
                  'reason': reason, 'unit': unit, 'terminal': data, 'stopped': stopped,
                  'runtime_removed': not work_root.exists()}
        try:
            return custody.finish(bundle, result)
        except (OSError, ValueError, KeyError):
            return {**result, 'returncode': 1, 'stdout': failure('EVIDENCE_FAILURE', source),
                    'reason': 'EVIDENCE_FAILURE', 'evidence': str(bundle)}
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def main(args, *, limits=Limits(), unit=None):
    if len(args) not in {4, 5} or (len(args) == 5 and args[4] != '--show-suppressed'):
        return 2
    try:
        result = run_job(*args[:4], show=len(args) == 5, limits=limits, unit=unit)
    except (OSError, ValueError):
        sys.stdout.write(failure('JOB_START_FAILURE', args[0]))
        return 1
    if result['reason']:
        print('skillspector-run: ' + result['reason'] + '; unit=' + result['unit'] +
              '; cleanup=' + ('stopped' if result['stopped'] else 'unconfirmed'), file=sys.stderr)
    if result.get('evidence'):
        print('skillspector evidence: ' + result['evidence'], file=sys.stderr)
    if result.get('recommendation'):
        print('skillspector recommendation: ' + result['recommendation'] +
              '; read ' + result['evidence'] + '/adoption.md', file=sys.stderr)
    sys.stdout.write(result['stdout'])
    return result['returncode']


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
