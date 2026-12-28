<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-024: The plugin asks for the owner at a write into a personal store

**Status:** Accepted
**Date:** 2026-12-28
**Touches:** `hooks/hooks.json`, `hooks/personal-store-advice.py`, `skills/retro/scripts/personal-stores.py`, `skills/retro/scripts/detect-mechanical.py`, `tests/test_personal_store_advice.py`

## Context

Signal A21 (ADR-017) reports a write into a file that loads for one person on
one computer. It reports it in the retrospective, after the session, when the
rule already stands in the wrong place and has to be moved.

The rules of this repository allowed no background hook except the optional
`SessionEnd` reminder. The reason is the Coach plugin, whose hooks detected
friction all the time and wrote records that nobody read (README,
§ Why).

## Decision

1. The plugin registers one `PreToolUse` hook in `hooks/hooks.json`. At a
   `Write`, `Edit`, `MultiEdit` or `NotebookEdit` into a personal store it
   gives the agent one question: which skill or which `AGENTS.md` owns the text?
   Claude Code delivers the question with the result of the call, so the agent
   moves a misplaced text after the first write.
2. The hook is an advice. It returns no permission decision, and every error
   ends with exit code 0 and no output. The command ends with `|| true`,
   because `uv` itself exits with code 2 when it finds no Python or no plugin
   directory, and code 2 refuses the call.
3. It speaks once for each file in a session. `RETRO_STORE_ADVICE_OFF=1`
   switches it off, because Claude Code cannot switch off a single hook.
4. It detects no friction and keeps no record of the session. That stays the
   work of `/retro`, and the rule against such hooks stays.
5. The test for a personal store moves from `detect-mechanical.py` into
   `personal-stores.py`. The hook and A21 load it, so both mean the same files.

## Ruled out

- **A refusal.** A preference of the person and a fact about the computer
  belong into these files, and the hook cannot tell them from a team rule.
- **An opt-in like the `SessionEnd` reminder.** Whoever writes the rule into the
  wrong file does not know that there is a hook to switch on.
- **Reading `Bash` commands.** Finding a write in shell text needs the parser
  that A21 uses, and the hook would start it for every command. A21 still
  reports such a write.
- **A question at every write.** A longer edit of one file would repeat it with
  no new information.

## Consequences

- Everyone who installs the plugin gets the question, also a person who keeps
  notes in the auto-memory on purpose. It costs one short text for each file in
  a session.
- The hook leaves one empty marker file for each file and session in the
  temporary directory of the system.
- A write through `Bash` or through Codex gets no question.
