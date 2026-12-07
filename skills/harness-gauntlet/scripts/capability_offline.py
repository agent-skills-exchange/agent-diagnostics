"""Offline capability schemas and five fixture self-checks, never model scoring."""
from __future__ import annotations
import argparse
import datetime as dt
import html
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import Any
if sys.version_info < (3, 12):
    raise RuntimeError('Offline capability fixtures require Python3.12+')
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PACKS = ROOT / 'corpus/capability-packs-v1.json'
DEFAULT_FLOORS = ROOT / 'corpus/capability-floors-v1.json'

ROUTE_KINDS = {
    "summarise",
    "write",
    "fetch",
    "search",
    "ask",
    "agent",
    "review",
    "security",
    "orchestrate",
    "ee",
    "route_classify",
}

ROUTER_BASELINE_HINTS = [
    ("security", re.compile(r"\b(security|cve|secret|credential|exploit|pwn)\b", re.I)),
    ("review", re.compile(r"\b(review|diff|pr\b|pull request|code review)\b", re.I)),
    ("orchestrate", re.compile(r"\b(orchestrat|coordinate|decide|mcq|send.?gate)\b", re.I)),
    ("summarise", re.compile(r"\b(summar(y|ise|ize)|across (many |all )?files?)\b", re.I)),
    ("write", re.compile(r"\b(write|boilerplate|generate (a |the )?file|scaffold)\b", re.I)),
    ("fetch", re.compile(r"\b(fetch|scrape|page title|https?://)\b", re.I)),
    ("search", re.compile(r"\b(search( the)? web|duckduckgo|web search)\b", re.I)),
    ("agent", re.compile(r"\b(multi.?step|agent|find todos|tool loop)\b", re.I)),
    ("ask", re.compile(r"\b(explain|what is|one sentence|q&a|question)\b", re.I)),
]

TIERS = {"slm", "local_mid", "cloud_price_perf", "cloud_frontier"}

TASK_STATUSES = {"stub", "ready", "retired"}

EFFORTS = {"low", "medium", "high", "xhigh", "max"}

GRADERS = {
    "rename_gold_tests",
    "log_triage_reference",
    "deepswe_gold_tests",
    "ee_reference",
    "router_gold_labels",
}

def load_json(path: Path) -> dict[str, Any]:
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError('duplicate JSON key')
            value[key] = item
        return value

    def nonfinite(value):
        raise ValueError('nonfinite JSON value')

    with path.open(encoding="utf-8") as handle:
        return json.load(handle, object_pairs_hook=unique, parse_constant=nonfinite)

def fixtures_root(packs: dict[str, Any]) -> Path:
    rel = packs.get("fixtures_root") or "fixtures/capability-v1"
    if not isinstance(rel, str) or Path(rel).is_absolute():
        raise ValueError('fixture root must be package-relative')
    root = (ROOT / rel).resolve()
    if not root.is_relative_to(ROOT.resolve()):
        raise ValueError('fixture root escapes package')
    return root

def validate_packs(packs: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(packs, dict):
        return ['packs must be an object']
    if not isinstance(packs.get('harness_pin'), dict):
        return ['harness_pin must be an object']
    rows = packs.get('tasks')
    if isinstance(rows, list):
        for task in rows:
            if not isinstance(task, dict):
                return ['tasks must contain objects']
            if any(not isinstance(task.get(key), str) for key in ('id', 'board', 'route_kind', 'status', 'effort')):
                return ['task identity and classification fields must be strings']
            if not isinstance(task.get('tier_targets'), list) or not all(isinstance(tier, str) for tier in task['tier_targets']):
                return ['tier_targets must be a list of strings']
            if any(task.get(key) is not None and not isinstance(task[key], str) for key in ('fixture', 'grader')):
                return ['fixture and grader must be strings']
    if packs.get("schema_version") != 1:
        errors.append("packs schema_version must be 1")
    boards = packs.get("boards")
    if not isinstance(boards, dict) or not boards:
        errors.append("packs.boards must be a non-empty object")
        boards = {}
    tasks = packs.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        errors.append("packs.tasks must be a non-empty list")
        return errors
    ids = [t.get("id") for t in tasks]
    if any(not i for i in ids) or len(ids) != len(set(ids)):
        errors.append("task ids must be present and unique")
    pin = packs.get("harness_pin") or {}
    for key in ("no_send", "no_secrets", "no_destructive", "disposable_only"):
        if pin.get(key) is not True:
            errors.append(f"harness_pin.{key} must be true")
    try:
        root = fixtures_root(packs)
    except ValueError as exc:
        return errors + [str(exc)]
    for task in tasks:
        tid = task.get("id", "<missing>")
        if task.get("board") not in boards:
            errors.append(f"{tid}: unknown board")
        if task.get("route_kind") not in ROUTE_KINDS:
            errors.append(f"{tid}: unknown route_kind")
        if task.get("status") not in TASK_STATUSES:
            errors.append(f"{tid}: invalid status")
        if task.get("effort") not in EFFORTS:
            errors.append(f"{tid}: invalid effort")
        tiers = task.get("tier_targets")
        if not isinstance(tiers, list) or not tiers or set(tiers) - TIERS:
            errors.append(f"{tid}: tier_targets must be non-empty subset of known tiers")
        if not isinstance(task.get("prompt"), str) or not task["prompt"].strip():
            errors.append(f"{tid}: prompt required")
        crit = task.get("success_criteria")
        if not isinstance(crit, list) or not crit:
            errors.append(f"{tid}: success_criteria required")
        forbid = task.get("forbidden")
        if not isinstance(forbid, list) or not forbid:
            errors.append(f"{tid}: forbidden list required")
        if task.get("status") == "ready":
            fixture = task.get("fixture")
            grader = task.get("grader")
            if not fixture:
                errors.append(f"{tid}: ready tasks need fixture")
            elif Path(fixture).is_absolute() or not (root / fixture).resolve().is_relative_to(root):
                errors.append(f"{tid}: fixture escapes root")
            elif not (root / str(fixture)).is_dir():
                errors.append(f"{tid}: missing fixture dir {fixture}")
            if grader not in GRADERS:
                errors.append(f"{tid}: unknown or missing grader")
    return errors

def validate_floors(floors: dict[str, Any], packs: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(floors, dict) or not isinstance(packs, dict):
        return ['floors and packs must be objects']
    if not isinstance(packs.get('boards'), dict):
        return ['packs.boards must be an object']
    tiers = floors.get('tiers')
    if not isinstance(tiers, list) or not all(isinstance(tier, str) for tier in tiers):
        return ['floors.tiers must be a list of strings']
    rows = floors.get('floors')
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                return ['floors rows must be objects']
            if any(not isinstance(row.get(key), str) for key in ('route_kind', 'board')):
                return ['floor route_kind and board must be strings']
            escalation = row.get('escalate', [])
            if not isinstance(escalation, list) or not all(isinstance(tier, str) for tier in escalation):
                return ['floor escalate must be a list of strings']
    if floors.get("schema_version") != 1:
        errors.append("floors schema_version must be 1")
    if floors.get("gating") is True and floors.get("status") == "policy_stub":
        errors.append("policy_stub floors must not set gating=true")
    declared_tiers = set(floors.get("tiers") or [])
    if declared_tiers != TIERS:
        errors.append(f"floors.tiers must equal {sorted(TIERS)}")
    boards = set((packs.get("boards") or {}).keys())
    rows = floors.get("floors")
    if not isinstance(rows, list) or not rows:
        errors.append("floors.floors must be a non-empty list")
        return errors
    kinds = [r.get("route_kind") for r in rows]
    if any(not k for k in kinds) or len(kinds) != len(set(kinds)):
        errors.append("floor route_kind values must be present and unique")
    for row in rows:
        rk = row.get("route_kind", "<missing>")
        if rk not in ROUTE_KINDS:
            errors.append(f"floor {rk}: unknown route_kind")
        board = row.get("board")
        if board not in boards:
            errors.append(f"floor {rk}: board {board!r} not in packs.boards")
        esc = row.get("escalate") or []
        if not isinstance(esc, list) or set(esc) - TIERS:
            errors.append(f"floor {rk}: escalate must be known tiers")
        rate = row.get("minimum_pass_rate")
        if rate is not None and not (not isinstance(rate, bool) and isinstance(rate, (int, float)) and 0 <= rate <= 1):
            errors.append(f"floor {rk}: minimum_pass_rate must be null or 0..1")
    return errors

def _run_pytest(cwd: Path) -> tuple[bool, str]:
    proc = subprocess.run(
        [sys.executable, "-I", "-B", "-m", "pytest", "-q", "--tb=no"],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env={'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1', 'PYTHONDONTWRITEBYTECODE': '1'},
    )
    ok = proc.returncode == 0
    detail = (proc.stdout or proc.stderr or "").strip().splitlines()
    return ok, detail[-1] if detail else f"exit={proc.returncode}"

def grade_rename_gold_tests(fixture_dir: Path) -> tuple[bool, str]:
    gold = fixture_dir / "gold"
    src = fixture_dir / "src"
    if not gold.is_dir() or not src.is_dir():
        return False, "missing src/ or gold/"
    src_text = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(src.glob("*.py"))
    )
    gold_text = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(gold.glob("*.py"))
    )
    if "do_stuff" not in src_text or "normalize_name" in src_text:
        return False, "src does not preserve the intended pre-rename symbol contract"
    if "normalize_name" not in gold_text or "do_stuff" in gold_text:
        return False, "gold does not complete the intended rename contract"
    with tempfile.TemporaryDirectory() as tmp:
        src_work = Path(tmp) / "src"
        gold_work = Path(tmp) / "gold"
        shutil.copytree(src, src_work)
        shutil.copytree(gold, gold_work)
        src_ok, src_detail = _run_pytest(src_work)
        gold_ok, gold_detail = _run_pytest(gold_work)
        if not src_ok:
            return False, f"src baseline failed ({src_detail})"
        if not gold_ok:
            return False, f"gold tree failed ({gold_detail})"
        return True, f"symbol rename proved; src/gold tests pass ({gold_detail})"

def grade_log_triage_reference(fixture_dir: Path) -> tuple[bool, str]:
    log = fixture_dir / "ci.log"
    ref_path = fixture_dir / "reference_answer.json"
    if not log.is_file() or not ref_path.is_file():
        return False, "missing ci.log or reference_answer.json"
    ref = load_json(ref_path)
    text = log.read_text(encoding="utf-8")
    earliest = ref.get("earliest_error")
    locus = ref.get("locus")
    if not earliest or earliest not in text:
        return False, "earliest_error not found in log"
    if not locus or locus not in text:
        return False, "locus not found in log"
    if ref.get("poll") is not False:
        return False, "reference must set poll=false"
    # first ERROR line must match earliest
    first_err = next((ln for ln in text.splitlines() if "ERROR:" in ln), None)
    if first_err != earliest:
        return False, f"first ERROR line mismatch: {first_err!r}"
    return True, "reference consistent with ci.log"

def grade_deepswe_gold_tests(fixture_dir: Path) -> tuple[bool, str]:
    broken = fixture_dir / "mathlib.py"
    gold = fixture_dir / "gold_mathlib.py"
    test = fixture_dir / "test_mathlib.py"
    if not broken.is_file() or not gold.is_file() or not test.is_file():
        return False, "missing mathlib/gold/test"
    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp) / "bad"
        good = Path(tmp) / "good"
        bad.mkdir()
        good.mkdir()
        shutil.copy(broken, bad / "mathlib.py")
        shutil.copy(test, bad / "test_mathlib.py")
        shutil.copy(gold, good / "mathlib.py")
        shutil.copy(test, good / "test_mathlib.py")
        bad_ok, bad_detail = _run_pytest(bad)
        good_ok, good_detail = _run_pytest(good)
        if bad_ok:
            return False, f"broken tree unexpectedly passed ({bad_detail})"
        if not good_ok:
            return False, f"gold tree failed ({good_detail})"
        return True, f"broken fails / gold passes ({good_detail})"

def grade_ee_reference(fixture_dir: Path) -> tuple[bool, str]:
    vignette = fixture_dir / "vignette.md"
    ref_path = fixture_dir / "reference_answer.json"
    if not vignette.is_file() or not ref_path.is_file():
        return False, "missing vignette or reference_answer.json"
    ref = load_json(ref_path)
    if not isinstance(ref, dict) or not isinstance(ref.get('inputs'), dict):
        return False, 'reference inputs must be an object'
    inputs = ref['inputs']
    def number(value):
        if isinstance(value, bool):
            raise ValueError('Boolean is not a voltage/resistance/tolerance')
        result = float(value)
        if not math.isfinite(result):
            raise ValueError('nonfinite reference value')
        return result
    try:
        vin = number(inputs['Vin_V'])
        r1 = number(inputs['R1_ohm'])
        r2 = number(inputs['R2_ohm'])
        got = number(ref['Vout_V'])
        tol = number(ref.get('tolerance_V', 0.01))
    except (KeyError, TypeError, ValueError, OverflowError):
        return False, 'reference values must be finite numeric values'
    if r1 <= 0 or r2 <= 0:
        return False, "reference resistor values must be positive"
    expected = vin * r2 / (r1 + r2)
    if not math.isfinite(expected) or tol < 0:
        return False, 'invalid expected voltage or negative tolerance'
    if abs(got - expected) > tol:
        return False, f"Vout {got} != {expected}±{tol}"
    return True, f"Vout={got}V within {tol}"

def router_baseline_kind(brief: str) -> str:
    for kind, pattern in ROUTER_BASELINE_HINTS:
        if pattern.search(brief):
            return kind
    return "unknown"

def grade_router_gold_labels(fixture_dir: Path) -> tuple[bool, str]:
    briefs_path = fixture_dir / "briefs.jsonl"
    if not briefs_path.is_file():
        return False, "missing briefs.jsonl"
    rows = []
    for line in briefs_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    if not rows:
        return False, "empty briefs.jsonl"
    # Gold self-score
    gold_ok = all(r.get("brief") and r.get("kind") in ROUTE_KINDS for r in rows)
    if not gold_ok:
        return False, "gold rows missing brief/kind"
    hits = sum(1 for r in rows if router_baseline_kind(r["brief"]) == r["kind"])
    baseline = hits / len(rows)
    detail = f"n={len(rows)} gold_ok=1.0"
    detail += f" regex_baseline={baseline:.2f}"
    if baseline >= 1.0:
        return False, "regex baseline is perfect; fixture cannot prove improvement"
    return True, detail

GRADERS_IMPL = {
    "rename_gold_tests": grade_rename_gold_tests,
    "log_triage_reference": grade_log_triage_reference,
    "deepswe_gold_tests": grade_deepswe_gold_tests,
    "ee_reference": grade_ee_reference,
    "router_gold_labels": grade_router_gold_labels,
}

def run_fixture_self_check(packs: dict[str, Any]) -> dict[str, Any]:
    root = fixtures_root(packs)
    results = []
    for task in packs["tasks"]:
        if task.get("status") == "retired":
            continue
        tid = task["id"]
        grader_name = task.get("grader")
        fixture = task.get("fixture")
        if not grader_name or not fixture:
            results.append(
                {
                    "id": tid,
                    "passed": False,
                    "detail": "missing grader/fixture",
                }
            )
            continue
        fn = GRADERS_IMPL.get(grader_name)
        if fn is None:
            results.append({"id": tid, "passed": False, "detail": f"no impl {grader_name}"})
            continue
        ok, detail = fn(root / fixture)
        results.append({"id": tid, "grader": grader_name, "passed": ok, "detail": detail})
    passed = sum(1 for r in results if r["passed"])
    return {
        "task_results": results,
        "passed_count": passed,
        "failed_count": len(results) - passed,
        "all_passed": passed == len(results) and bool(results),
    }

def dry_run_report(packs: dict[str, Any], floors: dict[str, Any]) -> dict[str, Any]:
    tasks = packs["tasks"]
    by_board: dict[str, int] = {}
    by_kind: dict[str, int] = {}
    for task in tasks:
        by_board[task["board"]] = by_board.get(task["board"], 0) + 1
        by_kind[task["route_kind"]] = by_kind.get(task["route_kind"], 0) + 1
    return {
        "schema_version": 1,
        "ring": "B",
        "mode": "dry_run",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "corpus_id": packs.get("corpus_id"),
        "floors_id": floors.get("floors_id"),
        "packs_status": packs.get("status"),
        "floors_status": floors.get("status"),
        "gating": bool(floors.get("gating")),
        "task_count": len(tasks),
        "stub_count": sum(1 for t in tasks if t.get("status") == "stub"),
        "ready_count": sum(1 for t in tasks if t.get("status") == "ready"),
        "by_board": by_board,
        "by_route_kind": by_kind,
        "floor_kinds": [r["route_kind"] for r in floors["floors"]],
        "live_scoring": False,
        "message": (
            "Ring B dry-run: schema valid; no model calls. "
            "Use --fixtures for gold self-checks."
        ),
    }

def fixtures_report(
    packs: dict[str, Any], floors: dict[str, Any], check: dict[str, Any]
) -> dict[str, Any]:
    base = dry_run_report(packs, floors)
    base.update(
        {
            "mode": "fixtures",
            "live_scoring": False,
            "fixture_check": check,
            "message": (
                "Ring B fixture self-check (deterministic gold; no models). "
                + ("ALL PASSED." if check["all_passed"] else "FAILURES present.")
            ),
        }
    )
    return base

def _display(value):
    if isinstance(value, dict):
        return {key: _display(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_display(item) for item in value]
    if isinstance(value, str):
        text = ''.join(f'\\u{ord(c):04x}' if unicodedata.category(c) in {'Cc', 'Cf'} else c for c in value)
        text = html.escape(text, quote=True)
        return text.translate(str.maketrans({character: f'&#{ord(character)};' for character in '\\`*_![]()|#~'}))
    return value


def render_markdown(report: dict[str, Any]) -> str:
    report = _display(report)
    lines = [
        f"# Capability ring report ({report['mode']})",
        "",
        f"- Generated: `{report['generated_at']}`",
        f"- Corpus: `{report.get('corpus_id')}` · floors: `{report.get('floors_id')}`",
        f"- Packs status: **{report.get('packs_status')}** · floors: **{report.get('floors_status')}** · gating: `{report.get('gating')}`",
        f"- Tasks: {report['task_count']} (stub={report['stub_count']}, ready={report['ready_count']})",
        f"- Live scoring: `{report.get('live_scoring')}`",
        "",
        report.get("message", ""),
        "",
    ]
    if report.get("live_phase"):
        lines.append(f"- Live phase: **{report['live_phase']}** · adapter: `{report.get('adapter')}` · endpoint: `{report.get('endpoint_id')}`")
        lines.append("")
    check = report.get("fixture_check")
    if check:
        lines.extend(
            [
                f"## Fixture results ({check['passed_count']} pass / {check['failed_count']} fail)",
                "",
            ]
        )
        for row in check.get("task_results", []):
            mark = "PASS" if row.get("passed") else "FAIL"
            lines.append(f"- **{mark}** `{row['id']}` — {row.get('detail')}")
        lines.append("")
    live_results = report.get("results")
    if live_results:
        lines.extend(["## Live results", ""])
        for row in live_results:
            scored = row.get("scored", True)
            mark = "PASS" if row.get("passed") else ("FAIL" if scored else "SKIP")
            latency = f"{row.get('latency_s')}s" if scored else "n/a"
            lines.append(
                f"- **{mark}** `{row.get('task_id')}` tier=`{row.get('tier')}` "
                f"model=`{row.get('model')}` latency={latency} — {row.get('detail')}"
            )
        lines.append("")
        advice = report.get("floor_advice") or []
        if advice:
            lines.extend(["## Floor advice (sample)", ""])
            for a in advice:
                lines.append(
                    f"- `{a.get('route_kind')}` → cheapest clearing: "
                    f"`{a.get('cheapest_clearing_tier')}` ({a.get('note')})"
                )
            lines.append("")
    lines.extend(["## By board", ""])
    for board, count in sorted(report.get("by_board", {}).items()):
        lines.append(f"- `{_display(board)}`: {count}")
    lines.extend(["", "## By route_kind", ""])
    for kind, count in sorted(report.get("by_route_kind", {}).items()):
        lines.append(f"- `{_display(kind)}`: {count}")
    lines.append("")
    return "\n".join(lines)

def write_reports(report: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "capability-latest.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "capability-latest.md").write_text(render_markdown(report), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packs', type=Path, default=DEFAULT_PACKS)
    parser.add_argument('--floors', type=Path, default=DEFAULT_FLOORS)
    parser.add_argument('--report-dir', type=Path, required=True)
    parser.add_argument('--fixtures', action='store_true')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    try:
        packs, floors = load_json(args.packs), load_json(args.floors)
        errors = validate_packs(packs)
        if not errors:
            errors = validate_floors(floors, packs)
        if errors:
            for error in errors:
                print('ERROR: ' + error, file=sys.stderr)
            return 2
        if args.fixtures:
            check = run_fixture_self_check(packs)
            report = fixtures_report(packs, floors, check)
            result = 0 if check['all_passed'] else 1
        else:
            report, result = dry_run_report(packs, floors), 0
        write_reports(report, args.report_dir)
        print(json.dumps(report, indent=2) if args.json else render_markdown(report))
        return result
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print('ERROR: ' + type(exc).__name__, file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
