<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-025: Phase 1b reads every ticket review, the passed ones too

**Status:** Accepted
**Date:** 2026-12-29
**Touches:** `commands/retro.md`, `skills/retro/SKILL.md`, `skills/retro/references/workflow.md`, `skills/retro/references/feedback-contract.md`, `skills/retro/references/friction-catalog.md`, `skills/retro/references/classification-heuristic.md`, `skills/retro/evals/passed-ticket-review-holds-rework.md`, `skills/retro/evals/sweep-fast-exit-short-clean-session.md`, `tests/fixtures/review-findings/passed-ticket-review.json`, `tests/test_tracker_neutrality.py`

## Context

Phase 1b reads PRs, MRs and native issues by itself. Comments in another ticket
system reach it only when the run supplies them, and the text asked for that
only to resolve a short reference. B19 named one case from a ticket: a ticket
sent back from QA.

A review that passes can hold the same kind of defect. The reviewer repairs it
during the review, and the ticket moves on. On 2026-12-29 a user had to ask for
these comments by hand. The session that read them reported repairs by the
reviewer in 12 of 20 passed reviews, and none of them showed in an MR.

## Decision

1. Phase 1b reads all comments of each ticket that the session worked on or
   whose work it ordered, whatever the status of the ticket.
2. A repair or a clean-up by the reviewer is a B19 candidate. A point that the
   reviewer did not verify shows evidence that the handover lacked, and is
   decided on its own.
3. The skill or connector that owns the ticket system reads the comments and
   supplies them with `--feedback-file`; a GitHub or GitLab issue goes in with
   `--ref`. The core names no ticket system.
4. A ticket of another system that could not be read is supplied as
   `read_failed` or `unsupported`; the collector marks a GitHub or GitLab issue
   itself. So the coverage is not complete and the fast exit does not apply. One
   line in the report names each such ticket with its reason.
5. This replaces item 2 of ADR-004. The fast exit needs
   `collect-review-findings.py`, run without `--scan-since` and read as JSON, to
   exit 0 with `complete: true`, empty `findings`, empty
   `unresolved_forge_commands`, `self_comments` 0 in every entry of `artefacts`
   and exactly one entry in `transcripts`; and `artefacts` has to hold every
   ticket and issue that the session worked on or whose work it ordered. A
   review that another session wrote under the same account is only counted in
   `self_comments`, and the collector drops an issue that the transcript only
   mentions. The reasons for one transcript and against `--scan-since` stand in
   ADR-004.

## Ruled out

- **A reader for one ticket system in the collector.** It brings back the
  credential and instance lookup that the feedback contract removed.
- **Only tickets that a review sent back.** That is the case that missed the
  repairs.
- **A signal of its own.** The question is the one of B19: which check has to
  find the defect before the handover?

## Consequences

A retro on a session with many tickets makes more calls to the ticket system.
The report names each ticket that could not be read, with its reason.
