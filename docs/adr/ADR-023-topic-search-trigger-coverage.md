<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-023: Trigger coverage may search the catalogue by topic

**Status:** Accepted
**Date:** 2026-12-28
**Touches:** `commands/retro.md`, `skills/retro/references/workflow.md`, `skills/retro/references/friction-catalog.md`, `tests/test_trigger_coverage.py`

## Context

ADR-018 made Phase 2b read the description of every catalogue entry. On the
machine it was written on, that is 520 descriptions with 132,147 characters.
A run that did not read them all had no way to say so: the report line offered
one count, `<n> descriptions read`.

## Decision

1. Reading every description stays allowed. Without it, a run reads two
   groups: every installed skill the runner can patch or whose owner is
   unknown (`owned` is not `false`, or outside any marketplace), and every hit
   of a search over all other entries by the topics of the session. On the same
   machine the first group holds 68 marketplace skills with 31,072 characters.
2. The report line states how many descriptions were read out of how many, and
   the topics searched:
   `Phase 2b (trigger coverage): nothing — <r> of <n> descriptions read (<i> installed, <c> catalogue-only); topics searched: <topics>`.
   This replaces item 4 of the decision in ADR-018. The rest of ADR-018 stays.

## Ruled out

- **Topic search over every entry.** A description that lacks the trigger
  words is the miss that leads to a `skill-update`, and a search for those
  words cannot find it. That fix is open only for a skill the runner can
  patch, so this group is read in full.
- **A search option in `find-org-skills.py`.** The topics come from judging
  the session, and any JSON tool can search the saved output.
- **A limit on the number of descriptions.** It would hide what was not read.

## Consequences

- For a skill of another owner whose catalogue text lacks the topic's words, a
  miss can stay unseen. The report line shows that not every description was
  read.
- `tests/test_trigger_coverage.py` checks the two groups and the report line.
