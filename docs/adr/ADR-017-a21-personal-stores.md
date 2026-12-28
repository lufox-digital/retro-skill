<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-017: A21 covers every personal store, not only auto-memory

**Status:** Accepted
**Date:** 2026-12-19
**Touches:** `skills/retro/scripts/detect-mechanical.py`, `skills/retro/scripts/personal-stores.py`, `tests/test_detect_mechanical_memory.py`, `skills/retro/references/friction-catalog.md`, `skills/retro/references/classification-heuristic.md`

## Context

A21 fired only for `Write`, `Edit`, `MultiEdit` and `NotebookEdit` on
`~/.claude/projects/<slug>/memory/`. An audit of 102 past retro runs found
writes to `~/.claude/CLAUDE.md`, `~/.claude/docs/` and `~/.claude/rules/`
through Edit, Write and Code Mode that A21 did not report. Those files load for
one user on one machine, like the memory store, and a team fact parked there
is lost to everyone else.

Seventeen literal `write("<path>")` / `edit("<path>")` calls in Code Mode
scripts of twelve transcripts on this machine were checked: every one has a
recorded call of its own (an `isVirtual` Write or Edit with a `repl_` id,
after the script's Poll). One of them was refused by a hook; its recorded Write
carries `is_error`. A21 missed these writes because of their path, not
because of the tool.

## Decision

A21 reports a write into a personal store, one finding per file, with a
`store` field:

- `memory`: `~/.claude/projects/<slug>/memory/`, as before. The finding
  keeps `name: memory_store_write`, `slug`, `index` and its hint.
- `global-rules`: `~/.claude/CLAUDE.md`, `~/.claude/rules/**/*.md` (any
  depth, since Claude Code reads rule files recursively),
  `~/.claude/docs/*.md` (one level).
- `codex-rules`: `~/.codex/AGENTS.md`.
- `projects-root`: an `AGENTS.md` or `CLAUDE.md` whose directory is
  inside no git repository (no `.git` or `.bare` in it or above it) and holds
  two or more repositories (children with `.git` or `.bare`).

The finding `name` stays `memory_store_write` for every store, so a
consumer that reads it keeps working; the kind is in `store`.

A path counts when it is literal. `~`, `$HOME` and `${HOME}` stand for the
home directory, and the file key ignores their spelling, so one file written
through Bash and Edit is one finding. The sources are the write tools'
`file_path`, a Bash redirect target (`>`, `>>`, `>|`, `&>`), the
operands of `tee`, of `sed` with `-i` and of `python` (also through
`uv run`), read with the tree-sitter parser A20 uses, and a Code Mode
`write("<path>", …)` or `edit("<path>", …)`. The code of a script counts
only in a session that holds no recorded Code Mode call (`isVirtual`): where
such records exist, they show whether a write ran, and a literal in the code
may be text the script only carries.

## Ruled out

- **A projects root by name** (`~/projects`): the directory is called
  differently on every machine.
- **"An AGENTS.md outside any repository"** alone: a fresh directory before
  `git init` and a temporary fixture tree would fire.
- **`git rev-parse` per path**: a subprocess per finding, and the same
  machine dependence as the file-system check.
- **Parsing every Code Mode script and counting its literals as writes**:
  measured above, each such write is recorded as its own call; a refused
  write would be reported as done, and so would a literal the script only
  carries as text.
- **A new finding name** (`personal_store_write`): breaks the field a
  consumer of the memory finding reads, for no information `store` lacks.

## Consequences

On the twelve transcripts above the detector reported 17 findings (13
`global-rules`, 4 `memory`) when this record was written; one turn came from a
Bash `python` call with the literal path, none from the code of a script. On
the 86 transcripts of retro runs that the audit behind this change read, it
reports 41 findings (35 `global-rules`, 6 `memory`). The count was the same
after the later fixes for rule subdirectories, a failed Bash call and Claude
Code's refusals, measured again at commit 689baa17.

The `projects-root` kind depends on the machine the detector runs on: a
transcript read where the directory does not exist misses it, it never fires
falsely there. A home directory that holds repositories qualifies too; its
`AGENTS.md` or `CLAUDE.md` is equally personal. A `python` command that only reads a personal-store file
fires too; the detector proposes, the classifier decides. A Bash call that
failed still counts, because a redirect before the failing command has
already written; only a call that a hook, the user or Claude Code refused is
skipped. A heredoc body
passed to `python` and a path built at run time (`${DA}/claude/CLAUDE.md`)
are not read, and Codex's `Patch` tool is not covered. If findings show a
projects root that this rule misses, the signature is a session that wrote the
root `AGENTS.md` without an A21 finding; widen the repository test, not the
path list.
