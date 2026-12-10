<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-011: Run from any host T3 Code drives, reading T3's own activity store

**Status:** Proposed
**Date:** 2026-12-10
**Touches:** `skills/retro/scripts/t3code-transcript.py`, `skills/retro/scripts/detect-mechanical.py`, `skills/retro/scripts/derive-session-scope.py`, `skills/retro/scripts/find-org-skills.py`, `skills/retro/scripts/steering-size.py`, `skills/retro/references/review-command.md`, `commands/retro-review.md`, `tests/test_t3code_transcript.py`, `tests/fixtures/t3/`

## Context

retro was built around Claude Code: `${CLAUDE_SKILL_DIR}` paths, Claude's
transcript format, `~/.claude` memory and rules. T3 Code runs six agent
providers (Claude Code, Codex, OpenCode, Antigravity, Pi, Muse) behind one
UI and keeps every thread in one store, `~/.t3/userdata/statev2.sqlite`. Pi
and Muse have no native session reader retro can use, and the fast exit and
several signals quietly assumed Claude. Once T3 Code is the host, a run that
reads the wrong agent's paths looks clean instead of wrong.

## Decision

1. **T3's activity store is a transcript source, not the transcript.** A new
   `t3code-transcript.py` reads turn items (from a JSONL export or the state
   database, opened read-only) into the Claude envelope the detector already
   reads. It is auto-detected like the Antigravity adapter, and refuses with
   exit 2 when there is no activity, when `--match` is not in a human message,
   or when tool calls were seen and none rendered.
2. **Native readers win where they exist.** The review command tries Claude
   JSONL, a Codex rollout, an opencode session and an Antigravity log before
   T3 activity, and records each refusal. T3 covers every provider; it is the
   floor, not the ceiling.
3. **T3 supplies what it knows.** `find-org-skills.py` gains `--host t3`
   (selected by `T3CODE_THREAD_ID`) and reads the union of the providers'
   skill roots, since T3 keeps no catalogue of its own. Promote stays
   Claude-only unless `--memory-root` names another store.
4. **A signal runs only where its evidence exists.** The pre-pass reads any
   host's envelope, but A5, A10, A11, A18, A21 and C6 assume Claude Code and
   are left out of a non-Claude review's default `--signals`. The report names
   what ran and what was skipped; a skipped signal's silence is not a clean
   result. C6 reads another host's rules file with `--global-rules-file`.
5. **One read-only review command for every host.** `/retro-review` selects
   the session, chooses the source, runs the unchanged scripts and reports
   findings with their coverage gaps. It writes nothing; materialization
   stays with the existing modes.

## Ruled out

- **A T3 workflow for the review now.** The workflow body cannot read another
  thread's activity, so the review would still shell out or run in the same
  thread. It adds durable execution before there is a change to apply; it can
  come later for the approval step.
- **Native Pi and Muse readers in the same change.** Their stores are not
  documented here and T3 already records their activity; a reader is added
  only when the T3 feed is measured to lose evidence a review needs.
- **Relying on T3 only, dropping the native readers.** Codex records exit
  codes and full output, and the ACP providers record JSON tool input; the
  T3 item is a projection of that and may omit what it does not model.
- **Patching the installed copies.** A patch goes to the source repo, never
  the cache or the installed copy.
- **Silently running Claude signals on another host.** A wrong signal is
  worse than a missing one, because it reads as a finding.

## Consequences

- A T3 thread from any provider can be reviewed, including Pi and Muse, but
  the T3 source's fidelity per provider is a coverage limit the report must
  state, not a guarantee.
- The adapter is a new `*-transcript.py` and follows `AGENTS.md`: its
  docstring names the T3 version measured, and `docs/t3code-live-test.md`
  records the live check.
- `T3CODE_THREAD_ID` joins `CODEX_THREAD_ID` as a host signal; a host that
  exports neither keeps the Claude default.
- Installed copies and the source checkout can drift (one already carried an
  uncommitted Antigravity patch); re-syncing after the upstream PR stays a
  manual, byte-compared step.
