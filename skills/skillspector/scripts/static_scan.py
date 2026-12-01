#!/usr/bin/env python3
"""Static-scan adapter. No source cleanup, baseline generation or LLM calls."""
import argparse
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile


def validate_report(report, maximum):
    if not isinstance(report, dict):
        raise ValueError("report must be an object")
    coverage = report.get("analysis_completeness")
    if report.get("execution_successful") is not True or not isinstance(coverage, dict):
        raise ValueError("missing or failed execution evidence")
    if coverage.get("execution_successful") is not True or coverage.get("is_complete") is not True:
        raise ValueError("incomplete analysis")
    total = coverage.get("total_components")
    scanned = coverage.get("scanned_components")
    if type(total) is not int or type(scanned) is not int or total < 1 or scanned != total:
        raise ValueError("invalid or incomplete component coverage")
    assessment = report.get("risk_assessment")
    issues = report.get("issues")
    if not isinstance(assessment, dict) or not isinstance(issues, list):
        raise ValueError("missing risk_assessment or issues")
    score = assessment.get("score")
    if type(score) is not int or not 0 <= score <= 100:
        raise ValueError("invalid score")
    severities = {"NONE", "INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL"}
    blocked = 0
    for issue in issues:
        if not isinstance(issue, dict) or issue.get("severity") not in severities:
            raise ValueError("invalid finding severity")
        blocked += issue["severity"] in {"HIGH", "CRITICAL"}
    return {"passed": score <= maximum and blocked == 0, "analysis_complete": True,
            "score": score, "issues": len(issues), "blocking_issues": blocked}


def check_tree(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("target must be a real directory")
    for item in [root, *root.rglob("*")]:
        mode = item.lstat().st_mode
        if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
            raise ValueError("symlink or special file in candidate")
        if item.name == "__pycache__" or item.suffix in {".pyc", ".pyo"}:
            raise ValueError("bytecode in candidate; source left unchanged")
    entry = root / "SKILL.md"
    if not entry.is_file() or entry.is_symlink():
        raise ValueError("missing regular SKILL.md")


def scan(source, scanner, maximum, timeout, report_path):
    if not 0 <= maximum <= 100 or timeout <= 0:
        raise ValueError("invalid threshold or timeout")
    source = Path(source).absolute()
    scanner = Path(scanner)
    if not scanner.is_absolute() or not scanner.is_file() or not os.access(scanner, os.X_OK):
        raise ValueError("scanner must be an approved absolute executable")
    check_tree(source)
    if Path(report_path).resolve().is_relative_to(source.resolve()):
        raise ValueError("report must be outside the candidate")
    # Reserve a private destination before launching; never overwrite a report.
    descriptor = os.open(report_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "wb") as saved, tempfile.TemporaryDirectory(prefix="skill-static-") as work:
        snapshot = Path(work) / "candidate"
        shutil.copytree(source, snapshot, symlinks=True)
        check_tree(snapshot)
        output = Path(work) / "report.json"
        result = subprocess.run(
            [str(scanner), "scan", str(snapshot), "--no-llm", "--format", "json", "--output", str(output)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=timeout, check=False, shell=False, cwd=work,
        )
        if output.is_symlink() or not output.is_file():
            raise ValueError("scanner produced no regular report")
        # Raw content stays in an explicitly selected, mode-0600 private artifact.
        with output.open("rb") as incoming:
            shutil.copyfileobj(incoming, saved)
        saved.flush()
        with output.open(encoding="utf-8") as incoming:
            report = json.load(incoming)
        verdict = validate_report(report, maximum)
        verdict["scanner_exit"] = result.returncode
        verdict["passed"] = verdict["passed"] and result.returncode == 0
        return verdict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("--scanner", required=True)
    parser.add_argument("--max-score", required=True, type=int)
    parser.add_argument("--timeout-seconds", required=True, type=float)
    parser.add_argument("--report", required=True, help="new private report path; never overwritten")
    args = parser.parse_args()
    try:
        result = scan(args.source, args.scanner, args.max_score, args.timeout_seconds, args.report)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        # Never include candidate text, external diagnostics or private paths.
        print(json.dumps({"passed": False, "error_type": type(error).__name__}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
