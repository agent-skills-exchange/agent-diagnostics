"""Preserved original diagnostic regressions; native control tests stay private."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "skills/token-budget/scripts/large_chat.py"
SPEC = importlib.util.spec_from_file_location("large_chat_check", SCRIPT)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
mega = None


class LargeChatCheckTests(unittest.TestCase):
    def setUp(self):
        global mega
        self.private_store = tempfile.TemporaryDirectory()
        self.addCleanup(self.private_store.cleanup)
        mega = module.LargeChatDiagnostics(
            state_dir=Path(self.private_store.name), projects_dir=Path(self.private_store.name),
            warn_usd=5, critical_usd=10, cache_ttl_seconds=300, realert_seconds=86400,
            page_size=500, max_pages=40, notable_context_percent=50)

    def test_explicit_unknown_conversation_does_not_fall_back(self):
        composers = [
            {
                "composerId": "legacy-composer",
                "contextUsagePercent": 90,
                "lastUpdatedAt": 999,
            }
        ]
        self.assertIsNone(mega._pick_composer(composers, "dashboard-conversation"))

    def test_cache_read_tokens_do_not_trip_tier(self):
        usage = mega._empty_usage()
        usage["cache_read_tokens"] = 80_000_000
        usage["charged_usd"] = 0.5
        usage["events"] = 3
        self.assertEqual(mega._tier(None, usage, {}), "none")

    def test_charged_usd_trips_critical(self):
        usage = mega._empty_usage()
        usage["charged_usd"] = mega.CRIT_USD
        self.assertEqual(mega._tier(None, usage, {}), "critical")

    def test_subagent_count_is_reported_only(self):
        usage = mega._empty_usage()
        self.assertEqual(
            mega._tier(None, usage, {"subagents": 3}),
            "none",
        )
        self.assertEqual(
            mega._tier(None, usage, {"subagents": 100}),
            "none",
        )

    def test_small_fresh_chat_is_allowed(self):
        usage = mega._empty_usage()
        usage["cache_read_tokens"] = 2_000_000
        usage["events"] = 3
        transcript = {"subagents": 1, "transcript_bytes": 50_000}
        self.assertEqual(mega._tier(20, usage, transcript), "none")

    def test_context_turn_and_tool_counts_are_reported_only(self):
        usage = mega._empty_usage()
        self.assertEqual(
            mega._tier(
                100,
                usage,
                {"assistant_messages": 1000},
            ),
            "none",
        )
        self.assertEqual(
            mega._tier(None, usage, {"tool_calls": 1000, "transcript_bytes": 1000000}),
            "none",
        )
        usage["events"] = 1000
        self.assertEqual(mega._tier(100, usage, {}), "none")

    def test_transcript_root_prefers_project_with_workers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            conversation_id = "chat-dup"
            empty = (
                root
                / "empty-window"
                / "agent-transcripts"
                / conversation_id
                / f"{conversation_id}.jsonl"
            )
            live = (
                root
                / "data-drive-project"
                / "agent-transcripts"
                / conversation_id
                / f"{conversation_id}.jsonl"
            )
            empty.parent.mkdir(parents=True)
            live.parent.mkdir(parents=True)
            empty.write_text('{"role":"user"}\n', encoding="utf-8")
            live.write_text(
                '{"role":"user"}\n{"role":"assistant","message":{"content":[]}}\n',
                encoding="utf-8",
            )
            (live.parent / "subagents").mkdir()
            (live.parent / "subagents" / "worker.jsonl").write_text(
                '{"role":"assistant"}\n', encoding="utf-8"
            )
            original = mega.PROJECTS_DIR
            mega.PROJECTS_DIR = root
            try:
                stats = mega._transcript_stats(conversation_id)
            finally:
                mega.PROJECTS_DIR = original
            self.assertEqual(stats["worker_ids"], ["worker"])
            self.assertEqual(stats["subagents"], 1)
            self.assertEqual(stats["transcript_bytes"], live.stat().st_size)

    def test_transcript_stats_count_messages_and_tool_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            conversation_id = "chat-123"
            transcript = (
                root
                / "project"
                / "agent-transcripts"
                / conversation_id
                / f"{conversation_id}.jsonl"
            )
            transcript.parent.mkdir(parents=True)
            rows = [
                {
                    "role": "assistant",
                    "message": {
                        "content": [
                            {"type": "text", "text": "working"},
                            {"type": "tool_use", "name": "Shell"},
                        ]
                    },
                },
                {
                    "role": "assistant",
                    "message": {
                        "content": [
                            {"type": "tool_use", "name": "Read"},
                            {"type": "tool_use", "name": "rg"},
                        ]
                    },
                },
            ]
            transcript.write_text(
                "".join(json.dumps(row) + "\n" for row in rows),
                encoding="utf-8",
            )
            subagent_dir = transcript.parent / "subagents"
            subagent_dir.mkdir()
            subagent = subagent_dir / "worker.jsonl"
            subagent.write_text(
                "".join(json.dumps(row) + "\n" for row in rows * 100),
                encoding="utf-8",
            )
            original = mega.PROJECTS_DIR
            mega.PROJECTS_DIR = root
            try:
                stats = mega._transcript_stats(conversation_id)
            finally:
                mega.PROJECTS_DIR = original
            self.assertEqual(stats["assistant_messages"], 2)
            self.assertEqual(stats["tool_calls"], 3)
            self.assertEqual(stats["subagents"], 1)
            self.assertEqual(stats["worker_ids"], ["worker"])
            self.assertEqual(stats["transcript_bytes"], transcript.stat().st_size)

    def test_parent_plus_worker_usage_raises_tier(self):
        usage = {
            "parent": {
                "charged_usd": 5.52,
                "events": 37,
                "input_tokens": 1,
                "output_tokens": 1,
                "cache_read_tokens": 1_000_000,
            },
            "worker-a": {
                "charged_usd": 5.93,
                "events": 24,
                "input_tokens": 1,
                "output_tokens": 1,
                "cache_read_tokens": 2_000_000,
            },
        }
        aggregated = mega._sum_usage(["parent", "worker-a"], usage)
        self.assertEqual(aggregated["charged_usd"], 11.45)
        self.assertEqual(aggregated["token_cost_usd"], 11.45)
        self.assertEqual(aggregated["events"], 61)
        self.assertEqual(aggregated["cache_read_tokens"], 3_000_000)
        self.assertEqual(mega._tier(None, usage["parent"], {}), "warn")
        self.assertEqual(mega._tier(None, aggregated, {}), "critical")

        action = mega.evaluate_one(
            {"composerId": "parent", "name": "demo"},
            usage,
            {},
            {
                "transcript_bytes": 1000,
                "subagents": 1,
                "assistant_messages": 10,
                "tool_calls": 10,
                "name": "demo",
                "worker_ids": ["worker-a"],
            },
        )
        self.assertEqual(action["tier"], "critical")
        self.assertEqual(action["chargedDollars"], 11.45)
        self.assertEqual(action["tokenCostDollars"], 11.45)
        self.assertEqual(action["events"], 61)
        self.assertEqual(action["workerIds"], ["worker-a"])

    def test_action_separates_invoice_from_token_work_cost(self):
        usage = {"chat": {"charged_usd": 1.25, "token_cost_usd": 6.0}}
        with mock.patch.object(mega, "_worker_ids", return_value=[]):
            action = mega.evaluate_one(
                {"composerId": "chat"}, usage, {}, transcript={}
            )
        self.assertEqual(action["chargedDollars"], 1.25)
        self.assertEqual(action["tokenCostDollars"], 6.0)

    def test_scan_rows_only_report_cost_as_trip_reason(self):
        composer = {"composerId": "chat-1", "contextUsagePercent": 95}
        with mock.patch.object(mega, "_archived_target_ids", return_value=set()):
            with mock.patch.object(mega, "_transcript_stats", return_value={}):
                rows = mega.scan_all([composer], {"chat-1": {"token_cost_usd": 6}}, limit=5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["tripReasons"], ["token_cost"])

    def test_legacy_charged_only_cache_rebuilds_full_cycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            usage_path = root / "usage.json"
            spend_path = root / "spend.json"
            usage_path.write_text(json.dumps({
                "fetched_at": 100,
                "cycle_start": "start",
                "by_conv": {"chat": {"charged_usd": 9, "events": 9}},
            }), encoding="utf-8")
            original_usage = mega.USAGE_CACHE_PATH
            original_spend = mega.TOKEN_COST_CACHE_PATH
            mega.USAGE_CACHE_PATH = usage_path
            mega.TOKEN_COST_CACHE_PATH = spend_path
            starts = []

            def dashboard(_token, path, payload=None):
                if path.endswith("GetCurrentPeriodUsage"):
                    return {"billingCycleStart": "start", "billingCycleEnd": "end"}
                starts.append(payload["startDate"])
                return {"usageEventsDisplay": [{
                    "conversationId": "chat", "chargedCents": 25,
                    "tokenUsage": {"totalCents": 50},
                }]}

            try:
                with mock.patch.object(mega, "_auth_token", return_value="token"):
                    with mock.patch.object(mega, "_post_dashboard", side_effect=dashboard):
                        usage = mega._fetch_usage_by_conv(force=False, offline=False)
            finally:
                mega.USAGE_CACHE_PATH = original_usage
                mega.TOKEN_COST_CACHE_PATH = original_spend
            self.assertEqual(starts, ["start"])
            self.assertEqual(usage["chat"]["token_cost_usd"], 0.50)
            self.assertEqual(usage["chat"]["events"], 1)

    def test_forced_usage_refresh_rebuilds_instead_of_double_counting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            usage_path = root / "usage.json"
            spend_path = root / "spend.json"
            usage_path.write_text(
                json.dumps(
                    {
                        "fetched_at": 100,
                        "cycle_start": "start",
                        "cycle_end": "end",
                        "by_conv": {
                            "chat": {
                                "charged_usd": 9,
                                "events": 9,
                                "input_tokens": 9,
                                "output_tokens": 9,
                                "cache_read_tokens": 9,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            original_usage = mega.USAGE_CACHE_PATH
            original_spend = mega.TOKEN_COST_CACHE_PATH
            mega.USAGE_CACHE_PATH = usage_path
            mega.TOKEN_COST_CACHE_PATH = spend_path

            def dashboard(_token, path, _payload=None):
                if path.endswith("GetCurrentPeriodUsage"):
                    return {"billingCycleStart": "start", "billingCycleEnd": "end"}
                return {
                    "usageEventsDisplay": [
                        {
                            "conversationId": "chat",
                            "chargedCents": 25,
                            "tokenUsage": {
                                "inputTokens": 1,
                                "outputTokens": 2,
                                "cacheReadTokens": 3,
                                "totalCents": 50,
                            },
                        },
                        {
                            "conversationId": "chat",
                            "chargedCents": 125,
                            "tokenUsage": {"totalCents": 0},
                        },
                    ]
                }

            try:
                with mock.patch.object(mega, "_auth_token", return_value="token"):
                    with mock.patch.object(mega, "_post_dashboard", side_effect=dashboard):
                        usage = mega._fetch_usage_by_conv(force=True, offline=False)
            finally:
                mega.USAGE_CACHE_PATH = original_usage
                mega.TOKEN_COST_CACHE_PATH = original_spend

            self.assertEqual(usage["chat"]["events"], 2)
            self.assertEqual(usage["chat"]["charged_usd"], 1.50)
            self.assertEqual(usage["chat"]["token_cost_usd"], 1.75)
            self.assertEqual(usage["chat"]["cache_read_tokens"], 3)
            self.assertEqual(mega._cost_usd(usage["chat"]), 1.75)

    def test_included_zero_invoice_uses_token_cents_as_cost(self):
        usage = {
            "charged_usd": 0.0,
            "token_cost_usd": 4.03,
            "events": 4,
        }
        self.assertEqual(mega._cost_usd(usage), 4.03)
        self.assertEqual(
            mega._event_token_cost_usd(
                {"chargedCents": 0},
                {"totalCents": 403},
            ),
            4.03,
        )
        self.assertEqual(
            mega._event_token_cost_usd(
                {"chargedCents": 125},
                {"totalCents": 0},
            ),
            1.25,
        )
        self.assertEqual(
            mega._tier(0, usage, {"tool_calls": 0, "assistant_messages": 0}),
            "none",
        )
        self.assertEqual(
            mega._tier(0, {"charged_usd": 0, "token_cost_usd": 6.0}, {}),
            "warn",
        )

    def test_pool_from_period_reads_plan_usage(self):
        pool = mega._pool_from_period(
            {
                "planUsage": {
                    "autoPercentUsed": 100,
                    "apiPercentUsed": 40,
                },
                "spendLimitUsage": {
                    "individualLimit": 200000,
                    "individualRemaining": 98862,
                },
            }
        )
        self.assertEqual(pool["auto_pct"], 100)
        self.assertEqual(pool["api_pct"], 40)
        self.assertEqual(pool["on_demand_limit_usd"], 2000.0)
        self.assertAlmostEqual(pool["on_demand_used_usd"], 1011.38, places=1)

    def test_pool_uses_cents_even_for_small_spend_limit(self):
        pool = mega._pool_from_period({
            "spendLimitUsage": {"individualLimit": 50, "individualRemaining": 25}
        })
        self.assertEqual(pool["on_demand_limit_usd"], 0.50)
        self.assertEqual(pool["on_demand_used_usd"], 0.25)

    def test_pool_does_not_guess_spend_cap_units(self):
        pool = mega._pool_from_period({
            "spendCapUsage": {"personalLimit": 50, "personalRemaining": 25}
        })
        self.assertIsNone(pool["on_demand_limit_usd"])
        self.assertIsNone(pool["on_demand_used_usd"])

    def test_trip_reasons_only_include_dollars(self):
        usage = {"charged_usd": 0.0, "token_cost_usd": 4.03, "events": 3}
        transcript = {
            "tool_calls": 1000,
            "assistant_messages": 10,
            "subagents": 0,
            "transcript_bytes": 0,
        }
        tier = mega._tier(10, usage, transcript)
        self.assertEqual(tier, "none")
        self.assertEqual(
            mega._trip_reasons(10, usage, transcript, tier),
            [],
        )
        usage["token_cost_usd"] = 5.01
        tier = mega._tier(10, usage, transcript)
        self.assertEqual(tier, "warn")
        self.assertEqual(mega._trip_reasons(10, usage, transcript, tier), ["token_cost"])
