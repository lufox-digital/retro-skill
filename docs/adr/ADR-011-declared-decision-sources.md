<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-011: Read decisions from the sources a project declares

**Status:** Proposed
**Date:** 2026-12-12
**Touches:** `skills/retro/scripts/check-decision-records.py`, `skills/retro/references/destination-taxonomy.md`, `skills/retro/references/friction-catalog.md`, `skills/retro/references/prior-attempts.md`

## Context

Jira keeps six output decisions under one architecture heading. Matrix links
two decisions alongside unrelated specifications. A directory-only reader
misses both sets and the conditions for repeating their comparisons.

## Decision

Keep [ADR-008](ADR-008-adr-reading-directives.md). When the root `AGENTS.md`
declares an alternative to an ADR directory, read local Markdown files and
sections linked in that declaration. Include decisions under a linked parent
heading and count each source location once. Report a missing declared
Markdown file or section as E7.

Report the source and conditions for a new comparison even for proposals
and unanchored records. Only a recognized binding ADR status enables E1 and
E8. Anchored `AGENTS.md` rules keep their existing status semantics.

## Ruled out

Following an index recursively would pull in unrelated specifications.
Assuming acceptance from a heading would turn incomplete records into rules.

## Consequences

Retro can cite earlier results before repeating a study. Read the full
conditions in the source because the excerpt can be incomplete. The project's
chosen destination and authoring rules stay the same.
