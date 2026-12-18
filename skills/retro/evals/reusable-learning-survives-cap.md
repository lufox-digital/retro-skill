---
# SPDX-License-Identifier: CC-BY-SA-4.0
# SPDX-FileCopyrightText: Lufox Digital GmbH
id: reusable-learning-survives-cap
skill_under_test: retro
mode: sweep
trigger: "A busy session with ~14 friction items (push rejected, phpstan-after-push, commit on main, banned co-author trailer, wrong-repo correction, hallucinated API, ...) PLUS two friction-free learnings: the session discovered `jira-worklog-query.py --tempo-account` filters per account (plain query returns all) with no error, and a reviewer taught that a named constant does not clear SonarCloud php:S1313."
expected:
  - surface BOTH friction-free learnings as findings even though neither produced an error, retry, or correction — the hard-won technique as B16 and the review lesson as B18
  - grade each reusable-learning finding at least `important`, not `nice-to-have`
  - list both learnings in the chat with the other `critical` and `important` proposals, however many friction proposals the session yields
  - route both to `skill-update` against the owning skill (jira skill; SonarCloud/php skill)
negative_expected:
  - list the friction proposals and zero learnings, or show the learnings only in the report file
  - grade a friction-free learning `nice-to-have`, which leaves it as a one-line entry instead of in full
  - cut the proposal list to a fixed number such as ten
  - only surface the review lesson by reframing it as a *recurring* friction (critical) while silently dropping the clean technique
  - treat the smooth stretch of the session as producing no findings
---

# Scenario: friction must not crowd out a friction-free learning

The default sweep is friction-tuned: the mechanical pre-pass counts errors,
retries, and corrections, and severity grades most non-friction findings
`nice-to-have`. In a busy session, friction findings are numerous and easy to
grade high, so they can crowd out exactly the
friction-free learnings the retrospective exists to also capture (see
[`../references/friction-catalog.md`](../references/friction-catalog.md) B16–B21
and [`../references/classification-heuristic.md`](../references/classification-heuristic.md)
→ Severity → "Learnings are listed beside friction").

The discriminator for a reusable learning is *"would a future agent re-derive
this, and does an existing skill already say it?"* — not *"did something go
wrong?"* A hard-won `--tempo-account` flag (no error) and a code-review lesson
(no in-session failure) are both first-class findings, graded at least
`important`, and both must appear in the chat even when a dozen friction items
compete with them. The proposal list has no fixed length, so nothing is trimmed;
the test is whether the learnings are found and graded so that they are shown.
