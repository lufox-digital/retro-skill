<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->

# Testing the opencode adapter against a real opencode 2.x

`skills/retro/scripts/opencode-transcript.py` reads two opencode schemas. Its unit tests build both from opencode's source schema. This page describes how to check the adapter against sessions that a real opencode 2.x wrote, without touching the opencode data already on the machine.

## Why isolation is mandatory

opencode 2.x migrates its database on first start: it copies every 1.x session into `session_v2` / `session_message` and adds tables to the existing file. Its default database is the same file 1.x uses, `~/.local/share/opencode/opencode.db`. Started without isolation, a 2.x test run migrates the real 1.x database in place.

2.x also runs a shared background server by default. `run --standalone` starts a private one for that call instead.

## Install 2.x without touching the installed 1.x

2.x is not published as `opencode-ai` on npm (that package still carries 1.x), and its GitHub tags have no releases. It ships as `@opencode/cli-<platform>`; the current version is at `https://opencode.ai/update/api/latest/cli/npm`.

```bash
O=/path/to/scratch/oc2; mkdir -p "$O" && cd "$O"
V=2.0.15
curl -fsSL -o cli.tgz "https://registry.npmjs.org/@opencode/cli-linux-x64/-/cli-linux-x64-$V.tgz"
want=$(curl -s "https://registry.npmjs.org/@opencode%2fcli-linux-x64/$V" | python3 -c "import json,sys; print(json.load(sys.stdin)['dist']['integrity'])")
got="sha512-$(openssl dgst -sha512 -binary cli.tgz | base64 -w0)"
[ "$want" = "$got" ] && tar -xzf cli.tgz   # binary: package/bin/opencode
```

## Run it isolated

A wrapper, saved as `$O/oc2.sh` and made executable, that redirects every path opencode uses:

```bash
#!/usr/bin/env bash
set -euo pipefail
O=/path/to/scratch/oc2
export HOME="$O/home"
export XDG_DATA_HOME="$O/home/.local/share" XDG_CONFIG_HOME="$O/home/.config"
export XDG_CACHE_HOME="$O/home/.cache" XDG_STATE_HOME="$O/home/.local/state"
export OPENCODE_DB="$O/home/.local/share/opencode/opencode.db"
mkdir -p "$XDG_DATA_HOME/opencode" "$XDG_CONFIG_HOME/opencode"
exec "$O/package/bin/opencode" "$@"
```

Check the isolation before the first session: `"$O/oc2.sh" debug paths db` must print the path under `$O`.

## Point it at a model

Any OpenAI-compatible endpoint works, for example a local LM Studio or Ollama. `$O/home/.config/opencode/opencode.jsonc`:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "providers": {
    "local": {
      "name": "Local",
      "env": ["LOCAL_API_KEY"],
      "package": "@opencode/ai/providers/openai-compatible",
      "settings": { "baseURL": "http://<host>:<port>/v1" },
      "models": { "<model-id>": { "name": "<model-id>" } }
    }
  }
}
```

A local server accepts any value for `LOCAL_API_KEY`. From WSL, a server running on the Windows host is usually reached at the default gateway (`ip route show default`), not at `localhost`.

## Produce sessions and render them

`--auto` lets the model run its tools without asking. The wrapper isolates only opencode's own data, so a shell command the model runs has your user's access to files, processes and the network. Run the test in a disposable container or VM with no host files mounted.

`RETRO` is the root of this repository's checkout. The model works in `$O/proj`, so the scripts are called by absolute path:

```bash
RETRO=/path/to/retro-skill
cd "$O/proj"
LOCAL_API_KEY=x "$O/oc2.sh" run --standalone --auto --model local/<model-id> \
  "Use your tools. Read app.py, edit it, run it, read it again."
DB="$O/home/.local/share/opencode/opencode.db"
sqlite3 "file:$DB?mode=ro" "select id from session_v2"
uv run "$RETRO/skills/retro/scripts/opencode-transcript.py" --db "$DB" --session <id> > "$O/session.jsonl"
uv run "$RETRO/skills/retro/scripts/detect-mechanical.py" --transcript-file "$O/session.jsonl"
```

`run --session <id> --fork "…"` creates a fork: its copied rows carry ids ending in `_<seq>`, and `session_v2.fork_session_id` names the parent. A prompt that reads a missing file produces a failed tool call (`state.error`, `content: []`).

## Test the migration on a copy

Never point 2.x at the real 1.x database. Copy it consistently with SQLite's backup, the source opened read-only, into a second isolated home `$M` (a copy of the wrapper with `O` replaced by `M`), and let 2.x open the copy:

```bash
M=/path/to/scratch/oc2-migration; mkdir -p "$M/home/.local/share/opencode"
sqlite3 "file:$HOME/.local/share/opencode/opencode.db?mode=ro" ".backup $M/home/.local/share/opencode/opencode.db"
```

After any 2.x start against the copy, every migrated session is in both schemas under one id, so `render()` reads it from V2 while `_render_legacy()` still reads the old rows. Comparing the two per session shows what the migration changed. Compare tool calls by id, not by position, because the migration drops some calls (subagent `task` calls) and shifts later positions. Record the real database's hash, size and mtime before the test and compare them afterwards. The copy holds the user's session contents: delete it when done.

## Skill calls (1.x and 2.x)

The `skill` tool takes `name` in 1.x (`packages/opencode/src/tool/skill.ts` at v1.19.6) and `id` in 2.x (`packages/core/src/tool/plugin/skill.ts` at v2.5.1). The adapter renames both to `skill`, the key that `detect-mechanical.py --since-command` reads. Each form was checked by rendering a real session and running the detector with the name of the skill it called:

| OpenCode | Date | Input key | Result |
|---|---|---|---|
| 2.4.2 | 2026-12-16 | `id` | the call is found, exit 0 |
| 1.18.23 | 2026-12-30 | `name` | the call is found, exit 0 |

A plugin can replace the `skill` tool. Five more sessions of OpenCode 1.18.23 hold a call of such a replacement, which takes `name` too. Four of the five calls are found. The fifth names its skill with a leading slash, `/typo3-conformance`, and `--since-command` does not match that form.

## Split message parts (OpenCode 2.4 and later)

From OpenCode 2.4 an assistant message keeps its text and tool blocks as `session_part` rows ordered by `ordinal` and leaves `data.content[]` empty. The table exists since 2.2.2; from 2.2.6 the `experimental.part_rows` setting turns the layout on, and from 2.4.0 it is on by default. The adapter reads the parts of each message in ordinal order and appends any inline content an older build wrote after the split, as `withParts` in opencode's `packages/core/src/session/history.ts` does, and it takes a part's type from the `type` column, as `decodePartRowSync` in the same file does. Reasoning parts are not rendered, and `--match` searches only the `text` and `tool` parts of assistant messages. The layout was checked against a real OpenCode 2.4.4 session on 2026-12-13; `tests/test_opencode_transcript.py` carries a redacted excerpt of it.
