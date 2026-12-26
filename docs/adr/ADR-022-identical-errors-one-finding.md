<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-022: Identical tool errors are one finding, totals count calls

**Status:** Accepted
**Date:** 2026-12-26
**Touches:** `skills/retro/scripts/detect-mechanical.py`, `skills/retro/references/workflow.md`, `skills/retro/references/friction-catalog.md`, `commands/retro.md`, `skills/retro/SKILL.md`, `tests/test_detect_mechanical.py`, `tests/test_detect_mechanical_scan_since.py`

## Context

ADR-014 has every candidate read and decided. A loop that asks a merge gate
again repeats one error text: in one measured session, 1,896 failed calls held
1,019 different error texts. The coverage table states the number of calls.

## Decision

The report merges A1 findings whose tool and whole result text are equal. The
finding keeps the first `turn` and gains `repeats`, `distinct_calls` and
`turns`, so no location is lost. A result that holds only an exit status names
no cause; such errors merge only when the call is the same too. Other texts can
hide different causes as well (`404 Not Found` for two projects), so a reader
opens the calls when `distinct_calls` is above 1. `findings_total` counts candidates,
not entries, and `findings_by_signal` gives the count per signal for the
coverage table.

ADR-009 stays: no measured value is dropped, and there is no overview that
needs a second lookup.

## Ruled out

- **`findings_total` as the length of `findings`.** A reader who fills the
  coverage table from it would report fewer candidates than the session had.
- **Merging by the snippet.** It is cut at 200 characters; two errors that
  differ later would become one.
- **`count` as the field name.** A8, A9 and A19 use it for the size of one
  candidate, so a sum over `count` would add unlike numbers.
- **Merging near-identical texts** (another PR number, another queue
  position). Which part may differ is a judgement for the reader.

## Consequences

- A consumer that counts entries has to add `repeats` or read the totals.
- Other signals keep one entry per candidate.
