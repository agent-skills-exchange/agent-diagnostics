#!/usr/bin/env python3
"""Baseline-free compatibility entrypoint to the single managed scan pipeline."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillspector_report as reports
import skillspector_snapshot as snapshots
import skillspector_run as managed


def validate_report(report, maximum):
    """Compatibility API, using the canonical strict 2.13.9 report gate."""
    if type(maximum) is not int or not 0 <= maximum <= 100:
        raise ValueError("invalid threshold")
    return reports.verdict(report, maximum, 0)


def check_tree(root):
    snapshots.inventory(Path(root).absolute())


def scan(source, scanner, maximum, timeout, report_path):
    if type(maximum) is not int or not 0 <= maximum <= 100 or timeout <= 0:
        raise ValueError("invalid threshold or timeout")
    limits = managed.Limits(seconds=timeout)
    limits.validate()
    source = Path(source).absolute()
    scanner = Path(scanner)
    if not scanner.is_absolute() or not scanner.is_file() or not os.access(scanner, os.X_OK):
        raise ValueError("scanner must be an approved absolute executable")
    check_tree(source)
    if (source / ".skillspector-baseline.yaml").exists():
        raise ValueError("baseline-free entrypoint refuses a baseline; source unchanged")
    report_path = Path(report_path)
    if report_path.resolve().is_relative_to(source.resolve()):
        raise ValueError("report must be outside the candidate")
    descriptor = os.open(report_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    os.close(descriptor)
    result = managed.run_job(source, scanner, report_path, maximum, limits=limits)
    if not report_path.is_file() or report_path.stat().st_size == 0:
        raise ValueError("managed scan produced no report")
    return {"passed": result["returncode"] == 0 and not result["reason"]
                      and result["stopped"] and result["runtime_removed"],
            "managed": True, "evidence": result.get("evidence"),
            "recommendation": result.get("recommendation")}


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
        print(json.dumps({"passed": False, "error_type": type(error).__name__}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
