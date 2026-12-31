<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# Workflow

The modes of `/retro` and how they share the underlying pipeline. Apply
`learning-contract.md`: required quality and accepted task completion constrain
time/cost optimization; evidence, decisions and hypotheses remain distinct.

## Mandate and attention

For the task, recover the intended benefit, non-goals, quality bar, valid
product/team/user decisions and already granted authority. Label inferred intent
and unresolved conflicts. Ask what the agent lacked to decide correctly within
its mandate; personal preferences do not automatically become team norms.

Use Mad/Sad/Glad in the same enrichment pass: avoidable friction, unmet benefits,
and what worked with which prerequisites. Check used sources and plausible
unused entry points/owning skills within the session's scope. Widen for concrete
gaps or repeated conflicts; a whole-organization reconciliation belongs to Audit.
Improve tools, setup and environment or simplify processes where that removes
the cause. Check rule purpose before adding enforcement.

Phase 8 checks existing authorization for the target, action and audience.
Execute covered changes and report them; present a concrete decision only where
authority is missing. This applies across modes, private repos and promotion.
New team norms, product decisions, permission changes or external effects beyond
the mandate require their responsible decision. Do not re-ask an already
answered approval. Critiquing a process does not expand the agent's authority.

## Modes

### Sweep — `/retro` (no arguments)

Full session analysis. Use at end of session — whether or not friction
accumulated. The sweep captures **both** classes: friction *and* reusable
learnings (hard-won techniques, proactive improvements, code-review lessons;
Schicht B, B16–B21). A session that went smoothly is not exempt — it still owes
its learnings, and a chain of fixes that stayed green can still hold a missed
situational check (B22), a procedure too heavy for the work (B23) or a brief
that lacked what the caller knew (B24), and a decision the user stated in chat
can still have reached no shared record, or not the one its reach and kind
name (B25). The fast exit below is the one
bounded exception.

```
Input: entire current session transcript
Output: every candidate decided — proposals grouped by destination
        and ranked by severity, dispositions counted per signal; no fixed count
        (friction + reusable-learnings; learnings listed even when friction is long)
Use case: explicit end-of-session retrospective
Token cost: highest (full transcript pass)
```

**Fast exit (ADR-004).** After Phase 1b, the Sweep stops when all of these
hold, read from both scripts' `--output-format json`:

- `detect-mechanical.py` exited 0 with `coverage.status` `supported` and
  `findings_total` 0;
- `collect-review-findings.py`, run without `--scan-since`, exited 0 with
  `complete: true`, empty `findings`, empty `unresolved_forge_commands`,
  `self_comments` 0 in every entry of `artefacts` (a review by another session
  under this account is only counted there) and exactly one entry in
  `transcripts` (no subagent transcript); and `artefacts` holds every ticket and
  issue that this session worked on or whose work it ordered;
- `user_messages` is at most 3 and `tool_uses` at most 10;
- the transcript is a Claude Code transcript, located and confirmed by its
  token; never a Codex or opencode rollout, whose adapters hide subagent work
  and incomplete coverage from these fields.

The counts and findings are those of the whole transcript, also on a repeat
`/retro` in one session; that only makes the exit rarer. `tool_uses` includes
the calls this run made to locate and confirm the transcript, and a retro
started by a natural-language trigger adds its user message and Skill call.
The report is then the line `Fast exit: <transcript path>; <each condition
with its measured value>`, one deviation line for the skipped Phases 2–9,
`B21: none (fast exit)`, and the Phase 11 line. Phase 11 still runs, after the
lines before its own are written: A22 reads the `Fast exit:` line and the B21
line from the report. Such a report is a reasoned no-op for Done gate 3. When a condition fails, one line
names it (`No fast exit: <condition> — <measured value>`) and the Sweep
continues. The fast exit skips the B16–B21 learning scan only because a
session this short rarely holds one; a convention the user stated in one
message, or a technique found without a failed call, is the residual risk.
`/retro --full` runs the full Sweep over the whole session. The fast exit
never applies in Spotlight, Outcome, Audit, Promote or Done mode, nor in a
Sweep that Done chains for its retro gate.

### Spotlight — `/retro "<problem>"`

Focused analysis. Use mid-session for direct fixes.

```
Input: User-described problem + last N turns of context
Output: proposals only for the described issue
Use case: "fix this specific thing now"
Token cost: low (targeted, narrow context)
```

The last turns are the default window. Widen the read when the evidence that
decides between explanations of the described problem can lie earlier, such as
a skill load, a decision or the first occurrence of a repeated failure. Search
for that evidence rather than reading everything, and say how far the search
reached.

Examples:
```
/retro "the assistant kept forgetting we use bun not npm"
/retro "skill X didn't trigger when it clearly should have"
/retro "git push failed because we missed phpstan"
```

A short or question-shaped argument that names retro itself (`/retro zur
retro?`, `/retro "and the retro?"`) is not a problem description: it can mean
a Spotlight on the work done since the last retro, or a retro of that retro
run — its scripts, phases and report, as Phase 11 checks them. Before Phase 1,
ask one question that names both readings, then run the one chosen. The first
reading covers every turn between the end of the previous retro run and this
invocation, not only the turns that match the argument (`--since-command
retro` does not give that range: it starts at this, the last, invocation); the
second covers the previous retro run itself. When no
retro ran earlier in the session, neither reading exists: run a Sweep of the
session instead of asking. This applies only to such an argument; a described
problem, even one that mentions retro in passing, is a Spotlight as usual.

An argument with no mode word that asks about earlier sessions or a period
(`/retro on past sessions retros, …`, `/retro last week?`) leaves the mode and
the sessions open. Before Phase 1, ask one question that names each reading
that exists: Audit; Outcome, only for sessions that ended more than 24 hours
ago; and a Sweep or Spotlight of this session, only when it holds work before
this invocation. Outcome needs a session id or a number of days: when the
argument gives neither, ask for it in the same question. When the argument
means a set of sessions that no reading selects, such as the sessions that
hold a retro run, say so there too. Then run the reading or the combination
the user chose. When an argument matches both this rule and the one above,
this rule applies. A described problem in this session that mentions an
earlier session is a Spotlight as usual.

### Outcome — `/retro outcome [session-id|--since N]`

Replay a past session through the lens of what happened to its output afterwards
— **good or bad**.

```
Input: past session id (or all sessions within --since window)
Output: Schicht D findings — candidate adverse outcomes whose cause is read
        first (D1–D10: reverted, rejected, CI-broken), persistent candidates to investigate (D11: merged,
        unreverted, CI-green is not evidence of actual use or benefit), and
        superseded temporary copies to prune (D12: a tracked canonical-source
        upstream content accepted, delivered and reachable → prune the labelled
        temporary copy to a reference; merge alone is insufficient)
Use case: monthly look-back — both what didn't survive contact with reality and
          what did and should become the default
```

Requires latency. Don't run within 24h of the session. Best run with `--since 30d` for the previous month.

### Audit — `/retro audit [--scope project|repo|skill]`

Constitutional review: cross-session architectural patterns vs declared design.

```
Input: scope (which project / repo / skill to audit)
Output: Schicht E findings (architectural drift, convention erosion, ADR violations)
Use case: quarterly or monthly system health check
```

Different output class from per-session retro. Destinations typically include ADR creation/update (via project-rule).

With `--scope project` or `--scope repo`, run the cross-session pre-pass
first: `PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "${CLAUDE_SKILL_DIR}/scripts/scan-cross-session.py" --recurring-failures` (C1) and
`--follow-up-sessions` (C5), each with `--project=<slug>` to narrow it. Both
read every transcript in the window, which is why they belong here and not in
the per-session sweep. Read the sessions a hit names before calling it a
finding.

For the rules of one always-loaded instruction file, or of a skill's
`SKILL.md` or one reference file, run
`PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "${CLAUDE_SKILL_DIR}/scripts/scan-cross-session.py" --rule-tally <file>` (C7) over a window of at
least `--min-sessions` scanned sessions; add `--project=<slug>` for a
repository's `AGENTS.md`. Prose outside list items is not tallied. The output
lists every rule, so write it to a temporary file, query it in the same
session and delete it afterwards. Read the violation candidates to judge followed or
violated. The report gives applicable, followed and violated per rule judged,
names the sessions read, and leaves the other rules unjudged. Before reporting a
`never_applicable` rule, read its keywords: one that is an example output, a
notation or holds letter placeholders (`wXhY`, `vX.Y.Z`, `timeout N`) cannot
occur literally, so ignore it. Report a rule as not measurable when no keyword is
left. Each other
`never_applicable` rule is a removal candidate for "Instruction pruning" in
`classification-heuristic.md`, never a removal.

With `--scope project` or `--scope repo`, also run
`PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "${CLAUDE_SKILL_DIR}/scripts/check-decision-records.py" --repo <repo>` for the declaration (E7) and
the anchors that are gone (E8). Pass the paths changed in the audit window to
it to list the records those changes crossed (E1 candidates):
`PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" ${CLAUDE_SKILL_DIR}/scripts/check-decision-records.py --repo <repo> --changed-files-from <(git -C <repo> log --since=<date> --name-only --format=)`.

With `--scope skill`, run the mechanical drift pre-pass first:
`PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "${CLAUDE_SKILL_DIR}/scripts/check-upstream-sources.py" --skill-dir <repo>` probes every
`[upstream]`-labelled link and every checkpoint `source:` URL (dead links →
B14 candidates; a failed probe is transport, never "gone") and flags
checkpoint `verified:` dates older than the max age for an LLM re-read. Only
`https` links to hosts with public addresses are requested; any other link is
reported as a failed probe, not as dead.

With `--scope skill`, the audit is also a **reconciliation** pass: classify the
skill's existing content by authority (upstream / code / org policy / team
record / agent-evidence — Axis 0 in `classification-heuristic.md`). Content already
documented by its canonical owner and reachable from the intended entry point
→ propose prune-to-reference; preserve an active bridge while delivery is pending.
Content humans
need that the owner lacks → propose `canonical-source` (upstream PR, or a
team-record edit after Phase 4c) paired
with the skill cleanup. Promote makes ephemeral knowledge durable; reconcile
moves already-durable knowledge to its rightful owner and dissolves the
duplicates. A learning system that can only ADD degrades — this is the REMOVE /
PROMOTE / MERGE half of the loop.

### Promote — `/retro promote`

Inventory the already-written memory **stock** (all project slugs) and re-home
each note upward, instead of detecting session friction.

```
Input: filesystem inventory of ~/.claude/projects/<slug>/memory/*.md (ALL slugs)
Output: C3/B8 findings -> the same classify -> materialize pipeline
Use case: drain accumulated local memory upward; empty the silo
```

Reads the stock, not the session flow. Reuses the scope-escalation rule
(skill-update > project-rule > personal-rule; never project-local memory) and
drains the source LAST, only after the accepted target is delivered and reachable
by the intended next reader. Keep the active note and index entry while a PR is
open or undelivered; add a minimal status/target bridge under the same Learning-Id.
An opened PR alone does not complete the handoff. Full detail:
`references/promote-mode.md`.

### Done — `/retro done`

Not a detector but a **gate**: eight checks that must all hold before the
session may be called finished — task delivered, findings triaged, retro run,
cleanup done, no open questions, tickets updated, time booked, dug-out
knowledge documented.

```
Input: live state of the session's artefacts (forge, tracker, configured time service,
       host), plus this session's Sweep result if one exists
Output: scope line + gate table (✅ / ❌ / ⏸ / N-A + evidence); writes only
       within the verified mandate
Use case: the last command of a session; the answer to "alles erledigt?"
Token cost: moderate — no transcript pass, except gate 8 on a report without a
       B21 statement, but one live-state read per
       artefact, one sweep per repository and one read of existing time entries per applicable day; a
       chained Sweep adds its own
```

Phases 1–3 skipped, except Phase 2 for B21 when gate 8 meets a report without
a B21 statement; chains the Sweep for gate 3 when none ran; Phases 8–11
for the bookings, comments and removals it proposes. Full detail:
`references/done-mode.md`.

### Auto — SessionEnd hook (off by default)

Optional automated trigger. Activate by merging the `hooks` object from `hooks/session-end.json` into `~/.claude/settings.json` (or a project `.claude/settings.json`); Claude Code does not load hooks from a `~/.claude/hooks/` directory.

```
Trigger: SessionEnd event
Behavior: Prints reminder to run /retro if session was non-trivial (>1000 words).
          Reads transcript_path from stdin JSON (the SessionEnd hook input format).
Use case: developers who want a nudge after long sessions
```

Currently the hook only prints a reminder; invoking slash commands from hooks varies by client.

## Shared pipeline

All six modes use the same underlying flow (with mode-specific Schicht selection):

The mechanical pre-pass requires the session transcript path — it is NOT
auto-discovered, and **whichever way you guess at it, confirm the file by its
content before analysing it.** The transcript is usually named after the session
id (`~/.claude/projects/<slug>/<session-id>.jsonl`); when that file exists, it is
the right answer. It is not always there — measured on one host, 8 of 12 session
ids had a matching top-level transcript, the rest did not (sub-agent transcripts
live one level down, under `<uuid>/subagents/*.jsonl`). So treat the id-named
path as a first guess to be verified, and keep a fallback for when it is absent:

```bash
TOKEN='the exact sentence the user typed'   # see "choosing a token" below
TF=""

# First guess: the id-named file, accepted only if it also carries the token.
if [ -n "${SESSION_ID:-}" ]; then
  CAND=~/.claude/projects/"$(pwd | tr '/.' '--')"/"${SESSION_ID}".jsonl
  if [ -f "$CAND" ] && grep -qF -- "$TOKEN" "$CAND"; then TF="$CAND"; fi
fi

# Fallback: slug-independent sweep, newest first.
if [ -z "$TF" ]; then
  CANDIDATES="$(find ~/.claude/projects -maxdepth 2 -name '*.jsonl' \
    -printf '%T@ %p\n' 2>/dev/null | sort -rn | cut -d' ' -f2-)"
  [ -n "$CANDIDATES" ] || { echo "no transcripts on this host — wrong path or user"; exit 1; }
  for f in $CANDIDATES; do
    if grep -qF -- "$TOKEN" "$f"; then TF="$f"; break; fi
  done
fi
[ -n "$TF" ] || { echo "transcripts exist but none contain the token — pick another phrase"; exit 1; }
PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "${CLAUDE_SKILL_DIR}/scripts/detect-mechanical.py" \
  --transcript-file "$TF" --output-format json
```

The detector reports `coverage.status` as `supported`, `empty`, or `unsupported`.
`unsupported` exits 2, writes the reason to standard error, and sets
`findings_total` and `findings_by_signal` to `null`: no analysis ran, so this is
not a clean assessment.
Native Codex `response_item` envelopes need a transcript adapter before the
pre-pass. `supported` recognizes the message envelope; it does not promise that
all content blocks or pending tool results were measured. A call made from a
Code Mode script (the REPL tool) is read from `toolUseResult`, for shell commands
and for tools that store a string there; its output never counts as A3. Results
of other nested tools, such as Read and WebSearch, stay empty. The loader still
ignores malformed and non-object JSON lines; `empty` means no object records
were loaded, not that the original file contained no bytes.

The JSON is one object. Its top-level keys are `transcript`, `coverage`
(read `coverage.status`), `events_total`, `user_messages`, `tool_uses`,
`findings_total`, `findings_by_signal` and `findings`. Identical tool errors
(A1) share one entry of `findings`, with `repeats` (the number of calls),
`distinct_calls` (how many of them differ) and `turns` (all of them); an entry
without `repeats` stands for one candidate. When `distinct_calls` is above 1,
open the calls at `turns` before you decide: the same text can have different
causes.
`findings_total` and `findings_by_signal` count candidates, so take the
coverage table's `Pre-pass` numbers from `findings_by_signal`, never from the
length of `findings`. Every entry of `findings` carries `signal`
(`A1`, `C6`, …) and `name` (`tool_error`, `wait_loop`, …); where a finding has
a location it is `turn`, `turns`, or `first_turn` and `last_turn`; the
aggregate signals (A4, A5, A9, A18, C6) have none. Each of these four fields
holds the 0-based position of an event in the transcript as the detector loads
it: one event per non-empty line that holds a JSON object, so the position
equals the 0-based line number only when every line of the file is a JSON
object (a blank line, a line that does not parse and a line such as `null` are
skipped). For a
tool call it is the event that holds the call. Every other field depends on the
signal: the text is in `snippet` for many (A1, A6, A13), in `command` for
others (A14, A17), and the aggregate ones carry counts and ratios instead.
There is no `id`, `summary` or `message` field. Read the keys of a signal
before filtering on them, e.g.
`jq '[.findings[] | select(.signal == "A4")][0] | keys'`.

Four things in that snippet are load-bearing:

**Search by content, not by mtime.** Several sessions share one project slug, so
the newest JSONL is frequently somebody else's: in one measured run six
transcripts under the same slug had been written within five minutes, the
runner-up one minute behind the winner, and one of them provably belonged to a
different conversation. `ls -t … | head -1` loses that race silently and every
downstream finding is then attributed to the wrong session. Newest-first here
only orders the candidates; the token decides.

**Do not derive the candidate list from `pwd`.** The slug encodes the directory
the session was *launched* from, not the current one. A session that entered a
worktree resolves `$(pwd | tr '/.' '--')` to a directory that does not exist —
verified: from `…/p/retro-skill/fix-transcript-selection` the derived slug misses
the live transcripts in `-home-sme-p` entirely. The `find` above sidesteps the
slug; if you do use a slug, take it from the launch directory.

**`grep -qF`, never bare `grep -q`.** The token is prose the user typed, and
prose contains regex metacharacters. Verified with ugrep 7.5: `grep -q
'config[0]'` does not match the literal text `config[0]` (it reads as a
character class), and an unmatched `[` exits 2 — which an `if` reads as "no
match", sending you to widen a token that was never the problem. `-F` makes it a
literal.

**The loop is deliberately pipe-free, and the candidate list avoids `ls`.**
`grep -l … | head -1` exits 141 under `pipefail` when `head` closes the pipe
early, and `grep -q … && TF=$f` as the last command of a loop body aborts under
`set -e` on the first non-matching candidate. Both fail in the direction that
reads as "no transcript found". `ls -t $(find …)` has the opposite failure: when
`find` matches nothing, `ls` receives no arguments and lists the *current
directory*, so the empty-candidates guard never fires and the loop greps
whatever happens to sit in the cwd. `find -printf | sort -rn` yields an empty
string when there is nothing to find, which is what the guard needs.

*Choosing a token:* a verbatim phrase the **user** typed in this conversation.
Not a repo name, PR number or ticket key — those are shared by every concurrent
session working the same thing, which is exactly the collision this procedure
exists to prevent. The two guards are separate on purpose: an empty candidate
list means the path or host is wrong, an empty `$TF` means the token is; the
remedies differ and one message for both sends you fixing the wrong one.

### Codex rollout

Codex CLI stores rollouts under `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl`.
Select the file by a phrase the human typed in this session, then convert it
before either transcript pre-pass. The adapter checks that `--match` occurs in
a human user message, not merely in a tool result or in text Codex injected
(`<environment_context>`, `AGENTS.md` instructions), and refuses a subagent
rollout, whose user messages repeat the main session's:

```bash
TOKEN='an exact phrase the user typed'
TF=""
for f in $(find ~/.codex/sessions -name 'rollout-*.jsonl' -printf '%T@ %p\n' | sort -rn | cut -d' ' -f2); do
  if PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "${CLAUDE_SKILL_DIR}/scripts/codex-transcript.py" --transcript-file "$f" --match "$TOKEN" > /tmp/retro-codex-session.jsonl 2>/dev/null; then
    TF=/tmp/retro-codex-session.jsonl
    break
  fi
done
[ -n "$TF" ] || echo "no Codex rollout carries the token as a human message"
PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "${CLAUDE_SKILL_DIR}/scripts/detect-mechanical.py" --transcript-file "$TF" --output-format json
PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "${CLAUDE_SKILL_DIR}/scripts/collect-review-findings.py" --transcript-file "$TF" --output-format json
```

On Windows, with PowerShell 7:

```powershell
$skillDir = 'C:\path\to\retro\skills\retro'
$transcript = 'C:\Users\you\.codex\sessions\YYYY\MM\DD\rollout-....jsonl'
$token = 'an exact phrase the user typed'
$normalized = Join-Path $env:TEMP 'retro-codex-session.jsonl'
$env:PYTHONUTF8 = '1'
Remove-Item Env:VIRTUAL_ENV, Env:CONDA_PREFIX -ErrorAction Ignore
$py = uv python find --system --directory $skillDir '>=3.11'
if ($LASTEXITCODE -ne 0) { throw 'uv found no Python 3.11 or later outside a virtual environment' }
uv run --python $py "$skillDir\scripts\codex-transcript.py" --transcript-file $transcript --match $token |
  Set-Content -LiteralPath $normalized -Encoding utf8NoBOM
uv run --python $py "$skillDir\scripts\detect-mechanical.py" --transcript-file $normalized --output-format json
uv run --python $py "$skillDir\scripts\collect-review-findings.py" --transcript-file $normalized --output-format json
```

The command above uses PowerShell 7's `utf8NoBOM` encoding. `uv python find
--system` selects a Python 3.11 or later outside any virtual environment, as
each script's header declares, where `python` or `python3` can resolve to an
older interpreter; removing `VIRTUAL_ENV` and `CONDA_PREFIX` keeps an active
environment from taking over, and a plain `uv run` in the session's directory
would execute a `.venv` interpreter it finds there; `PYTHONUTF8=1` turns on
Python's UTF-8 mode, the same as `-X utf8`, and keeps Chinese and other
non-ASCII output from failing under a legacy console encoding.

Coverage differs by record shape; the adapter's docstring names the Codex
versions each was measured on. `exec_command` and `shell` calls, and a direct
`apply_patch`, carry their results and exit codes, so error signals work. The
`functions.exec` runtime, the default of `codex exec` 0.163.0, wraps tools in
one JavaScript call, and the wrapper's own output only says whether the script
failed. Codex 0.163.0 also records each command and patch the script ran as an
executed item with its real command, exit code and output; the converter
renders the wrapper's calls from those items, so a command that exits non-zero
is an error even inside a completed script, and a script that throws after its
commands succeeded adds a failing `exec` call. A rollout without such items falls
back to the script's source: literal `tools.exec_command` and
`tools.apply_patch` calls are unfolded, computed arguments are counted on
stderr, and only a wrapper with a single call gets the wrapper's output as its
result. For such a session, treat missing tool-error and review signals as
incomplete coverage, read the original rollout for context, and pass created
PRs/MRs with `--pr-list` when the review collector cannot recover them. A
rollout whose tool calls all fail to render is refused with exit 2.

On a repeat `/retro` within one session, filter findings to turns after the
previous retro — earlier signals were already proposed and must not be
re-presented. `detect-mechanical.py --scan-since <time of the previous retro>`
does that for the pre-pass and keeps the turn numbers of the whole transcript.
A fast-exit report (§ Sweep) is no previous retro for this filter: it proposed
nothing, so `/retro --full` after it reads the whole session.

The review collector takes the same window with the same option: `--scan-since
<time of the previous retro>` reads only the transcript events at or after it, so only the
PRs, MRs and issues written since then are read from the forge. Subagent
transcripts last written before it are not opened, and the output counts what
was skipped. On a long session this is the difference between minutes and
seconds: a 382 MB session with 1,091 subagent transcripts named 1,072
artefacts, its last hour 13. `--since` keeps its own meaning (which comments
are listed); add `--since` with the same time when only feedback from the
window matters. Outcome mode reads a past session whole and does not pass
`--scan-since`.

```bash
PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "${CLAUDE_SKILL_DIR}/scripts/collect-review-findings.py" --transcript-file "$TF" \
  --scan-since 2026-11-21T23:00:00Z --since 2026-11-21T23:00:00Z --output-format json
```

```
1. Mechanical pre-pass (Schicht A)
1b. Native reviews plus supplied tracker feedback (collect-review-findings.py);
    delegate contextual reference resolution per feedback-contract.md.
    Read every review in the tickets that the session worked on or ordered, the
    passed ones too; one line names the tickets that were not read.
    Subagent transcripts (<session id>/subagents/agent-*.jsonl) are read
    with the main one.
    PRs/MRs a script opened (a fleet driver's opened.jsonl) are not in the
    transcript: add them with --pr-list <file> (origin "listed")
2. LLM enrichment (Schicht B)
3. Consult prior attempts for recurrence, transfer or a previous measure
   (prior-attempts.md); other Schicht C enrichment is optional.
4. Skill discovery (full catalogue, input to classification)
4b. Project-harness inspection (for project-rule / harness-artefact; states the
    size of the steering files with steering-size.py)
4c. Documentation lookup (B21 candidates: inventory, repo docs, runbooks, wiki,
    tickets; states what it searched)
5. Classification → 7 destinations (authority first)
6. Eval consultation (when present)
7. Proposal generation (prose Why + How-to-apply; an edit to a steering file
   states its size delta; a harness-artefact names its carrier and audience)
8. Authorization (reuse existing mandate; grouped uncovered decisions)
9. Materialization per destination convention
10. Report
```

Differences between modes:

| Phase | Sweep | Spotlight | Outcome | Audit | Auto |
|---|---|---|---|---|---|
| 1 (mechanical A) | Full transcript | Argument-filtered turns | Skipped (past session) | Skipped | Full transcript |
| 1b (review/ticket feedback) | Session's PRs/MRs/issues/tickets | Only if the argument is about a review | **Primary** with Phase 3b, `--since` the session end | Skipped | Same as Sweep |
| 2 (LLM enrich B) | Full transcript | Argument-focused | Past session highlights | Cross-session prose | Full transcript |
| 2b (trigger-coverage B15) | Yes | Only the argument's skill area | Skipped | **Whole inventory**, by the topics of every audited session | Yes |
| 3 (cross-session C) | Yes | Yes (filtered) | Yes | Yes (wider window) | Yes |
| 3b (outcome D) | No | No | **Primary** | Some | No |
| 3c (constitutional E) | No | No | No | **Primary** | No |
| 4b (project harness) | Yes | Only the argument's surface | Skipped | **Primary** (with E) | Yes |
| 4c (documentation lookup) | Every B21 candidate | Only the argument's facts | B21 candidates, if any | B21 and team-record reconciliation candidates, if any | Yes |
| 4-9 | Same | Same (fewer findings) | D-focused | E-focused | Same |
| 10 (report) | Detailed | Targeted | Outcome-table | Architectural-table | Reminder only |

A Sweep that takes the fast exit (§ Sweep, ADR-004) skips Phases 2–9 with one
deviation line; the Sweep column holds for every other Sweep.

**Promote** substitutes Phase 1 with `${CLAUDE_SKILL_DIR}/scripts/scan-memory-inventory.py` (a
filesystem inventory of every slug's `memory/`, the global rules file and the
other personal stores, not a transcript), skips Phases
1b/2/2b/3/3b/3c/4b, runs Phases 4 and 4c–11 (4c for notes holding a fact about the team's
own systems), and adds a verified **materialize-then-drain**
post-step to Phase 9 — drain via `scan-memory-inventory.py drain <path>` only
after actual target availability is confirmed (tombstone move, never `rm`; an
inline unit of `MEMORY.md` drains by its `content_sha256`). A unit of the
global rules file or of another personal store leaves its file as the agent
edit `promote-mode.md` describes, a personal-store unit only after the user
approved its removal.
The low-level drain verifies the source hash, not target delivery; the agent
must verify the latter. Keep the active note/index and bridge until then. The
Phase-10 report gains availability and "Source drained?" columns.

**Done** skips Phases 1–3 (announce it) unless its retro gate finds no Sweep
for this session; then the Sweep runs in full first, without the fast exit. Gate 8 runs Phase 2 for B21
alone on a report without a B21 statement. Phase 8 checks authority for each
write Done proposes (a booking, ticket comment, removing anything unpushed), and the
Phase-10 report is the scope line plus the eight-gate table. See
`references/done-mode.md`.

## Efficiency targets

These are working defaults, never substitutes for required quality or evidence.
Measure comparable tasks and total effort; a missing measurement is unknown.

| Metric | Target | Why |
|---|---|---|
| LLM passes per `/retro` | One enrichment pass by default | Add focused checks only for an evidenced need |
| `detect-mechanical.py` invocations | 1 | Capture the JSON once, post-process the saved output; never re-run the detector just to reshape/bucket its output (a full second transcript scan for nothing) |
| Tool calls for skill discovery | ≤5 | Cached per session |
| Proposals presented | No fixed count; every candidate decided | Not 1011 undecided candidates (Coach anti-pattern) and not a sample: each candidate is a proposal or a one-line disposition, and `critical` and `important` proposals are always in the chat (§ Proposal list and coverage). A gate+propagation pair (`destination-taxonomy.md`, "Paired materialization") counts as **one** |
| Time and total cost | Compare observed wall time, available usage and human rework | Include retro, changes, checks, delegation and maintenance; no claimed saving without a comparable baseline |
| Setup time before first proposal | Reuse available pre-pass/discovery results | First-time dependency setup and unavailable tools can dominate; preserve the reason |

## Phase transparency

### Evidence for cost and later effects

Read `references/session-metrics.md` when making a material time, cost or
effectiveness claim. `PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "${CLAUDE_SKILL_DIR}/scripts/collect-session-metrics.py" --transcript-file <raw
or normalized JSONL>` preserves recorded usage, observed time and available
configuration provenance. Costs, active time, human waiting, unmeasured stages
and unsupported counters stay unknown. A timestamp span is not time to an
accepted result. Parent/child containment needs evidence; parallel intervals
are unioned rather than summed. Include human repair and all stages when
comparing required quality and economic feasibility.

For C4, supply checked later observations via
`PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "${CLAUDE_SKILL_DIR}/scripts/scan-cross-session.py" --learning-observations <observations.json>`.
The existing Learning-Id links accepted/delivered/loaded state, applicability,
actual application and the previously stated acceptance outcome. The scanner
deduplicates opportunity ids and reports unknown states and applicable
opportunities; it does not infer non-use from absent citations or estimate
causality. A stale version needs a delivery fix, and an applied but unsuccessful
measure can refute its hypothesis. No later opportunity leaves effect untested.
Preserve successful counterexamples, changed requirements and incomplete
coverage. Original task completion remains separate from this later check.

### Proposal list and coverage

A Sweep proposes no fixed number of items. Every pre-pass candidate and every
Phase 1b finding is read and ends with a decision, and so does every finding
that Phases 2, 2b, 3, 4b and 4c add: a proposal, or a one-line disposition —

- **duplicate** of a finding or proposal of this run or of an earlier run of
  this session, named (never of an existing rule or control: Phase 5's "already
  covered" is no disposition);
- **no action**, with its cost;
- **not a defect**, with the reason;
- **rejected before**: the user rejected this fix earlier; name the entry in
  `~/.claude/retro/rejected-edits.md` or the record of the rejection, and do
  not propose it again.

Phase 2b adds two outcomes of its own: an install recommendation is a
proposal whose destination reads `install (user)`, numbered like the others,
which no closing word carries out, for a skill that is not installed; an
installed skill the listing omitted or showed without its description is a
**no action** line whose text is what the listing showed, in place of a cost,
unless its own frontmatter sets `disable-model-invocation: true`. A disposition is set in Phases 2–7. Identical candidates of one
signal may share one line with their count. A short list that leaves
candidates undecided is a sample, not a retrospective: one Sweep over a session
with 31 user messages, 4283 tool calls and 422 pre-pass candidates reported 6
proposals under the earlier ten-item cap, which left room to pick candidates
instead of deciding each one (ADR-014).

- **Chat.** Every `critical` and `important` proposal, ranked by severity and
  never shortened to fit; reusable learnings (B16–B21) are among them.
- **Report file.** When the proposals and the disposition lines together are
  more than 10, the full list goes to
  `~/.claude/retro/reports/<session id>-<UTC time as YYYYMMDDTHHMMSSZ>.md`,
  outside any repository; the session id is the file stem of the transcript
  confirmed in Phase 1 (for Codex, the original session file, not the
  normalized copy). If the path exists, append
  `-2`, `-3`, … and never overwrite a report. The file holds every proposal
  with its Why and How to apply, and every disposition line, grouped by signal
  with counts. The chat then shows the `critical` and `important` proposals in
  full, one line per `nice-to-have` proposal (`#n · destination → target — what
  changes`), the coverage table, the number of candidates with a disposition,
  and the path. With 10 or fewer, the chat holds everything and no file is
  written. When the write is refused, the full list goes into the chat; it is
  never dropped.
- **Numbers.** Proposals are ranked by severity and, within one severity,
  grouped by destination, then numbered once in that order (`#1` is the most
  severe); the chat and the file use the same numbers. On a repeat run, a
  candidate that an earlier run of this session already proposed is its
  duplicate and names that run's report file, or its chat report when it wrote
  none, and its number. When that earlier fix was applied and the failure
  recurred, the candidate is a new proposal instead, and its Why names the
  earlier proposal.
- **Coverage per signal.** A table with one row per signal the pre-pass
  reported or a later phase added, and one row `Review` for the Phase 1b
  findings, with the columns Signal, Pre-pass, Read, Proposal, Duplicate, No
  action, Not a defect and Rejected before. `Read` is the sum of the five
  outcome columns. A proposal counts in the row of its first candidate, unless
  another signal's row claims that candidate (B25 claims an A6, A21 or B8
  candidate that states a B25 decision, see Phase 2); its candidates in other rows count as
  `Duplicate` of it. A B8 proposal for the instruction behind such a write is
  its own candidate in the B8 row. B25 claims a whole A21 or B8 finding that
  records a B25 decision: the finding counts once in its row, as `Duplicate`,
  and that disposition line names each other item the finding recorded with
  its outcome. A row whose `Read` is
  smaller than its `Pre-pass` gets one line naming the unread candidates and
  the reason, so a sample shows as one. Findings that a later phase added
  without a pre-pass candidate are counted in their signal's row with
  `Pre-pass` `–`.
- **Modes.** These rules apply to the Sweep, also when Done chains it for gate
  3, and to Spotlight, whose rows are the signals found in the
  argument-matching turns. The
  fast exit's report has no candidates to count. Outcome, Audit, Promote and
  Done keep their own report form.

### Closing question

When the Phase-10 report holds proposals that the run has not carried to the
end, the report ends with one question: are the proposals carried out, and how
far. The user can answer it with one word. Ask in the user's language, through
the channel the user's rules name for decisions, and list the three words with
what each one does:

| Word (English / German) | What follows |
|---|---|
| `complete` / `komplett` | Create the PRs, review and fix them until a round finds nothing new, then merge each PR in a repository the team owns and release each PR in a foreign repository from draft, once every gate is green. In Done mode too, this answer is the explicit authorization for these merges |
| `noted` / `fertig` | Change nothing; the user has taken note of the proposals |
| `propose` / `vorlegen` | Create the PRs, review and fix them until a round finds nothing new, and leave them as drafts for the user |

- One question covers all open proposals of the run, including the
  `nice-to-have` ones the chat shows as one line each. Ask it once, as the last item of the report, never
  per proposal.
- The answer is the Phase-8 mandate for those proposals. `complete` includes
  the merge in repositories the team owns; do not ask again per PR.
- A recommendation to install a skill (Phase 2b, B7) changes the user's
  configuration, so no word carries it out: the report names the exact
  command for the user to run (Claude Code:
  `claude plugin install <plugin>@<marketplace>`; another host: plugin and
  marketplace for that host's own installer).
- A proposal that does not become a PR (a personal rule, a memory, a ticket)
  follows its own destination. Under `complete` it is written and read back.
  Under `propose` the report shows the exact text and target, unwritten. Under
  `noted` nothing is written.
- A word that the user already gave for this run (also as the argument, for
  example `/retro komplett`) is the answer. Apply it and do not ask. An answer
  word, `--full`, or both in either order as the only arguments run the Sweep
  and are no Spotlight problem: `/retro komplett` is a Sweep answered with
  `complete`, `/retro --full komplett` the same without the fast exit. With a
  problem description or a mode name, `--full` has no effect. A mode name is never an
  answer: `/retro done` selects Done mode and still ends with the question,
  whereas `/retro done komplett` answers it.
- With no open proposal there is no question. The report says that nothing
  remains to carry out.
- A change that the run already made under an existing mandate stays reported
  as made; the question asks only how far the open part goes. A PR that the run
  opened as a draft before the answer still gets the review and fix rounds
  under `propose` and `complete`.

### Report deviations

The mode table above is the *contract*. When a run deviates — skips a phase,
or substitutes an ad-hoc step for the prescribed script — **say so in one line**,
with the reason:

```
Phase 3 (cross-session): scoped session index unavailable, original record not supplied; recurrence unknown.
Phase 4 (skill discovery): used `find … SKILL.md | grep` instead of find-org-skills.py because <reason>.
```

Silent skips make the Phase-10 report read as "all phases ran" when they did
not — which is itself a friction signal a future retro will (correctly) flag.
Before writing the report, go through the mode table row by row: each phase
either ran as prescribed or has its deviation line.
Prefer the prescribed scripts (`find-org-skills.py`, `scan-cross-session.py`)
over ad-hoc substitutes; reach for an ad-hoc step only when the script genuinely
cannot serve, and announce it when you do.

Phase 4 is not optional in any mode that runs it (a Sweep that takes the fast
exit does not), and least of all when the
owning skill seems obvious: opening the skills you expect by path is a
substitute for `find-org-skills.py`, not the phase, and needs its deviation
line. The `find-org-skills.py` call of Phase 2b in the same run is that call,
so Phase 4 matches against its output without a second call. The catalogue is
what shows a second owner or a better-fitting skill; the routing being right
afterwards does not make the skip harmless.

## Phase 11: Self-check

Every run ends by asking what went wrong **in the retro itself**. Without this
step retro improves only when someone runs a retro on a retro: the four
findings below surfaced only because the user asked "should the retro also
review itself?" after two runs in one session (2026-11-04), and none of them
was in either report.

**Scope.** Retro's own instruments and procedure: its scripts, the output it
had to read, the phases of this table, and how it read the invocation. A
failure of the work being materialized in Phase 9 — a push the forge rejected,
a test that failed in the target repository — belongs to that target, not here.

**Mechanical input.** Re-run the pre-pass over the retro run only:

```bash
PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "${CLAUDE_SKILL_DIR}" ">=3.11") && env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "${CLAUDE_SKILL_DIR}/scripts/detect-mechanical.py" \
  --transcript-file <same transcript> --signals A1,A2,A22 --since-command retro
```

Run it once the report is written up to its Phase 11 line, so that A22 can
read the B21 statement.

The transcript is the session's own, located as in § Shared pipeline. Promote
and Done skip that location step in Phase 1, so they locate it here; when no
transcript of this session can be found, Phase 11 is skipped and says so in one
deviation line, like any other skipped phase.

`--since-command retro` blanks every event before the last `/retro`
invocation and keeps the turn numbers. An invocation counts only at the start
of a user message: Claude Code's expansion (plugin namespaces such as
`/retro:retro` included), a typed `/retro` or `$retro` in OpenCode/OpenChamber,
or a Codex skill link such as
`[$retro:retro](/path/to/SKILL.md)` with an absolute local path. If the next
event injects a skill, its name and path must match the human link.
Quoted links and indented code examples do not move the start. The
agent's own `Skill` call of `retro` or `retro:retro` counts too: a trigger
phrase starts Done mode that way, without command tags, and passes
`args: "done"` so that A22 reads the mode. Exit 2
means no list to read — no `/retro` ran, the name was refused, or the
transcript is unsupported (that one prints `"findings": []` with
`"findings_total": null`). Read an empty list as "none found" only after exit
0 and a supported `coverage.status`. Keep only the errors whose call ran a
retro script or read its output; drop the materialization work.

**Phase coverage (A22, ADR-015).** For a Sweep and a Spotlight, A22 lists
each required script with no call in the run (`retro_script_not_called`,
with `script` and `phase`): `detect-mechanical.py` (Phase 1, not the
self-check's own call), `collect-review-findings.py` (1b),
`find-installed-skills.sh` (2b), `find-org-skills.py` (4) and
`steering-size.py` (4b). Spotlight needs only 2b, 4 and 4b; a Sweep whose
report holds a `Fast exit:` line needs only Phases 1 and 1b. On a Codex run,
`find-org-skills.py --host codex` covers 2b. A `find-org-skills.py` call
earlier in the session counts, since the catalogue is cached per session
(`skill-discovery.md`). A call is a command of the shell syntax tree that
runs the script, in a Bash command or in a `$` template literal of a Code
Mode (REPL) script. The script text is read only in a session where Claude
Code recorded no call made inside a script, and always for the script that
runs this self-check, whose records are written only when it ends; a command that only names it (`grep`, `cat`, a report
line, `python3 -m`) is no call. The calls inside a shell file count when the
session wrote the file with `Write`, or with a REPL `write()` that Claude Code
recorded as a call, and ran it afterwards under the same path. A shell function counts as the command in it when that
command passes all arguments on as its last word (`run() { uv run --python "$PY" "$@"; }`) and the file calls the function
directly. A function that uses `shift` first or passes them to a second function is not followed. A file written with a heredoc
is not read, and a later change with `Edit` is not seen. When the run wrote a file with a shell redirect and started it
with `bash` or `sh` under the same path, the finding names that file: read it before you report the phase as skipped. No
name does not prove that no such file ran. A22 also reports a run whose report holds neither a
`B21: none` line nor a B21 table (`b21_statement_missing`); a report file
under `~/.claude/retro/reports/` counts. Each A22 finding answers question 2:
a deviation line explains a skip, it does not replace the call. Outcome,
Audit, Promote and Done are not checked, and A22 reports nothing without
`--since-command`. A22 takes the mode from the argument as typed: when the
mode question chose only Outcome or Audit, or a Sweep that took the fast
exit, A22's findings do not apply.

**Three closed questions**, each answered from the transcript, never from
recollection:

1. Did a retro script fail, return something incomplete, or need output read
   by guessing its shape?
2. Did a phase run differently than this table prescribes? The Report
   deviations lines are the first source; a deviation not reported there is a
   second finding.
3. Did the invocation leave a decision open — an ambiguous argument, a mode
   that two readings would select — that the run settled without asking?

**Evidence rule.** A self-check finding names its evidence: the turn of a tool
error, the deviation line, the argument as typed. Without such evidence there
is no finding, and the phase prints one line:

```
Phase 11 (self-check): nothing found — 0 script errors, 0 deviations, invocation unambiguous.
```

**Bounded output.** At most two findings. All A22 findings of a run count as
one: a question-2 finding that lists every missing script and the missing B21
form. A finding with a cause retro-skill
can remove becomes a `skill-update` proposal against retro-skill (the catalogue
entry that owns `retro`), through Phase 8 like any other proposal. A finding
without such a cause — a one-off slip the text already forbids — is reported
in the Phase 11 line with its evidence and no proposal:

```
Phase 11 (self-check): 1 finding, no proposal — Phase 4 skipped without a deviation line (no find-org-skills.py call); routing re-checked, unchanged.
```

Read `~/.claude/retro/rejected-edits.md` first; a rejected self-edit is not
proposed again. The self-check does not check itself.

The four findings that motivated this phase are its evals:
`self-check-guessed-script-output`, `self-check-unread-feedback-source`,
`self-check-unreported-skipped-phase` and `self-check-ambiguous-invocation`;
`self-check-clean-run-stays-silent` guards the other direction.

## Delegating a phase to subagents

Phases 1–3 over a large stock (Promote meets hundreds of notes) are worth
fanning out. Two constraints decide whether the fan-out returns anything:

**Ask for findings as text; write the file yourself.** Whether an agent may
write a report file is not something you can assume. In one promote run the two
agents dispatched directly wrote their reports fine, while the four *they* in
turn dispatched were refused — each reported "the Write tool blocked creation of
the report file, findings must be returned as text" and delivered its findings
as its final message instead. The discriminator was not established; the lesson
does not depend on it. An orchestrator that hands out "write your batch to
`report_batch_NN.md`" and then waits is betting on a capability it never
checked, and loses silently: the children finish, the files never appear, and
the absence is indistinguishable from work still in progress. Same defect class
as a poll loop with no failure branch — an outcome that *cannot* arrive is read
as one that has *not yet* arrived. Text always works, so make text the contract.

**A finished agent does not get more thorough by being poked.** Before nudging
or re-dispatching, check whether the result already landed somewhere else (a
task notification to the orchestrator, a sibling's message). Re-dispatching a
completed agent restarts it at full cost and returns the same answer.

Keep verification claims attributable: require each batch to return the command
and its output per finding, not a count. A batch that reports "2 stale" without
naming them cannot be merged into the report, and asking for the detail
afterwards costs a second round.

**Fan-out briefs must survive a host restart.** In-process subagents die with
the host and are not resumable by name — a killed fan-out is re-issued, not
resumed. Write briefs re-issuable: pin the tree state (SHA) they inspect,
keep scope deterministic, and commit worktree state before dispatching long
fan-outs (observed: the same three-agent classification fan-out was killed by
two restarts and re-ran verbatim only because the briefs were SHA-pinned).

## Failure modes and graceful degradation

| Issue | Fallback |
|---|---|
| Subagent reports its report file was blocked | Have it return findings as text; do not re-dispatch |
| Batch returns counts without evidence | Re-ask for the table; do not enter counts on trust |
| JSONL scan slow | Limit to current project's sessions, last 30 days |
| Skill discovery returns no matches | Inspect plausible skills' contents and catalogue coverage (`skill-discovery.md`); propose `new-skill` only for a confirmed uncovered capability, retaining uncertainty when discovery is incomplete |
| A documentation system is unreachable | Report it `not-searched`; never as absent |
| Source repo URL unresolvable | Ask user; offer local-edit fallback |
| Worktree dirty | Isolate reversible work in a separate clone/worktree; preserve existing changes and ask only if the fallback changes scope or risks them |
| Private repo not authenticated | Graceful failure with login instruction |
| All proposals rejected by user | Report empty; no error |
| Pre-pass script errors | Log + continue with LLM-only |

## Manual escape hatches

User can always:
- Edit a proposal before approving
- Reject all proposals
- Run `/retro` again with `--no-cross-session` (if implemented) for faster mode
- Materialize manually after /retro shows proposals (no approval, just inspect output)

A rejected skill-update edit is recorded in `~/.claude/retro/rejected-edits.md`
(target skill · edit summary · reason · date) and suppressed in later sessions,
so the same rejected edit is not proposed again.

## Measurements over stored transcripts

Freeze the input first. The host deletes old sessions, and the transcript of a running
session grows. Write down the list of files with their sizes or checksums, run both
variants over that list in one process, and leave out the running session.

Sessions that run at the same time share the configuration of the user. An edit of a
rule or a setting reaches all of them at once. So name the time of the file
(`stat -c %y FILE`) with each statement about the configuration in a session.

## Honest limitations

retro detects friction *and* reusable learnings observable in or near the session
(Sweep / Spotlight) or in the stored backlog (Promote). A learning is detectable
only when it surfaced in the session (a technique the agent worked out, an
improvement it named) or was written on the session's PRs, MRs, linked issues
and tracker evidence supplied by the owning integration, which Phase 1b reads
(`collect-review-findings.py --feedback-file`); retro does
**not** detect: silent badness (architecturally wrong but friction-free choices
the agent never recognized as a learning, where the session showed no warning
sign at the time; a visible one that went unanswered is B22); external signals outside forge and
tracker (customer complaints, prod alerts, Slack / Matrix / Sentry); feedback on
an external ticket for which no owning integration supplied evidence; a PR or
MR a script opened inside one call, unless its list is passed with `--pr-list`
(a fleet release driver's `opened.jsonl` is such a list); what a documentation
system holds when no integration reaches it (`not-searched`); an opaque
reference whose tracker, instance and artifact identity remain unresolved; a write whose output and words name no target in a shape the scope script can prove (listed as an
unresolved forge command instead); the target of a `curl` write (listed as
unresolved with its method and URL, never attributed); a write through another tool
than `gh`, `glab`, `curl`, the GitHub MCP tools and `pr-merge.sh`; slow constitutional drift
without `audit`; or outcomes the agent never saw (a reverted commit or rejected
PR is seen, an unspoken "the customer hated it" is not). For those, run
`/retro outcome` (post-hoc) or `/retro audit` (cross-session).

## See also

- `references/friction-catalog.md` — What is detected
- `references/destination-taxonomy.md` — Where it goes
- `references/classification-heuristic.md` — How it's routed
- `references/project-harness-inspection.md` — What the worked-in repo could gate
- `references/documentation-lookup.md` — What the team's records already say
- `references/learning-contract.md` — Purpose, evidence and configuration bounds
- Spec: `docs/specs/retro-skill.md`
