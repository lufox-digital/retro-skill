<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# ADR-016: Skill ownership follows the runner's identity

**Status:** Accepted
**Date:** 2026-12-19
**Touches:** `commands/retro.md`, `skills/retro/scripts/find-org-skills.py`, `skills/retro/scripts/materialize-pr.sh`, `skills/retro/references/classification-heuristic.md`, `skills/retro/references/skill-discovery.md`, `skills/retro/references/patch-workflow.md`, `docs/SECURITY-ASSURANCE.md`, `tests/test_find_org_skills.py`, `tests/test_materialize_pr.py`

## Context

Classification decided whether an owning skill is editable "by the
marketplace it comes from", but `find-org-skills.py` gave no field that said
which marketplaces the user maintains; the agent had to guess from the
marketplace name. An audit of 102 past retro runs found two `skill-update`
PRs opened against a foreign repository (`addyosmani/agent-skills`); both
were closed. `materialize-pr.sh` trusted a target's pre-commit hooks by a
hard-coded `github.com/lufox-digital/` pattern, which is right only for
members of that one organisation and wrong for everyone else who installs
retro.

## Decision

1. `find-org-skills.py` adds `owned` to every entry: `true` when the owner of
   the entry's `repo_url` is the runner's account or one of their
   organisations, `false` when that identity was read and the owner is not
   in it, `null` when it could not be read. The entry's `repo_url` decides;
   the marketplace's source repository decides only for an entry that names
   none (the existing `repo_url` fallback). A marketplace we maintain can
   list a skill whose repository is someone else's, and that skill is not
   ours to patch.
2. Identities: `gh api user` and `gh api user/orgs --paginate` for
   github.com; `glab api user` and `glab api groups?min_access_level=30
   --paginate` with `GITLAB_HOST` set, for every other host the catalogue
   names that `glab` stores its own token for, with the GitLab token
   variables removed from the environment. A third party writes the
   catalogue, so a host without a stored token gets no call and stays
   unknown. On a GitLab host a subgroup of an owned group is owned. Names are
   compared case-insensitively.
3. A missing CLI, a failed or unparsable call, or no network gives `null`,
   never `false`. GitHub answers `GET /user/orgs` with an empty list for a
   fine-grained token, so on github.com an empty organisation list keeps the
   login known and gives `null` for every other owner. `--offline` skips the
   calls. Entries sort owned, unknown,
   not owned; installed before not installed within each group.
4. `materialize-pr.sh finish` runs a target's hooks by itself only when
   `find-org-skills.py --owned-url <origin>` prints `true`. The URL must be
   https, or SSH on github.com: any other SSH host may be an alias from
   `~/.ssh/config` and stays untrusted. `MATERIALIZE_PR_HOOKS=1/0` still
   overrides. The provenance-line check is unchanged; it names the tool, not
   a trusted organisation.

## Ruled out

- **A configured list of trusted organisations.** It is one more file to
  keep in step with the forge, and it goes stale when a membership changes;
  the forge already answers the question.
- **Owned when either the marketplace or the skill repository is owned.**
  It marks a foreign skill listed in our own marketplace as editable, which
  is the case the audit found.
- **`false` when the lookup fails.** It hides "we do not know" behind
  "not yours", and an offline run would then route every learning away
  from skills the user maintains.
- **Trusting any SSH host the identity lookup answers for.** An SSH alias
  can name a host that `glab` knows while pointing elsewhere; requiring
  https off github.com keeps the old host check.

## Consequences

- Discovery makes up to two network calls per host unless `--offline` is
  set; tests inject identities and never call the network.
- Organisation membership is taken as the right to patch. A member without
  write access to one repository still gets `true`; the push then fails
  visibly.
- An SSH origin on a GitLab host needs `MATERIALIZE_PR_HOOKS=1` for its hooks
  to run.
