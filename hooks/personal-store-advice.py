#!/usr/bin/env -S uv run --script
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
#
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///

"""PreToolUse advice: a write into a file that loads for this user only.

A rule written into ~/.claude/CLAUDE.md, ~/.claude/rules/, ~/.claude/docs/, an
auto-memory note, ~/.codex/AGENTS.md or the AGENTS.md of a projects root
reaches one person on one computer. Signal A21 finds such a write in the
retrospective; this hook asks for the owner at the write (ADR-024). Claude Code
delivers the question with the result of the call.

It never refuses a call and never decides a permission. It speaks once for
each file in a session. Every error ends without output, so that a defect of
the hook cannot stop a write. RETRO_STORE_ADVICE_OFF=1 switches it off.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "retro" / "scripts"
sys.path.insert(0, str(SCRIPTS))

WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
ADVICE = (
    "{path} loads for this person on this computer only. Which skill or which "
    "AGENTS.md owns this text? A rule of one project belongs in the AGENTS.md of "
    "that project, a rule or a technique of a team in the skill that covers the "
    "topic: move such a text there. A local file is only for what concerns this person or this computer."
)


def first_time(session: str, key: str) -> bool:
    """True once for each session and file; True as well when it cannot be stored."""
    name = hashlib.sha256(f"{session}\0{key}".encode()).hexdigest()[:32]
    marker = Path(tempfile.gettempdir()) / f"retro-personal-store-advice-{name}"
    try:
        marker.touch(exist_ok=False)
    except FileExistsError:
        return False
    except OSError:
        return True
    return True


def advice(payload: dict) -> str | None:
    from sibling_loader import load_sibling

    if payload.get("tool_name") not in WRITE_TOOLS:
        return None
    inp = payload.get("tool_input") or {}
    path = str(inp.get("file_path") or inp.get("notebook_path") or "")
    stores = load_sibling(str(SCRIPTS / "personal-stores.py"), "personal-stores.py")
    store = stores.personal_store(path)
    if store is None or not first_time(str(payload.get("session_id")), store[1]):
        return None
    return ADVICE.format(path=path)


def main() -> None:
    if os.environ.get("RETRO_STORE_ADVICE_OFF") == "1":
        return
    try:
        text = advice(json.load(sys.stdin))
    except Exception:  # noqa: BLE001 - an advice must never stop a write
        return
    if text:
        output = {"hookEventName": "PreToolUse", "additionalContext": text}
        print(json.dumps({"hookSpecificOutput": output}))


if __name__ == "__main__":
    main()
