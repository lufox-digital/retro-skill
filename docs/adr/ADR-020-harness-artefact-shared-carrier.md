<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-020: A harness artefact prefers a carrier the team shares

**Status:** Proposed
**Date:** 2026-12-19
**Touches:** `skills/retro/references/destination-taxonomy.md`, `skills/retro/references/classification-heuristic.md`, `skills/retro/references/patch-workflow.md`, `skills/retro/references/workflow.md`, `commands/retro.md`, `tests/test_harness_artefact_carrier.py`

## Context

The destination `harness-artefact` (a hook, a CI check, a gate) had no rule
for where the artefact lives. The taxonomy named a Claude Code hook wired in
`~/.claude/settings.json` as the instrument for rules the agent keeps
violating across repositories, and paired it with a `skill-update` carrying
an install recipe when teammates needed the same gate.

An audit of 102 past retro runs found that harness-artefact proposals were
usually materialized as hooks in the user's personal configuration
repository: several hundred file writes under its `claude/hooks` directory
during retro runs. The count is approximate because the run boundaries were
wide. A hook there reaches one user; the team the skill serves never runs it.

## Decision

1. A harness artefact prefers a carrier the team shares: a hook or check
   shipped by the plugin of the skill that owns the topic (`hooks/hooks.json`
   in its source repository) for agent behaviour that holds in every
   repository, or the CI or pre-commit configuration of the repository whose
   work it guards.
2. A hook in the user's personal configuration (`~/.claude/hooks/`,
   `~/.claude/settings.json`) is right only for the user's own preference, or
   when no shared carrier can run it. The proposal says which holds and why.
3. Every Phase 7 proposal for a `harness-artefact` names its carrier and its
   audience (who runs the artefact once it lands).
4. A plugin-shipped hook has no propagation half: installing the plugin
   installs the gate. For that carrier the target is the skill's source
   repository, found by skill discovery.

## Ruled out

- **A personal hook plus an install recipe in the owning skill (the previous
  pair).** The recipe asks every teammate to copy a script and edit their
  settings by hand; the past runs show the first half landing and the second
  not. A plugin hook delivers the same gate through the installation the team
  already has.
- **Banning personal hooks.** A preference of one user, or a check that needs a
  credential or path only one machine has, has no shared carrier; the rule
  keeps that case with a stated reason.
- **A script field for the carrier.** No script lists destinations with
  sub-fields for proposals, so the rule stays in prose and in Phase 7.

## Consequences

- Proposals that today land in personal configuration move to skill source
  repositories or target repositories, which need their own authorization and
  review.
- `tests/test_harness_artefact_carrier.py` fails when the carrier rule, its
  two exceptions, or the Phase 7 fields leave the references or the command.
