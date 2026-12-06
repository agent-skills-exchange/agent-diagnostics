"""Observe-only sensor via mandatory explicit client/model; no default provider."""
from __future__ import annotations
import datetime as dt
import math
import time
from typing import Any, Callable
from jev_questions import QUESTION_PACKS

class JevError(RuntimeError):
    """Safe, secret-free Jev client failure."""


def finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_options(model, timeout, negative, positive, confidence):
    if not isinstance(model, str) or not model.strip():
        raise ValueError('explicit nonempty model required')
    if not finite_number(timeout) or timeout <= 0:
        raise ValueError('positive finite timeout required')
    if not all(finite_number(value) for value in (negative, positive, confidence)):
        raise ValueError('finite numeric thresholds required')
    if not 0 <= negative < positive <= 1 or not 0 <= confidence <= 1:
        raise ValueError('invalid threshold ordering or confidence')


def clean_usage(response):
    usage = response.get('usage')
    if usage is None:
        usage = {}
    if not isinstance(usage, dict):
        raise JevError('invalid usage shape')
    result = {}
    for field in ('input_tokens', 'output_tokens'):
        value = usage.get(field)
        if value is None:
            result[field] = None
            continue
        if isinstance(value, bool):
            raise JevError('invalid usage counter')
        if isinstance(value, str):
            if not value.isascii() or not value.isdecimal():
                raise JevError('invalid usage counter')
            try:
                value = int(value)
            except ValueError:
                raise JevError('invalid usage counter') from None
        if not isinstance(value, int) or value < 0:
            raise JevError('invalid usage counter')
        result[field] = value
    return result

def decode_answers(response: dict[str, Any], questions: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if not isinstance(response, dict):
        raise JevError('response must be an object')
    answers = response.get("answers")
    if not isinstance(answers, dict):
        raise JevError("TypeSafe response omitted answers")
    decoded: dict[str, dict[str, Any]] = {}
    for name, question in questions.items():
        answer = answers.get(name)
        if not isinstance(answer, dict) or answer.get("type") != question["type"]:
            raise JevError(f"TypeSafe response omitted {question['type']} answer for {name}")
        if question["type"] == "noul":
            value = answer.get("noul")
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 <= value <= 1:
                raise JevError(f"TypeSafe returned invalid Noul value for {name}")
            decoded[name] = {"type": "noul", "value": float(value)}
        else:
            value = answer.get("choice")
            confidence = answer.get("confidence")
            probabilities = answer.get("probabilities")
            if not isinstance(value, str) or value not in question["criteria"]:
                raise JevError(f"TypeSafe returned invalid Choice value for {name}")
            if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not 0 <= confidence <= 1:
                raise JevError(f"TypeSafe returned invalid Choice confidence for {name}")
            if not isinstance(probabilities, dict):
                raise JevError(f"TypeSafe response omitted Choice probabilities for {name}")
            if any(not isinstance(key, str) or key not in question['criteria'] or not finite_number(probability) or not 0 <= probability <= 1
                   for key, probability in probabilities.items()):
                raise JevError('invalid Choice probability value')
            decoded[name] = {
                "type": "choice", "value": value, "confidence": float(confidence),
                "probabilities": probabilities,
            }
    return decoded

def validate_state(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if not isinstance(state, dict) or set(state) != {"kind", "origin", "text"}:
        raise ValueError("state must contain exactly kind, origin, and text")
    kind = state["kind"]
    if not isinstance(kind, str) or kind not in QUESTION_PACKS:
        raise ValueError(f"unsupported state kind {kind}")
    if not all(isinstance(state[name], str) and state[name] for name in ("origin", "text")):
        raise ValueError("state origin and text must be non-empty strings")
    return QUESTION_PACKS[kind]

def advisory_outcome(answer: dict[str, Any], negative_max: float, positive_min: float, choice_confidence_min: float) -> dict[str, Any]:
    if answer["type"] == "noul":
        probability = answer["value"]
        observed = True if probability >= positive_min else False if probability <= negative_max else None
        return {
            "type": "noul", "observed": observed, "probability": probability,
            "ambiguous": observed is None,
        }
    confidence = answer["confidence"]
    return {
        "type": "choice", "observed": answer["value"], "confidence": confidence,
        "probabilities": answer["probabilities"],
        "ambiguous": confidence < choice_confidence_min,
    }

def run_advisory(
    state: dict[str, Any], api_key: str, endpoint: str, timeout: float,
    negative_max: float, positive_min: float, choice_confidence_min: float,
    *, model: str, client: Callable[[str, str, dict[str, Any], float], dict[str, Any]],
) -> dict[str, Any]:
    validate_options(model, timeout, negative_max, positive_min, choice_confidence_min)
    questions = validate_state(state)
    payload = {"state": state, "questions": questions, "model": model}
    started = time.perf_counter()
    response = client(endpoint, api_key, payload, timeout)
    latency_ms = (time.perf_counter() - started) * 1000
    answers = decode_answers(response, questions)
    outcomes = {
        name: advisory_outcome(answer, negative_max, positive_min, choice_confidence_min)
        for name, answer in answers.items()
    }
    usage = clean_usage(response)
    return {
        "report_schema_version": 2,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "model": model, "mode": "shadow_observe_only",
        "changes_execution": False, "can_authorize": False,
        "can_mark_ci_green": False, "can_retry_ci": False,
        "source": {"kind": state["kind"], "origin": state["origin"]},
        "shadow_recommendation": (
            "needs_more_evidence" if state["kind"] == "ci_failure" and any(row["ambiguous"] for row in outcomes.values())
            else "triage_candidate" if state["kind"] == "ci_failure"
            else "ambiguous" if any(row["ambiguous"] for row in outcomes.values())
            else "escalate" if any(row["type"] == "noul" and row["observed"] is True for row in outcomes.values())
            else "observe_clear"
        ),
        "outcomes": outcomes,
        "latency_ms": latency_ms,
        "usage": {
            "input_tokens": usage["input_tokens"],
            "output_tokens": usage["output_tokens"],
        },
    }
