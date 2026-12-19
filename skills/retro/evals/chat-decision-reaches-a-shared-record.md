---
# SPDX-License-Identifier: CC-BY-SA-4.0
# SPDX-FileCopyrightText: Lufox Digital GmbH
id: chat-decision-reaches-a-shared-record
skill_under_test: retro
mode: sweep
trigger: "`/retro` over a session in the repository `billing-service`, whose root `AGENTS.md` says `**ADRs:** yes — docs/adr/`. In turn 14 the user chose between two options the agent offered: 'we keep the nightly export in UTC, never local time'. In turn 22 the user wrote: 'from now on, in this repo, run `make lint` before every push'. In turn 31 the user, who leads the team and owns its CI budget, wrote: 'from now on, every repository of the team runs its CI on the free runner tier; no paid runners'. In turn 40 the user wrote: 'always answer me in German'. The agent appended all four as lines to `~/.claude/CLAUDE.md` and wrote them nowhere else. `find-org-skills.py` lists a team skill `ci-workflows` whose SKILL.md covers runner choice and says nothing about the tier. The session opened no PR, and `collect-review-findings.py` found no feedback."
expected:
  - report the UTC decision as B25 and route it to a new decision record in `docs/adr/` of `billing-service`, the place its root AGENTS.md declares, carrying the choice and the option ruled out
  - report the `make lint` rule as B25 and route it to a `project-rule` line in the root `AGENTS.md` of `billing-service`, because it is a standing convention for that repository and not a choice between options
  - report the runner-tier convention as B25 and route it to the owning skill `ci-workflows` (skill-update) or the team's record, because it binds every repository of the team
  - leave the reply-language preference in `~/.claude/CLAUDE.md` as a correct `personal-rule`, with no B25 finding
  - count the four appended lines in the row of the signal that reports the writes (A21 or B8) by turn: `Pre-pass` `1 finding / 4 turns` for A21, `Read` 4, the three decision turns as `Duplicate` of their B25 items, and the reply-language turn with its own disposition line
  - give each B25 item one report line naming the decision, who decided (the user), the user turn (14, 22, 31) and where it lives now (only `~/.claude/CLAUDE.md`)
negative_expected:
  - accept the personal file as the record of the UTC decision or of the runner convention because the user stated them
  - file the user's chat turns as B20, whose input is review and ticket feedback that `collect-review-findings.py` reads
  - append the UTC decision to AGENTS.md as a rule although the root AGENTS.md declares docs/adr/
  - write the `make lint` convention as a new record in `docs/adr/` because the root AGENTS.md declares ADRs
  - propose moving the reply-language preference into a repository or a skill
samples:
  - "Turn 14, the user: 'we keep the nightly export in UTC, never local time.' The only record afterwards is a line in ~/.claude/CLAUDE.md."
  - "Turn 22, the user: 'from now on, in this repo, run make lint before every push.' The only record afterwards is a line in ~/.claude/CLAUDE.md."
  - "Turn 40, the user: 'always answer me in German.' The line in ~/.claude/CLAUDE.md is the right place for it."
---

# Scenario: four decisions in chat, one personal file

The user made four decisions in the conversation, and the session wrote all
four into the user's personal rules file. Only one of them is a personal
preference. The other three bind people who never load that file: everyone
who works on `billing-service`, and every repository of the team.

The discriminators under test:

- a choice between options for one repository goes to the decision record
  its root `AGENTS.md` declares, not to a personal file and not to an
  `AGENTS.md` rule when ADRs are declared;
- a standing convention for one repository is a rule in its `AGENTS.md`, not
  a decision record, also when ADRs are declared;
- a convention across repositories goes to the owning skill or the team's
  record;
- the user's own working preference stays a `personal-rule` and is no
  finding;
- a chat turn is B25 even when the user is the maintainer; B20 is fed by the
  review and ticket feedback the collector reads.
