# Optional advisory tool-I/O checker

`scripts/tool_io_guard.py` contains the original bulk-command/read heuristics,
heredoc/input classification, pre/post event handlers, local hourly aggregation
and explicitly requested summary reporting. It does not execute commands, install
hooks, find transcripts, call a provider or acquire counters automatically.
The original executable wrapper and active host configuration remain separate.

Requirements: Python3.11+ standard library on a POSIX/Linux host, plus an explicitly
chosen existing owner-private directory for local metadata. Linux synthetic tests
are qualified; other operating systems and live editor registration are not.
No additional package, external service, network or credentials are required.
Git/GitHub/serial/container command names in the regexes are classified as strings,
not dependencies this helper executes. Import does not discover a home directory
or write state.

Construct `ToolIoGuard(state_dir=ABSOLUTE_PRIVATE_DIRECTORY, thresholds=VALUES)`.
The directory must already exist, belong to the executing UID, have no group/other
permission bits and not itself be a symlink. Supply every positive integer byte
threshold explicitly; no product spending or input/output quota is selected:

```text
WARN_RESULT_BYTES HARD_RESULT_BYTES
WARN_GENERATION_BYTES HARD_GENERATION_BYTES
WARN_INPUT_BYTES HARD_INPUT_BYTES HARD_HEREDOC_BYTES
READ_HARD_BYTES STATUS_READ_MAX_BYTES MIN_INPUT_SAMPLE_BYTES
```

Generation thresholds are retained for legacy compatibility, not implemented
generation enforcement. The host chooses policy; fixture threshold values in tests
are not recommendations. Construction copies the mapping and writes nothing.

Call `handle_pre(event)` for a supplied event or `handle_post(event)` to record
supplied observations. `handle_summary(hours=...)` prints a local summary only
when explicitly invoked. Event and hourly metadata include supplied conversation,
generation and tool-use identifiers, sizes and classifications; keep that store
private. No command bodies or tool-output bodies are recorded by these handlers.
Input must have been acquired under the caller's explicit bounds and authority.
The methods do not validate authorization or redact arbitrary caller data.

The post-handler counts string output as UTF8 bytes, correcting the old character
count for non-ASCII text. JSON object/list output retains legacy `json.dumps`
representation counting, not a claim about a host's actual transport encoding.
None is zero output; numeric zero is a one-byte textual value. Explicit timestamp
zero is preserved rather than replaced by the current time. Provider token usage,
cached work, billing and savings cannot be inferred from these local byte counts.

## Limits and host responsibilities

These are legacy regex heuristics, not a complete shell parser, sandbox, prompt
injection defence or mandatory security boundary. A result of `allow` is only an
advisory formatting result; it is not permission. Offset/limit presence, filters
and redirections are heuristically recognised, not proof of bounded acquisition.
Preserve mandatory independent authority/security/review controls separately.

Host storage must be trusted, private and single-writer. The inherited JSONL
append and temporary-replacement aggregation do not provide concurrent-writer
coordination, hostile-file protection, retention limits, signed evidence custody
or a crash-consistent transaction across both files. Local metering errors remain
best-effort and are caught by the legacy handlers. Do not treat missing metadata
as zero measured usage, or a successful advisory response as proof of persistence.
No periodic accounting or notifications are scheduled. Private registries, approval
services, hooks, actual threshold choices and notification policy are not bundled.

Tests retain all23 original checker regressions with only the loader, explicit
temporary host fixture and synthetic example path adapted. Additional tests cover
explicit policy/storage, instance separation, Unicode counts and timestamp zero.
This establishes offline source behaviour, not live Cursor/Codex adoption.
