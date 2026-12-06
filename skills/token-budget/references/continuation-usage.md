# Requested continuation-counter diagnosis

The optional first-party [reader](../scripts/ci_continuation_usage.py) parses one
local Codex JSONL rollout to correlate one provider-event wake with a completed
turn and its latest structured cumulative counters. Python3.11+ standard library.
It makes no model, provider, network, billing, message or CI call and writes no
report file. Loading this skill does not run it, discover chats or start accounting.
Use only for an explicitly requested diagnostic; migration tests use synthetic files.

Run from the skill folder with explicit input, expected thread and event ID:

```text
python3 -I -B scripts/ci_continuation_usage.py --rollout /approved/rollout.jsonl --thread 00000000-0000-4000-8000-000000000001 --event-id foundries:example-factory:123
```

Alternatively select an explicit --codex-home root plus --thread. That searches
its sessions/archived_sessions layouts for the requested thread and chooses the
latest matching file by mtime. It is not ambient-home discovery or proof that the
chosen file is authoritative. Duplicate/forked histories can need manual selection;
prefer an exact approved rollout path. No default environment/home lookup remains.
The caller owns resource authority, acquisition deadlines, safe paths, file
ownership/symlink/concurrent-write checks and privacy. No sandbox is supplied;
large JSONL records can consume memory and the supplied root search is unbounded
by this helper. Missing/incomplete/forked/schema-incompatible data is not zero use.

The reader validates the existing Foundries event shape or generic GitHub
owner/repository/run/attempt shape. The private donor admitted one particular
GitHub repository; that account binding stays in the private caller/continuation
service, not this generic observational parser. Accepted text never admits a
provider, resource or operation. Installed provider allowlists are unchanged.

Only a bounded codex_app/send_message_to_thread function-output record with the
provider-event marker and valid turn UUID qualifies as a wake; an ordinary message
mention does not. Marker matching rejects longer IDs sharing a prefix. Duplicate
wakes and conflicting thread metadata fail. Malformed JSON/object shapes are
counted and skipped, not silently counted as valid evidence. This format-specific
parser does not authenticate metadata, a notification, author or provider receipt.
The exact transport/schema must be checked before interpreting a real report.

A turn needs start/completion records with timezone-aware ordered timestamps and
structured nonnegative integer counters. Booleans are not counters and cached
input cannot exceed input. The latest turn counter record is treated as cumulative;
that assumption is not verified by summing response records. The response count is
number of counter records, not guaranteed provider requests. Reported total falls
back to input plus output when missing/zero, preserving the existing contract;
provider cache-write/reasoning semantics may differ. These local counters are
neither invoice totals nor cost-equivalent usage; cost remains unavailable.

Output includes event/thread/turn IDs, timing and counters, not message content
or raw log lines. Those identifiers can still be private and require review before
disclosure. Parsing performs multiple reads without an atomic file snapshot;
thread identity is rechecked by the CLI but this does not establish immutable
source provenance. Unknown evidence remains unknown. No quota, cap, reservation,
spending ledger, monitor, alert, hook or automatic continuation is introduced.

All four original synthetic regressions retained, with private identifiers replaced.
Additional boundary tests cover exact event matching, malformed records, counters,
timezones, conflicting identity and explicit CLI selection. Actual transcripts,
provider contracts, continuation/admission/replay services and live billing remain
outside this source-only qualification.
