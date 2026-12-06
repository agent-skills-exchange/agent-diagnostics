"""Request construction via explicit transport; calling may send data."""
from __future__ import annotations
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from capability_submission import extract_python_source, validate_deepswe_source

def openai_base(url: str) -> str:
    """Normalize endpoint URL to OpenAI-compat /v1 base."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError('explicit HTTP(S) endpoint without URL credentials/query/fragment required')
    parsed.port  # reject malformed/out-of-range ports
    u = url.rstrip("/")
    if u.endswith("/v1"):
        return u
    # Ollama serves OpenAI compat at /v1
    return u + "/v1"

def chat_completion(
    *,
    base_url: str,
    model: str,
    messages: list[dict[str, str]],
    timeout_s: float,
    open_url,
) -> dict[str, Any]:
    if isinstance(timeout_s, bool) or not math.isfinite(timeout_s) or timeout_s <= 0:
        raise ValueError('positive finite request timeout required')
    url = openai_base(base_url) + "/chat/completions"
    body = json.dumps(
        {
            "model": model,
            "messages": messages,
            "temperature": 0.1,
            "stream": False,
        }
    ).encode()
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with open_url(req, timeout=timeout_s) as resp:
        return json.load(resp)

def health_ok(endpoint: dict[str, Any], *, open_url, timeout_s: float = 5.0) -> tuple[bool, str]:
    if isinstance(timeout_s, bool) or not math.isfinite(timeout_s) or timeout_s <= 0:
        raise ValueError('positive finite health timeout required')
    openai_base(endpoint["url"])  # validate before any transport call
    base = endpoint["url"].rstrip("/")
    last = "no health_paths"
    for path in endpoint.get("health_paths") or ["/"]:
        try:
            with open_url(base + path, timeout=timeout_s):
                pass
            return True, f"ok {path}"
        except Exception as exc:  # noqa: BLE001 — probe
            last = str(exc)
            continue
    return False, last

def adapter_local_openai(
    *,
    fixture_dir: Path,
    work: Path,
    endpoint: dict[str, Any],
    model: str,
    timeout_s: float,
    open_url,
) -> dict[str, Any]:
    broken = (work / "mathlib.py").read_text(encoding="utf-8")
    test_src = (work / "test_mathlib.py").read_text(encoding="utf-8")
    prompt = (
        "You are fixing a one-line bug in a disposable fixture.\n"
        "Return ONLY the full corrected contents of mathlib.py as a python "
        "code fence. No explanation.\n\n"
        f"### mathlib.py (broken)\n```python\n{broken}```\n\n"
        f"### test_mathlib.py\n```python\n{test_src}```\n"
    )
    base = openai_base(endpoint["url"])
    t0 = time.time()
    try:
        resp = chat_completion(
            base_url=base,
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You fix Python bugs. Output only a python code fence.",
                },
                {"role": "user", "content": prompt},
            ],
            timeout_s=timeout_s,
            open_url=open_url,
        )
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"chat HTTP {exc.code}: {exc.reason}") from exc
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"chat failed: {exc}") from exc
    latency = round(time.time() - t0, 3)
    choice = (resp.get("choices") or [{}])[0]
    content = ((choice.get("message") or {}).get("content")) or ""
    usage = resp.get("usage") or {}
    source = extract_python_source(content)
    validate_deepswe_source(source)
    (work / "mathlib.py").write_text(source, encoding="utf-8")
    return {
        "adapter": "local_openai",
        "model": model,
        "endpoint_id": endpoint.get("id"),
        "base_url_redacted": base.split("://")[-1].split("/")[0],
        "latency_s": latency,
        "tokens_in": usage.get("prompt_tokens"),
        "tokens_out": usage.get("completion_tokens"),
        "detail": f"wrote mathlib.py ({len(source)} bytes)",
    }
