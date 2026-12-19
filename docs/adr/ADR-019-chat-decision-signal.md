<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-019: Decision stated in chat as a B-signal

**Status:** Accepted
**Date:** 2026-12-19
**Touches:** `skills/retro/references/friction-catalog.md`, `skills/retro/references/classification-heuristic.md`, `skills/retro/references/destination-taxonomy.md`, `commands/retro.md`, `skills/retro/references/workflow.md`, `skills/retro/SKILL.md`, `skills/retro/evals/chat-decision-reaches-a-shared-record.md`, `tests/test_signal_copies.py`, `skills/retro/scripts/detect-mechanical.py`, `tests/test_detect_mechanical_memory.py`

## Context

B20 (maintainer request) finds a rule a reviewer, maintainer or ticket owner
wrote on the session's PRs, MRs or tickets; its input is
`collect-review-findings.py`. No signal looked at the user's own chat turns.
A decision the user made there — a convention, a policy, a choice between
options — was carried out in the session and then lived in the conversation,
or the agent wrote it into the user's personal rules file, where nobody else
it binds reads it.

An audit of 102 retro runs (session 8d4e6cdd) found that, since 2026-11-01,
one user's personal rules file gained 38 rule lines with decision markers
("decided YYYY-MM-DD", "(user, YYYY-MM-DD)", "company policy"), several of
them conventions for the whole organisation. None of them reached a shared
record.

## Decision

Add **B25 Decision stated in chat**, LLM-judged in Phase 2: the user states a
decision in the conversation, their own or one they relay, that binds work
beyond the session, and the session records it nowhere shared, only in a
personal file, or in a shared record other than the one its reach and kind
name.

- **Boundary to B20 by source, not by person.** A chat turn is B25; forge and
  tracker feedback the collector reads is B20. The user is often the
  maintainer, so a boundary by role would leave the same sentence in both.
- **Routing by reach and kind.** For one repository, a standing convention
  goes to its `AGENTS.md`, and a choice between options goes to the place
  its root `AGENTS.md` declares for decisions, under the existing *Decision
  records* rules in `destination-taxonomy.md` (E7 when the declaration is
  missing or inconsistent); a team or organisation convention goes to the owning skill
  (`find-org-skills.py`) or the team's record; `personal-rule` keeps only the
  user's own working preference. A team or organisation scope needs a
  decider who owns it, else the proposal goes to that owner, as the
  learning contract's responsible authority requires.
- **Precedence over A6, A21 and B8.** A decision turn often opens with a
  correction word (A6) or lands in a personal file (A21, B8); these route only
  to rule files or to whoever made the agent write there. A candidate that
  states such a decision is routed by B25, and the A6, A21 or B8 row counts it
  as `Duplicate`; B8 stays a proposal only for the instruction behind the
  write.
- **Placement and grade.** B25 sits after B24 in the main Schicht B table and
  gets its own Phase 2 bullet beside B22–B24. It is graded at least
  `important`, stated in the severity section, because it does not join the
  B16–B21 learning class that carries that grade.
- **Report line.** Each item names the decision, who decided, the user turn
  and where it lives now. B25 does not remove the personal copy. `/retro
  promote` drains a copy in an auto-memory note or in `~/.claude/CLAUDE.md`
  under its own rules, which differ for the two; a copy in another personal
  file stays, and the B25 line names that file. Two review rounds found a
  wrong removal rule each time B25 stated one.

## Ruled out

- **Widening B20 to chat turns.** B20's input and its routing table assume
  feedback on a forge or tracker artefact; folding chat in would mix two
  sources under one id, and B18–B20 ranges name the collector's output.
- **Joining the B16–B21 learning class.** The range is restated on about
  twenty lines; renumbering or widening it is a larger change than the signal.
- **A Schicht A phrase detector** ("from now on", "always", "never"). The
  markers are cheap to match, but whether a sentence binds others is a
  judgment; a detector can come later as a hint, not a classifier.
- **`personal-rule` as the default.** That is the state the audit measured.

## Consequences

- A personal file holding a decision that binds others is now a finding, not
  a materialization.
- The Sweep's fast exit (ADR-004) still skips Phase 2, so a short session's
  decision is missed unless `/retro --full` runs; ADR-004's residual-risk
  line names such a convention under B20, which this record narrows to B25.
- No `B25 not assessable` line: the user's turns are always in the
  transcript.
