"""Source-preserving scan snapshots. Read-only mounts are not full isolation.

Selective reuse: bytecode/link/special-file rejection from the retained
scanner-split-draft-15 check_tree, whose GPLv3 source/licence remain preserved.
No experimental engine, independent work plan or analyzer inventory is used.
"""
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import resource


class InputRejected(ValueError):
    pass


def identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns, info.st_nlink)


def inventory(source, destination=None):
    """Walk using no-follow directory descriptors; fail on observed changes."""
    contents, identities = {}, {}

    def walk(fd, relative, dest):
        before = os.fstat(fd)
        identities[relative] = identity(before)
        contents[relative] = ("directory", stat.S_IMODE(before.st_mode))
        with os.scandir(fd) as entries:
            names = sorted(entry.name for entry in entries)
        for name in names:
            if name == "__pycache__" or Path(name).suffix in {".pyc", ".pyo"}:
                raise InputRejected("BYTECODE: source left unchanged")
            key = relative + "/" + name if relative else name
            observed = os.stat(name, dir_fd=fd, follow_symlinks=False)
            mode = observed.st_mode
            if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise InputRejected("UNSAFE_ENTRY: link or special file; source left unchanged")
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            if stat.S_ISDIR(mode):
                flags |= os.O_DIRECTORY
            child = os.open(name, flags, dir_fd=fd)
            try:
                if identity(os.fstat(child)) != identity(observed):
                    raise InputRejected("INPUT_CHANGED")
                target = dest / name if dest is not None else None
                if stat.S_ISDIR(mode):
                    if target is not None:
                        target.mkdir(mode=0o700)
                    walk(child, key, target)
                    if target is not None:
                        target.chmod(stat.S_IMODE(mode))
                else:
                    digest = hashlib.sha256()
                    output = target.open("xb") if target is not None else None
                    try:
                        while True:
                            block = os.read(child, 1024 * 1024)
                            if not block:
                                break
                            digest.update(block)
                            if output is not None:
                                output.write(block)
                    finally:
                        if output is not None:
                            output.close()
                    if target is not None:
                        target.chmod(stat.S_IMODE(mode))
                    contents[key] = ("file", stat.S_IMODE(mode), digest.hexdigest())
                    identities[key] = identity(observed)
                if identity(os.fstat(child)) != identity(observed):
                    raise InputRejected("INPUT_CHANGED")
                if identity(os.stat(name, dir_fd=fd, follow_symlinks=False)) != identity(observed):
                    raise InputRejected("INPUT_CHANGED")
            finally:
                os.close(child)
        if identity(os.fstat(fd)) != identity(before):
            raise InputRejected("INPUT_CHANGED")

    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        walk(fd, "", destination)
        if destination is not None:
            destination.chmod(stat.S_IMODE(os.fstat(fd).st_mode))
    finally:
        os.close(fd)
    if contents.get("SKILL.md", (None,))[0] != "file":
        raise InputRejected("MISSING_SKILL")
    return contents, identities


def prepare(source, snapshot):
    snapshot.mkdir(mode=0o700)
    original = inventory(source, snapshot)
    if inventory(source) != original or inventory(snapshot)[0] != original[0]:
        raise InputRejected("INPUT_CHANGED")
    return original


def command(scanner, snapshot, output, show_suppressed):
    # One namespace performs the read-only mount, not a nested test sandbox.
    # Expose only runtime files and the snapshot, never the source/home tree.
    # The outer managed job owns deadlines/resources, including preparation
    # and report validation; do not introduce a second competing timer here.
    scanner = Path(scanner).resolve(strict=True)
    args = [str(scanner), "scan", "/mnt", "--no-llm",
            "--fail-on-incomplete", "--format", "json", "--output", "/var/tmp/report.json"]
    if (snapshot / ".skillspector-baseline.yaml").is_file():
        args += ["--baseline", "/mnt/.skillspector-baseline.yaml"]
    if show_suppressed:
        args.append("--show-suppressed")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import skillspector_runtime
    runtime = []
    for path in skillspector_runtime.bindings(scanner, snapshot):
        runtime += ["--ro-bind", str(path), str(path)]
    return ["/usr/bin/bwrap", "--die-with-parent", "--new-session",
            "--unshare-all", "--cap-drop", "ALL",
            "--ro-bind", "/usr", "/usr", "--ro-bind", "/lib", "/lib",
            "--ro-bind", "/lib64", "/lib64", *runtime, "--tmpfs", "/tmp",
            "--ro-bind", str(snapshot), "/mnt", "--bind", str(output), "/var/tmp",
            "--proc", "/proc", "--dev", "/dev", "--chdir", "/mnt",
            "--clearenv", "--setenv", "PATH", "/usr/bin",
            "--setenv", "HOME", os.environ['HOME'],
            "--setenv", "LANG", "C.UTF-8", "--setenv", "LC_ALL", "C.UTF-8",
            "--setenv", "TMPDIR", "/tmp", "--setenv", "XDG_CACHE_HOME", "/tmp/cache",
            "--setenv", "PYTHONDONTWRITEBYTECODE", "1", *args]


def scan(source, scanner, report, show_suppressed=False, temporary_parent='/tmp'):
    source = Path(source)
    # Never create temporary output inside the candidate, even if TMPDIR points
    # there. The broad / and /tmp targets cannot satisfy that invariant.
    if source.resolve() in {Path('/'), Path('/tmp')}:
        raise InputRejected("BROAD_SOURCE")
    if Path(report).resolve().is_relative_to(source.resolve()):
        raise InputRejected("OUTPUT_INSIDE_SOURCE")
    if Path(temporary_parent).resolve().is_relative_to(source.resolve()):
        raise InputRejected('TEMPORARY_INSIDE_SOURCE')
    with tempfile.TemporaryDirectory(prefix="skillspector-snapshot-", dir=temporary_parent) as temporary:
        root = Path(temporary)
        snapshot, output = root / "candidate", root / "output"
        output.mkdir(mode=0o700)
        original = prepare(source, snapshot)
        result = subprocess.run(command(scanner, snapshot, output, show_suppressed),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=False)
        file_limit = resource.getrlimit(resource.RLIMIT_FSIZE)[0]
        if file_limit != resource.RLIM_INFINITY:
            for path in output.rglob('*'):
                info = path.lstat()
                if stat.S_ISREG(info.st_mode) and info.st_size >= file_limit:
                    raise InputRejected('FILE_LIMIT')
        if inventory(source) != original or inventory(snapshot)[0] != original[0]:
            raise InputRejected("INPUT_CHANGED")
        # Report-custody hardening is item 5; do not follow a scanner-made link.
        fd = os.open(output / "report.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as incoming:
            if not stat.S_ISREG(os.fstat(incoming.fileno()).st_mode):
                raise InputRejected("INVALID_REPORT")
            saved_fd = os.open(report, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            with os.fdopen(saved_fd, "wb") as saved:
                info = os.fstat(saved.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise InputRejected("INVALID_OUTPUT")
                if (info.st_dev, info.st_ino) in {value[:2] for value in original[1].values()}:
                    raise InputRejected("OUTPUT_IS_SOURCE")
                saved.truncate(0)
                shutil.copyfileobj(incoming, saved)
        return result.returncode if result.returncode >= 0 else 128 - result.returncode


def main(args):
    try:
        if len(args) in {5, 6} and args[0] == 'gate':
            if len(args) == 6 and args[5] != '--show-suppressed':
                raise InputRejected('INVALID_ARGUMENTS')
            # -I disables ambient imports; add only this trusted module owner.
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import skillspector_evidence
            temporary_parent = os.environ.get('SKILLSPECTOR_WORK_ROOT')
            if not temporary_parent:
                raise InputRejected('MANAGED_JOB_REQUIRED')
            bundle = os.environ.get('SKILLSPECTOR_EVIDENCE_BUNDLE')
            if not bundle:
                raise InputRejected('EVIDENCE_REQUIRED')
            try:
                return skillspector_evidence.inspect(args[1], args[2], args[3], args[4],
                                                     len(args) == 6, bundle, sys.modules[__name__])
            except skillspector_evidence.EvidenceError as error:
                print('skillspector-evidence: ' + str(error), file=sys.stderr)
                gate_failure(args[1], str(error))
                return 2
        if len(args) == 2 and args[0] == "check":
            inventory(args[1])
            return 0
        if len(args) in {4, 5} and args[0] == "scan":
            if len(args) == 5 and args[4] != "--show-suppressed":
                raise InputRejected("INVALID_ARGUMENTS")
            return scan(args[1], args[2], args[3], len(args) == 5)
        raise InputRejected("INVALID_ARGUMENTS")
    except InputRejected as error:
        print("skillspector-snapshot: " + str(error), file=sys.stderr)
        if args and args[0] == 'gate':
            gate_failure(args[1], str(error).split(':')[0])
        return 2
    except (OSError, ValueError):
        print("skillspector-snapshot: INPUT_OR_SCAN_FAILURE; no acceptance", file=sys.stderr)
        if args and args[0] == 'gate':
            gate_failure(args[1], 'INPUT_OR_SCAN_FAILURE')
        return 2


def resource_events():
    """Detect cgroup pressure/fork-denial even when a scanner catches failure."""
    rows = Path('/proc/self/cgroup').read_text().splitlines()
    relative = next(row[3:] for row in rows if row.startswith('0::'))
    root = Path('/sys/fs/cgroup') / relative.lstrip('/')
    memory = dict(row.split() for row in (root / 'memory.events').read_text().splitlines())
    tasks = dict(row.split() for row in (root / 'pids.events').read_text().splitlines())
    return any(int(memory.get(key, '0')) for key in ('max', 'oom', 'oom_kill')) or int(tasks.get('max', '0')) > 0


def gate_failure(source, reason):
    clean = lambda text: ''.join(char if char.isprintable() else '?' for char in str(text))
    print('FAIL\t-\tEXECUTION\t-\t-\t' + clean(Path(source).name) + '\t' + clean(source) + '\t' + reason)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
