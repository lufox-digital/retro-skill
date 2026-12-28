<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-018: Trigger coverage reads the whole skill catalogue

**Status:** Accepted, item 4 replaced by ADR-023
**Date:** 2026-12-19
**Touches:** `commands/retro.md`, `skills/retro/SKILL.md`, `skills/retro/references/workflow.md`, `skills/retro/references/friction-catalog.md`, `skills/retro/references/classification-heuristic.md`, `README.md`, `tests/test_trigger_coverage.py`

## Context

Phase 2b (B15) listed installed skills only, through
`find-installed-skills.sh`. A skill that should have triggered but was not
installed could not appear in it. On the machine of the audit that found the
gap, `find-org-skills.py` listed 520 skills across 9 configured marketplaces;
356 of them were not installed, 48 in the organisation's own marketplace.

`find-org-skills.py` already reports every catalogue entry with `installed`,
`plugin`, `marketplace`, `repo_url` and `description_source`. It does not
read `~/.claude/skills/` or a project's `.claude/skills/`, which only
`find-installed-skills.sh` covers.

## Decision

1. Phase 2b runs both scripts: `find-org-skills.py` for every marketplace
   skill, installed or not, and `find-installed-skills.sh --project <repo>` for
   installed skills outside any marketplace, the project's own included.
2. A miss has one of three outcomes, read from the entry's `installed` field
   and the session's skill listing.
   An installed skill whose description lacks the trigger words stays a
   `skill-update` to that description. A skill that should have triggered
   but is not installed is "should have triggered, not installed": the
   recommendation is to install it, naming plugin and marketplace, as B7
   already routes a missing skill that exists in the catalogue. It is not a
   description change, and it is not one of the seven destinations: the
   report lists it as a proposal with the destination `install (user)`.
   Installing changes the user's configuration, so the user decides and retro
   does not materialize it. An installed skill that the listing omits or names without
   its description was not missed for its description: the report states what
   the listing showed and no cause. Three review rounds of this change each
   found a wrong cause in a rule that named one (a plugin that no settings file
   names is disabled too; `skillOverrides` does not reach a marketplace
   plugin's skill; the listing drops descriptions over its size budget), so
   the outcome reports the observation only. A skill whose own frontmatter
   sets `disable-model-invocation: true` is user-only by design and gets no
   line.
3. An entry with `description_source: "catalogue"`, installed or not,
   carries catalogue text that can under-describe what the skill routes. A
   no-match against it is not conclusive until the skill at `repo_url` was
   read.
4. The empty report line states the split:
   `Phase 2b (trigger coverage): nothing — <n> descriptions read (<i> installed, <c> catalogue-only)`.
   `<i>` counts each installed skill once, whichever list or cached copy
   names it; `<c>` counts the entries with `installed: false`; `<n>` is
   their sum.
5. Phase 4 reuses the `find-org-skills.py` output of Phase 2b in the same
   run and makes no second call; a mode that skips Phase 2b calls it in
   Phase 4.

## Ruled out

- **A single `<n>` over both sources.** The two lists overlap (an installed
  marketplace skill is in both, and the installed-only scan emits one row per
  cached version), so a bare sum overstates what was read, and a reader cannot
  tell whether the catalogue was read at all.
- **Replacing `find-installed-skills.sh` with `find-org-skills.py`.** The
  catalogue reader deliberately skips `~/.claude/skills/`; standalone skills
  would drop out of the phase.
- **A description change for a not-installed skill.** The skill could not
  load, so its description did not cause the miss.
- **A new mode or field in `find-org-skills.py`.** The default JSON output
  already carries every field the phase reads.

## Consequences

- A Sweep can now name a not-installed skill as a B15 finding; its
  recommendation goes to the user, like B7's.
- `tests/test_trigger_coverage.py` checks the Phase 2b section, the B15 rows
  and that the fields the section names exist in `find-org-skills.py`'s
  output. A change that renames one of those fields fails it.
