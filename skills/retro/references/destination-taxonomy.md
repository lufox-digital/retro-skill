<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# Destination Taxonomy

Every friction finding maps to one of seven destinations — or, in the bounded
pair shapes below ("Paired materialization"), to two coupled parts approved as
one proposal. Each destination owns a specific materialization format defined
by a specialist skill.

Route knowledge by its responsible source before choosing a storage location.
Preserve evidence, scope, authority and permitted audience from
`learning-contract.md`. A personal preference cannot become a team norm just
because a shared destination reaches more readers. Prefer corrections,
references and consolidation to another copy. Changes to tools or working
environments use their existing owning repositories/configuration through
these seven destinations; they require no eighth knowledge store.

The authorization check in `patch-workflow.md` applies throughout: use an
existing mandate covering the target, action and audience; ask only for
uncovered decisions.

## The Seven

| # | Destination | When | Owner Skill (materialization format) | Storage Location |
|---|---|---|---|---|
| 1 | `personal-rule` | Personal preference, style, recurring quirk across projects | retro-skill (appends a rule) | `~/.claude/CLAUDE.md` (the always-loaded global rules file) |
| 2 | `project-rule` | Project-specific convention or command | retro-skill (appends a rule) | `<project>/AGENTS.md` |
| 3 | `skill-update` | Existing skill missing instruction or has wrong guidance | `skill-repo-skill` (defines `materialization-contract`) | PR to skill **source repo** (never cache) |
| 4 | `new-skill` | Friction is skill-shaped gap, no existing skill matches | `skill-repo-skill` (defines scaffolding) | New repo via scaffolding workflow |
| 5 | `checkpoint` | Mechanically detectable rule, regex/script possible | `automated-assessment-skill` (defines YAML schema) | Entry in target skill's `checkpoints.yaml` |
| 6 | `harness-artefact` | Repo missing hook / CI / template | `agent-harness-skill` (defines artefact templates) | Hook / CI workflow / PR template in target repo, or a hook in the owning skill's plugin (§6, "Carrier") |
| 7 | `canonical-source` | The fact's canonical owner is an artefact outside the agent system: upstream docs, code, schema, handbook, or a team record such as the inventory, a ticket, repository docs, a runbook or the wiki (Axis 0 in `classification-heuristic.md`) | Domain skill's contribution reference (e.g. `typo3-docs`'s `upstream-docs-contribution.md`); mechanics per `patch-workflow.md`; a team record through its owning integration | PR/patch to the canonical source (docs repo, defining code, manifest), or an approved edit of the team record |

## Format details

### 1. `personal-rule` — add or remove a rule in `~/.claude/CLAUDE.md`

> Renamed from `user-memory`. That name is a **deprecated alias**: accept it
> wherever a destination is read (a user's phrasing, an older proposal, an
> archived report), and always emit `personal-rule` in output. What this
> destination materializes is a line in the always-loaded global rules file —
> a durable *instruction*, not a recollection of past sessions. Calling it
> memory put it in the same category as the session transcript, which is the
> one category it is not.

A cross-project personal preference belongs in the **always-loaded global rules
file**, `~/.claude/CLAUDE.md`. Append a short, titled rule:

```markdown
## <Short rule title>

<1-2 sentences: what to do and why. State the trigger and the action.>
```

**Do NOT** write to `~/.claude/projects/<slug>/memory/`. That directory is
**cwd-scoped** — a file written there while working in `~/p/foo` is only
recalled when the cwd resolves to that same project slug, so it is *not* a
global memory at all. It silently fragments "personal preferences" across
projects (the failure this skill exists to surface). Global rules go in
`~/.claude/CLAUDE.md`, or in a file that loads with it everywhere: a
`~/.claude/rules/` file or a `docs/` file that `CLAUDE.md` links. The
`/retro promote` mode exists to drain memories already written to this
cwd-scoped location upward into the correct destination — see
`references/promote-mode.md`.

A decision the user states in chat that binds others — a convention for one
repository, a team or organisation policy — is no personal preference, even
though the user stated it: it is B25 and goes where its reach says
(`classification-heuristic.md`). `personal-rule` keeps the user's own working
preference.

### 2. `project-rule` — add or remove a rule in `<project>/AGENTS.md`

A project-specific convention belongs in that repo's `AGENTS.md` (committed,
versioned, loaded for everyone working the repo). Append a titled rule in the
same form as above. Do not create `<project>/CLAUDE.md` or
`<project>/docs/feedback/` files — `AGENTS.md` is the single project rule store.
A repository document that `AGENTS.md` links, or that a configured agent loads
(a review guide its review agent reads), is part of that store: moving a rule
there is still `project-rule`.

**Decision records.** A decision — what was chosen, what was ruled out and
why — is a `project-rule` too. Its place is the one the root `AGENTS.md`
  declares, as `**ADRs:** yes — <directory>` or
  `**ADRs:** no — <where decisions are recorded instead>`. An instruction
  such as “read the relevant ADRs in `docs/adr/`” also declares the directory.
  “Review ADRs in `Documentation/Developer/Adr/`” has the same effect.
  A choice between options the user states in chat (B25) goes to the same
  place; a standing convention stated there is a rule in this `AGENTS.md`.

For TYPO3, the reader lists numbered reStructuredText ADRs in the declared
directory. Without a declaration it checks `Documentation/Adr/` and
`Documentation/Developer/Adr/` for existing decisions. These records give
context only. Discovery leaves E7, the authoring destination and anchor
verification unchanged. The reader never expands RST includes.

- With `yes`, write a new record in that directory and follow its `AGENTS.md`.
- With `no`, write the decision where the declaration says.
- When the declaration is missing or inconsistent (E7), choose no place.
  Report E7 and name the project owner, who decides yes or no.

**ADR status.** Follow the project's status conventions and decision authority,
including for inline ADRs. Keep an open choice `Proposed` even if the proposal
itself merges. During review and before delivery, check which decisions the
PR adopts. Include `Accepted` for those records in that PR so it takes effect
on merge. An explicit decision to keep existing behaviour counts. If adoption
is unclear, flag it for the decision owner and leave the status unchanged.

When replacing a decision, name the original and explain why in a new record.
In the adopting PR, mark the original `Superseded by ADR-NNN` and preserve
its decision and rationale. A `**Touches:**` path that only moved with its
code is a reference fix and may be corrected in place.

**ADR anchors.** For every new or newly adopted ADR, including proposals
and individual decisions in a shared file, read the implementation. Trace
entry points, callers, configuration and executable instructions such as
skill commands. Include each file where an edit could reverse this choice,
even if unchanged in the diff. Exclude incidental edits and mere mentions.
Never infer the choice from the diff. Before editing, save the expected
mapping as described in [Verify ADR anchors](patch-workflow.md#verify-adr-anchors).

Write one `**Touches:**` field directly below each decision's status and
date, before any subheading. List exact repository-relative files in
backticks. For an organizational choice with no governed file, replace
`**Touches:**` with a single line beside the other metadata, for example
`**No governed file:** Meeting chairs rotate by verbal agreement only.`
The explanation must match the plan's `reason` after whitespace normalization.
Never combine both fields or use this exception for missing evidence.
If the project format or source prevents verification, report the gap and
leave delivery pending.

When a file disappears, trace its replacement and update the reference.
If none exists, review what still implements the choice and whether the
owner needs to revisit it. Never silently drop the last anchor or change
status from a deletion alone. Leave unrelated legacy records alone.

Give project rules about specific code a `**Touches:**` field too. E8 detects
a missing file and E1 flags a later change. The reader still supports
directories and globs in existing records and rules. Here is an inline ADR.

```markdown
### ADR 1

**Status:** Accepted
**Touches:** `src/retry.py`, `config/retries.toml`
```

`check-decision-records.py` reads anchored rules in each `AGENTS.md` and ADRs
in the declared directory. A project can also declare
`**ADRs:** no separate directory. See [decisions](docs/design.md#decisions).`
The reader checks ADRs in directly linked local Markdown files or sections,
including decisions under a linked heading. It skips `AGENTS.md`, `CLAUDE.md`,
`README.md`, `index.md` and templates as ADR sources. Incidental links, remote
URLs and links inside an index do not expand that scope.

`agent-rules-skill` defines the `AGENTS.md` conventions;
`scripts/check-decision-records.py` documents the forms it reads.

### 3. `skill-update` — PR to source repo

Branch: `feat/retro-<slug>`
Commit: Conventional Commits format; no harness-invented attribution, and the disclosure trailer the user's rules prescribe
PR body: references the friction, describes the change, opens `## Came from` with the provenance line naming lufox-digital/retro-skill (template in `references/patch-workflow.md`)

See `references/patch-workflow.md` for the full workflow including workspace
selection, signing and authorization scope.

### 4. `new-skill` — Scaffolding

Invokes `skill-repo-skill` scaffolding with:
- Proposed skill name (kebab-case)
- Initial trigger description
- Initial reference doc covering the friction pattern
- Initial eval covering the friction (TDD)

Scaffold within the agreed mandate; ask if name, ownership or repository
creation remain uncovered. Marketplace listing is a separate action.

### 5. `checkpoint` — YAML entry

Added to target skill's `checkpoints.yaml`. See `automated-assessment-skill/references/learning-derived-checkpoints.md` for the schema.

Example:
```yaml
- id: <skill-prefix>-<number>
  type: regex|file_exists|command
  target: <path>
  pattern: <pattern>
  severity: error|warning|info
  desc: "<what the check enforces>"
  provenance: regression          # authority class; see the schema reference
  source: <session/issue/PR where the failure was observed>
  learning_id: retro-YYYYMMDD-<slug>   # provenance chain back to the finding
```

### 6. `harness-artefact` — Bootstrap

Invokes `agent-harness-skill` bootstrap for a specific artefact:
- **agent-harness hook** — a Claude Code `PreToolUse`/`Stop` hook (deny or
  systemMessage nudge). This is the instrument for rules the *agent* keeps
  violating across every repo — a merge gate on `gh pr merge`, a deny on
  hand-rolled poll loops. Its carrier is the plugin of the skill that owns the
  topic, which reaches every user of that skill; see "Carrier" below.
- pre-commit hook (lefthook / captainhook / husky / pre-commit)
- linter or static-analysis rule — a new ESLint/PHPStan/golangci-lint rule, a
  raised analyzer level, a `.yamllint.yml` rule, `fail_level: error` on a
  reviewdog action. Ships where the analyzer already runs, so it needs no new
  instrument; often the cheapest gate available.
- CI workflow file, or a job/step added to an existing one
- branch protection / ruleset — server-side, the only instrument nobody bypasses
- PR or MR template
- AGENTS.md / docs/ scaffolding

**Carrier — where the artefact lives.** Prefer a carrier the team shares:

- a hook or check shipped by the plugin of the skill that owns the topic
  (`hooks/hooks.json` in that skill's source repository; mechanics in
  `skill-repo-skill/references/plugin-hooks.md`), for a rule about agent
  behaviour that holds in every repository;
- any file or setting of the repository whose work it guards (CI, pre-commit, analyzer configuration, Makefile target, ruleset, branch protection, template, `AGENTS.md` or `docs/` scaffolding), for a rule about that repository.

A fix of an existing artefact stays in its carrier; moving it is a separate
proposal.

A hook in the user's personal configuration (`~/.claude/hooks/`,
`~/.claude/settings.json`) reaches one user. It is right only for the user's
own preference, or when no shared carrier can run it (the check needs a
credential, a path or a tool that exists only on the user's machine); the
proposal then says which of the two holds and why. Every `harness-artefact`
proposal names its carrier and its audience: who runs the artefact once it
lands — the users of a plugin, the contributors and CI of a repository, or one
user.

Materialization mechanics — target-repo selection, verify-before-bootstrap,
CI/hook parity, and why server-side rules cannot be a PR — are in
`references/patch-workflow.md` ("Harness artefacts").

### 7. `canonical-source` — PR/patch to the owning artefact

For facts whose canonical owner sits outside the agent system (Axis 0 in
`classification-heuristic.md`): official upstream documentation, the code that
defines the value (a `configure()` method, a schema, a manifest), an org
handbook, or a team record.

**Team records (sub-case, not an eighth destination).** A fact about our own
systems and work has its owner outside the agent system too. Axis 0 in
`classification-heuristic.md` picks the record: inventory or asset system, ticket
system, repository docs, runbook, wiki last. Phase 4c
(`documentation-lookup.md`) has already said what it holds, and the state picks
the write: new text for `searched-absent`, a correction for `found-wrong`, a link
from the reader's starting point for `found-unreachable`. Report it as
`canonical-source (team record: <kind>)`.

- Repository docs and runbooks in a repository go by PR as above. Everything else
  is edited through its **owning integration**: retro owns no credentials or tool
  paths for it, and it is not a PR. Read the record back; its URL is the evidence.
- Phase 8 checks authorization for the exact record, intended content and
  audience. Reuse permission already given; an uncovered disclosure requires
  the user's decision before writing. Report the resulting change.
- Check the audience: everyone who can read the record must be allowed to see the
  fact. Internal names stay out of a public README. A credential goes into no
  record; name where it is stored instead.
- **No temporary copy in a skill.** The fallback below is for upstream gaps. A
  skill reaches everyone who installs it and can be public, so a fact about our
  own systems never goes there. With no integration or no write access, file a
  ticket for the record's owner with the proposed text, or hand the text to the
  user.
- The skill keeps at most the pointer ("host facts live in the inventory") plus
  the agent-specific delta.

- Materialize as a PR/patch **to the owning artefact**, following the owning
  project's contribution workflow. A domain skill often documents that path
  (e.g. `typo3-docs`'s `references/upstream-docs-contribution.md`); branch,
  commit, and sign-off mechanics as in `references/patch-workflow.md`.
- The skill involved keeps at most a **reference + agent-specific delta**. Any
  duplicate it already carries is pruned in the same proposal after confirmed
  availability — pair the upstream PR with that `skill-update` cleanup
  ("Paired materialization" below), keeping the active bridge while pending.
- If the owner cannot take the fix now (no contribution path, upstream gap),
  fall back to a **labelled temporary copy** in the skill: authority class,
  the upstream issue/PR link, and the finding's `Learning-Id`. That triple is
  the reassessment trigger: `/retro outcome` detects the merged upstream PR
  (**D12**) and checks delivery and reachability before reducing the copy to a
  reference; `/retro audit --scope skill` catches whatever outcome mode missed.
- An upstream PR is an **outward-facing artefact in a foreign project**:
  existing authorization must cover the exact target, content and audience.
  Otherwise prepare it for the user's decision before posting.

- A public post carries only what the user decided. An option that the user did not
  choose stays out, also as "we may add". A default that you announced yourself is no
  consent. When the planned channel does not exist, the plan is void: ask again.

First check that the rule still serves a valid product, team or quality goal
(`classification-heuristic.md`). Removing or simplifying a harmful process can
be the right measure. For a necessary rule, choose support/enforcement by fit:
`agent-harness-skill/references/enforcement-mechanisms.md` ranks all ten from
server-side to convention-based, and requires **CI/hook parity** — every fast,
deterministic check in CI must also run as a pre-commit hook. A proposal that
adds a CI check meeting the fast-check definition without the matching hook is
half-materialized.

## Choosing between adjacent destinations

| Question | Answer | Pick |
|---|---|---|
| Is the fact owned by an artefact outside the agent system (official docs / code / schema / handbook / a team record)? | yes | `canonical-source` (+ paired `skill-update` reference/cleanup) |
| Is the rule mechanical (regex / script)? | yes | `checkpoint` (`mechanical:`) |
| Is the rule mechanical but enforces a workflow gate? | yes | `harness-artefact` (pre-commit / CI / linter rule) |
| Is it checkable but by judgment, not by pattern? | yes | `checkpoint` (`llm_reviews:`) |
| Is it a permanent personal preference? | yes | `personal-rule` |
| Is it specific to this project? | yes | `project-rule` |
| Would another project benefit from the same fix? | yes | `skill-update` |
| Does the friction reveal a missing capability category? | yes | `new-skill` |

**Three axes, in order: authority, then enforceability, then reach.** Read the
table top-to-bottom — the first row is the authority axis (who owns the truth),
the next three rows are the enforceability axis. Validate the rule's purpose
before that axis. A fact fixed at its owner outranks a local copy; for a rule
that remains necessary, use `checkpoint`/`harness-artefact` when a suitable
check would prevent the observed problem without disproportionate burden.

For whatever remains prose, bias *upward in reach*: `skill-update`/`new-skill`
(shared with everyone) › project `AGENTS.md` (shared with the repo) › global
`~/.claude/CLAUDE.md` (personal). The two axes pull against each other — a gate
lands in one repo, a skill reaches all of them — so where a gate is possible,
the prose that belongs beside it is the *recipe for installing that gate
elsewhere*, not a restatement of the rule the gate already enforces.

Only narrow when escalation would be wrong (the lesson is genuinely personal or
repo-specific). Never project-local memory. See "Routing — authority first, then
enforceability, then reach" in `classification-heuristic.md`. When the *fit* is truly ambiguous,
ask the user.

## Paired materialization — the bounded exceptions to "one destination"

Two pair shapes are recognized; both materialize as **one proposal with two
coupled parts**:

| Pair shape | Part 1 | Part 2 |
|---|---|---|
| **Gate + propagation** — the finding is enforceable in the repo it occurred in *and* the same gate belongs in sibling repos | `harness-artefact` or `checkpoint`: the check, in the repo the friction happened in | `skill-update`: the recipe for installing that gate elsewhere, in the skill that owns the topic |
| **Canonical fix + cleanup** — the fact's owner is outside the agent system *and* a skill currently duplicates or contradicts it | `canonical-source`: PR/patch to the owning artefact, or the approved edit of a team record | `skill-update`: replace the skill's copy with a reference (+ agent-specific delta) |

Rules, all binding:

- **A pair is one authorization unit and one proposal.** Splitting it into two proposals allows one half to be approved while
  the other is rejected — a prose rule without its gate reproduces the failure
  the enforceability axis exists to prevent, and a skill cleanup without its
  owner's update deletes knowledge before its new home exists.
- **The mandate/proposal names both targets**, because they are usually two
  different repos and one of them is not the repo the user is standing in:
  `harness-artefact → <repo> (lefthook.yml) + skill-update → <skill> (install recipe)`.
- **The propagation half must not restate the rule.** It carries how to add the
  gate and how to tell whether a repo already has it. If the prose you are
  writing would still make sense with the gate deleted, it is a restatement —
  drop it and ship the gate alone.
- **The cleanup half must not keep the fact.** After a canonical-fix pair, the
  skill states *where the truth lives* plus the agent-specific delta. If the
  skill text still asserts the fact itself, it is a copy, not a reference.
  Ordering is materialize → verify availability → retire the active copy, as
  in promote mode. A PR's existence alone is insufficient: verify acceptance,
  delivery and the intended reader's route to the content. Keep the minimal
  active handoff reference until then. A team record's readback must likewise
  establish the content and its accessibility to the intended reader.
- **Two parts maximum.** No three-part materializations. If a finding seems to
  need a third, it is more than one finding.
- **Both parts appear as separate rows in the Phase-10 report**, so a pair that
  half-fails is visible rather than reported as done.

Pair only when the second half is real. A hook shipped by the owning skill's
plugin has no second half: installing the plugin installs the gate. A gate that
is meaningful in exactly one repo — a project-specific path, a one-off migration guard — is a plain
`harness-artefact` with no second half; an upstream fact no skill currently
duplicates is a plain `canonical-source` with no second half.

## See also

- `references/classification-heuristic.md` — Friction signal → destination mapping
- `references/patch-workflow.md` — Materialization mechanics for skill-update / new-skill
- `references/documentation-lookup.md` — Phase 4c, what a team record holds before a proposal
- Spec: `docs/specs/retro-skill.md`
