"""Explicit bounded JSON POST transport; no ambient provider/proxy/credential lookup.

Derived from the original first-party post_system_one mechanism. Callers must
commission the operation and supply a real action-bound verifier. A callback is
not proof that verification exists. urllib's timeout is not a whole-job deadline.
"""
from __future__ import annotations
import hashlib
import json
import math
import urllib.error
import urllib.parse
import urllib.request
from jev_sensor import JevError


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise JevError('provider redirects are not accepted')


def strict_object(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate JSON key')
            result[key] = value
        return result

    def nonfinite(value):
        raise ValueError('nonfinite JSON value')

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError('nonfinite JSON number')
        return number

    value = json.loads(data.decode('utf-8'), object_pairs_hook=unique,
                       parse_constant=nonfinite, parse_float=finite_float)
    if not isinstance(value, dict):
        raise ValueError('provider response must be an object')
    return value


def post_system_one(endpoint, api_key, payload, timeout, *, authorize, max_response_bytes):
    """POST once, only after an explicit request-bound verifier returns None.

    HTTPS only, default certificate verification, no redirects or environment
    proxies. The required byte bound is chosen by the commissioning caller,
    not an invented universal quota. No retries or background work are started.
    """
    if not isinstance(endpoint, str) or any(c.isspace() or ord(c) < 32 for c in endpoint):
        raise ValueError('explicit HTTPS endpoint required')
    try:
        url = urllib.parse.urlsplit(endpoint)
        port = url.port
    except ValueError:
        raise ValueError('invalid HTTPS endpoint') from None
    if url.scheme != 'https' or not url.hostname or url.username is not None or url.password is not None or url.fragment:
        raise ValueError('HTTPS endpoint without embedded credentials or fragment required')
    if not isinstance(api_key, str) or any(c in api_key for c in '\r\n'):
        raise ValueError('explicit header-safe credential required')
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError('positive finite timeout required')
    if type(max_response_bytes) is not int or max_response_bytes <= 0:
        raise ValueError('explicit positive response byte bound required')
    if not callable(authorize) or not isinstance(payload, dict):
        raise ValueError('explicit verifier and object payload required')
    body = json.dumps(payload, allow_nan=False).encode('utf-8')
    headers = {'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json',
               'User-Agent': 'agent-diagnostics-jev/2'}
    binding = dict(method='POST', endpoint=endpoint,
                   body_sha256=hashlib.sha256(body).hexdigest(),
                   headers_sha256=hashlib.sha256(json.dumps(headers, sort_keys=True).encode()).hexdigest(),
                   timeout=timeout, max_response_bytes=max_response_bytes)
    if authorize(binding) is not None:
        raise ValueError('verifier must raise on denial and return None only on success')
    request = urllib.request.Request(endpoint, data=body, method='POST', headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(max_response_bytes + 1)
            if len(raw) > max_response_bytes:
                raise JevError('provider response exceeded commissioned byte bound')
            return strict_object(raw)
    except JevError:
        raise
    except urllib.error.HTTPError as exc:
        raise JevError(f'provider returned HTTP {exc.code}') from None
    except urllib.error.URLError:
        raise JevError('provider network unavailable') from None
    except (OSError, ValueError, RecursionError):
        raise JevError('provider timed out or returned invalid JSON') from None
