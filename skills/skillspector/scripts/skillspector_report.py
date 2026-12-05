"""Pinned SkillSpector 2.13.9 report shape and existing host risk gate.

Schema validity is separate from coverage acceptance and safety. Item 2 rejects
failed/partial execution and requires review for caveats or declared gaps.
Only fixed, locally generated error output is returned to the shell wrapper.
"""
import json
import math
import os
import stat
import sys

SEVERITIES = frozenset({"NONE", "INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL"})
STATUSES = frozenset({"complete", "complete_with_caveats", "partial", "failed"})


class InvalidReport(ValueError):
    pass


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidReport("duplicate field")
        result[key] = value
    return result


def invalid_constant(_value):
    raise InvalidReport("nonfinite number")


def finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise InvalidReport("nonfinite number")
    return number


def parse_report(text):
    return json.loads(text, object_pairs_hook=unique_fields,
                      parse_constant=invalid_constant, parse_float=finite_float)


def load_report(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r", encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
            raise InvalidReport("missing regular report")
        return parse_report(stream.read())


def require(condition):
    if not condition:
        raise InvalidReport("invalid report schema")


def known(value, choices):
    return type(value) is str and value in choices


def count(value):
    return type(value) is int and value >= 0


def validate_report(report):
    require(type(report) is dict)
    require(type(report.get("execution_successful")) is bool)
    coverage = report.get("analysis_completeness")
    require(type(coverage) is dict)
    require(type(coverage.get("execution_successful")) is bool)
    require(type(coverage.get("is_complete")) is bool)
    require(known(coverage.get("status"), STATUSES))
    require(report["execution_successful"] == coverage["execution_successful"])
    complete_status = coverage["status"] in {"complete", "complete_with_caveats"}
    require(coverage["is_complete"] == complete_status)
    require((coverage["status"] == "failed") == (not coverage["execution_successful"]))
    fields = ("total_components", "scanned_components", "fully_inspected_files",
              "partially_inspected_files", "entirely_uninspected_files")
    require(all(count(coverage.get(key)) for key in fields))
    total, scanned, full, partial, missing = (coverage[key] for key in fields)
    require(total >= 1 and scanned == full and full + partial + missing == total)
    require(not complete_status or (full == total and partial == missing == 0))
    # Collection meaning is checked separately by the item-2 acceptance policy.
    for key in ("ledger_exceptions", "scope_exclusions", "limitations", "analyzer_statuses"):
        require(type(coverage.get(key)) is list)
    assessment = report.get("risk_assessment")
    issues = report.get("issues")
    require(type(assessment) is dict and type(issues) is list)
    score = assessment.get("score")
    require(type(score) is int and 0 <= score <= 100)
    require(known(assessment.get("severity"), SEVERITIES))
    if "max_issue_severity" in assessment:
        require(known(assessment["max_issue_severity"], SEVERITIES))
    for issue in issues:
        require(type(issue) is dict and known(issue.get("severity"), SEVERITIES))
    require(count(report.get("suppressed_count")))
    require(type(report.get("suppressed")) is list)
    return report


def declared_analyzers_complete(rows):
    """Check declared work only; no fixed analyzer inventory or external plan."""
    if not rows:
        return False
    seen = set()
    fields = ("planned_work", "completed", "partial", "skipped", "failed", "unaccounted")
    for row in rows:
        if type(row) is not dict:
            return False
        name = row.get("analyzer_id")
        if type(name) is not str or not name or name in seen:
            return False
        seen.add(name)
        counts = [row.get(key) for key in fields]
        if not all(count(value) for value in counts) or any(counts[2:]):
            return False
        if row.get("status") == "completed" and counts[0] == counts[1]:
            continue
        reason = {"disabled": "disabled_by_configuration",
                  "not_applicable": "no_applicable_files"}.get(row.get("status") if type(row.get("status")) is str else None)
        if reason and not any(counts) and row.get("reason_code") == reason:
            continue
        return False
    return True


def verdict(report, maximum, scanner_exit):
    report = validate_report(report)
    require(type(scanner_exit) is int)
    assessment = report["risk_assessment"]
    issues = report["issues"]
    coverage = report["analysis_completeness"]
    high = sum(issue["severity"] in {"HIGH", "CRITICAL"} for issue in issues)
    reasons = []
    failed = False
    if scanner_exit != 0:
        reasons.append("SCANNER_EXIT"); failed = True
    if not report["execution_successful"] or not coverage["execution_successful"]:
        reasons.append("EXECUTION_FAILED"); failed = True
    if not coverage["is_complete"] or coverage["status"] in {"partial", "failed"}:
        reasons.append("INCOMPLETE"); failed = True
    if coverage["status"] == "complete_with_caveats":
        reasons.append("CAVEATS")
    if any(coverage[key] for key in ("ledger_exceptions", "scope_exclusions", "limitations")):
        reasons.append("DECLARED_GAPS")
    if not declared_analyzers_complete(coverage["analyzer_statuses"]):
        reasons.append("ANALYZER_GAPS")
    if assessment["score"] > maximum or high:
        reasons.append("RISK"); failed = True
    return {"passed": not reasons, "status": "OK" if not reasons else "FAIL" if failed else "REVIEW",
            "reason": ",".join(reasons),
            "score": assessment["score"], "severity": assessment["severity"],
            "issues": len(issues), "suppressed": report["suppressed_count"]}


def display_path(value):
    return "".join(char if char.isprintable() else "?" for char in value)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 4:
        return 2
    path, skill, maximum, scanner_exit = args
    name = display_path(os.path.basename(skill.rstrip("/")))
    skill = display_path(skill)
    try:
        result = verdict(load_report(path), int(maximum), int(scanner_exit))
    except (OSError, ValueError, TypeError, RecursionError):
        print(f"FAIL\t-\tINVALID\t-\t-\t{name}\t{skill}")
        return 2
    print(f"{result['status']}\t{result['score']}\t{result['severity']}\t{result['issues']}\t{result['suppressed']}\t{name}\t{skill}\t{result['reason']}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
