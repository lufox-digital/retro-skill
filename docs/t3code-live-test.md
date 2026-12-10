<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# T3 Code activity live check

Checked on Linux on 2026-12-10 with T3 Code `v0.1.16-nightly.20261210.6030`,
reading the live state database of a thread that had run Codex and an ACP
registry provider (`subquadratic/subq-savant-1.4`) over several turns.

## What was read

`~/.t3/userdata/statev2.sqlite`, opened read-only: the thread's turn items in
`orchestration_v2_projection_turn_items` (229 items at the first read).
`command_execution` (120), `dynamic_tool` (67), `assistant_message` (57),
`web_search` (21), `file_search` (16), `file_change` (7), `user_message` (6),
`checkpoint` (5), `reasoning` (2), `handoff` (1), `system_notice` (1).

## How

```sh
uv run skills/retro/scripts/t3code-transcript.py \
  --db ~/.t3/userdata/statev2.sqlite --thread <thread id> \
  --match "<a phrase the user typed>" > session.jsonl
uv run skills/retro/scripts/detect-mechanical.py --transcript-file session.jsonl --output-format json
```

The adapter's docstring notes that `file_search`, `checkpoint`, `handoff` and
`system_notice` are not conversation and are skipped; `reasoning` is skipped
because it is model thinking, not what the thread said. The `--match` guard is
what selects the thread: the same database holds every thread, and the token is
checked against human messages only, never tool output.

## Result

`coverage.status: supported`; 232 tool uses paired; 120 findings (A1 17,
A2 4, A3 40, A4 1, A5 17, A6 1, A9 10, A11 1, A12 4, A16 1, A18 10, A19 5).
The run grew between the first and second read, as expected on a live thread.

## Per-provider coverage

| Provider | Native id | Input | Output | Exit code | Notes |
|---|---|---|---|---|---|
| Codex | strong | yes | yes | yes | shell lines are reduced to their command; full output |
| ACP registry (subquadratic) | strong | JSON | JSON or object | no | a running item has no result and is not counted |
| Pi, Muse | via T3 only | what T3 records | what T3 records | unknown | no native reader yet; the T3 item is the transcript |

A provider that computes a tool argument inside a script may record no input
for that call; the call is still counted, and its input stays empty. Running
items are emitted without a result so they never count as successful calls.
