# Optional large-chat diagnostics

`scripts/large_chat.py` preserves usage aggregation, invoice/token-cost separation,
current-period field decoding, supplied-composer selection, explicit-project-root
transcript statistics, archived-target filtering, cache refresh/rebuild logic,
advisory tier/deduplication planning and compact local reporting. It is not a
running collector, billing authority, permission service or notification sender.
Use only for an explicitly requested diagnostic; no periodic accounting is added.

Python3.11+ standard library on a Linux/POSIX host is required. No network/client,
credential manager, native database reader or subprocess is bundled. Synthetic
Linux tests establish offline behaviour, not live API/editor support. The native
credential lookup, composer database, HTTP client, sender, CLI/registered hooks and
personal message wording remain separately configured private adapters.

Construct `LargeChatDiagnostics` with all of these explicit keyword arguments:

```text
state_dir projects_dir warn_usd critical_usd cache_ttl_seconds realert_seconds
page_size max_pages notable_context_percent
```

Both directories must exist, be absolute and not themselves be symlinks. The state
root must belong to the executing UID and have no group/other permission bits.
Constructor writes nothing. Policy numbers must be finite/nonnegative; critical
must be at least warning; page counts must be positive integers. Fixture values
are not product defaults. These parameters classify requested observations; they
do not impose spending limits or confer rights. Generation/cache/context/transcript
volume is reported, not automatically a dollar-tier trigger.

`evaluate_one(composer, usage, alerted, transcript=...)` and
`scan_all(composers, usage, limit=...)` consume supplied objects. Transcript/worker
fallbacks inspect only the explicitly configured project tree or a supplied hook
path. Such a path is caller-selected input, not a confinement or authorization
boundary: validate identity and permitted paths before calling. The legacy prefix
composer matcher is approximate, not proof of identity. Use exact verified IDs
for consequential callers. Missing or partial transcript reads are marked by
`transcriptReadStatus`; `parsed` is not a source-stability attestation. Parent
transcript bytes/messages/tools are parent-only; supplied worker usage is summed
separately. Duplicate IDs within an aggregate are counted once. Missing usage IDs
are retained in `missingUsageIds`, not silently established as zero measured use.

## Explicit optional adapters

Optional constructor callables are `auth_token()`, `dashboard(token, endpoint,
payload)`, `message_builder(...)` and `followup_builder(...)`. None is discovered
or invoked on import/construction. Missing auth returns None; a missing dashboard
raises if called; absent builders return empty strings. No sender exists.
Callables are trusted caller code, not verified or sandboxed here. Their identity,
authority, disclosure destination, response schema/acquisition bounds, whole-job
deadline and any credential handling remain the host's responsibilities. Never
interpret a callback or receipt as execution authority.

`_fetch_usage_by_conv()` is offline by default. It reads only the explicit local
cache and never requests credentials in that mode. `offline=False` explicitly
selects the provisioned adapters. There is no default HTTP/endpoint client or
credential lookup; no live calls were used in qualification. Endpoint strings
and cents decoding retain the original Cursor Dashboard schema, not a universal
provider contract. No retry service, paid provider/model or listener is created.

Inspect `last_fetch_status`: not-requested, cache-ttl, offline-cache, no-auth-cache,
invalid-cycle-cache, refreshed, refresh-failed-cache or page-limit-incomplete-cache.
Cached/empty fallback is not current measured zero. Exhausting the explicit page
coverage leaves old cache/timestamps unchanged, rather than accepting a truncated
refresh. A full final page requires another page to prove completion. Forced and
legacy charged-only refreshes rebuild rather than double-add old aggregates.
State metadata records cycle/time; TTL is not independent proof of freshness.

## Retained limitations

Legacy JSON/numeric coercion is not strict schema/finite-number validation.
Unrecognised/missing counters can remain zero-valued lower bounds; missing ID
metadata is not proof every field/event was covered. Cents fallback conventions
separate invoice settlement from token-work cost but do not validate actual bills.
Do not sum parent and worker scan rows as a new billing total: rows can overlap.
Incremental millisecond watermarks do not prove late/backfilled events were
acquired; force a separately authorised complete refresh when needed.

Transcript reads and directory discovery are inherited trusted-local-file code,
not an untrusted-input containment mechanism or acquisition deadline. Corrupt
rows can leave partial statistics. Cache/alert JSON uses best-effort, trusted-
directory single-writer temporary replacement, not concurrency coordination,
hostile-file protection, guaranteed persistence or signed evidence custody.
Caller file permissions and destinations remain essential. Output names can
contain text derived from private transcripts; this module is not redaction.

`should_alert`/`should_followup` and `_should_alert` are advisory plans only,
not approval to notify, spend, spawn agents or block a prompt. `_mark_alerted`
persists caller-reported outcomes only on explicit invocation. No native parent
prompt block or active subagent policy is changed. The host owns delivery,
follow-up loops, recipients, consent and quiet policy. No active caller has been
switched to this source.

All18 applicable original diagnostic regressions remain with explicit temporary
layout/policy and fake adapters. Five native-hook/personal-message tests stay with
their private owners, not claimed as public passes. Additional tests cover policy,
offline defaults, explicit fake refreshes, capped-page preservation, missing usage,
partial transcripts and no implicit credentials/notifications/home lookup.
