<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# Review Command — `/retro-review` (read-only)

Reviews one session and returns findings. It writes nothing: no proposals are
materialized, no memory is drained, no PR is opened. Use it when the work is
finished but not yet reviewed, or when a session ran on a host where the other
modes' writes are not set up.

It is the Sweep's Phases 1, 1b, 2 and 4–7 with two host-neutral additions: a
**session-selection** step and a **transcript-source** choice. Everything else
is the existing pipeline, run unchanged.

## Step 1: Select the session

The thread under review is named, in order of preference:

1. an explicit id in the invocation (`/retro-review <thread id>`);
2. the current T3 thread id (`T3CODE_THREAD_ID`), when running under T3 Code;
3. the current provider session id (`CODEX_THREAD_ID`, `CLAUDE_SESSION_ID`).

The selected transcript is confirmed **by content**, never by mtime or path:
a verbatim phrase the user typed must occur in a human message. If the
candidate fails the check, sweep the native session directories newest-first
and take the first file that carries the token (see `workflow.md` § Shared
pipeline). An empty candidate list means the path or host is wrong; an empty
match means the token is.

## Step 2: Choose the transcript source

Try these in order and keep the first that works. Print the choice and why, so
the report is reproducible:

| Priority | Source | How |
|---|---|---|
| 1 | Native Claude Code transcript | the session JSONL under `~/.claude/projects/<slug>/` |
| 2 | Native Codex rollout | `codex-transcript.py --transcript-file <rollout> --match <token>` |
| 3 | Native opencode session | `opencode-transcript.py --match <token> --session <id>` |
| 4 | Native Antigravity ACP log | `antigravity-transcript.py --transcript-file <transcript.jsonl>` |
| 5 | T3 Code activity | `t3code-transcript.py --db ~/.t3/userdata/statev2.sqlite --thread <id> --match <token>` |

The T3 source is the fallback that works for every provider T3 runs,
including Pi and Muse, which have no native reader here. The native sources
keep more detail where they exist (Codex records exit codes and full output;
ACP providers record JSON tool input), so they win when present. A source that
refuses (no matching human message, no rendered tool call) falls through to the
next one with its reason recorded.

## Step 3: Run the native scripts unchanged

```bash
# The gated signal set: see friction-catalog.md § Source-host coverage.
uv run ${CLAUDE_SKILL_DIR}/scripts/detect-mechanical.py \
  --transcript-file "$TF" --signals "$SIGNALS" --output-format json

# Review threads and tracker feedback on the session's PRs/MRs and issues.
uv run ${CLAUDE_SKILL_DIR}/scripts/collect-review-findings.py \
  --transcript-file "$TF" [--ref <PR or issue URL> ...] [--feedback-file <json>] \
  --output-format json
```

`SIGNALS` is:

```
A1,A2,A3,A4,A6,A7,A8,A9,A12,A13,A14,A16,A17,A19,A20
```

for a non-Claude source, and the full set (omit `--signals`) for a Claude Code
transcript. On a repeat review in one session, add `--scan-since <time of the
previous review>` to both scripts.

Then continue with the LLM phases: read the pre-pass JSON before scanning the
transcript yourself (Phase 2 of `commands/retro.md`), discover skills
(`find-org-skills.py`, which selects the T3 host by `T3CODE_THREAD_ID`), and
classify each finding with `classification-heuristic.md` into the seven
destinations (Phase 5).

## Step 4: Report

Return a short report and nothing else:

- **Source:** thread id and the transcript source chosen in Step 2 (and every
  source tried before it, with its refusal reason).
- **Findings:** the pre-pass findings and the LLM findings, each with its
  signal or class, its evidence (turn number or quoted line) and its proposed
  destination with one line of Why.
- **Coverage:** the signals that ran and those skipped for lack of host
  evidence (Step 3), tool calls the adapter could not render, child
  transcripts not read, and `UNRESOLVED`/`NOT READ` forge lines. A gap is
  reported as unknown, never as clean.

## Host invocation

| Host | Invocation |
|---|---|
| Antigravity CLI | `/retro-review` |
| Claude Code | `/retro:review` |
| Codex | `$retro-review` |
| OpenCode | ask it to use the `retro-review` skill |
| Pi | `/skill:retro-review` |
| Muse CLI | `/retro-review` |

Claude Code loads the plugin command; the other hosts load the skill and its
`references/review-command.md`. None of them needs a T3 UI to run, but under T3
the thread id and child links come from the session for free.
