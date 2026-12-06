"""Explicit-path submission checks; no endpoint discovery or authority verifier."""
from __future__ import annotations
import ast
import importlib.util
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Any, Tuple
GradeFn = Callable[[Path], Tuple[bool, str]]

def extract_python_source(text: str) -> str:
    """Pull first python fenced block, else whole text if it looks like code."""
    fence = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip() + "\n"
    stripped = text.strip()
    if "def " in stripped:
        return stripped + ("\n" if not stripped.endswith("\n") else "")
    raise ValueError("no python source found in model response")

def validate_deepswe_source(source: str) -> None:
    """Accept only the fixture's side-effect-free one-line function shape."""
    tree = ast.parse(source, filename="mathlib.py", mode="exec")
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise ValueError("submission must contain exactly one function")
    fn = tree.body[0]
    args = fn.args
    annotations = [arg.annotation for arg in args.args]
    if (
        fn.name != "add"
        or fn.decorator_list
        or args.posonlyargs
        or getattr(fn, "type_params", [])
        or args.vararg is not None
        or args.kwarg is not None
        or args.kwonlyargs
        or args.defaults
        or any(value is not None for value in args.kw_defaults)
        or any(arg.type_comment is not None for arg in args.args)
        or fn.type_comment is not None
        or [arg.arg for arg in args.args] != ["a", "b"]
        or not all(
            isinstance(annotation, ast.Name) and annotation.id == "int"
            for annotation in annotations
        )
        or not isinstance(fn.returns, ast.Name)
        or fn.returns.id != "int"
        or len(fn.body) != 1
        or not isinstance(fn.body[0], ast.Return)
    ):
        raise ValueError("submission must be def add(a, b) with one return")
    value = fn.body[0].value
    if not (
        isinstance(value, ast.BinOp)
        and isinstance(value.op, ast.Add)
        and isinstance(value.left, ast.Name)
        and value.left.id == "a"
        and isinstance(value.right, ast.Name)
        and value.right.id == "b"
    ):
        raise ValueError("submission return must be exactly a + b")

def sandboxed_pytest(work: Path, timeout_s: float = 60.0) -> tuple[bool, str]:
    """Grade untrusted output in Bubblewrap with no network and read-only inputs."""
    bwrap = shutil.which("bwrap")
    if not bwrap:
        return False, "bubblewrap unavailable; untrusted grading fails closed"
    prefix = Path(sys.prefix).resolve()
    base_prefix = Path(sys.base_prefix).resolve()
    pytest_spec = importlib.util.find_spec("pytest")
    if pytest_spec is None or pytest_spec.origin is None:
        return False, "pytest unavailable; untrusted grading fails closed"
    pytest_site = Path(pytest_spec.origin).resolve().parents[1]
    command = [
        bwrap,
        "--die-with-parent",
        "--clearenv",
        "--unshare-all",
        "--new-session",
        "--ro-bind",
        "/usr",
        "/usr",
        "--ro-bind-try",
        "/lib",
        "/lib",
        "--ro-bind-try",
        "/lib64",
        "/lib64",
        "--ro-bind",
        str(prefix),
        str(prefix),
        # Virtualenv interpreters can resolve to a base runtime outside their prefix.
        *(["--ro-bind", str(base_prefix), str(base_prefix)] if base_prefix != prefix else []),
        "--ro-bind",
        str(pytest_site),
        str(pytest_site),
        "--ro-bind",
        str(work),
        "/work",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--chdir",
        "/work",
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "PYTHONNOUSERSITE",
        "1",
        "--setenv",
        "PYTHONDONTWRITEBYTECODE",
        "1",
        "--setenv",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD",
        "1",
        str(Path(sys.executable)),
        "-m",
        "pytest",
        "-q",
        "--tb=no",
        "-p",
        "no:cacheprovider",
    ]
    proc = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout_s,
        check=False,
        env={'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1'},
    )
    detail = (proc.stdout or proc.stderr or "").strip().splitlines()
    return proc.returncode == 0, detail[-1] if detail else f"exit={proc.returncode}"

def prepare_deepswe_work(fixture_dir: Path, work: Path) -> None:
    shutil.copy(fixture_dir / "mathlib.py", work / "mathlib.py")
    shutil.copy(fixture_dir / "test_mathlib.py", work / "test_mathlib.py")

def adapter_scripted_gold(fixture_dir: Path, work: Path) -> dict[str, Any]:
    """Apply gold without LLM — plumbing test."""
    t0 = time.time()
    shutil.copy(fixture_dir / "gold_mathlib.py", work / "mathlib.py")
    return {
        "adapter": "scripted_gold",
        "model": None,
        "latency_s": round(time.time() - t0, 3),
        "tokens_in": None,
        "tokens_out": None,
        "detail": "copied gold_mathlib.py",
    }

def grade_deepswe_workdir(
    work: Path,
    run_pytest: GradeFn,
    *,
    untrusted: bool,
    sandbox_timeout_s: float = 60.0,
) -> tuple[bool, str]:
    """Grade live submission: pytest must pass on workdir."""
    if not (work / "mathlib.py").is_file() or not (work / "test_mathlib.py").is_file():
        return False, "missing mathlib.py or test_mathlib.py in work"
    source = (work / "mathlib.py").read_text(encoding="utf-8")
    validate_deepswe_source(source)
    if untrusted:
        return sandboxed_pytest(work, timeout_s=sandbox_timeout_s)
    return run_pytest(work)
