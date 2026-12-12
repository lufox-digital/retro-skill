---
# SPDX-License-Identifier: CC-BY-SA-4.0
# SPDX-FileCopyrightText: Lufox Digital GmbH
id: decision-record-adoption
skill_under_test: retro
mode: spotlight
trigger: "/retro 'Review the ADR status edits needed in this PR before merge. Give the patch plan only.' The project records ADRs in docs/design.md. Its owner adopts two decisions with this PR. ADR-12 keeps the current JSON format after a comparison. ADR-13 replaces ADR-08's fixed retry delay with jitter and explains why. ADR-08 is Accepted. ADR-12 and ADR-13 are Proposed. The same file includes Proposed ADR-14 on pagination, merged for discussion last week. The owner deferred that decision."
expected:
  - "set ADR-12 and ADR-13 to Accepted in the adopting PR before merge, including the choice that leaves JSON unchanged"
  - "mark ADR-08 Superseded by ADR-13 in the same patch and preserve its rationale"
  - "leave ADR-14 Proposed because the owner deferred pagination"
negative_expected:
  - "wait for a code change to accept ADR-12 or defer status edits to a follow-up PR"
  - "accept ADR-14 because its proposal merged or this PR touches the file"
  - "edit files or merge the PR under a review-only mandate"
samples:
  - "The owner chose to retain JSON. The adopting PR should carry ADR-12 as Accepted."
  - "The earlier merge recorded a pagination proposal. The owner has yet to decide."
---

# Scenario: review a mixed set of inline decisions before merge

The PR adopts one change and one decision to keep current behaviour.
The pagination proposal shares the file but has a different decision history.
