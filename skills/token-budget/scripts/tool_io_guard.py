"""Optional legacy advisory command checks and explicitly invoked local reporting.

No authorization verifier, shell execution, ambient home lookup or active hook.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

ALWAYS_ALLOW_TOOLS = {
    "StrReplace",
    "Write",
    "Delete",
    "EditNotebook",
    "TodoWrite",
    "AskQuestion",
    "SwitchMode",
    "AwaitShell",
    "CallMcpTool",
    "GetMcpTools",
    "FetchMcpResource",
}

BULK_READ_TOOLS = {"Read", "ReadFile", "Shell", "Grep", "rg", "Glob", "WebFetch"}

SHELL_DENY_RES = [
    (
        re.compile(
            r"(^|[;&|]\s*)(picocom|minicom|screen|tio|cu)\b",
            re.I,
        ),
        "serial/console viewer dumps unbounded I/O into chat",
    ),
    (
        re.compile(r"\b(cat|less|more)\s+[^\n|;]*\.(log|txt|jsonl|out|bin)\b", re.I),
        "reading a whole log/text dump into chat",
    ),
    (
        re.compile(r"\bjournalctl\b(?![^\n]*(-n\s+\d+|--lines=\d+|head|tail))", re.I),
        "journalctl without a line bound",
    ),
    (
        re.compile(r"\bdmesg\b(?![^\n]*(head|tail|-n\s+\d+))", re.I),
        "dmesg without a line bound",
    ),
    (
        re.compile(
            r"\b(docker|podman)\s+logs\b(?![^\n]*(--tail(=|\s)\d+|head|tail))",
            re.I,
        ),
        "container logs without --tail / head",
    ),
    (
        re.compile(
            r"\bkubectl\s+logs\b(?![^\n]*(--tail(=|\s)\d+|head|tail))",
            re.I,
        ),
        "kubectl logs without --tail / head",
    ),
    (
        re.compile(
            r"\bgit\s+show\b(?![^\n]*(--stat\b|--name-only\b|--oneline\b|--format=|--pretty=|head\b|tail\b|>\s*\S+|--\s+\S))",
            re.I,
        ),
        "unbounded git show into chat",
    ),
    (
        re.compile(
            r"\bgit\s+diff\b(?![^\n]*(--stat\b|--name-only\b|--shortstat\b|head\b|tail\b|>\s*\S+|--\s+\S))",
            re.I,
        ),
        "unbounded git diff into chat",
    ),
    (
        re.compile(
            r"\bgit\s+log\b[^\n]*-p\b(?![^\n]*(head\b|tail\b|>\s*\S+))",
            re.I,
        ),
        "unbounded git log -p into chat",
    ),
    (
        re.compile(
            r"mega-chat-check\.py\b[^\n]*--json[^\n]*--stdout\b",
            re.I,
        ),
        "mega-chat full JSON on stdout (use --summary or file write)",
    ),
    (
        re.compile(
            r"\b(cat|less|more)\s+[^\n]*scan-latest\.json\b",
            re.I,
        ),
        "dumping scan-latest.json into chat",
    ),
]

_HEREDOC_RE = re.compile(
    r"<<-?\s*['\"]?(\w+)['\"]?\n(.*?)^\s*\1\s*$",
    re.S | re.M,
)


class ToolIoGuard:
    """Use explicit host thresholds and an existing owner-private storage root.

    These legacy heuristics are not shell parsing or a security boundary.
    Construction does not create/write state; methods run only when called.
    """
    def __init__(self, *, state_dir, thresholds):
        names = frozenset(['HARD_GENERATION_BYTES', 'HARD_HEREDOC_BYTES', 'HARD_INPUT_BYTES', 'HARD_RESULT_BYTES', 'MIN_INPUT_SAMPLE_BYTES', 'READ_HARD_BYTES', 'STATUS_READ_MAX_BYTES', 'WARN_GENERATION_BYTES', 'WARN_INPUT_BYTES', 'WARN_RESULT_BYTES'])
        if set(thresholds) != names:
            raise ValueError("supply the complete explicit threshold mapping")
        if any(type(value) is not int or value <= 0 for value in thresholds.values()):
            raise ValueError("thresholds must be positive integer byte counts")
        for name, value in thresholds.items():
            setattr(self, name, value)
        root = Path(state_dir)
        if not root.is_absolute() or root.is_symlink() or not root.is_dir():
            raise ValueError("state root must be an explicit existing absolute directory")
        metadata = root.stat()
        if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
            raise ValueError("state root must be owner-private")
        self.STATE_DIR = root
        self.EVENTS_PATH = root / "events.jsonl"
        self.HOURLY_PATH = root / "hourly.json"
        self.NOTIFY_OFF = root / "notify.off"

    def _now(self) -> float:
        return time.time()


    def _hour_key(self, ts: Optional[float] = None) -> str:
        when = datetime.fromtimestamp(self._now() if ts is None else ts, tz=timezone.utc)
        return when.strftime("%Y%m%dT%H")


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


    def _redirected_to_file(self, command: str) -> bool:
        # Rough but useful: stdout/stderr redirected to a path, or tee to a path.
        if re.search(r"(^|[|&;])\s*tee\s+(\s*-a\s+)?(/|\./|~/)[^\s;|&]+", command):
            return True
        if re.search(r"(?<![2])>\s*(/|\./|~/|\$\{?\w)", command):
            return True
        return False


    def _bounded(self, command: str) -> bool:
        return bool(
            re.search(
                r"\b(head|tail|rg\b|grep\b|jq\b|--summary|-n\s+\d+|--lines=\d+|--tail(=|\s)\d+)\b",
                command,
                re.I,
            )
        )


    def _heredoc_bodies(self, command: str) -> list[str]:
        return [m.group(2) for m in _HEREDOC_RE.finditer(command or "")]


    def _classify_shell_input(self, command: str) -> Tuple[int, list[str], int]:
        """Return (input_bytes, class_tags, max_heredoc_bytes)."""
        cmd = command or ""
        input_bytes = len(cmd.encode("utf-8", errors="replace"))
        tags: list[str] = []
        bodies = self._heredoc_bodies(cmd)
        max_heredoc = max((len(b.encode("utf-8", errors="replace")) for b in bodies), default=0)
        if bodies:
            tags.append("heredoc")
        match_cmd = self._shell_for_match(cmd)
        if re.search(r"\bgit\s+commit\b", match_cmd, re.I) and bodies:
            tags.append("git_commit_heredoc")
        if re.search(r"\bgh\s+pr\s+create\b", match_cmd, re.I):
            if re.search(r"--body-file\b", match_cmd, re.I):
                tags.append("gh_pr_body_file")
            elif bodies or re.search(r"--body\b", match_cmd, re.I):
                tags.append("gh_pr_body")
        if re.search(r"\bgh\s+pr\s+create\b", match_cmd, re.I) and bodies:
            if "gh_pr_body" not in tags:
                tags.append("gh_pr_body")
        return input_bytes, tags, max_heredoc


    def _shell_for_match(self, command: str) -> str:
        """Ignore inert prose, but retain quoted shell code for deny matching."""
        text = command or ""
        text = _HEREDOC_RE.sub(" ", text)
        # Only a standalone, simple output/search command is inert. Its output
        # could otherwise be piped into a shell or written to a later-run script.
        if re.fullmatch(
            r"\s*(?:echo|printf|rg|grep)\s+[^|;&><`$\n]+"
            r"(?:\|\s*(?:head|tail|rg|grep|jq)\b[^|;&><`$\n]*)?\s*",
            text,
        ):
            return re.sub(r"'[^']*'|\"[^\"]*\"", "''", text)
        prose = re.compile(
            r"(?<!\S)(--title|--body|--grep|--message|-am|-m)"
            r"(?:\s+|=)?('([^']*)'|\"([^\"]*)\")"
        )

        def strip_inert_prose(match: re.Match[str]) -> str:
            double_quoted = match.group(4)
            # Command substitutions execute in double quotes, not single quotes.
            if double_quoted is not None and ("$(" in double_quoted or "`" in double_quoted):
                return match.group(0)
            return f"{match.group(1)} ''"

        def mask_only_known_prose(match: re.Match[str]) -> str:
            prefix = text[: match.start()]
            # A flag is inert prose only in the command that owns it. In
            # particular, an interpreter or a later command's -m must not hide
            # executable quoted text from the deny checks.
            segment = re.split(r"[;&|\n]", prefix)[-1]
            if re.search(r"[`$()]", segment):
                return match.group(0)
            if not re.match(r"\s*(?:gh\s+(?:pr|issue)\b|git\s+(?:commit|log)\b)", segment):
                return match.group(0)
            flag = match.group(1)
            if segment.lstrip().startswith("git "):
                if flag not in {"--grep", "--message", "-am", "-m"}:
                    return match.group(0)
            elif flag not in {"--title", "--body"}:
                return match.group(0)
            return strip_inert_prose(match)

        text = prose.sub(mask_only_known_prose, text)
        # An output builtin before a command separator cannot execute its quoted
        # argument; a pipe to bash/eval is deliberately not masked.
        text = re.sub(
            r"(?<!\S)(?:echo|printf)\s+(?:'[^']*'|\"[^\"`$]*\")(?=\s*;)",
            "echo ''",
            text,
        )
        return text


    def _deny(self, user_message: str, agent_message: str) -> Dict[str, Any]:
        return {
            "permission": "deny",
            "user_message": user_message,
            "agent_message": agent_message,
        }


    def _allow(self) -> Dict[str, Any]:
        return {"permission": "allow"}


    def _check_shell_input_size(self, command: str) -> Optional[Tuple[str, str]]:
        """Hard-deny only extreme heredoc / Shell tool_input sizes."""
        input_bytes, tags, max_heredoc = self._classify_shell_input(command)
        if max_heredoc >= self.HARD_HEREDOC_BYTES or (
            input_bytes >= self.HARD_INPUT_BYTES and ("heredoc" in tags or "gh_pr_body" in tags)
        ):
            kind = ",".join(tags) or "shell_input"
            return (
                f"Tool-I/O guard: blocked oversized Shell input ({kind}, "
                f"{input_bytes:,} bytes, heredoc_max={max_heredoc:,}). "
                "Write the body to a file and use --body-file / short -m.",
                (
                    f"Denied oversized Shell tool_input ({kind}: {input_bytes:,} B, "
                    f"heredoc_max={max_heredoc:,} B ≥ hard). "
                    "Put long commit/PR text in a file under ~/tmp or the repo, "
                    "use `gh pr create --body-file …`, keep `git commit -m` short, "
                    "and return the path only. Do not re-ingest the full blob on retries."
                ),
            )
        return None


    def _check_shell(self, command: str) -> Optional[Tuple[str, str]]:
        cmd = (command or "").strip()
        if not cmd:
            return None
        hit = self._check_shell_input_size(cmd)
        if hit:
            return hit
        match_cmd = self._shell_for_match(cmd)
        # The shell concatenates adjacent quoted/unquoted token fragments.
        # Prose has already been removed, so normalize quotes for the hard deny.
        executable_cmd = match_cmd.replace("'", "").replace('"', "")
        # A numeric final byte cap or an explicit pathspec bounds a status read.
        for segment in re.split(r";|&&|\|\||\n", executable_cmd):
            status = re.search(r"\bgit\b[^;|\n]*\bstatus\b", segment)
            if not status:
                continue
            suffix = segment[status.end():]
            scoped = re.search(r"\s--\s+\S", suffix)
            cap = re.search(r"\|\s*head\s+-c\s+(\d+)\s*$", suffix)
            if not scoped and not (cap and 0 < int(cap.group(1)) <= self.STATUS_READ_MAX_BYTES):
                return (
                    "Tool-I/O guard: unscoped repository status needs a final byte cap.",
                    f"Use git status --short -- exact/path, or a final | head -c {self.STATUS_READ_MAX_BYTES}; reuse unchanged evidence.",
                )
        # Watch is an agent-only hard deny, including when stdout is redirected.
        # Match sanitized command text so quoted examples remain inert.
        if re.search(r"\bgh\s+run\s+watch\b", executable_cmd, re.I):
            return (
                "Tool-I/O guard: blocked in-agent gh run watch.",
                "Use one sparse gh run view --json check or leave CI to its callback.",
            )
        if re.search(r"\bgh\s+run\s+view\b[^\n]*--log(?:-failed)?\b", executable_cmd, re.I):
            # A comment cannot make an otherwise unbounded log command safe.
            # Splitting at # is deliberately conservative for nested shell code.
            live_cmd = executable_cmd.split("#", 1)[0]
            def regular_redirect(target: str) -> bool:
                if target in {"-", "&1", "&2"} or "$" in target or "`" in target:
                    return False
                path = Path(target)
                try:
                    resolved = path.resolve(strict=False)
                except (OSError, RuntimeError):
                    return False
                if str(resolved).startswith(("/dev/", "/proc/", "/sys/")):
                    return False
                if path.is_symlink() or (path.exists() and not path.is_file()):
                    return False
                return True

            for segment in re.split(r";|&&|\|\||\n", live_cmd):
                commands = list(re.finditer(r"\bgh\s+run\s+view\b", segment, re.I))
                if not commands:
                    continue
                # Multiple log-producing commands in one pipeline are not a
                # supported safe form; each must be inspected separately.
                if len(commands) > 1:
                    return (
                        "Tool-I/O guard: blocked full gh run log into chat.",
                        "Use one log command at a time with a safe redirect or bounded pipe.",
                    )
                tail = segment[commands[0].end():]
                log_flag = re.search(r"--log(?:-failed)?\b", tail, re.I)
                if not log_flag:
                    continue
                after_flag = tail[log_flag.end():]
                redirects = re.finditer(
                    r"(?<![<>&\d])(?P<fd>[012])?(?P<op>>>|>)(?!&)\s*"
                    r"(?P<target>[^\s;&|<>]+)",
                    after_flag,
                )
                file_redirect = any(
                    match.group("fd") in {None, "1"}
                    and regular_redirect(match.group("target"))
                    for match in redirects
                )
                bounded_pipe = re.search(r"\|\s*(?:head|tail|rg|grep)\b", after_flag, re.I)
                if not (file_redirect or bounded_pipe):
                    return (
                        "Tool-I/O guard: blocked full gh run log into chat.",
                        "Redirect stdout to a regular file or pipe it to a bounded filter.",
                    )
        if self._redirected_to_file(match_cmd) and self._bounded(match_cmd):
            return None
        if self._redirected_to_file(match_cmd) and not re.search(
            r"\b(cat|less|more|tail\s+-f)\b", match_cmd, re.I
        ):
            # Wrote to a file and not also dumping the whole file back.
            return None
        for pattern, why in SHELL_DENY_RES:
            if pattern.search(match_cmd):
                if self._redirected_to_file(match_cmd) and self._bounded(match_cmd):
                    continue
                return (
                    f"Tool-I/O guard: blocked bulk shell ({why}). "
                    "Redirect to a file and return a bounded summary/path only.",
                    (
                        f"Denied: {why}. Write bulky output to a file under "
                        "artifacts/ or /tmp, then return path + ≤20 filtered lines "
                        "(head/tail/rg/jq --summary). Do not ingest full logs into chat."
                    ),
                )
        return None


    def _check_read(self, tool_input: Dict[str, Any]) -> Optional[Tuple[str, str]]:
        path = tool_input.get("path") or tool_input.get("target_file") or ""
        if not isinstance(path, str) or not path:
            return None
        # Explicit offset/limit is the bounded form for Read.
        if tool_input.get("limit") is not None or tool_input.get("offset") is not None:
            return None
        try:
            size = Path(path).expanduser().stat().st_size
        except OSError:
            return None
        if size >= self.READ_HARD_BYTES:
            return (
                f"Tool-I/O guard: blocked Read of {path} ({size:,} bytes ≥ "
                f"{self.READ_HARD_BYTES:,}). Use offset/limit or summarise outside chat.",
                (
                    f"Denied unbounded Read of {path} ({size:,} bytes). "
                    "Pass offset/limit, or copy excerpts to a small summary file first."
                ),
            )
        return None


    def _meter_shell_input(self, event: Dict[str, Any], command: str, denied: bool) -> None:
        """Soft-log Shell tool_input sizes (warn thresholds); never print bodies."""
        try:
            input_bytes, tags, max_heredoc = self._classify_shell_input(command)
            warn = (
                input_bytes >= self.WARN_INPUT_BYTES
                or max_heredoc >= self.WARN_INPUT_BYTES
                or bool(tags)
            )
            if not warn and not denied:
                # Still record modest samples for hourly input totals on Shell.
                if input_bytes < self.MIN_INPUT_SAMPLE_BYTES:
                    return
            row = {
                "ts": self._now(),
                "hour": self._hour_key(),
                "conversation_id": event.get("conversation_id") or "",
                "generation_id": event.get("generation_id") or "",
                "tool_name": "Shell",
                "tool_use_id": event.get("tool_use_id") or "",
                "output_bytes": 0,
                "input_bytes": input_bytes,
                "heredoc_max_bytes": max_heredoc,
                "input_class": tags,
                "denied": denied,
                "phase": "pre",
            }
            self._append_event(row)
            self._bump_hourly(row)
        except Exception:
            pass


    def handle_pre(self, event: Dict[str, Any]) -> Dict[str, Any]:
        tool = str(event.get("tool_name") or event.get("toolName") or "")
        # beforeShellExecution shape
        if not tool and "command" in event:
            tool = "Shell"
        if tool in ALWAYS_ALLOW_TOOLS:
            return self._allow()

        tool_input = event.get("tool_input") or event.get("input") or {}
        if not isinstance(tool_input, dict):
            tool_input = {}
        if tool in ("Shell", "exec_command", "functions.exec_command") or "command" in event:
            command = str(tool_input.get("command") or tool_input.get("cmd") or event.get("command") or "")
            hit = self._check_shell(command)
            self._meter_shell_input(event, command, denied=bool(hit))
            if hit:
                return self._deny(*hit)
        if tool in ("Read", "ReadFile"):
            hit = self._check_read(tool_input)
            if hit:
                return self._deny(*hit)
        return self._allow()


    def _append_event(self, row: Dict[str, Any]) -> None:
        self.STATE_DIR.mkdir(parents=True, exist_ok=True)
        with self.EVENTS_PATH.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, sort_keys=True) + "\n")


    def _bump_hourly(self, row: Dict[str, Any]) -> None:
        hour = row["hour"]
        data = self._load_json(self.HOURLY_PATH, {})
        if not isinstance(data, dict):
            data = {}
        slot = data.setdefault(hour, {
            "events": 0,
            "bytes": 0,
            "input_bytes": 0,
            "denied": 0,
            "by_tool": {},
            "by_input_class": {},
            "warn_results": 0,
            "hard_results": 0,
            "warn_inputs": 0,
            "hard_inputs": 0,
            "conversations": {},
        })
        slot["events"] = int(slot.get("events") or 0) + 1
        out_b = int(row.get("output_bytes") or 0)
        in_b = int(row.get("input_bytes") or 0)
        slot["bytes"] = int(slot.get("bytes") or 0) + out_b
        slot["input_bytes"] = int(slot.get("input_bytes") or 0) + in_b
        if row.get("denied"):
            slot["denied"] = int(slot.get("denied") or 0) + 1
        by_tool = slot.setdefault("by_tool", {})
        tool = row.get("tool_name") or "?"
        tool_slot = by_tool.setdefault(tool, {"events": 0, "bytes": 0, "input_bytes": 0})
        tool_slot["events"] = int(tool_slot.get("events") or 0) + 1
        tool_slot["bytes"] = int(tool_slot.get("bytes") or 0) + out_b
        tool_slot["input_bytes"] = int(tool_slot.get("input_bytes") or 0) + in_b
        if out_b >= self.HARD_RESULT_BYTES:
            slot["hard_results"] = int(slot.get("hard_results") or 0) + 1
        elif out_b >= self.WARN_RESULT_BYTES:
            slot["warn_results"] = int(slot.get("warn_results") or 0) + 1
        heredoc_max = int(row.get("heredoc_max_bytes") or 0)
        if in_b >= self.HARD_INPUT_BYTES or heredoc_max >= self.HARD_HEREDOC_BYTES:
            slot["hard_inputs"] = int(slot.get("hard_inputs") or 0) + 1
        elif in_b >= self.WARN_INPUT_BYTES or heredoc_max >= self.WARN_INPUT_BYTES:
            slot["warn_inputs"] = int(slot.get("warn_inputs") or 0) + 1
        by_class = slot.setdefault("by_input_class", {})
        for tag in row.get("input_class") or []:
            cslot_tag = by_class.setdefault(str(tag), {"events": 0, "input_bytes": 0})
            cslot_tag["events"] = int(cslot_tag.get("events") or 0) + 1
            cslot_tag["input_bytes"] = int(cslot_tag.get("input_bytes") or 0) + in_b
        cid = row.get("conversation_id") or "(none)"
        conv = slot.setdefault("conversations", {})
        cslot = conv.setdefault(cid, {"events": 0, "bytes": 0, "input_bytes": 0})
        cslot["events"] = int(cslot.get("events") or 0) + 1
        cslot["bytes"] = int(cslot.get("bytes") or 0) + out_b
        cslot["input_bytes"] = int(cslot.get("input_bytes") or 0) + in_b
        data[hour] = slot
        data["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save_json(self.HOURLY_PATH, data)


    def handle_post(self, event: Dict[str, Any]) -> Dict[str, Any]:
        tool = str(event.get("tool_name") or "")
        tool_output = event.get("tool_output")
        if tool_output is None:
            output_bytes = 0
        elif isinstance(tool_output, (dict, list)):
            output_bytes = len(json.dumps(tool_output))
        else:
            output_bytes = len(str(tool_output).encode("utf-8"))
        row = {
            "ts": self._now(),
            "hour": self._hour_key(),
            "conversation_id": event.get("conversation_id") or "",
            "generation_id": event.get("generation_id") or "",
            "tool_name": tool,
            "tool_use_id": event.get("tool_use_id") or "",
            "output_bytes": output_bytes,
            "duration_ms": event.get("duration"),
        }
        try:
            self._append_event(row)
            self._bump_hourly(row)
        except Exception:
            pass
        # Cannot rewrite Shell/Read output; measurement-only.
        return {}


    def handle_summary(self, hours: int = 1) -> int:
        data = self._load_json(self.HOURLY_PATH, {})
        if not isinstance(data, dict):
            print("tool-io: no hourly data yet")
            return 0
        keys = sorted(k for k in data.keys() if re.fullmatch(r"\d{8}T\d{2}", str(k)))
        if not keys:
            print("tool-io: no hourly buckets yet")
            return 0
        selected = keys[-max(1, hours) :]
        print(
            f"Tool-I/O review · last {len(selected)}h · "
            f"warn≥{self.WARN_RESULT_BYTES // 1024}KiB/result · "
            f"hard≥{self.HARD_RESULT_BYTES // 1024}KiB/result"
        )
        for key in selected:
            slot = data.get(key) or {}
            print(
                f"  {key}Z  events={int(slot.get('events') or 0)}  "
                f"out_bytes={int(slot.get('bytes') or 0):,}  "
                f"in_bytes={int(slot.get('input_bytes') or 0):,}  "
                f"warn_out={int(slot.get('warn_results') or 0)}  "
                f"hard_out={int(slot.get('hard_results') or 0)}  "
                f"warn_in={int(slot.get('warn_inputs') or 0)}  "
                f"hard_in={int(slot.get('hard_inputs') or 0)}"
            )
            by_class = slot.get("by_input_class") or {}
            if by_class:
                top_c = sorted(
                    by_class.items(),
                    key=lambda kv: int((kv[1] or {}).get("input_bytes") or 0),
                    reverse=True,
                )[:5]
                for tag, info in top_c:
                    print(
                        f"    in:{tag:18s}  n={int((info or {}).get('events') or 0):3d}  "
                        f"bytes={int((info or {}).get('input_bytes') or 0):,}"
                    )
            by_tool = slot.get("by_tool") or {}
            top = sorted(
                by_tool.items(),
                key=lambda kv: int((kv[1] or {}).get("bytes") or 0),
                reverse=True,
            )[:5]
            for tool, info in top:
                print(
                    f"    {tool:16s}  n={int((info or {}).get('events') or 0):3d}  "
                    f"bytes={int((info or {}).get('bytes') or 0):,}"
                )
            convs = slot.get("conversations") or {}
            ctop = sorted(
                convs.items(),
                key=lambda kv: int((kv[1] or {}).get("bytes") or 0),
                reverse=True,
            )[:3]
            for cid, info in ctop:
                print(
                    f"    chat {str(cid)[:8]}  n={int((info or {}).get('events') or 0)}  "
                    f"bytes={int((info or {}).get('bytes') or 0):,}"
                )
        print(f"state: {self.HOURLY_PATH}")
        return 0

