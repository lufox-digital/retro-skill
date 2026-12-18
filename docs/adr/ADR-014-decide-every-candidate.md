<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-014: Decide every candidate; no fixed number of proposals

**Status:** Accepted
**Date:** 2026-12-18
**Touches:** `commands/retro.md`, `skills/retro/SKILL.md`, `skills/retro/references/workflow.md`, `skills/retro/references/classification-heuristic.md`, `skills/retro/references/destination-taxonomy.md`, `skills/retro/references/promote-mode.md`, `skills/retro/references/friction-catalog.md`, `skills/retro/evals/reusable-learning-survives-cap.md`, `skills/retro/evals/mechanical-failure-not-skill-update.md`, `skills/retro/evals/no-action-low-confidence.md`, `skills/retro/evals/sweep-large-session-decides-every-candidate.md`, `README.md`

## Context

Phase 7 said "Show ≤10 items, ranked by severity", with a rule that reserved
slots for reusable learnings when the list was trimmed. The cap came from the
Coach plugin's 1011 undecided candidates: retro was to return a short list
instead of a pile nobody triages.

A Sweep over a session with 31 user messages, 4283 tool calls and 422
pre-pass candidates reported 6 proposals. The report did not say how many of
the 422 candidates had been read or what became of them. A fixed cap leaves
room to pick candidates instead of deciding each one, and nothing in the
report shows the difference.

## Decision

1. There is no fixed number of proposals. Every pre-pass candidate and every
   Phase 1b finding is read and, like every finding that Phases 2, 2b, 3, 4b
   and 4c add, ends with a proposal or a one-line disposition: duplicate of a
   named finding of this or an earlier run of the session (never of an existing
   rule), no action with its cost, not a defect with the reason, or rejected
   before (the entry in `~/.claude/retro/rejected-edits.md` or the record of
   the rejection is named, and the fix is not proposed again). Identical
   candidates of one signal may share a line with their count.
2. The chat shows every `critical` and `important` proposal, ranked by severity
   and never cut. When the proposals and the disposition lines together are
   more than 10, the full list goes to
   `~/.claude/retro/reports/<session-id>-<UTC time>.md`, outside any
   repository, and the chat shows each `nice-to-have` proposal as one line, the
   coverage table, the number of candidates with a disposition and the path, so
   the closing question covers only proposals the user has seen. A refused
   write puts the full list in the chat.
3. The report states a coverage table per signal the pre-pass reported or a
   later phase added, plus one row for the review findings of Phase 1b: found,
   read, and the split into the five outcomes. A row read below its found count
   names the unread candidates and the reason.
4. The learning protection stays, without trimming: reusable learnings are
   graded at least `important`, so they are listed in the chat however long
   the friction list is.

The anti-Coach premise holds in a different form: the difference to 1011
pending candidates is that every candidate is decided, not that few are shown.

## Ruled out

- **A higher cap (20, 30).** It moves the number at which candidates are
  picked instead of decided; the session above would still fit a sample.
- **Every proposal in full in the chat.** A session with dozens of
  `nice-to-have` items buries the ones that need a decision. One line each in
  the chat and the full text in the file keep them reachable with the same
  numbers.
- **Coverage only as a total.** One total hides which signal was sampled; the
  per-signal row shows it.
- **Writing the report file into the repository.** The list quotes session
  content and is the user's working material, not a project artefact.

## Consequences

- A long session produces a long report file; the chat holds the `critical`
  and `important` proposals in full, one line per `nice-to-have` proposal
  and the coverage table.
- The one closing question covers every proposal, the one-line ones included.
- Phase 11's "at most two findings" of the self-check and the fast exit's
  `tool_uses ≤ 10` are separate bounds and unchanged.
- Whether runs now read every candidate is not measured yet; the coverage
  table is what a later retro reads to check it.
