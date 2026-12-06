"""Explicit-dependency historical L1 orchestration; not autonomous commissioning."""
from __future__ import annotations
import tempfile
import math
from pathlib import Path
from typing import Any, Callable
from capability_submission import prepare_deepswe_work, adapter_scripted_gold, grade_deepswe_workdir
from capability_adapter import health_ok, adapter_local_openai

L1_TASK_ID = "cap-deepswe-one-line-fix"
L1_SUPPORTED_TASKS = {L1_TASK_ID}
LOCAL_TIERS = {"local_mid", "slm"}
CLOUD_TIERS = {"cloud_price_perf", "cloud_frontier"}
TIER_COST_ORDER = ("slm", "local_mid", "cloud_price_perf", "cloud_frontier")


def _authorize(check, statement):
    # Validator protocol: raise on denial; only an explicit normal None return allows.
    if check(statement) is not None:
        raise PermissionError('authority validator returned an invalid decision')

def cheapest_clearing_tier(results: list[dict[str, Any]]) -> str | None:
    passed = {
        row.get("tier")
        for row in results
        if row.get("scored", True) and row.get("passed")
    }
    return next((tier for tier in TIER_COST_ORDER if tier in passed), None)

def run_live_l1(
    *,
    packs: dict[str, Any],
    floors: dict[str, Any],
    fixtures_root: Path,
    run_pytest: Callable[[Path], tuple[bool, str]],
    dry_run_report: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]],
    endpoint_id: str,
    endpoint: dict[str, Any],
    model: str,
    timeout_s: float,
    authorize,
    open_url,
    tiers: list[str],
    task_id: str = L1_TASK_ID,
    adapter: str,
    fixture_check: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not callable(authorize):
        raise TypeError('explicit live-authority callback required')
    if not tiers:
        raise ValueError('explicit nonempty tiers required')
    if isinstance(timeout_s, bool) or not math.isfinite(timeout_s) or timeout_s <= 0:
        raise ValueError('positive finite operation timeout required')
    _authorize(authorize, {'endpoint_id': endpoint_id, 'endpoint': endpoint, 'model': model,
               'tiers': list(tiers), 'task_id': task_id, 'adapter': adapter})
    unknown = set(tiers) - (LOCAL_TIERS | CLOUD_TIERS)
    if unknown:
        raise ValueError(f"unknown tiers: {sorted(unknown)}")
    if task_id not in L1_SUPPORTED_TASKS:
        raise ValueError(
            f"L1 only supports {sorted(L1_SUPPORTED_TASKS)}; got {task_id!r}"
        )
    if "slm" in tiers:
        raise ValueError("slm tier not supported for deepswe L1")

    task = next(t for t in packs["tasks"] if t["id"] == task_id)
    fixture_dir = fixtures_root / task["fixture"]
    if not fixture_dir.is_dir():
        raise FileNotFoundError(fixture_dir)

    if adapter == 'local_openai':
        if not callable(open_url) or not model:
            raise ValueError('explicit transport and model required')
        ok, detail = health_ok(endpoint, open_url=open_url)
        if not ok:
            raise RuntimeError(f'endpoint unhealthy: {detail}')
    elif adapter != 'scripted_gold':
        raise ValueError(f'unknown adapter {adapter!r}')

    results = []
    for tier in tiers:
        if tier in CLOUD_TIERS:
            results.append(
                {
                    "task_id": task_id,
                    "tier": tier,
                    "scored": False,
                    "passed": False,
                    "detail": "cloud adapter not implemented in L1",
                }
            )
            continue
        with tempfile.TemporaryDirectory(prefix="capability-live-") as tmp:
            work = Path(tmp)
            prepare_deepswe_work(fixture_dir, work)
            try:
                if adapter == "scripted_gold":
                    meta = adapter_scripted_gold(fixture_dir, work)
                elif adapter == "local_openai":
                    _authorize(authorize, {'endpoint_id': endpoint_id, 'endpoint': endpoint, 'model': model,
                               'tiers': [tier], 'task_id': task_id, 'adapter': adapter})
                    meta = adapter_local_openai(
                        fixture_dir=fixture_dir,
                        work=work,
                        endpoint=endpoint,
                        model=model,
                        timeout_s=timeout_s,
                        open_url=open_url,
                    )
                else:
                    raise ValueError(f"unknown adapter {adapter!r}")
                passed, grade_detail = grade_deepswe_workdir(
                    work,
                    run_pytest,
                    untrusted=adapter == "local_openai",
                    sandbox_timeout_s=timeout_s,
                )
                detail = f"{meta.get('detail')}; grade: {grade_detail}"
            except Exception as exc:  # noqa: BLE001 — per-task capture
                passed = False
                meta = {
                    "adapter": adapter,
                    "model": model if adapter == "local_openai" else None,
                    "latency_s": None,
                    "tokens_in": None,
                    "tokens_out": None,
                }
                detail = f"adapter/grade error: {exc}"
            results.append(
                {
                    "task_id": task_id,
                    "tier": tier,
                    "endpoint_id": endpoint_id if adapter == "local_openai" else None,
                    "model": meta.get("model"),
                    "effort": task.get("effort"),
                    "adapter": meta.get("adapter", adapter),
                    "scored": True,
                    "passed": passed,
                    "latency_s": meta.get("latency_s"),
                    "tokens_in": meta.get("tokens_in"),
                    "tokens_out": meta.get("tokens_out"),
                    "cost_usd_est": None,
                    "detail": detail,
                }
            )

    report = dry_run_report(packs, floors)
    report.update(
        {
            "mode": "live",
            "live_phase": "L1",
            "live_scoring": True,
            "tiers_run": tiers,
            "adapter": adapter,
            "endpoint_id": endpoint_id,
            "fixture_check": fixture_check,
            "results": results,
            "floor_advice": [
                {
                    "route_kind": task.get("route_kind"),
                    "cheapest_clearing_tier": cheapest_clearing_tier(results),
                    "note": "L1 single-task sample — not a Kaizen Act",
                }
            ],
            "message": (
                "Ring B live L1 (local_openai / deepswe one-task). "
                + (
                    "ALL PASSED."
                    if results and all(r.get("passed") for r in results)
                    else "FAILURES or incomplete."
                )
            ),
        }
    )
    return report
