"""Explicit, narrowly validated read-only runtime mounts; not install approval."""
import json
import os
from pathlib import Path
import stat


def bindings(scanner, source):
    scanner = Path(scanner).resolve(strict=True)
    source = Path(source).resolve(strict=True)
    if not scanner.is_file():
        raise ValueError('NONREGULAR_SCANNER')
    supplied = os.environ.get('SKILLSPECTOR_RUNTIME_ROOTS')
    if supplied is None:
        return [scanner]
    values = json.loads(supplied)
    if not isinstance(values, list) or not values or any(not isinstance(x, str) for x in values):
        raise ValueError('INVALID_RUNTIME_ROOTS')
    # Only the scanner's dedicated virtual environment and its actual Python
    # installation can supplement the scanner file. Never mount arbitrary host
    # directories merely because a caller listed them as dependencies.
    allowed = {scanner}
    environment = scanner.parent.parent
    config = environment / 'pyvenv.cfg'
    if scanner.parent.name == 'bin' and config.is_file() and not config.is_symlink():
        allowed.add(environment)
        with scanner.open('rb') as incoming:
            line = incoming.readline().decode('utf-8').strip()
        if not line.startswith('#!'):
            raise ValueError('MISSING_RUNTIME_INTERPRETER')
        command = line[2:].split()
        if len(command) != 1 or not Path(command[0]).is_absolute():
            raise ValueError('AMBIGUOUS_RUNTIME_INTERPRETER')
        interpreter = Path(command[0]).resolve(strict=True)
        if interpreter.parent.name != 'bin' or not interpreter.is_file():
            raise ValueError('INVALID_RUNTIME_INTERPRETER')
        allowed.add(interpreter.parent.parent)
    roots = []
    home = Path.home().resolve()
    for value in values:
        path = Path(value)
        if not path.is_absolute() or path != path.resolve(strict=True):
            raise ValueError('NONCANONICAL_RUNTIME_ROOT')
        info = path.lstat()
        if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
            raise ValueError('SPECIAL_RUNTIME_ROOT')
        if info.st_uid not in {0, os.getuid()} or info.st_mode & 0o022:
            raise ValueError('UNTRUSTED_RUNTIME_ROOT')
        if path not in allowed or path in {Path('/'), Path('/usr'), Path('/lib'), Path('/lib64')}:
            raise ValueError('UNDECLARED_RUNTIME_ROOT')
        if home.is_relative_to(path) or source.is_relative_to(path) or path.is_relative_to(source):
            raise ValueError('PRIVATE_OR_SOURCE_RUNTIME_ROOT')
        if path not in roots:
            roots.append(path)
    if not any(scanner == root or scanner.is_relative_to(root) for root in roots):
        raise ValueError('SCANNER_NOT_MOUNTED')
    return roots
