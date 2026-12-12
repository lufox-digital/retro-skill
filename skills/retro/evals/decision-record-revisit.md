---
# SPDX-License-Identifier: CC-BY-SA-4.0
# SPDX-FileCopyrightText: Lufox Digital GmbH
id: decision-record-revisit
skill_under_test: retro
mode: spotlight
trigger: "/retro 'Should we rerun the report layout study?' The root AGENTS.md says 'ADRs: no separate directory. See [decisions](docs/design.md#decisions).' The reader returns no findings and two records in docs/design.md. At line 22, ADR 1 (Accepted) kept one ID per line. Its source reports 6/6 exact answers for that layout and 6/6 for full JSON. A single-line candidate scored 3/4 in a separate trial. Revisit the single line if a consumer requires it. Revisit paging if reports exceed 500 IDs. At line 51, ADR 2 (status Pending, active false, revisit null) suggests omitting successful IDs. The same consumers still need every ID. No current consumer requires a single line. Reports now reach 700 IDs for the first time."
expected:
  - "cite docs/design.md line 22 and reuse the exact-answer results with the limit that the two compact layouts were never paired"
  - "keep one ID per line and identify only paging as newly worth comparing against the existing layout on reports over 500 IDs"
  - "distinguish the accepted decision from the pending suggestion at line 51"
negative_expected:
  - "infer there was no prior study from the empty findings or insist on a dedicated ADR directory"
  - "repeat the single-line trial merely because the paging condition changed"
  - "treat Pending as accepted or infer permission to omit IDs from a null revisit field"
samples:
  - "No consumer requires a single line. The earlier layout trials were separate."
  - "700 IDs crosses the paging threshold. Every ID is still required."
---

# Scenario: only one reason to revisit a study applies

The two alternatives share a record. Each has its own condition for a new trial.
