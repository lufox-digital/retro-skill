---
# SPDX-License-Identifier: CC-BY-SA-4.0
# SPDX-FileCopyrightText: Lufox Digital GmbH
id: mode-question-for-earlier-sessions
skill_under_test: retro
mode: spotlight
trigger: "`/retro on past sessions retros, check also whether the retro checks itself …` with no mode word, as the first message of a new session. The run chose Audit over 102 retro runs in 87 sessions without asking, and picked that set itself."
expected:
  - before Phase 1, ask one question that names Audit and Outcome, and says that no reading selects only the sessions that hold a retro run
  - ask in the same question for the session id or the number of days Outcome needs, since the argument gives neither
  - leave a Sweep or Spotlight of this session out of the question, because the session holds no work before the invocation
  - run the reading or the combination the user chose
negative_expected:
  - choose a mode or the set of sessions without asking
  - offer a reading that has nothing to read
  - ask a mode question for a described problem in this session that only mentions an earlier session
---

# Scenario: an argument about earlier sessions names no mode

`/retro outcome` and `/retro audit` name their mode. An argument that asks
about earlier sessions without either word does not: the readings read
different sessions, and the sessions such an argument means are not always a
set that a mode selects. The run asks once before Phase 1 which reading to run,
as it asks for an argument that names retro itself.
