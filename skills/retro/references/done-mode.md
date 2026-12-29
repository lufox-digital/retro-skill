<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# Done Mode — `/retro done`

Every other retro mode asks *what did we learn*. Done mode asks *are we actually
finished* — and refuses to say so until eight gates hold with evidence. It
exists because "done" was being declared with the retro not run and the time
not booked: the original task was complete, the session was not.

It is a **gate**, not a detector: it reuses the pipeline's approval and
materialization phases (8–10) for the writes it triggers (bookings, ticket
comments) and chains the Sweep for gate 3 when no retro has run yet.

Phase 8 reuses valid authorization for the target, action and audience; only
uncovered decisions require a new approval. Do not invent ticket, billing or
publication obligations beyond the task and owning rules. Completion of the
original task is separate from later application and benefit of a retro measure:
name an open effect check and its next suitable opportunity without holding the
original task open merely because no future opportunity has occurred.

## The eight gates

A gate is ✅ only with evidence from the system that owns the truth — a status
read back, a URL, a command's output — never from what the agent remembers
doing.

| Mark | Meaning | Closes by |
|------|---------|-----------|
| ✅ | holds, with evidence | — |
| ❌ | work remains | doing it |
| ⏸ | **waiting on the user**, and the user can close it | one named answer or action |
| N/A | does not apply here, with the reason | nothing — it is already settled |

**⏸ and N/A are not interchangeable.** Determine applicability from the
project/organization policy, not from the repository type or the presence of a
ticket. Work without a ticket may still require time recording. A missing
integration or unknown required booking target is not N/A: name the person and
action that can unblock it. Use N/A only with evidence that the requirement does
not apply; do not invent a ticket or a time-accounting obligation.

So: **⏸ only when a named person can close it with a named action.** Everything
structurally absent is N/A with its reason. `done` may be said when every row is
✅ or N/A.

| # | Gate | Evidence that closes it |
|---|------|-------------------------|
| 1 | **Task** — the original request, as the user phrased it, is delivered | Every artefact named with its live state: PR/MR (state, checks, threads, `mergeStateStatus` / `detailed_merge_status`), issue, tag, deploy. "I pushed" is not a state. |
| 2 | **Findings** — every interim finding is *fixed*, *filed* or *rejected* | One row per finding: fixed (commit SHA) · filed (issue/ticket URL in the row — "filed" without a URL is not filed) · rejected (one-line reason the user has seen). In a repository the team maintains, *fixed* is the default: a defect found there gets a fix PR (a Phase 8 write) rather than an issue describing it, because an issue hands a later session the context this one already holds; *filed* is for a fix that needs a human decision the session cannot take, and the agent asks before filing. The native and explicitly supplied tracker findings are listed by `collect-review-findings.py --transcript-file <session.jsonl>` — every open thread and every human comment there is a row. Resolve relevant coverage gaps from `complete: false` before passing this gate; see `feedback-contract.md`. Plus the open counts of every changed repository, each with its owner: *Open counts per repository* below. |
| 3 | **Retro** — the Sweep ran for this session | Named report with scope, evidence/coverage and disposition: an authorized change with path/URL, explicit rejection, or a reasoned no-op with no useful measure. Missing evidence is an incomplete run, not a no-op; a `B22 not assessable` or `B24 not assessable` line is a stated coverage limit and does not hold this gate. A fast-exit report (ADR-004) is a reasoned no-op. No such record → run the Sweep now (Phases 1–11), without the fast exit. A new rule or memory write is not required to pass. |
| 4 | **Cleanup** — nothing of the session's own making is left running or lying around | The sweep list below, each line with its command output. |
| 5 | **Questions** — nothing is pending on the user that the task still needs | Either no open question, or exactly one human-gated decision stated once with the exact command, and the loop stopped there. Re-listing a parked decision is a ❌. A message or inbox thread is an open question only when its tool reports that it waits for the person; see *Threads* below. |
| 6 | **Tickets** — required outcomes are recorded on the confirmed work items | Print each canonical URL, native state and responsible party where applicable, read back after approved writes. Apply the owning project's QA, hand-back and assignment rules; do not invent status names or transitions. N/A only when no ticket obligation applies. Unresolved relevant references or unavailable required integrations are not a pass. |
| 7 | **Time** — applicable time-accounting obligations are met | List the required per-day entries and read-back evidence from the configured service. Apply the project/organization policy, not a default provider. N/A requires an explicit applicability reason; missing tickets alone are not enough. See *Booking* below. |
| 8 | **Docs** — every B21 item from the Sweep and Spotlight reports is written to its owner, filed or rejected | One row per item from the Phase-10 table of every Sweep or Spotlight of this session (`documentation-lookup.md`; a repeat `/retro` reports only new items): written (URL of the record, read back, or of the PR for repository docs; a link or a correction counts) · filed (issue/ticket URL) · rejected (one-line reason the user has seen). An item that stays `not-searched` is closed only by a filed or rejected row, never by being absent from the table. A Sweep or Spotlight report that holds neither a B21 table nor `B21: none` → run Phase 2 for B21 over that report's scope, Phase 4c, then Phases 5 and 7 for what they find, so that Phase 8 has a proposal to approve. N/A only when all of those reports state `B21: none`; `B21: none (fast exit)` is N/A by design (ADR-004): that Sweep skipped the B21 scan on purpose and searched nothing. Gate 6 stays about ticket state: a ticket comment that records the knowledge closes its row here, not gate 6. |

### What "delivered" covers (gate 1)

When the task is to resolve a ticket, a merged change is an intermediate state. Report
for each ticket how far it has come: merged, released, deployed where the reporter
tests, a new test requested, the status moved. Do not merge, release or deploy from
Done mode. List a missing step as open, with its owner and with what brings it back;
a step that another session took over is such a step.

The result also has a surface that users and maintainers see. Check it before you call
the task done: the user documentation with its screenshots, every place in the
interface where the feature has to appear (a new module also belongs into the overview
and the menu), and the coverage of new files.

Two states are easy to miss:

- **Commits since the last tag.** Judge them by the files that they ship
  (`git diff --name-only <tag> origin/main`), not by their titles.
- **Files that a test replaced,** for example a patched copy in `vendor/`. Prove with a
  checksum or a count that the original is back.

### One ticket for each finding (gate 2)

A comment lists findings, but nobody can discuss or close one of them there. So a
finding that needs a decision gets a ticket of its own in your team's tracker, also
when you will not fix it, for example a design decision or a defect of a third party.
Ask once for the whole list before you file, unless the owner already asked for it. A
finding that the user rejected needs no ticket. A finding in your own open pull request
that needs nobody else's decision is fixed there.

## Cleanup sweep (gate 4)

**Name the scope before running anything, and derive it — do not recall it.**
The sweep is only as wide as the set it runs over, and `git worktree list` in
the wrong repository returns clean: a ✅ that measured nothing. The list comes
from the transcript, which recorded every path verbatim:

```bash
PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "${CLAUDE_SKILL_DIR}/scripts/derive-session-scope.py" \
  --transcript-file "$TF"        # $TF located as in workflow.md § Shared pipeline
```

`uv run` installs the shell parser the script declares in its header
(tree-sitter-bash); plain `python3` stops with a message saying so.

It reads the session, not one file: the transcript and, when its file name is
the session UUID, every subagent's transcript below `<session id>/subagents/`
(a Workflow's agents in `subagents/workflows/wf_*/`). A repository or a PR
only a subagent touched is in the list; `transcripts read: 1 main + N
subagent` (`transcripts` in the JSON) names the population. A converted
transcript at a fixed path is read alone. On a session with ~950 subagents
it runs for about a minute.

It prints the repositories, the days, the tags, the forge slugs addressed by
`-R`, the PRs/MRs/issues the session created or wrote to, and the paths it
could not resolve — read that last group, because a path built from a shell
variable is where a missing entry hides. Add anything you know it cannot see
(a repository reached only through a tool that took no path), then sweep that.

**Recalling the list does not work, and the failure is silent.** In the session
that prompted the script the agent named three repositories, swept them, and
reported cleanup ✅. Asked again it found eight and two held leftovers. The
script, run on the same transcript, returned **fifteen** — and two of the seven
nobody had looked at held an orphaned branch and a dirty worktree. Each round
was honest and each was short, because the instrument was memory.

**Touched is not the same as made.** The script lists every repository the
session entered, including ones it only read. The sweep *inspects* all of them
and *removes* what this session created: a worktree it added, a branch it
pushed, a process it started. The one addition is the next paragraph: in the
repository the session worked in, an ended session's leftover goes after the
person approves its removal. A stale branch from July in a repository you only
grepped belongs to whoever left it — report it in the table and leave it, as
the Boundaries section requires.

**In the repository the session worked in, a leftover from an earlier session is
reported with a recommendation, not only listed.** This covers a session that
has ended; a worktree a running session still uses stays untouched. Read each
one the way the removal checks below read your own (`git status --porcelain`,
`git cherry` against the base, the remote branch and its PR's state), and check
that no process works in it: neither `lsof -a -d cwd -Fn 2>/dev/null` nor the
`/proc/*/cwd` links name a path inside the worktree. Then give it a verdict in
the table: *remove* (content on the base, PR merged or closed as superseded, no
uncommitted work, no process inside) or *keep, because …* (unpushed commits, a
dirty tree, an open PR, a process inside, or a process check that could not
run). When the table holds *remove* rows, close the report with one question
that removes all of them at once; with none, ask nothing. Remove nothing before
the answer. A bare "left in place" makes the person ask
for the cleanup in a second turn; observed 2026-11-23 on
`t3x-rte_ckeditor_image`, where three such worktrees showed up in the
person's workspace list and drew "aufräumen!".

```bash
# $SCRATCH is the scratchpad path from the system prompt — it is NOT in the
# environment, and unset it would expand to `du -sh /*`, walking the root
# filesystem. Set it explicitly and let the sweep fail loudly if it is missing.
SCRATCH="${SCRATCH:?paste the scratchpad path from the system prompt}"

pgrep -af 'php -S|node|python -m http'          # dev servers a subagent started
pgrep -af "$SCRATCH|make gate|runTests|--watch|until gh"   # this session's own
docker ps -a                                    # see the ownership note below
du -sh "$SCRATCH"/*                             # scratch disk

for r in <the repositories named above>; do     # per repo, never just the cwd
  git -C "$r" worktree list
  git -C "$r" branch -vv | grep ': gone]'       # remote deleted
done

# Stash and status need a WORKING TREE. In the bare-repo layout the path above
# is `<project>/.bare`, where both abort with "fatal: this operation must be run
# in a work tree" — and `| wc -l` turns that abort into a reassuring 0. Read the
# checkouts out of the repository and ask them instead:
for r in <the repositories named above>; do
  # `sed`, not `awk '{print $2}'`: a worktree path containing a space would be
  # cut at the space, and the guard below would then answer for another path.
  git -C "$r" worktree list --porcelain | sed -n 's/^worktree //p' | while read -r w; do
    # `worktree list` names the bare repository too, and asking IT is the very
    # mistake this loop exists to avoid. Do not try to spot it in the porcelain:
    # a `.bare` created by `git clone --bare` can print a HEAD and a branch and
    # no `bare` marker at all. Ask git whether the path has a work tree.
    [ "$(git -C "$w" rev-parse --is-inside-work-tree 2>/dev/null)" = "true" ] || continue
    git -C "$w" stash list
    git -C "$w" status --porcelain
  done
done

ls -d /tmp/phpstan /tmp/cache/PHPStan /tmp/rector_cached_files 2>/dev/null
```

**Two process shapes, not one.** The first `pgrep` finds dev servers — the
classic subagent leftover. The second finds what a verification-heavy session
leaves: a backgrounded `make gate`, a `runTests.sh`, a `--watch` on a pull
request, an `until gh run …` loop. Neither pattern catches the other's shape.

**Containers are reported, never stopped.** `docker ps -a` lists every session's
containers, and a machine running several agents shows mostly foreign ones.
Under a heading called *Cleanup* that reads as an instruction; stopping another
session's e2e stack is worse than the mess this gate exists to prevent. Compare
against what was running when the session started, name only the difference as
yours, and list the rest as *foreign — untouched*.

Plus: subagents stopped (`TaskStop`), background watchers ended, no `/loop`
armed. **Before removing a worktree or branch:** `git status --porcelain`,
`git stash list`, `git cherry -v origin/main <branch>` — anything unpushed
stays, and the report says so.

**A cleanup decides; it never parks a decision.** "Unpushed" means content
that is not on the base, not commits no branch contains. For a worktree whose
HEAD no branch contains, or a branch with commits, read `git cherry -v`: a `-`
line already has an equivalent patch upstream. For each `+` line search its
subject on the base (`git log origin/main --fixed-strings --grep='<subject>'`),
because a squash or a re-landed rebase changes the patch and usually keeps the
subject, and compare the found commit's diff with it. `origin/main` stands for
the branch's base here: for a branch cut from a release line, fetch and use
that line. `git cherry` skips merge commits, and a patch that reached the base
can have been reverted since, so before removing anything read
`git diff <base> <branch> -- $(git diff --name-only <base>...<branch>)`: a line
it shows only on the branch side is content the base does not hold. Content
found on the base is removed, with the SHA in the report. Content not found
stays, with the reason, under *Ask first* below. Never create a backup ref and report "delete
later if nobody needs it": that hands the same decision to a later session that
has less context. Six such refs, left behind by one cleanup, held 77 commits,
and every one was already on `main`.

**Stashes are their own row, not a footnote to worktree removal.** They live in
the repository, not in a worktree, so a repo can report a clean tree, no
worktrees and no stray branches while still holding them — and a stash whose
branch is gone is invisible from every other check. Read each one before
dropping it: `git stash show --stat`, then look for its content in the target
(`git stash show -p | grep '^+'` and search a distinctive line on `main`).
Three stashes from March, April and June were each already merged by another
route; the SHA goes in the report so the drop stays reversible.

**A skills grep needs `-R`, not `-r`.** `~/.claude/skills/<name>` can be a
symlink into `~/.agents/skills/<name>` (on installs that link skills from
there), and `grep -r` does not follow a symlinked
directory given as a path argument. A coverage check run with `-r` therefore
reports "not covered" for every term — a clean, confident, wholly wrong
negative that sends the retro on to propose what the skills already say.
Measured 2026-09-21: eight terms, eight NONE with `-r`; with `-R`, five were
already documented.

**Three more rows the obvious list misses.** Each one produced a false "all
done" in the session this mode came out of:

| Check | Why it is not covered above |
|---|---|
| Memory-store consistency: no orphaned notes, no dead index links | A note deleted this session can leave `[[wikilinks]]` in surviving notes; an unindexed note is invisible at session start although the file exists |
| **Author** of every open PR before classifying it | "Renovate handles those" was wrong for one of five — it was an own PR with 14 red checks, waved through by the label rather than read |
| Consumer cache after a release (`~/.claude/plugins/cache/<marketplace>/<skill>/`) | A published release is not an installed one; "consumers have the fix" is false until the cache shows the version |

## Open counts per repository (gate 2)

Finishing the own pull requests says nothing about what else is open there. Before
the report, count for every repository the session changed, and write each number
into the gate 2 row with what happens to it: *this session's* (then it is a
finding and needs its own row), or its owner (a person, a bot, a running session,
an issue URL). A count without an owner keeps gate 2 at ❌. Pre-existing items are
counted and named, not fixed under this gate.

```bash
R=<owner>/<repo>; KEY=<SonarCloud project key>
count() {   # <endpoint> <jq filter>: a number, or "not read: <message>"
  local out
  if out=$(gh api --paginate --jq "$2" "repos/$R/$1" 2>/dev/null); then grep -c . <<<"$out"
  else echo "not read: $(jq -r '"\(.message) (HTTP \(.status))"' <<<"$out" 2>/dev/null)"; fi
}
# open issues, bot pull requests, code-scanning alerts, secret-scanning alerts
count "issues?state=open&per_page=100" '.[] | select(.pull_request | not) | .number'
count "pulls?state=open&per_page=100" '.[] | select(.user.type == "Bot") | .number'
count "code-scanning/alerts?state=open&per_page=100" '.[].number'
count "secret-scanning/alerts?state=open&per_page=100" '.[].number'
# SonarCloud: the first call must print the key, the second the count; a private project needs SONAR_TOKEN
sonar() { curl -sS ${SONAR_TOKEN:+-H "Authorization: Bearer $SONAR_TOKEN"} "https://sonarcloud.io/api/$1"; }
sonar "components/show?component=$KEY" | jq -c '.component.key // .errors // .'
sonar "issues/search?componentKeys=$KEY&issueStatuses=OPEN,CONFIRMED&ps=1" | jq -c '.total // .errors // .'
```

Use the equivalent of another forge or analyzer where the repository has one.

`not read` is not 0. The message decides:

- **N/A, with the message as the reason:** the scanner is off. Private repositories
  answered `Code scanning is not enabled for this repository` or `Advanced Security must
  be enabled …` (HTTP 403), and `Secret scanning is disabled on this repository` (HTTP
  404; read on 2026-12-15).
- **N/A, "configured, never analysed anything":** `no analysis found` or `no default
  branch found` (HTTP 404), when `gh api "repos/$R/code-scanning/default-setup" --jq
  '{state, languages}'` shows no languages. With languages listed, a scan is missing:
  ⏸. The hint of `gh` to request another scope is misleading for these answers.
- **N/A, no analyzer project:** a repository without an analyzer project is
  N/A only when the analyzer's own project list or its owner says so.
  Missing configuration files prove nothing: automatic analysis needs none.
- **⏸, with the person who can read it:** any other failure, for example a bare
  `Not Found` or missing rights.
- **Wrong key:** SonarCloud answers `total: 0` for a project key that does not exist.
  The count is valid only after the component lookup printed the key. Take the key
  from the analyzer's link on a pull request; it can still carry an old owner name.

## Threads (gate 5)

Only the threads of this session's task count here; leave other sessions' threads
alone. Without a message tool in use, this part is N/A. Read the state from the
tool itself, in this run, not from an earlier report. Only a thread that the tool
marks as waiting for the person's answer is an open question.

| Thread | Gate 5 |
|---|---|
| Waits for the person | open question: name it once |
| Answered, and the answer is carried out | mark it resolved where the tool can; not a question |
| Answered, but the work is not done | work of this session under gate 1 or 2: finish it; not a question |
| The tool is unreachable or shows no such state | ⏸: say that the threads were not read and who can read them |

"Unresolved" is not "unanswered": a tool can list an answered thread as open until
somebody resolves it.

## Booking (gate 7)

Determine whether time recording is required, which service owns the record,
and what identifiers and units it requires from the active project or
organization policy. Delegate service-specific operations to its integration.
Do not infer these rules from an installed skill, a ticket prefix, or the fact
that the repository contains skills or infrastructure.

Prepare entries for the applicable days with their evidence and estimation
method. Distinguish human effort, agent elapsed time and billable time; do not
silently equate them or apply a universal gap threshold. Project/activity,
required ticket linkage and field constraints come from the owning policy.
When policy permits ticketless work, do not invent a ticket requirement.

Read existing entries immediately before each approved write to prevent
duplicates, including entries from parallel sessions or synchronized systems.
Read back the result. Never write independently to both sides of a synchronized
service. Missing access, policy or a required identifier remains a visible
blocker with a named next action; it is not permission to guess or mark N/A.

## Integration boundary

Use the responsible forge/tracker/time integration for native reads and
approved writes. Retro owns the evidence gate, not credentials, tool paths,
provider response formats or organization workflow rules. Built-in GitHub and
GitLab feedback readers keep their existing access restrictions. Other tracker
feedback enters through [the local feedback contract](feedback-contract.md).

A bare key or branch name is a hint. Resolve it with its source context before
any external lookup. An unavailable integration, read failure or incomplete
page is unknown evidence, not an empty result. A user may explicitly reject an
irrelevant candidate with a reason: record it as a *rejected* row in gate 2. The
collector does not remember the rejection, so the candidate reappears on the
next run; do not silently discard it.

## Pipeline mapping

- Phases 1–3 (detection) are skipped — announce it in one line — unless gate 3
  triggers the Sweep, which then runs in full, without the fast exit. The one exception is gate 8: on a
  report that holds neither a B21 table nor `B21: none`, it runs Phase 2 for B21
  alone.
- Phase 8 (authorization) applies to every write Done mode proposes: each booking,
  each ticket comment, each write to a team record, each worktree removal with
  anything unpushed. Reuse authority already granted for the same scope; ask
  only where a necessary decision remains uncovered.
- Phase 10 report is the scope line plus the gate table; the word **done**
  appears only when every row is ✅ or N/A.

## Report format

The scope line comes first — without it the table says only "the checks I chose
to run passed", and a reader cannot tell whether gate 4 swept three repositories
or one.

```
Scope (derive-session-scope.py): t3x-nr-llm, agent-rules-skill, retro-skill · 26.–28.08. · PRs #872 #91 #95, tag v3.15.3

| # | Gate      | State | Evidence / next step |
|---|-----------|-------|----------------------|
| 1 | Task      | ✅    | PR #174 OPEN, 71/71 checks, 0 threads, CLEAN; assignee aseemann |
| 2 | Findings  | ✅    | 2 filed: #175, #176 · 1 fixed: 234b50b · 0 rejected · open in t3x-nr-llm: 5 issues (team), 4 bot PRs (Renovate), code scanning 42 (#175), secret scanning N/A (disabled), analyzer 0 (project key confirmed) |
| 3 | Retro     | ✅    | 3 memory files written (paths), 1 skill PR #81 |
| 4 | Cleanup   | ✅    | 3 repos swept: 0 own containers (6 foreign, untouched), 0 processes, 0 stashes, worktree pr169 removed, pr174 kept (PR open) |
| 5 | Questions | ✅    | none; CI wiring parked by user (stated once) |
| 6 | Tickets   | ✅    | https://tracker.example/NEXT-155 · Closed · — · https://tracker.example/NEXT-156 · Closed · — (assignee cleared: project closes with no owner) |
| 7 | Time      | N/A   | project policy explicitly exempts this work from time recording |
| 8 | Docs      | ✅    | 2 B21 items: 1 written https://inventory.example/assets/17 · 1 filed https://tracker.example/NEXT-157 (wiki not searched) |
```

A ⏸ or ❌ row ends the report with what is needed to close it — not with
"erledigt". An N/A row needs no follow-up: it carries its reason and is settled.
The word **done** may be said when every row is ✅ or N/A.

When proposals of this session's retro are still open, the report ends after
the table with the closing question from `workflow.md` § Closing question:
`complete`, `noted` or `propose`, answered in one word. The mode word `done`
is not an answer.

## Boundaries

**Never:** stop or remove a container, process or worktree belonging to another
session, except an ended session's leftover in the session's own repository
that the person approved for removal (gate 4); mark a structurally impossible row ⏸ instead of N/A; merge, tag or
deploy from Done mode (those are the task's own,
explicitly authorized steps; a `complete` answer to the closing question is that
authorization for the merges of the retro's own PRs); book time without approval or required policy context; dismiss a scanner
alert to turn a gate green; delete a worktree or branch holding unpushed
commits; declare done with a ⏸ or ❌ in the table.

**Ask first:** missing required tracker identity or policy after checking the owning context; removal of anything
with unpushed work; any ticket transition that closes a ticket someone else
owns.

## Evals

`../evals/done-gate-holds-on-unbooked-time.md` — the gate must refuse "done"
when the retro or the booking is missing, even though the code task is
complete.

`../evals/done-gate-holds-on-unwritten-doc-fact.md` — the gate must refuse
"done" while a B21 item has no URL and no recorded rejection.

`../evals/done-gate-counts-what-is-open.md` — the gate must refuse "done" while
a changed repository has uncounted open items, and must not report an answered
thread as a question to the person.
