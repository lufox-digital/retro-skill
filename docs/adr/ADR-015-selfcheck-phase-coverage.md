<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-015: Phase 11 checks phase coverage mechanically (A22)

**Status:** Accepted
**Date:** 2026-12-19
**Touches:** `skills/retro/scripts/detect-mechanical.py`, `tests/test_detect_mechanical_phase_coverage.py`, `commands/retro.md`, `skills/retro/references/workflow.md`

## Context

Phase 11 (self-check) read only script failures (A1, A2) and answered three
closed questions from the transcript. An audit of 102 retro runs measured what
that misses: in 101 Sweep and Spotlight runs `find-org-skills.py` had no call
in 35; 24 of them named the skip in a deviation line, 11 did not, and Phase 11
flagged it in one. In 43 of 100 runs since 2026-11-05 the report held neither
`B21: none` nor a B21 table.

## Decision

Add Schicht-A signal A22 to `detect-mechanical.py`. It runs only with
`--since-command` and reads the run from the last `/retro` invocation on;
Phase 11 selects it with `--signals A1,A2,A22`.

- The mode comes from the invocation's arguments: none, one answer word
  (`complete`, `komplett`, `noted`, `fertig`, `propose`, `vorlegen`),
  `--full`, or `--full` with one answer word is a Sweep (workflow.md
  § Closing question); `outcome`, `audit`, `promote` and
  `done` are not checked; anything else is a Spotlight, also an argument
  that the mode question of `commands/retro.md` resolves. When that question
  chose only Outcome or Audit, or a Sweep that took the fast exit, Phase 11
  sets A22's findings aside.
- `retro_script_not_called` names each required script without a call: a
  Sweep needs `detect-mechanical.py` (Phase 1), `collect-review-findings.py`
  (1b), `find-installed-skills.sh` (2b), `find-org-skills.py` (4) and
  `steering-size.py` (4b); a Sweep with a `Fast exit:` line needs only the
  first two; a Spotlight needs the last three, because it skips Phase 1 and
  runs Phase 1b only for an argument about a review (`workflow.md`). A Codex
  run's `find-org-skills.py --host codex` call covers Phase 2b, since the
  shell scanner reads Claude caches only (`skill-discovery.md`).
- A call is a command in the shell syntax tree (tree-sitter-bash) whose
  program is the script's path, or an interpreter (`uv run`, `python`,
  `bash`, `sh`, or one a variable names) whose first operand is the script;
  `env`, `timeout` and similar wrappers are stepped over; a path is split at
  `/` and at a Windows `\`. It counts in a Bash command, and in a `$` template
  literal of a Code Mode (REPL) script only in a session where Claude Code
  recorded no call made inside a script: where it did, those records are the
  calls. The script that runs the self-check (`--since-command`) is read in
  any case, because Claude Code writes a script's records when it ends. An
  argument, a string or a heredoc body is no command, so a `grep`, a `cat`, an
  interpreter run with `-m` or `-c` and a report line that names the script
  are no call, and the self-check's own `--since-command` pre-pass is not
  Phase 1.
- A `find-org-skills.py` call earlier in the session counts:
  `skill-discovery.md` caches the catalogue per session. No other script may
  come from before the run.
- `b21_statement_missing` is reported when no assistant text of the run, no
  report file written under `~/.claude/retro/reports/` and no shell command
  writing there holds a line that starts with the label `B21`, as a heading or not, bold or not and
  with or without a parenthetical such as `(documentation)`, then a colon and
  a statement on that line or a table on the next (list and quote forms too; the words after it follow the user's language,
  so `B21: keine` counts like `B21: none`), the table header
  `| Fact | Starting point |`, a heading that names B21, or a paragraph whose
  opening bold text names B21, followed by a table (read with markdown-it-py, so the label
  needs no colon and the header may be translated), or one of the untranslated
  state values of `documentation-lookup.md` (`found-correct`, `searched-absent`, ...).
  Phase 11 therefore runs once
  the report is written up to its Phase 11 line.
- A deviation line explains a skip and does not cancel the finding.

## Ruled out

- **A sibling script.** It would repeat the transcript loading, the adapters
  for other clients, `last_command_event` and the coverage check that
  `detect-mechanical.py` already has; Phase 11 already calls that script.
- **Accepting a deviation line as coverage.** 24 of the 35 runs without the
  catalogue named the skip; the line was the excuse, not the catalogue.
- **Running A22 without `--since-command`.** Phase 1 runs every signal before
  the run it would check has happened; A22 then reports nothing.
- **Checking Outcome, Audit, Promote and Done.** They keep their own report
  forms and skip different phases; a rule for them needs its own evidence.

## Consequences

Phase 11 gets findings for question 2 that no longer depend on the model
noticing its own skip. A Spotlight on a surface that is not a steering file
still needs `steering-size.py`, since the Phase 4b line states the steering
sizes. A run whose report is only written after Phase 11 gets a false
`b21_statement_missing`; the ordering rule in Phase 11 prevents it, and a
recurring false finding of that shape reopens this record.
