"""Optional large-chat diagnostic functions; no native credentials or sender.

Explicitly invoked only. Legacy accounting heuristics are not authority or billing
proof. See references/large-chat.md for data-quality and integration limitations.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

TIER_RANK = {"none": 0, "warn": 1, "critical": 2}


class LargeChatDiagnostics:
    """Explicit host layout/policy with optional caller-provided adapters."""
    def __init__(self, *, state_dir, projects_dir, warn_usd, critical_usd,
                 cache_ttl_seconds, realert_seconds, page_size, max_pages,
                 notable_context_percent, auth_token=None, dashboard=None,
                 message_builder=None, followup_builder=None):
        for value in (warn_usd, critical_usd, cache_ttl_seconds,
                      realert_seconds, notable_context_percent):
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError("explicit policy numbers must be finite and nonnegative")
        if critical_usd < warn_usd:
            raise ValueError("critical threshold must not be below warning")
        for value in (page_size, max_pages):
            if type(value) is not int or value <= 0:
                raise ValueError("explicit page counts must be positive integers")
        roots = [Path(state_dir), Path(projects_dir)]
        for root in roots:
            if not root.is_absolute() or root.is_symlink() or not root.is_dir():
                raise ValueError("supply existing absolute non-symlink directories")
        metadata = roots[0].stat()
        if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
            raise ValueError("state root must be owner-private")
        self.STATE_DIR, self.PROJECTS_DIR = roots
        self.ALERTED_PATH = self.STATE_DIR / "alerted.json"
        self.TOKEN_COST_CACHE_PATH = self.STATE_DIR / "token-cost-by-conv.json"
        self.USAGE_CACHE_PATH = self.STATE_DIR / "usage-by-conv.json"
        self.ARCHIVED_TARGETS_PATH = self.STATE_DIR / "archived-targets.json"
        self.SCAN_JSON_PATH = self.STATE_DIR / "scan-latest.json"
        self.NOTIFY_OFF = self.STATE_DIR / "notify.off"
        self.WARN_USD, self.CRIT_USD = warn_usd, critical_usd
        self.SPEND_TTL_SEC, self.REALERT_SEC = cache_ttl_seconds, realert_seconds
        self.page_size, self.max_pages = page_size, max_pages
        self.notable_context_percent = notable_context_percent
        for adapter in (auth_token, dashboard, message_builder, followup_builder):
            if adapter is not None and not callable(adapter):
                raise ValueError("adapters must be explicit callables or None")
        self._auth_token = auth_token or (lambda: None)
        self._post_dashboard = dashboard or self._no_dashboard
        self._wa_message = message_builder or (lambda *args, **kwargs: "")
        self._followup_message = followup_builder or (lambda *args, **kwargs: "")
        self.last_fetch_status = "not-requested"

    @staticmethod
    def _no_dashboard(*args, **kwargs):
        raise RuntimeError("no dashboard adapter provisioned")

    def _now(self) -> float:
        return time.time()


    def _load_json(self, path: Path, default: Any) -> Any:
        try:
            if path.is_file():
                return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
        return default


    def _save_json(self, path: Path, data: Any) -> None:
        self.STATE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
        tmp.replace(path)


    def _archived_target_ids(self) -> set[str]:
        data = self._load_json(self.ARCHIVED_TARGETS_PATH, {})
        return {
            str(cid)
            for cid in (data.get("ids") or [])
            if isinstance(cid, str) and cid
        }


    def _empty_usage(self) -> Dict[str, Any]:
        return {
            "charged_usd": 0.0,
            "token_cost_usd": 0.0,
            "events": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cache_read_tokens": 0,
        }


    def _event_token_cost_usd(self, ev: Dict[str, Any], tokens: Dict[str, Any]) -> float:
        """Work cost in USD. Included/Ultra usage is not free.

        tokenUsage.totalCents is the token bill. chargedCents is invoice
        settlement (often 0 on included events). Fall back to chargedCents
        when totalCents is absent or zero and a charge was recorded.
        """
        if isinstance(tokens, dict) and tokens.get("totalCents"):
            return float(tokens["totalCents"]) / 100.0
        return float(ev.get("chargedCents") or 0) / 100.0


    def _cost_usd(self, usage: Dict[str, Any]) -> float:
        token_cost = float(usage.get("token_cost_usd") or 0)
        if token_cost:
            return token_cost
        return float(usage.get("charged_usd") or 0)


    def _fnum(self, value: Any) -> Optional[float]:
        try:
            if value is None or value == "":
                return None
            return float(value)
        except (TypeError, ValueError):
            return None


    def _first_num(self, obj: Dict[str, Any], keys: tuple) -> Optional[float]:
        for key in keys:
            n = self._fnum(obj.get(key))
            if n is not None:
                return n
        return None


    def _pool_from_period(self, period: Dict[str, Any]) -> Dict[str, Any]:
        """Allotment snapshot from GetCurrentPeriodUsage (same call as cycle bounds)."""
        pu = period.get("planUsage") or {}
        if not isinstance(pu, dict):
            pu = {}
        auto = self._first_num(pu, ("autoPercentUsed",))
        api = self._first_num(pu, ("apiPercentUsed",))
        spend = period.get("spendLimitUsage") or {}
        if not isinstance(spend, dict):
            spend = {}
        limit = self._first_num(spend, ("individualLimit",))
        remain = self._first_num(spend, ("individualRemaining",))
        # The Dashboard spend-limit fields are cents. Do not infer units for
        # spendCapUsage.personal* if a different API schema is returned.
        limit = (limit / 100.0) if limit is not None else None
        remain = (remain / 100.0) if remain is not None else None
        used = None
        if limit is not None and remain is not None:
            used = round(limit - remain, 2)
        return {
            "auto_pct": auto,
            "api_pct": api,
            "on_demand_used_usd": used,
            "on_demand_limit_usd": round(limit, 2) if limit is not None else None,
            "on_demand_remaining_usd": round(remain, 2) if remain is not None else None,
            "source": "GetCurrentPeriodUsage",
        }


    def _trip_reasons(self, 
        context_pct: Optional[float],
        usage: Dict[str, Any],
        transcript: Optional[Dict[str, Any]],
        tier: str,
    ) -> List[str]:
        """Only billed token cost can trigger a tier."""
        if tier == "none":
            return []
        usd_cut = self.CRIT_USD if tier == "critical" else self.WARN_USD
        return ["token_cost"] if self._cost_usd(usage) >= usd_cut else []


    def _sum_usage(self, ids: List[str], usage: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        """Sum Dashboard usage across parent + worker conversation IDs."""
        total = self._empty_usage()
        total["missing_usage_ids"] = []
        for cid in dict.fromkeys(ids):
            if not cid:
                continue
            if not usage.get(cid):
                total["missing_usage_ids"].append(cid)
            row = usage.get(cid) or self._empty_usage()
            total["charged_usd"] += float(row.get("charged_usd") or 0)
            total["token_cost_usd"] += float(
                row.get("token_cost_usd") or row.get("charged_usd") or 0
            )
            total["events"] += int(row.get("events") or 0)
            total["input_tokens"] += int(row.get("input_tokens") or 0)
            total["output_tokens"] += int(row.get("output_tokens") or 0)
            total["cache_read_tokens"] += int(row.get("cache_read_tokens") or 0)
        total["charged_usd"] = round(float(total["charged_usd"]), 4)
        total["token_cost_usd"] = round(float(total["token_cost_usd"]), 4)
        return total


    def _transcript_root(self, 
        conversation_id: str, hook_event: Optional[dict] = None
    ) -> Optional[Path]:
        candidates: List[Path] = []
        if hook_event:
            raw_path = hook_event.get("transcript_path")
            if isinstance(raw_path, str) and raw_path:
                candidates.append(Path(raw_path))
        if conversation_id:
            candidates.extend(
                self.PROJECTS_DIR.glob(
                    f"*/agent-transcripts/{conversation_id}/{conversation_id}.jsonl"
                )
            )
        existing = [p for p in candidates if p.is_file()]
        if not existing:
            return None

        def _rank(path: Path) -> Tuple[int, int, int]:
            # Prefer hook-provided paths, then roots that already have workers,
            # then the largest parent transcript (likely the live project copy).
            has_workers = 1 if (path.parent / "subagents").is_dir() else 0
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            hook_first = 1 if hook_event and str(path) == str(
                (hook_event or {}).get("transcript_path") or ""
            ) else 0
            return (hook_first, has_workers, size)

        transcript = max(existing, key=_rank)
        return transcript.parent


    def _worker_ids(self, 
        conversation_id: str, hook_event: Optional[dict] = None
    ) -> List[str]:
        root = self._transcript_root(conversation_id, hook_event)
        if root is None:
            return []
        subagent_dir = root / "subagents"
        if not subagent_dir.is_dir():
            return []
        return sorted(
            p.stem
            for p in subagent_dir.glob("*.jsonl")
            if p.is_file() and p.stem and p.stem != conversation_id
        )


    def _fetch_usage_by_conv(self, 
        force: bool = False, offline: bool = True
    ) -> Dict[str, Dict[str, Any]]:
        """Return current-cycle usage keyed by Dashboard conversationId."""
        self.last_fetch_status = "cache-unverified"
        cache = self._load_json(self.USAGE_CACHE_PATH, {})
        fetched_at = float(cache.get("fetched_at") or 0)
        if not force and cache.get("by_conv") and (self._now() - fetched_at) < self.SPEND_TTL_SEC:
            self.last_fetch_status = "cache-ttl"
            return {
                k: dict(v) for k, v in cache["by_conv"].items() if isinstance(v, dict)
            }
        if offline:
            self.last_fetch_status = "offline-cache"
            return {
                k: dict(v)
                for k, v in (cache.get("by_conv") or {}).items()
                if isinstance(v, dict)
            }

        token = self._auth_token()
        if not token:
            self.last_fetch_status = "no-auth-cache"
            return {
                k: dict(v)
                for k, v in (cache.get("by_conv") or {}).items()
                if isinstance(v, dict)
            }

        try:
            period = self._post_dashboard(
                token, "aiserver.v1.DashboardService/GetCurrentPeriodUsage", {}
            )
            start = str(period.get("billingCycleStart") or "")
            end = str(period.get("billingCycleEnd") or "")
            if not start or not end:
                self.last_fetch_status = "invalid-cycle-cache"
                return {
                    k: dict(v)
                    for k, v in (cache.get("by_conv") or {}).items()
                    if isinstance(v, dict)
                }

            same_cycle = str(cache.get("cycle_start") or "") == start
            cached_slots = (cache.get("by_conv") or {}).values()
            cache_has_token_cost = all(
                isinstance(slot, dict) and "token_cost_usd" in slot
                for slot in cached_slots
            )
            # A forced refresh is a full rebuild. Reusing the old aggregate while
            # querying the whole cycle would count the same events twice. Legacy
            # charged-only caches must also rebuild to price historical tokens.
            incremental = (
                not force
                and bool(cache.get("by_conv"))
                and same_cycle
                and fetched_at > 0
                and cache_has_token_cost
            )
            by_conv: Dict[str, Dict[str, Any]] = {}
            if incremental:
                for cid, slot in cache["by_conv"].items():
                    if not isinstance(slot, dict):
                        continue
                    merged = self._empty_usage()
                    merged.update(slot)
                    by_conv[cid] = merged
            query_start = (
                str(int(fetched_at * 1000) + 1) if incremental else start
            )
            page = 1
            while page <= self.max_pages:
                r = self._post_dashboard(
                    token,
                    "aiserver.v1.DashboardService/GetFilteredUsageEvents",
                    {
                        "page": page,
                        "pageSize": self.page_size,
                        "startDate": query_start,
                        "endDate": end,
                    },
                )
                events = r.get("usageEventsDisplay") or []
                if not events:
                    break
                for ev in events:
                    cid = ev.get("conversationId") or ""
                    if not cid or cid == "(none)":
                        continue
                    slot = by_conv.setdefault(cid, self._empty_usage())
                    tokens = ev.get("tokenUsage") or {}
                    if not isinstance(tokens, dict):
                        tokens = {}
                    slot["charged_usd"] += float(ev.get("chargedCents") or 0) / 100.0
                    slot["token_cost_usd"] += self._event_token_cost_usd(ev, tokens)
                    slot["events"] += 1
                    slot["input_tokens"] += int(tokens.get("inputTokens") or 0)
                    slot["output_tokens"] += int(tokens.get("outputTokens") or 0)
                    slot["cache_read_tokens"] += int(
                        tokens.get("cacheReadTokens") or 0
                    )
                if len(events) < self.page_size:
                    break
                page += 1
            else:
                # Do not publish a capped prefix as a complete refresh or
                # advance its timestamp past events that were never acquired.
                self.last_fetch_status = "page-limit-incomplete-cache"
                raise ValueError("refresh exceeded explicit page coverage")

            for slot in by_conv.values():
                slot["charged_usd"] = round(float(slot["charged_usd"]), 4)
                slot["token_cost_usd"] = round(float(slot["token_cost_usd"]), 4)

            self._save_json(
                self.USAGE_CACHE_PATH,
                {
                    "fetched_at": self._now(),
                    "cycle_start": start,
                    "cycle_end": end,
                    "pool": self._pool_from_period(period),
                    "by_conv": by_conv,
                },
            )
            self._save_json(
                self.TOKEN_COST_CACHE_PATH,
                {
                    "fetched_at": self._now(),
                    "cycle_start": start,
                    "cycle_end": end,
                    "by_conv": {
                        cid: float(self._cost_usd(slot)) for cid, slot in by_conv.items()
                    },
                },
            )
            self.last_fetch_status = "refreshed"
            return by_conv
        except Exception:
            if self.last_fetch_status != "page-limit-incomplete-cache":
                self.last_fetch_status = "refresh-failed-cache"
            return {
                k: dict(v)
                for k, v in (cache.get("by_conv") or {}).items()
                if isinstance(v, dict)
            }


    def _transcript_stats(self, 
        conversation_id: str, hook_event: Optional[dict] = None
    ) -> Dict[str, Any]:
        stats: Dict[str, Any] = {
            "read_status": "not-found",
            "transcript_bytes": 0,
            "subagents": 0,
            "assistant_messages": 0,
            "tool_calls": 0,
            "name": "",
            "worker_ids": [],
        }
        root = self._transcript_root(conversation_id, hook_event)
        if root is None:
            return stats

        transcript = root / f"{conversation_id}.jsonl"
        if not transcript.is_file() and hook_event:
            raw_path = hook_event.get("transcript_path")
            if isinstance(raw_path, str) and raw_path:
                transcript = Path(raw_path)
        if not transcript.is_file():
            return stats

        worker_ids = self._worker_ids(conversation_id, hook_event)
        stats["worker_ids"] = worker_ids
        stats["subagents"] = len(worker_ids)
        # Parent growth determines the parent's transcript tier. Subagent count
        # remains a separate signal, but worker bytes/messages/tools must not be
        # added again. Dashboard spend/cache is aggregated separately.
        stats["transcript_bytes"] = transcript.stat().st_size
        stats["read_status"] = "partial"
        try:
            with transcript.open(encoding="utf-8") as stream:
                for line in stream:
                    event = json.loads(line)
                    if event.get("role") == "assistant":
                        stats["assistant_messages"] += 1
                    content = event.get("message", {}).get("content") or []
                    stats["tool_calls"] += sum(
                        1
                        for item in content
                        if isinstance(item, dict) and item.get("type") == "tool_use"
                    )
            stats["read_status"] = "parsed"
        except Exception:
            pass

        try:
            with transcript.open(encoding="utf-8") as stream:
                first = stream.readline()
            event = json.loads(first)
            content = event.get("message", {}).get("content") or []
            text = "\n".join(
                item.get("text") or ""
                for item in content
                if isinstance(item, dict) and item.get("type") == "text"
            )
            match = re.search(r"<user_query>\s*(.*?)\s*</user_query>", text, re.S)
            title = (match.group(1) if match else text).strip().splitlines()[0]
            stats["name"] = title[:80]
        except Exception:
            pass
        return stats


    def _tier(self, 
        context_pct: Optional[float],
        usage: Dict[str, Any],
        transcript: Optional[Dict[str, Any]] = None,
    ) -> str:
        cost_usd = self._cost_usd(usage)
        if cost_usd >= self.CRIT_USD:
            return "critical"
        if cost_usd >= self.WARN_USD:
            return "warn"
        return "none"


    def _pick_composer(self, 
        composers: List[Dict[str, Any]], composer_id: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        if composer_id:
            for c in composers:
                if c.get("composerId") == composer_id:
                    return c
            # prefix match (truncated ids)
            for c in composers:
                cid = c.get("composerId") or ""
                if cid.startswith(composer_id) or composer_id.startswith(cid[:12]):
                    return c
            return None
        # Most recently updated with a context reading
        ranked = [
            c
            for c in composers
            if c.get("contextUsagePercent") is not None and not c.get("isArchived")
        ]
        ranked.sort(key=lambda c: int(c.get("lastUpdatedAt") or 0), reverse=True)
        return ranked[0] if ranked else None


    def _extract_composer_id(self, hook_event: Optional[dict]) -> Optional[str]:
        if not hook_event:
            return None
        for key in (
            "composerId",
            "conversationId",
            "composer_id",
            "conversation_id",
        ):
            v = hook_event.get(key)
            if isinstance(v, str) and v:
                return v
        # Nested common shapes
        for nest in ("composer", "conversation", "session", "metadata"):
            obj = hook_event.get(nest)
            if isinstance(obj, dict):
                for key in ("composerId", "conversationId", "id"):
                    v = obj.get(key)
                    if isinstance(v, str) and v:
                        return v
        return None


    def _alerted_state(self) -> dict:
        return self._load_json(self.ALERTED_PATH, {})


    def _should_alert(self, alerted: dict, composer_id: str, tier: str) -> Tuple[bool, bool]:
        """Return (should_whatsapp, should_followup).

        Followup only on first warn (or first time we ever alert this id).
        WhatsApp on new tier or 24h re-alert at same/higher tier.
        """
        if tier == "none":
            return False, False
        entry = alerted.get(composer_id) or {}
        prev_tier = entry.get("tier") or "none"
        last_at = float(entry.get("alerted_at") or 0)
        followup_sent = bool(entry.get("followup_sent"))
        rank_new = TIER_RANK[tier]
        rank_old = TIER_RANK.get(prev_tier, 0)

        upgrade = rank_new > rank_old
        stale = (self._now() - last_at) >= self.REALERT_SEC if last_at else True
        should_wa = upgrade or (rank_new >= rank_old and stale and rank_new > 0)
        should_followup = (not followup_sent) and rank_new >= TIER_RANK["warn"]
        return should_wa, should_followup


    def _mark_alerted(self, 
        alerted: dict,
        composer_id: str,
        tier: str,
        *,
        sent_wa: bool,
        sent_followup: bool,
    ) -> None:
        prev = alerted.get(composer_id) or {}
        entry = {
            "tier": tier
            if TIER_RANK[tier] >= TIER_RANK.get(prev.get("tier") or "none", 0)
            else prev.get("tier"),
            "alerted_at": self._now() if sent_wa else float(prev.get("alerted_at") or self._now()),
            "followup_sent": bool(prev.get("followup_sent")) or sent_followup,
            "name": prev.get("name"),
        }
        alerted[composer_id] = entry
        self._save_json(self.ALERTED_PATH, alerted)


    def evaluate_one(self, 
        composer: Dict[str, Any],
        usage: Dict[str, Dict[str, Any]],
        alerted: dict,
        transcript: Optional[Dict[str, Any]] = None,
    ) -> dict:
        cid = composer.get("composerId") or ""
        transcript = transcript or self._transcript_stats(cid)
        name = composer.get("name") or transcript.get("name") or ""
        ctx = composer.get("contextUsagePercent")
        try:
            ctx_f: Optional[float] = float(ctx) if ctx is not None else None
        except (TypeError, ValueError):
            ctx_f = None
        worker_ids = list(transcript.get("worker_ids") or self._worker_ids(cid))
        usage_row = self._sum_usage([cid, *worker_ids], usage)
        charged = self._cost_usd(usage_row)
        invoice = float(usage_row.get("charged_usd") or 0)
        cache_tokens = int(usage_row.get("cache_read_tokens") or 0)
        events = int(usage_row.get("events") or 0)
        subagents = int(transcript.get("subagents") or 0)
        assistant_messages = int(transcript.get("assistant_messages") or 0)
        tool_calls = int(transcript.get("tool_calls") or 0)
        transcript_bytes = int(transcript.get("transcript_bytes") or 0)
        tier = self._tier(ctx_f, usage_row, transcript)
        reasons = self._trip_reasons(ctx_f, usage_row, transcript, tier)
        should_wa, should_followup = self._should_alert(alerted, cid, tier)
        return {
            "composerId": cid,
            "name": name,
            "tier": tier,
            "tripReasons": reasons,
            "contextPct": ctx_f,
            "chargedDollars": round(invoice, 2),
            "tokenCostDollars": round(charged, 2),
            "cacheReadTokens": cache_tokens,
            "events": events,
            "subagents": subagents,
            "assistantMessages": assistant_messages,
            "toolCalls": tool_calls,
            "transcriptBytes": transcript_bytes,
            "transcriptReadStatus": transcript.get("read_status", "caller-supplied-unverified"),
            "workerIds": worker_ids,
            "missingUsageIds": usage_row["missing_usage_ids"],
            "lastUpdatedAt": composer.get("lastUpdatedAt"),
            "should_alert": should_wa,
            "should_followup": should_followup,
            "wa_message": self._wa_message(
                name,
                ctx_f,
                charged,
                tier,
                cache_tokens,
                events,
                subagents,
                assistant_messages,
                tool_calls,
                reasons,
            )
            if tier != "none"
            else "",
            "followup_message": self._followup_message(
                name,
                ctx_f,
                charged,
                cache_tokens,
                events,
                subagents,
                assistant_messages,
                tool_calls,
                tier,
            )
            if should_followup
            else "",
        }


    def scan_all(self, 
        composers: List[Dict[str, Any]],
        usage: Dict[str, Dict[str, Any]],
        limit: int,
    ) -> List[dict]:
        rows = []
        seen = set()
        worker_seen: set[str] = set()
        archived_targets = self._archived_target_ids()
        for c in composers:
            if c.get("isArchived"):
                continue
            cid = c.get("composerId") or ""
            if cid in archived_targets:
                continue
            seen.add(cid)
            ctx = c.get("contextUsagePercent")
            try:
                ctx_f = float(ctx) if ctx is not None else None
            except (TypeError, ValueError):
                ctx_f = None
            transcript = self._transcript_stats(cid)
            worker_ids = list(transcript.get("worker_ids") or [])
            worker_seen.update(worker_ids)
            usage_row = self._sum_usage([cid, *worker_ids], usage)
            charged = self._cost_usd(usage_row)
            tier = self._tier(ctx_f, usage_row, transcript)
            reasons = self._trip_reasons(ctx_f, usage_row, transcript, tier)
            if tier == "none" and (ctx_f or 0) < self.notable_context_percent and charged < self.WARN_USD:
                continue
            rows.append(
                {
                    "composerId": cid,
                    "name": c.get("name") or "",
                    "tier": tier,
                    "tripReasons": reasons,
                    "contextPct": ctx_f,
                    "chargedDollars": round(float(usage_row.get("charged_usd") or 0), 2),
                    "tokenCostDollars": round(charged, 2),
                    "cacheReadTokens": int(usage_row.get("cache_read_tokens") or 0),
                    "events": int(usage_row.get("events") or 0),
                    "subagents": int(transcript.get("subagents") or 0),
                    "assistantMessages": int(
                        transcript.get("assistant_messages") or 0
                    ),
                    "toolCalls": int(transcript.get("tool_calls") or 0),
                    "transcriptBytes": int(transcript.get("transcript_bytes") or 0),
                    "transcriptReadStatus": transcript.get("read_status", "caller-supplied-unverified"),
                    "workerIds": worker_ids,
                    "missingUsageIds": usage_row["missing_usage_ids"],
                    "lastUpdatedAt": c.get("lastUpdatedAt"),
                }
            )
        for cid, usage_row in usage.items():
            if cid in seen or cid in worker_seen:
                continue
            if cid in archived_targets:
                continue
            transcript = self._transcript_stats(cid)
            if not transcript.get("transcript_bytes"):
                continue
            worker_ids = list(transcript.get("worker_ids") or [])
            worker_seen.update(worker_ids)
            aggregated = self._sum_usage([cid, *worker_ids], usage)
            tier = self._tier(None, aggregated, transcript)
            reasons = self._trip_reasons(None, aggregated, transcript, tier)
            charged = self._cost_usd(aggregated)
            if tier == "none" and charged < self.WARN_USD:
                continue
            rows.append(
                {
                    "composerId": cid,
                    "name": transcript.get("name") or "",
                    "tier": tier,
                    "tripReasons": reasons,
                    "contextPct": None,
                    "chargedDollars": round(float(aggregated.get("charged_usd") or 0), 2),
                    "tokenCostDollars": round(charged, 2),
                    "cacheReadTokens": int(aggregated.get("cache_read_tokens") or 0),
                    "events": int(aggregated.get("events") or 0),
                    "subagents": int(transcript.get("subagents") or 0),
                    "assistantMessages": int(
                        transcript.get("assistant_messages") or 0
                    ),
                    "toolCalls": int(transcript.get("tool_calls") or 0),
                    "transcriptBytes": int(transcript.get("transcript_bytes") or 0),
                    "transcriptReadStatus": transcript.get("read_status", "caller-supplied-unverified"),
                    "workerIds": worker_ids,
                    "missingUsageIds": aggregated["missing_usage_ids"],
                    "lastUpdatedAt": None,
                }
            )
        rows.sort(
            key=lambda r: (
                TIER_RANK.get(r["tier"], 0),
                r["tokenCostDollars"] or 0,
                r["contextPct"] or 0,
            ),
            reverse=True,
        )
        return rows[:limit]


    def _tier_counts(self, rows: List[dict]) -> Dict[str, int]:
        counts = {"critical": 0, "warn": 0, "none": 0}
        for row in rows:
            tier = str(row.get("tier") or "none")
            counts[tier] = counts.get(tier, 0) + 1
        return counts


    def _print_scan_summary(self, rows: List[dict], *, disabled: bool, path: Optional[Path] = None) -> None:
        counts = self._tier_counts(rows)
        parts = [
            f"Mega-chat summary · {len(rows)} notable",
            f"critical={counts.get('critical', 0)}",
            f"warn={counts.get('warn', 0)}",
            f"warn≥${self.WARN_USD:.0f}/crit≥${self.CRIT_USD:.0f}",
        ]
        if disabled:
            parts.append("NOTIFY OFF")
        if path is not None:
            parts.append(f"json={path}")
        print(" · ".join(parts))
        for row in rows[:5]:
            trip = ",".join(row.get("tripReasons") or []) or "-"
            print(
                f"  {row.get('tier', '?'):8s}  ${float(row.get('tokenCostDollars') or 0):6.2f}  "
                f"msg={int(row.get('assistantMessages') or 0):3d}  "
                f"tools={int(row.get('toolCalls') or 0):3d}  "
                f"trip={trip}  "
                f"{(row.get('name') or '(untitled)')[:40]}  "
                f"{str(row.get('composerId') or '')[:8]}"
            )
        if len(rows) > 5:
            print(f"  … {len(rows) - 5} more (open json file / raise --limit; do not dump full JSON in-chat)")

