<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# Decision records

This directory holds the decision records (ADRs) of retro-skill. The root
`AGENTS.md` declares it with `**ADRs:** yes`, and
`skills/retro/scripts/check-decision-records.py` reads both.

## When a decision needs a record

Write a record when a change chooses between options that a later change
could reverse without knowing why: a routing rule, a script's contract, a
signal's meaning, a measured limit. A wording fix or a single bug fix needs
none; its pull request is its record.

## Form

One file per decision, `ADR-NNN-<slug>.md`, numbered in order. Use the bold
fields below, then the sections:

```markdown
# ADR-NNN: <Title>

**Status:** Proposed | Accepted | Accepted, item N replaced by ADR-NNN | Superseded by ADR-NNN
**Date:** YYYY-MM-DD
**Touches:** `skills/retro/scripts/check-decision-records.py`, `tests/test_verify_anchors.py`

## Context
## Decision
## Ruled out
## Consequences
```

- For new or adopted records, derive exact files from the implementation,
  callers and executable guidance before editing. Write `**Touches:**`
  and [verify the mapping](../../skills/retro/references/patch-workflow.md#verify-adr-anchors).
  For an organizational decision with no governed file, substitute
  `**No governed file:** <reason>` on one line with the plan's reason.
  Existing directories and globs still work for E1 and E8.
- `## Ruled out` names the options that were rejected and why.

## Reviewing and merging a decision

Use `Proposed` while the choice is open, even if a PR merges the proposal
for discussion. During review, check which decisions the PR adopts. Set
those records to `Accepted` in that PR before merge, including decisions
to keep existing behaviour. Acceptance takes effect on merge.

To replace an accepted decision, write a new record that names the old one
and explains why the decision changed. In the PR adopting the replacement,
set the old status to `Superseded by ADR-NNN`, or to `Accepted, item N
replaced by ADR-NNN` when only one item changes. Preserve the original
decision and rationale. A typo, a broken link or a `**Touches:**` path
that moved with its code may be fixed in place.

## Detector and collector output decisions

- [ADR-009: Mechanical detector findings and signal selection](ADR-009-mechanical-detector-output.md)
- [ADR-010: Review feedback and detail lookups](ADR-010-review-collector-output.md)
- [ADR-026: Comments under the own account are listed on request](ADR-026-own-comments-listed-on-request.md)
- [ADR-015: Phase 11 checks phase coverage mechanically (A22)](ADR-015-selfcheck-phase-coverage.md)
- [ADR-017: A21 covers every personal store](ADR-017-a21-personal-stores.md)
- [ADR-021: Promote lists every personal store](ADR-021-promote-personal-stores.md)
- [ADR-022: Identical tool errors are one finding](ADR-022-identical-errors-one-finding.md)
