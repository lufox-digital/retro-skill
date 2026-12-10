#!/usr/bin/env -S uv run --script
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
#
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Render T3 Code thread activity as the Claude-shaped JSONL retro reads.

    uv run t3code-transcript.py --transcript-file activity.jsonl \\
        --match "a phrase the user typed" > session.jsonl
    uv run t3code-transcript.py --db ~/.t3/userdata/statev2.sqlite \\
        --thread <thread id> > session.jsonl

WHY THIS EXISTS. T3 Code runs several agent providers (Claude Code, Codex,
OpenCode, Antigravity, Pi, Muse) from one UI and keeps every thread in one
store. The providers' native logs stay the richest source where they exist;
this adapter covers what T3 itself recorded, which is the only transcript for
a thread whose provider wrote none that retro can read (Pi and Muse today).

WHAT T3 RECORDS. A thread is a list of runs, and a run is a list of turn items
in ``orchestration_v2_projection_turn_items``: ``user_message`` and
``assistant_message`` carry text, ``command_execution`` carries a shell line
with its output and exit code, ``dynamic_tool`` carries an MCP or native tool
call with its input and output, ``web_search`` and ``file_change`` carry what
their names say, plus ``reasoning`` items that hold model thinking rather than
conversation. Each payload also names the provider's own item (``nativeItemRef``)
and the run it belongs to. ``orchestration_v2_projection_messages`` holds the
same conversation as plain messages, and ``--db`` reads both.

MEASURED AGAINST T3 Code v0.1.16-nightly.20261210.6030 on Linux, reading the
state database of live threads run by Codex and by an ACP registry provider
(subquadratic). Coverage differs by provider: Codex items carry a strong
native id, exit codes and full command output; ACP-provider items carry the
tool's JSON input and output. A running item has no result yet and is emitted
without one, and a provider that computes a tool argument inside a script may
record no input at all - neither is a successful call.

REFUSALS. Exit 2 when the file holds no T3 activity, when ``--match`` does not
occur in a human message, or when tool calls were seen and none rendered.
No input file is modified; the database is opened read-only.
"""

from __future__ import annotations

import argparse
import functools
import json
import re
import shlex
import sqlite3
import sys
from pathlib import Path
from typing import Any

# The tests or siblings may load this script by path without scripts/ on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sibling_loader import load_sibling


@functools.cache
def _opencode():
    return load_sibling(__file__, "opencode-transcript.py")


@functools.cache
def _metrics():
    return load_sibling(__file__, "collect-session-metrics.py")


#: Turn item types measured in the T3 store (v0.1.16-nightly.20261210.6030).
T3_ITEM_TYPES = frozenset(
    {
        "user_message",
        "assistant_message",
        "command_execution",
        "dynamic_tool",
        "web_search",
        "file_change",
    }
)
#: Types read for detection but not rendered as conversation.
T3_SKIP_TYPES = frozenset({"reasoning"})
#: Statuses that mean the call failed.
ERROR_STATUSES = frozenset({"failed", "error", "cancelled", "canceled"})
#: Tool names that map onto Claude's vocabulary by meaning.
TOOL_NAMES = {
    "task": "Agent",
    "delegate_task": "Agent",
    "invoke_subagent": "Agent",
    "skill": "Skill",
    "shell": "Bash",
    "run_command": "Bash",
    "exec_command": "Bash",
    "read_file": "Read",
    "write_file": "Write",
    "edit_file": "Edit",
    "apply_patch": "Patch",
    "search_web": "WebSearch",
}
USER_REQUEST_INNER = re.compile(
    r"<user_request>\s*([\s\S]*?)\s*</user_request>", re.DOTALL
)
USER_REQUEST_OUTER = re.compile(
    r"<USER_REQUEST>\s*([\s\S]*?)\s*</USER_REQUEST>", re.DOTALL
)
SHELL_FLAG = re.compile(r"^(?P<shell>\S*(?:bash|sh|zsh|fish|pwsh|powershell))\s+"
                        r"(?:-[a-z]*c[a-z]*)\s+(?P<rest>[\s\S]*)$", re.IGNORECASE)


def is_t3_rows(rows: list[dict[str, Any]]) -> bool:
    """True when rows come from T3's activity store rather than Claude/Codex."""
    has_t3 = False
    for row in rows:
        if not isinstance(row, dict):
            continue
        kind = row.get("type")
        if isinstance(kind, str):
            if kind in ("user", "assistant", "response_item"):
                return False
            if "step_index" in row:
                # Antigravity ACP rows; its own adapter reads them.
                return False
            if kind in T3_ITEM_TYPES or kind in T3_SKIP_TYPES:
                if isinstance(row.get("runId"), str) or "threadId" in row:
                    has_t3 = True
                continue
        if _is_message_row(row):
            has_t3 = True
    return has_t3


def _is_message_row(row: dict[str, Any]) -> bool:
    """A row of the messages projection: role, text and a thread identity."""
    return (
        row.get("role") in ("user", "assistant")
        and isinstance(row.get("text"), str)
        and "message" not in row
        and ("threadId" in row or "runId" in row or "messageId" in row)
    )


def _human_text(raw: Any) -> str:
    """The user's own words, without T3's wrapper instructions or metadata."""
    if not isinstance(raw, str):
        return ""
    inner = USER_REQUEST_INNER.search(raw)
    if inner:
        return inner.group(1).strip()
    outer = USER_REQUEST_OUTER.search(raw)
    text = outer.group(1) if outer else raw
    text = text.split("<ADDITIONAL_METADATA>", 1)[0]
    return text.strip()


def _command(text: Any) -> str:
    """The command inside a recorded shell line, quotes removed."""
    if isinstance(text, dict):
        for key in ("command", "cmd", "CommandLine", "input"):
            if key in text:
                return _command(text[key])
        return json.dumps(text)
    if not isinstance(text, str):
        return ""
    match = SHELL_FLAG.match(text.strip())
    if not match:
        return text.strip()
    rest = match.group("rest").strip()
    try:
        parts = shlex.split(rest)
    except ValueError:
        return rest
    return " ".join(parts) if parts else rest


def _tool_name(raw: str) -> str:
    """Map a provider tool name onto the name Claude gives the same tool."""
    name = raw.strip()
    lowered = name.lower()
    if lowered in TOOL_NAMES:
        return TOOL_NAMES[lowered]
    tail = re.split(r"[.:]", lowered)[-1]
    return TOOL_NAMES.get(tail, name)


def _text_of(value: Any) -> str:
    """Flatten a tool output - string, content parts or an object - to text."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(part for item in value if (part := _text_of(item)))
    if isinstance(value, dict):
        for key in ("text", "content", "output", "stdout"):
            if key in value:
                return _text_of(value[key])
        if "error" in value:
            return _text_of(value["error"])
        return json.dumps(value, ensure_ascii=False)
    return json.dumps(value, ensure_ascii=False)


def _is_error(item: dict[str, Any], output: Any) -> bool:
    if str(item.get("status") or "").lower() in ERROR_STATUSES:
        return True
    code = item.get("exitCode")
    if isinstance(code, int) and not isinstance(code, bool) and code != 0:
        return True
    text = _text_of(output)
    return text.startswith("tool call error") or text.startswith("Error:")


def _call_id(item: dict[str, Any]) -> str:
    native = item.get("nativeItemRef")
    if isinstance(native, dict) and isinstance(native.get("nativeId"), str):
        return native["nativeId"]
    return str(item.get("id") or "")


def _tool_input(item: dict[str, Any], name: str) -> dict[str, Any]:
    raw = item.get("input")
    if name == "Bash":
        return {"command": _command(raw)}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw:
        return {"input": raw}
    return {}


def _file_paths(text: str) -> list[str]:
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip().startswith("/") and " " not in line.strip()
    ]


def _tool_use(item: dict[str, Any]) -> dict[str, Any] | None:
    """The Claude tool_use block for one T3 tool item, or None if not a call."""
    kind = item.get("type")
    if kind == "command_execution":
        name = "Bash"
    elif kind == "dynamic_tool":
        name = _tool_name(str(item.get("toolName") or "tool"))
    elif kind == "web_search":
        name = "WebSearch"
    elif kind == "file_change":
        name = "Patch"
    else:
        return None
    tool_input = _tool_input(item, name)
    if kind == "web_search" and "query" not in tool_input:
        if isinstance(item.get("query"), str):
            tool_input["query"] = item["query"]
    if kind == "file_change":
        tool_input = {"file_paths": _file_paths(_text_of(item.get("text")))}
    return {
        "type": "tool_use",
        "id": _call_id(item),
        "name": name,
        "input": tool_input,
    }


def _timestamp(item: dict[str, Any]) -> Any:
    for key in ("startedAt", "updatedAt", "completedAt", "createdAt"):
        if item.get(key):
            return item[key]
    return None


def _ordered(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sort by T3's ordinal when every row has one; else keep file order."""
    if rows and all(
        isinstance(r.get("ordinal"), int) and not isinstance(r.get("ordinal"), bool)
        for r in rows
        if isinstance(r, dict)
    ):
        return sorted(rows, key=lambda r: r["ordinal"])
    return rows


def _collect_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = _metrics()
    stamps = [
        stamp
        for row in rows
        if isinstance(row, dict)
        and (stamp := metrics._time(_timestamp(row))) is not None
    ]
    start, end = (min(stamps), max(stamps)) if stamps else (None, None)
    thread_ids = {
        row["threadId"]
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("threadId"), str)
    }
    providers = {
        row["nativeItemRef"]["driver"]
        for row in rows
        if isinstance(row, dict)
        and isinstance(row.get("nativeItemRef"), dict)
        and isinstance(row["nativeItemRef"].get("driver"), str)
    }
    return {
        "schema_version": 1,
        "timing": {
            "observed_start": start.isoformat() if start else None,
            "observed_end": end.isoformat() if end else None,
            "observed_span_seconds": (
                (end - start).total_seconds() if start and end else None
            ),
            "active_seconds": None,
            "human_wait_seconds": None,
            "time_to_accepted_result_seconds": None,
        },
        "usage": metrics._unknown("T3 activity items carry no token usage"),
        "cost": None,
        "quality": None,
        "provenance": {
            "runtime": "t3code",
            "runtime_version": None,
            "session_id": next(iter(thread_ids)) if len(thread_ids) == 1 else None,
            "execution": {
                "reported_models": [],
                "exact_model_version": None,
            },
            "retro_reviewer": None,
            "eval_executor": None,
            "eval_judge": None,
            "loaded_skills": None,
            "tool_environment": ",".join(sorted(providers)) or None,
            "eval_version": None,
        },
        "coverage": {
            "records_read": len(rows),
            "complete_session": None,
            "stages": {
                "task": None,
                "retro": None,
                "implementation": None,
                "verification": None,
                "delegation": None,
                "maintenance": None,
                "human_rework": None,
            },
        },
    }


def normalize_events(
    rows: list[dict[str, Any]],
    source_path: Path | None = None,
    token: str | None = None,
) -> list[dict[str, Any]]:
    """Convert T3 activity rows into Claude-shaped event dicts."""
    rows = _ordered([row for row in rows if isinstance(row, dict)])
    events: list[dict[str, Any]] = []
    human_seen: list[str] = []
    calls_seen = 0
    rendered_calls = 0

    for item in rows:
        kind = item.get("type")
        if not isinstance(kind, str):
            kind = None

        if _is_message_row(item) or kind in ("user_message", "assistant_message"):
            role = item.get("role") if _is_message_row(item) else (
                "user" if kind == "user_message" else "assistant"
            )
            raw = item.get("text")
            text = _human_text(raw) if role == "user" else (
                raw if isinstance(raw, str) else _text_of(raw)
            )
            is_meta = role == "user" and (
                item.get("createdBy") not in (None, "user") or not text
            )
            if not is_meta and text:
                human_seen.append(text)
            message: dict[str, Any] = {
                "role": role,
                "content": [{"type": "text", "text": text}] if text else [],
            }
            if role == "assistant":
                message["id"] = item.get("messageId") or item.get("id")
            events.append(
                {
                    "type": role,
                    "isMeta": is_meta if role == "user" else None,
                    "timestamp": _timestamp(item),
                    "uuid": item.get("id"),
                    "message": message,
                }
            )
            continue

        if kind in T3_SKIP_TYPES:
            continue

        use = _tool_use(item)
        if use is None:
            continue
        calls_seen += 1
        rendered_calls += 1
        events.append(
            {
                "type": "assistant",
                "timestamp": _timestamp(item),
                "uuid": use["id"],
                "message": {
                    "id": item.get("messageId") or use["id"],
                    "role": "assistant",
                    "content": [use],
                },
            }
        )
        # A running item has no result yet; one is withheld so it is not
        # counted as a successful call.
        status = str(item.get("status") or "").lower()
        if status == "running":
            continue
        output = item.get("output")
        result = _opencode()._tool_result(
            use["id"], _text_of(output), _is_error(item, output)
        )
        if item.get("parentItemId") is not None:
            result["nested"] = True
        events.append(
            {
                "type": "user",
                "isMeta": True,
                "timestamp": _timestamp(item),
                "uuid": use["id"],
                "message": {"role": "user", "content": [result]},
            }
        )

    if not events:
        raise ValueError("no T3 Code activity found")
    if calls_seen and not rendered_calls:
        raise ValueError(f"{calls_seen} tool calls, none rendered")
    if token and not any(token in text for text in human_seen):
        raise ValueError(f"no human user message contains {token!r}")

    events[0]["retro_metrics"] = _collect_metrics(rows)
    return events


def render(
    rows: list[dict[str, Any]],
    token: str | None = None,
    source_path: Path | None = None,
) -> list[str]:
    events = normalize_events(rows, source_path=source_path, token=token)
    return [json.dumps(event, ensure_ascii=False) for event in events]


def read_rows(
    transcript_file: Path | None, db: Path | None, thread: str | None
) -> list[dict[str, Any]]:
    if db is not None:
        return _rows_from_db(db, thread)
    assert transcript_file is not None
    rows: list[dict[str, Any]] = []
    with transcript_file.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def _rows_from_db(db: Path, thread: str | None) -> list[dict[str, Any]]:
    """Turn items of one thread, read-only, from T3's state database."""
    if not thread:
        raise ValueError("--db needs --thread")
    # mode=ro: the server keeps this database open; a reader must not write.
    connection = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows: list[dict[str, Any]] = []
        query = (
            "select payload_json from orchestration_v2_projection_turn_items"
            " where thread_id = ? order by ordinal"
        )
        for (payload,) in connection.execute(query, (thread,)):
            try:
                row = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
        if not rows:
            raise ValueError(f"no turn items for thread {thread!r}")
        return rows
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="t3code-transcript",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--transcript-file", type=Path)
    parser.add_argument("--db", type=Path, help="T3 statev2.sqlite")
    parser.add_argument("--thread", help="T3 thread id, with --db")
    parser.add_argument("--match", help="literal phrase in a human user message")
    args = parser.parse_args()
    if args.transcript_file is None and args.db is None:
        parser.error("give --transcript-file or --db")
    try:
        rows = read_rows(args.transcript_file, args.db, args.thread)
        lines = render(rows, token=args.match, source_path=args.transcript_file)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(2, f"t3code-transcript: {error}\n")
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8", errors="backslashreplace")
    for line in lines:
        print(line)


if __name__ == "__main__":
    main()
