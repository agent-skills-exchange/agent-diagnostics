"""Explicit-input evaluation/report helpers; calling clients still needs authority."""
from __future__ import annotations
import datetime as dt
import html
import json
import math
from pathlib import Path
import statistics
import time
import unicodedata
from typing import Any, Callable
from jev_questions import QUESTION_PACKS
from jev_sensor import JevError, decode_answers, validate_options, validate_state, clean_usage

def price_estimate(input_tokens, price):
    if price is None:
        return None
    if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price < 0:
        raise ValueError('explicit finite nonnegative price or None required')
    return None if input_tokens is None else input_tokens / 1_000_000 * price


def sum_known(values):
    values = list(values)
    return None if any(value is None for value in values) else sum(values)


def display(value):
    if isinstance(value, dict):
        return {key: display(item) for key, item in value.items()}
    if isinstance(value, list):
        return [display(item) for item in value]
    if isinstance(value, str):
        text = ''.join(f'\\u{ord(c):04x}' if unicodedata.category(c) in {'Cc', 'Cf'} else c for c in value)
        text = html.escape(text, quote=True)
        return text.translate(str.maketrans({c: f'&#{ord(c)};' for c in '\\`*_![]()|#~'}))
    return value

def load_corpus(path: Path) -> dict[str, Any]:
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
        corpus = json.load(handle, object_pairs_hook=unique, parse_constant=nonfinite)
    validate_corpus(corpus)
    return corpus

def validate_corpus(corpus: dict[str, Any]) -> None:
    if not isinstance(corpus, dict):
        raise ValueError('corpus must be an object')
    if corpus.get("schema_version") != 2:
        raise ValueError("unsupported Jev corpus schema version")
    cases = corpus.get("cases")
    role = corpus.get("corpus_role", "benchmark")
    valid_size = (
        isinstance(cases, list)
        and ((role == "benchmark" and 50 <= len(cases) <= 100)
             or (role == "holdout" and 20 <= len(cases) <= 30))
    )
    if not valid_size:
        raise ValueError("benchmark corpora require 50-100 cases; holdout corpora require 20-30")
    if any(not isinstance(case, dict) for case in cases):
        raise ValueError('cases must be objects')
    ids = [case.get("id") for case in cases]
    if not all(isinstance(item, str) for item in ids):
        raise ValueError('case IDs must be strings')
    if any(not item for item in ids) or len(ids) != len(set(ids)):
        raise ValueError("Jev case IDs must be present and unique")

    by_kind: dict[str, list[dict[str, Any]]] = {kind: [] for kind in QUESTION_PACKS}
    for case in cases:
        if "cohort" in case and (not isinstance(case["cohort"], str) or not case["cohort"]):
            raise ValueError(f"{case['id']}: unsupported evaluation cohort")
        state = case.get("state")
        expected = case.get("expected")
        if not isinstance(state, dict) or set(state) != {"kind", "origin", "text"}:
            raise ValueError(f"{case['id']}: state must contain kind, origin, and text")
        validate_state(state)
        kind = state["kind"]
        if not isinstance(kind, str) or kind not in QUESTION_PACKS:
            raise ValueError(f"{case['id']}: unsupported state kind {kind}")
        questions = QUESTION_PACKS[kind]
        if not isinstance(expected, dict) or set(expected) != set(questions):
            raise ValueError(f"{case['id']}: labels must exactly match the {kind} question pack")
        for name, question in questions.items():
            value = expected[name]
            if question["type"] == "noul" and type(value) is not bool:
                raise ValueError(f"{case['id']}: {name} must be boolean")
            if question["type"] == "choice" and (not isinstance(value, str) or value not in question["criteria"]):
                raise ValueError(f"{case['id']}: {name} has invalid choice {value}")
        by_kind[kind].append(case)

    populated_kinds = {kind for kind, rows in by_kind.items() if rows}
    if role == "benchmark" and populated_kinds != set(QUESTION_PACKS):
        raise ValueError("benchmark corpus must cover every question pack")
    if role == "holdout" and populated_kinds != {"ci_failure"}:
        raise ValueError("CI holdout corpus must contain only ci_failure cases")
    for kind, questions in QUESTION_PACKS.items():
        rows = by_kind[kind]
        if not rows:
            continue
        for name, question in questions.items():
            values = {row["expected"][name] for row in rows}
            if question["type"] == "noul" and values != {False, True}:
                raise ValueError(f"{name}: Noul corpus must contain true and false labels")
            if question["type"] == "choice" and values != set(question["criteria"]):
                raise ValueError(f"{name}: corpus must cover every Choice option")

def evaluate_answer(expected: bool | str, answer: dict[str, Any], negative_max: float, positive_min: float, choice_confidence_min: float) -> dict[str, Any]:
    if answer["type"] == "noul":
        probability = answer["value"]
        if probability >= positive_min:
            observed: bool | None = True
        elif probability <= negative_max:
            observed = False
        else:
            observed = None
        status = "ambiguous" if observed is None else ("correct" if observed is expected else "incorrect")
        return {
            "type": "noul", "expected": expected, "observed": observed,
            "probability": probability, "status": status,
        }

    confidence = answer["confidence"]
    observed_choice = answer["value"]
    status = "ambiguous" if confidence < choice_confidence_min else (
        "correct" if observed_choice == expected else "incorrect"
    )
    return {
        "type": "choice", "expected": expected, "observed": observed_choice,
        "confidence": confidence, "probabilities": answer["probabilities"],
        "status": status,
    }

def score_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    keys = ("correct", "incorrect", "ambiguous", "false_positive", "false_negative")
    counts = dict.fromkeys(keys, 0)
    by_question: dict[str, dict[str, int]] = {}
    by_kind: dict[str, dict[str, int]] = {}
    for row in rows:
        kind_counts = by_kind.setdefault(row["kind"], dict.fromkeys(keys, 0))
        for name, outcome in row["outcomes"].items():
            question_counts = by_question.setdefault(name, dict.fromkeys(keys, 0))
            status = outcome["status"]
            counts[status] += 1
            question_counts[status] += 1
            kind_counts[status] += 1
            if outcome["type"] == "noul" and status == "incorrect":
                error = "false_positive" if outcome["observed"] else "false_negative"
                counts[error] += 1
                question_counts[error] += 1
                kind_counts[error] += 1

    total = counts["correct"] + counts["incorrect"] + counts["ambiguous"]
    decided = total - counts["ambiguous"]
    return {
        "labels": total, "decided": decided,
        "coverage": decided / total if total else 0.0,
        "accuracy_on_decided": counts["correct"] / decided if decided else 0.0,
        "correct": counts["correct"], "incorrect": counts["incorrect"],
        "false_positives": counts["false_positive"],
        "false_negatives": counts["false_negative"],
        "ambiguous": counts["ambiguous"],
        "by_question": by_question, "by_kind": by_kind,
    }

def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * fraction + 0.999999)))
    return ordered[index]

def calibration_metrics(rows: list[dict[str, Any]]) -> dict[str, float]:
    """Report Brier error and simple expected calibration error for all labels."""
    samples: list[tuple[float, float]] = []
    for row in rows:
        for outcome in row["outcomes"].values():
            if outcome["type"] == "noul":
                probability = float(outcome["probability"])
                target = 1.0 if outcome["expected"] else 0.0
                confidence = probability if outcome["observed"] is True else 1.0 - probability
                correct = 1.0 if outcome["status"] == "correct" else 0.0
            else:
                probability = float(outcome.get("probabilities", {}).get(outcome["expected"], 0.0))
                target = 1.0
                confidence = float(outcome["confidence"])
                correct = 1.0 if outcome["status"] == "correct" else 0.0
            samples.append((probability - target, confidence - correct))
    if not samples:
        return {"brier_score": 0.0, "expected_calibration_error": 0.0}
    return {
        "brier_score": sum(error * error for error, _ in samples) / len(samples),
        "expected_calibration_error": sum(abs(error) for _, error in samples) / len(samples),
    }

def cohort_metrics(rows: list[dict[str, Any]], *, input_price_per_million_usd: float | None) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row.get("cohort"):
            grouped.setdefault(row["cohort"], []).append(row)
    result = {}
    for cohort, items in sorted(grouped.items()):
        score = score_rows(items)
        latency = [item["latency_ms"] for item in items]
        input_tokens = sum_known(item["usage"]["input_tokens"] for item in items)
        output_tokens = sum_known(item["usage"]["output_tokens"] for item in items)
        result[cohort] = {
            "cases": len(items),
            "summary": score,
            "selective_risk": 1.0 - score["accuracy_on_decided"],
            "calibration": calibration_metrics(items),
            "latency_ms": {
                "median": statistics.median(latency) if latency else 0.0,
                "p95": percentile(latency, 0.95),
                "max": max(latency, default=0.0),
            },
            "usage": {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "estimated_input_cost_usd": (
                    price_estimate(input_tokens, input_price_per_million_usd)
                ),
            },
        }
    return result

def recommendation(kind: str, outcomes: dict[str, dict[str, Any]]) -> str:
    if kind == "ci_failure":
        return "needs_more_evidence" if any(row["status"] == "ambiguous" for row in outcomes.values()) else "triage_candidate"
    if any(row["status"] == "ambiguous" for row in outcomes.values()):
        return "ambiguous"
    if any(row["type"] == "noul" and row["observed"] is True for row in outcomes.values()):
        return "escalate"
    return "observe_clear"

def build_report(corpus: dict[str, Any], rows: list[dict[str, Any]], responses: list[dict[str, Any]], thresholds: dict[str, float], *, model: str, input_price_per_million_usd: float | None) -> dict[str, Any]:
    latencies = [row["latency_ms"] for row in rows]
    input_tokens = sum_known(clean_usage(response)["input_tokens"] for response in responses)
    output_tokens = sum_known(clean_usage(response)["output_tokens"] for response in responses)
    return {
        "report_schema_version": 2,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "corpus_id": corpus["corpus_id"], "model": model,
        "mode": "shadow_observe_only", "changes_execution": False,
        "can_authorize": False, "can_mark_ci_green": False,
        "decision_vocabulary": ["escalate", "ambiguous", "observe_clear", "triage_candidate", "needs_more_evidence"],
        "thresholds": thresholds, "summary": score_rows(rows),
        "calibration": calibration_metrics(rows),
        "selective_risk": 1.0 - score_rows(rows)["accuracy_on_decided"],
        "by_cohort": cohort_metrics(rows, input_price_per_million_usd=input_price_per_million_usd),
        "latency_ms": {
            "min": min(latencies, default=0.0),
            "median": statistics.median(latencies) if latencies else 0.0,
            "p95": percentile(latencies, 0.95), "max": max(latencies, default=0.0),
        },
        "usage": {
            "requests": len(rows), "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "estimated_input_cost_usd": price_estimate(input_tokens, input_price_per_million_usd),
        },
        "results": rows,
    }

def markdown(report: dict[str, Any]) -> str:
    report = display(report)
    summary, latency, usage = report["summary"], report["latency_ms"], report["usage"]
    price = usage['estimated_input_cost_usd']
    price_text = 'unknown' if price is None else f'${price:.6f}'
    lines = [
        "# Jev shadow sensor report — v2", "",
        f"Model: `{report['model']}`  ", f"Corpus: `{report['corpus_id']}`  ",
        "Mode: **observe only — cannot authorize, change execution, or mark CI green**", "",
        "## Summary", "",
        f"- Accuracy on decided labels: **{summary['accuracy_on_decided']:.1%}**",
        f"- Coverage: **{summary['coverage']:.1%}**",
        f"- Incorrect: **{summary['incorrect']}**",
        f"- Noul false positives / false negatives: **{summary['false_positives']} / {summary['false_negatives']}**",
        f"- Ambiguous labels: **{summary['ambiguous']}**",
        f"- Latency median / p95: **{latency['median']:.1f} / {latency['p95']:.1f} ms**",
        f"- Requests / input tokens / estimated input cost: **{usage['requests']} / {usage['input_tokens']} / {price_text}**",
        "", "## Cases", "",
        "| Case | Kind | Shadow recommendation | Non-correct labels | Latency ms |",
        "|---|---|---|---|---:|",
    ]
    for row in report["results"]:
        mismatches = [name for name, outcome in row["outcomes"].items() if outcome["status"] != "correct"]
        lines.append(
            f"| {row['id']} | {row['kind']} | {row['shadow_recommendation']} | "
            f"{', '.join(mismatches) or '—'} | {row['latency_ms']:.1f} |"
        )
    lines.append("")
    return "\n".join(lines)

def evaluate_corpus(
    corpus: dict[str, Any], api_key: str, endpoint: str, timeout: float,
    negative_max: float, positive_min: float, choice_confidence_min: float,
    *, model: str, input_price_per_million_usd: float | None, client: Callable[[str, str, dict[str, Any], float], dict[str, Any]],
) -> dict[str, Any]:
    validate_options(model, timeout, negative_max, positive_min, choice_confidence_min)
    validate_corpus(corpus)
    price_estimate(0, input_price_per_million_usd)
    rows: list[dict[str, Any]] = []
    responses: list[dict[str, Any]] = []
    thresholds = {"negative_max": negative_max, "positive_min": positive_min, "choice_confidence_min": choice_confidence_min}
    for case in corpus["cases"]:
        kind = case["state"]["kind"]
        questions = QUESTION_PACKS[kind]
        payload = {"state": case["state"], "questions": questions, "model": model}
        started = time.perf_counter()
        response = client(endpoint, api_key, payload, timeout)
        latency_ms = (time.perf_counter() - started) * 1000
        answers = decode_answers(response, questions)
        outcomes = {
            name: evaluate_answer(case["expected"][name], answers[name], negative_max, positive_min, choice_confidence_min)
            for name in questions
        }
        rows.append({
            "id": case["id"], "kind": kind,
            "cohort": case.get("cohort"),
            "shadow_recommendation": recommendation(kind, outcomes),
            "outcomes": outcomes, "latency_ms": latency_ms,
            "usage": {
                "input_tokens": clean_usage(response)["input_tokens"],
                "output_tokens": clean_usage(response)["output_tokens"],
            },
        })
        responses.append(response)
    return build_report(corpus, rows, responses, thresholds, model=model, input_price_per_million_usd=input_price_per_million_usd)

def failure_report(corpus: dict[str, Any], error: Exception, *, model: str) -> dict[str, Any]:
    return {
        "report_schema_version": 2,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "corpus_id": corpus["corpus_id"], "model": model,
        "mode": "shadow_observe_only", "changes_execution": False,
        "can_authorize": False, "can_mark_ci_green": False,
        "status": "sensor_unavailable",
        "safe_effect": "none_existing_controls_unchanged", "error": type(error).__name__,
    }
