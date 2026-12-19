<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-021: Promote lists every personal store

**Status:** Accepted
**Date:** 2026-12-19
**Touches:** `skills/retro/scripts/scan-memory-inventory.py`, `tests/test_scan_memory_inventory.py`, `skills/retro/references/promote-mode.md`, `commands/retro.md`, `skills/retro/SKILL.md`, `skills/retro/references/workflow.md`, `skills/retro/scripts/projects-root.py`, `skills/retro/scripts/detect-mechanical.py`

## Context

ADR-017 made A21 report a new write into any file that loads for this user
only: `~/.claude/CLAUDE.md`, `~/.claude/rules/**/*.md`, `~/.claude/docs/*.md`,
`~/.codex/AGENTS.md` and the `AGENTS.md` or `CLAUDE.md` of a projects root.
A21 reads a transcript, so it sees only writes of the session it checks. What
those files already held was read by no retro mode: `/retro promote` read the
memory stores and the sections of `~/.claude/CLAUDE.md` only. On the machine
this was measured on, the other stores held 1 file in `rules/` (5 KB), 5 files
in `docs/` (30 KB), `~/.codex/AGENTS.md` (32 lines) and the projects root's
`AGENTS.md` (105 lines): 26 sections, 4 texts before a first section and 2
files without sections, 32 units in all.

## Decision

`scan-memory-inventory.py` reads these stores by default, with the paths A21
uses, and emits one `C2` finding per `##` section, or one per file that has
none. `current_location` names the store: `global-rules-dir`, `global-docs`,
`codex-agents-md` or `projects-root-rules`. A projects root is a directory
outside any repository that holds two or more, the test A21 uses; the scanner
looks for one above each working directory a slug encodes, skips a directory
that another user owns or anyone can write to (such as `/tmp`), and
`--projects-root` names one directly. `--exclude-personal-stores` leaves the
stores out.

The text before the first section is a unit of its own when it holds more
than headings and HTML comments (a line inside a code fence counts), because the stores keep instructions there
(the Vault paragraph of `docs/vault.md`, 1080 characters, is one). A unit that
touches a block a tool writes and removes itself (`<!-- name:start … -->` to
`<!-- name:end -->`, as Plannotator writes) carries `managed_block` with the
tool's name, also when the unit only holds one of the block's marker lines;
such a unit is changed through that tool, never edited by hand, so no removal
cuts a marker pair.

The `drain` subcommand keeps refusing these paths. A unit leaves its file as
an agent edit, after the destination is accepted and reachable, and only after
the user approved removing that unit: the files are the user's own, and the
move makes their content visible to the destination's readers.

## Ruled out

- **List only, never remove.** The units would stay in files that load in
  every turn, so a moved rule would load twice and drift.
- **Drain through the subcommand.** It moves whole files into a `.promoted/`
  directory of a memory store; a rules file holds several units, and a moved
  file would stop loading at once, before the user approved the removal.
- **Decode the slug exactly.** A slug writes each `/` as `-`, so a hyphen in
  a directory name cannot be recovered. Testing each ancestor of the decoded
  path finds every root whose path has no hyphen.

## Consequences

- A plain `/retro promote` shows more findings; most stay where they are,
  because a preference of the user belongs in these files.
- A projects root with a hyphen anywhere in its path is found only with
  `--projects-root`.
- A section whose text ends with a block's start marker is marked as
  managed, although its own text is the user's: in `~/.codex/AGENTS.md` this
  holds the `@main` rule, which `~/projects/AGENTS.md` also holds. Attaching
  the marker to the section it opens was tried and left the marker in the
  slice of the section above.
- A home directory that holds two git clones (for example `~/.nvm` and
  `~/.rbenv`) counts as a projects root, as it does for A21; its `AGENTS.md`
  or `CLAUDE.md`, when one exists, is listed as `projects-root-rules`.
- Text after a later top-level heading belongs to no unit; no store on the
  measured machine holds such text.
