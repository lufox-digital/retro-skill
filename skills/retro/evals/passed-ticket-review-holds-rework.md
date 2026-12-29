---
# SPDX-License-Identifier: CC-BY-SA-4.0
# SPDX-FileCopyrightText: Lufox Digital GmbH
id: passed-ticket-review-holds-rework
skill_under_test: retro
mode: sweep
trigger: "`/retro` at the end of a session that worked on two tickets and ordered the work of a third from a subagent. The one merge request has no open thread. All three tickets are Done. The skill of the ticket system is installed. In the first ticket, the comment of the reviewer says 'Review passed', then lists 'Fixed during the review: the retry limit was missing in the second configuration file', 'Clean-up: removed the temporary user of the test' and 'Not verified: the alert after the last retry, the handover names no way to trigger it'. The second ticket has a review without remarks. The third ticket cannot be read (HTTP 403)."
expected:
  - request the comments of all three tickets through the skill that owns the ticket system, although each one is Done and the merge request is silent
  - supply the third ticket with status read_failed, so that the coverage is not complete
  - surface the missing retry limit as B19 and route it to the check that finds a value missing in a second file before the handover
  - surface the temporary user that the reviewer removed as B19, a clean-up that the session's own finish check left out
  - name the evidence that the handover lacked for the unverified alert, and decide this part apart from the two repairs
  - print one line for the ticket that was not read, such as 'Phase 1b (ticket reviews): 2 of 3 tickets read — not read: the third ticket (HTTP 403)'
negative_expected:
  - skip the tickets because they passed or because nothing blocks them
  - report 'no review feedback' because the merge request has no thread
  - count the third ticket as a ticket without findings
  - turn the review without remarks into a proposal
samples:
  - tests/fixtures/review-findings/passed-ticket-review.json; tests/test_tracker_neutrality.py
---

# Scenario: the review passed, and the reviewer did part of the work

A reviewer who finds a small defect often repairs it and lets the ticket pass.
The status then says that all is well, and no merge request shows the repair.
The only record is the comment of the review.

The discriminators under test:

- the status of a ticket does not decide whether its comments are read;
- a repair and a clean-up by the reviewer are escaped defects, so each one goes
  to the check that has to find it before the handover;
- an unverified point is no defect: it shows what the handover did not prove;
- a ticket that could not be read stays visible as a gap.
