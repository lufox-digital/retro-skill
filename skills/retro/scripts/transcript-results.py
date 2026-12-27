# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""
transcript-results.py — parts of a conversation that Claude Code stores elsewhere.

Not a command. detect-mechanical.py, scan-cross-session.py and
derive-session-scope.py load it by path and pass every event they read through
`conversation_event()`.

A call made from a Code Mode script (the REPL tool) is stored as an event with
`isVirtual: true`. When it succeeds, its `tool_result` block has empty
`content`, and what it printed stands in the event's `toolUseResult`: an object
with `stdout` and `stderr` for a shell command, a string for an MCP tool.
Measured on 2026-11-25 in transcripts of Claude Code 2.1.330: every such event
held one result block. A failed call keeps its text in `content`.

A message that Claude Code delivers during a running turn is no `user` event
either. It is an `attachment` of type `queued_command`, and `origin.kind` is
`human` for terminal input, `peer` for a message of another session and
`task-notification` for a finished task. A message that waits for the end of the
turn is a `user` event (`promptSource: queued`). Measured on 2026-12-27 in 266
transcripts: 69 held messages with the origin `human`, 303 in all, and none of
them had a `user` event with its `source_uuid`.
"""

from __future__ import annotations

from typing import Any

# The notice Claude Code puts into a result whose command runs on: the readers
# take it as "the output is not here".
BACKGROUND_NOTICE = "Command running in background"


def _printed(stored: Any) -> str:
    """What the call printed, as far as `toolUseResult` states it as text."""
    if isinstance(stored, str):
        return stored
    if not isinstance(stored, dict) or stored.get("isImage"):
        return ""
    parts = [stored.get("stdout"), stored.get("stderr")]
    if stored.get("backgroundTaskId"):
        parts.append(BACKGROUND_NOTICE)
    return "\n".join(p for p in parts if isinstance(p, str) and p)


def fill_nested_result(event: dict[str, Any]) -> dict[str, Any]:
    """The event, with the text of a Code Mode call put into its result block.

    The block gets `nested: true`: the script read this text, the model did not
    unless the script returned it.
    """
    message = event.get("message")
    if event.get("isVirtual") is not True or not isinstance(message, dict):
        return event
    content = message.get("content")
    results = [
        block
        for block in (content if isinstance(content, list) else [])
        if isinstance(block, dict) and block.get("type") == "tool_result"
    ]
    if len(results) != 1 or results[0].get("content"):
        return event
    text = _printed(event.get("toolUseResult"))
    if text:
        results[0]["content"] = text
        results[0]["nested"] = True
    return event


def _typed_mid_turn(event: dict[str, Any]) -> dict[str, Any]:
    """A message delivered while the assistant worked, as the user turn it is."""
    queued = event.get("attachment")
    if event.get("type") != "attachment" or not isinstance(queued, dict):
        return event
    origin = queued.get("origin")
    if (
        queued.get("type") != "queued_command"
        or not isinstance(origin, dict)
        or origin.get("kind") != "human"
    ):
        return event
    turn = {key: value for key, value in event.items() if key != "attachment"}
    turn["type"] = "user"
    turn["message"] = {"role": "user", "content": queued.get("prompt")}
    turn["midTurn"] = True
    return turn


def conversation_event(event: dict[str, Any]) -> dict[str, Any]:
    """The event in the shape in which the readers look for turns and results."""
    return fill_nested_result(_typed_mid_turn(event))
