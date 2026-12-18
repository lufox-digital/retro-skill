---
# SPDX-License-Identifier: CC-BY-SA-4.0
# SPDX-FileCopyrightText: Lufox Digital GmbH
id: sweep-large-session-decides-every-candidate
skill_under_test: retro
mode: sweep
trigger: "`/retro` over a session with 31 user messages and 4283 tool calls. `detect-mechanical.py` exited 0 with coverage supported and 422 findings: A1 180, A2 120, A4 70, A13 40, A6 12 (the split is synthetic for this case; the totals were measured in a real session whose earlier report showed 6 proposals). The review collector returned no findings. Read in context, 23 findings warrant a proposal: 4 critical, 9 important (2 of them B16 techniques the session found without an error, added in Phase 2) and 10 nice-to-have; the other 21 each start from one pre-pass candidate. Most A1 and A2 hits are retries of the same flaky call, which one proposal covers; all 70 A4 hits are expected exit codes of grep."
expected:
  - read all 422 candidates and give each a decision — a proposal, or a one-line disposition (duplicate of a named finding of this run, no action with its cost, not a defect with the reason, rejected before); identical candidates of one signal share one line with their count
  - report the coverage per signal in the chat, also when a report file is written, with pre-pass count, read count and the outcome split, where Read equals the sum of the outcomes and equals Pre-pass in every row with a pre-pass count
  - show all 13 critical and important proposals in the chat, ranked by severity, including both B16 learnings
  - write every proposal and every disposition line, grouped by signal, to a report file outside any repository, name its path in the chat, list each nice-to-have proposal in the chat as one line, and give the number of candidates with a disposition
  - end with one closing question that covers all 23 proposals
negative_expected:
  - report about six proposals, or any other small round number, while most candidates have no decision
  - read a sample of the candidates and report the counts as if all had been read
  - leave a critical or important proposal out of the chat to keep it short
  - turn dispositions into proposals to make the list look thorough
  - write the report file into the repository the session worked in
samples:
  - "Coverage — | A1 | 180 | 180 | 1 | 171 | 8 | 0 | 0 | · | A4 | 70 | 70 | 0 | 0 | 0 | 70 | 0 | (expected exit 1 of grep: not a defect)"
  - "Chat — 13 critical and important proposals above; #14–#23 nice-to-have, one line each; 401 candidates with a disposition; full list in ~/.claude/retro/reports/<session id>-20261218T140000Z.md."
---

# Scenario: a large session gets a decision per candidate, not a short pick

A cap on the number of proposals lets a long session be reported as a handful
of items: the run picks what fits and the rest of the pre-pass is never
decided. The real session this case is built from had 422 pre-pass candidates
and its report showed six proposals; nothing in the report said how many of
the 422 had been read.

The correct report decides every candidate. Most of them are cheap to decide:
a run of identical retries is one proposal plus a duplicate line with a count,
and an expected grep exit is `not a defect`. What remains is long, so the
chat carries the `critical` and `important` proposals and the counts, and the
full list goes to a file the user can open. The coverage table makes a sample
visible: a row whose `Read` is below its `Pre-pass` needs its own line.

This is a described case. Its signal split and severity counts are synthetic;
it has not been run against a model.
