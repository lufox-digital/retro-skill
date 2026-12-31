<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-026: Comments under the own account are listed on request, never as findings

**Status:** Accepted
**Date:** 2026-12-31
**Touches:** `skills/retro/scripts/collect-review-findings.py`, `skills/retro/references/friction-catalog.md`, `skills/retro/references/feedback-contract.md`, `skills/retro/SKILL.md`, `commands/retro.md`, `tests/test_own_comments.py`

## Context

The collector takes the account of the token as `self` and counted its
comments. A person and an agent often write under one account. Then an
objection of the person was only a number in `self_comments`, and the result
read "no finding".

## Decision

1. The text output says how many comments of the own account since `--since` it
   does not list. `own_comment_count` in the JSON holds that number.
2. `--own-comments` lists them, in the JSON in the field `own_comments`.
3. They are no findings. `self_comments` keeps its meaning, and so does the
   fast exit of ADR-025.
4. Whoever classifies them treats a comment of unclear origin as the person's.

## Ruled out

- **List them always.** In most sessions they are the agent's own replies, and
  the reader has to read past them.
- **Put them into `findings`.** The feedback contract says that `self` entries
  are not feedback of somebody else, and D4 and B18–B20 count findings.
- **Guess the author from the text.** A wrong guess hides the objection again.

## Consequences

Supplied feedback holds a number only, so the output names that part apart and
sends the reader to the tracker.
