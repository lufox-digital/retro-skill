#!/usr/bin/env -S uv run --script
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
#
# /// script
# requires-python = ">=3.11"
# dependencies = ["tree-sitter==0.26.0", "tree-sitter-bash==0.25.1"]
# ///
"""
derive-session-scope.py — the repositories, days and artefacts a session touched.

Front-end for gate 4 of `/retro done`. That gate is only as wide as the set it
sweeps: `git worktree list` in the wrong repository returns clean, and a ✅ that
measured nothing is worse than a ❌. Until now `references/done-mode.md` said
the repository list was "an input, not an output" because no command produced
it, so it came from what the agent remembered doing.

That is exactly where it fails. In the session that prompted this script the
agent named three repositories and reported the sweep clean; asked again it
found eight, two of them holding leftovers. This script, on the same
transcript, returned fifteen — and two of the seven nobody had looked at held
an orphaned branch and a dirty working tree. Every round was an honest
recollection and every round was short, because remembering is the wrong
instrument for a list that is written down, verbatim, in the transcript.

So this reads the transcript and emits the scope line. Every path a `git -C`,
a `cd`, a file write or a `--repo`/`-R` argument named, resolved to its
repository root, plus the days the session spans and the artefacts it created.

A subagent keeps its own transcript, `<session id>/subagents/agent-*.jsonl`
beside `<session id>.jsonl` (a Workflow's agents in `subagents/workflows/wf_*/`).
When `--transcript-file` is named by its session UUID, every one below that
directory is read with it; `transcripts` in the output lists the files read,
the main transcript first. collect-review-findings.py reads the same set.

Usage:
    derive-session-scope.py --transcript-file <session.jsonl> [--output-format text|json]
        [--gitlab-host <host>]

The output is a starting point that is complete where the transcript is: a
repository the session only ever reached through a tool with no path in its
input cannot appear here. Read the list, add what you know is missing, and
sweep that — the point is that nothing the transcript recorded is silently
dropped.
"""

from __future__ import annotations

import argparse
import functools
import itertools
import json
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote as unquote_url

# The tests load this script by path, so its directory is not on sys.path there.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sibling_loader import load_sibling
from utf8_stdio import use_utf8_output


def _load_sibling(filename: str):
    """A sibling script, loaded by path: its name is hyphenated like ours."""
    return load_sibling(__file__, filename)


_masking = _load_sibling("mask-secrets.py")
mask, squeeze = _masking.mask, _masking.squeeze
conversation_event = _load_sibling("transcript-results.py").conversation_event

try:
    import tree_sitter_bash
    from tree_sitter import Language, Parser
except ImportError:  # pragma: no cover - depends on how the script is started
    sys.exit(
        "derive-session-scope.py reads shell commands with tree-sitter-bash, which "
        "is not installed here. Run it with `uv run <path>/derive-session-scope.py` "
        "(the dependencies are declared in the script header)."
    )

BASH = Parser(Language(tree_sitter_bash.language()))

# `-R owner/repo`, `--repo owner/repo`. The directories a command works in
# (`git -C <path>`, `cd <path>`) and the release tags it names are read from
# the parse tree, in `_command_scope`.
FORGE_RE = re.compile(
    r"(?:-R|--repo)[\s=]['\"]?(?P<scheme>https?://)?"
    r"(?P<slug>[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)+)['\"]?"
)
# A release tag, as a whole argument of `git tag` or `git push`.
RELEASE_TAG_RE = re.compile(r"v?\d+\.\d+\.\d+")
# Commands that run the command after their own options: `sudo git -C …`.
COMMAND_WRAPPERS = frozenset(
    {"sudo", "env", "command", "exec", "nice", "nohup", "timeout", "time"}
)
# Options of git itself that take the next word as their value.
GIT_VALUE_OPTIONS = frozenset({"-c", "--git-dir", "--work-tree", "--namespace"})
# Options of `git tag` / `git push` that take the next word as their value:
# `-m 1.2.3` is a message, not a tag.
TAG_VALUE_OPTIONS = frozenset(
    {"-m", "-F", "-u", "--message", "--file", "--local-user", "--cleanup"}
)
PUSH_VALUE_OPTIONS = frozenset(
    {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
)
# A `git tag` or `git push` with one of these deletes, lists or checks a tag.
NOT_A_RELEASE = frozenset({"-d", "--delete", "-l", "--list", "-v", "--verify"})
# A shell given its program as a string: `bash -lc 'cd /r && git status'`.
SHELLS = frozenset({"bash", "sh", "zsh"})

GITHUB_HOST = "github.com"
# Public forges a `-R` value can name without a scheme; any other dotted
# first segment is a GitLab group (`some.group/sub/proj`).
PUBLIC_FORGE_HOSTS = frozenset(["gitlab.com", "bitbucket.org", "codeberg.org"])

# Pull requests, merge requests and issues, by URL. A GitLab project path may
# be nested (`group/sub/project`), and the `/-/` separator is what marks it.
# GitLab prints a new issue as a work item (`/-/work_items/N`); its issue API
# answers for the same number.
GITHUB_URL_RE = re.compile(
    r"https://github\.com/(?P<project>[\w.-]+/[\w.-]+)/(?P<kind>pull|issues)/(?P<number>\d+)"
)
GITLAB_URL_RE = re.compile(
    r"https://(?P<host>(?!github\.com)[\w.-]+\.[a-z]{2,})/"
    r"(?P<project>[\w.-]+(?:/[\w.-]+)+)/-/(?P<kind>merge_requests|issues|work_items)/"
    r"(?P<number>\d+)"
)
# A command that may write to a PR/MR/issue: a gh/glab subcommand, or a REST
# call through `gh api` / `glab api` with a write method or body fields. The
# command only says a write may have happened; what it wrote to is read from
# its output (see `_forge_write_artefacts`).
FORGE_WRITE_RE = re.compile(
    r"\b(?P<cli>gh|glab)\s+(?P<noun>pr|mr|issue)\s+"
    r"(?P<verb>create|edit|update|comment|note|merge|ready|review|close|reopen|approve"
    r"|rebase|delete)\b"
)
# gh writes whose own report is a status line (`✓ Pull request o/r#5 is
# marked as "ready for review"`, `✓ Merged pull request #5 (…)`), never a URL
# alone on a line, which is what `gh pr create` prints. Measured over the 130
# successful single-write calls of these verbs in session e72080f1
# (2026-10-18): none printed a URL alone on a line. `review` is left out:
# `--comment` and `--request-changes` report with `-`/`+`, not a status line.
STATUS_REPORT_VERBS = frozenset({"ready", "merge"})
API_WRITE_RE = re.compile(
    r"\b(?P<cli>gh|glab)\s+api\b[^\n;|&]*?"
    r"(?:(?:-X|--method)[\s=]*(?:POST|PATCH|PUT|DELETE)\b"
    r"|\s(?:-f|-F|--field|--raw-field|--input)[\s=])"
)
# How a CLI names its target when it prints no URL: `owner/repo#12` (gh),
# `group/project!12` (a glab MR), or a bare `#12` / `!12`.
SLUG_REF_RE = re.compile(
    r"(?<![\w/.-])(?P<project>[\w.-]+(?:/[\w.-]+)+)(?P<sep>[#!])(?P<number>\d+)\b"
)
# gh and glab send a request with fields as POST unless told otherwise; an
# explicit GET, and a GraphQL call that is not a mutation, only read.
EXPLICIT_GET_RE = re.compile(r"(?:-X|--method)[\s=]*GET\b")
# The endpoint of a REST write names its target on its own: repository and
# number are in the path, not in any text the call carries.
GH_API_PATH_RE = re.compile(
    r"\brepos/(?P<project>[\w.-]+/[\w.-]+)/(?P<kind>pulls|issues)/(?P<number>\d+)\b"
)
GLAB_API_PATH_RE = re.compile(
    r"\bprojects/(?P<project>[\w.-]*%2F[\w.%-]+)/(?P<kind>merge_requests|issues)/"
    r"(?P<number>\d+)\b",
    re.IGNORECASE,
)
# GitLab also takes the numeric project id. It names the project only to the
# forge, so the caller has to ask for the path.
GLAB_API_ID_PATH_RE = re.compile(
    r"\bprojects/(?P<project>\d+)/(?P<kind>merge_requests|issues)/(?P<number>\d+)(?![\w$])",
    re.IGNORECASE,
)
# A REST path about a PR, MR or issue that the literal patterns cannot read —
# a variable (`repos/$R/pulls/29`), a placeholder, a comment id, a create.
PR_ENDPOINT_RE = re.compile(r"/(?:pulls|issues|merge_requests)\b")
HOSTNAME_RE = re.compile(r"--hostname[\s=](?P<host>[\w.-]+)")
# Every place where a command names the host of a glab call: the environment,
# the option, or a full URL as endpoint.
HOST_MENTION_RE = re.compile(
    r"(?:\b(?:GITLAB|GL)_HOST=|--hostname[\s=])[\"']?(?:https?://)?(?P<value>[^\s;&|\"']*)"
    r"|https?://(?P<url>[^/\s]+)/api/v4/projects/"
)
# A call the harness refused never ran: its result is the refusal. Bash marks
# it `is_error` without the `Exit code N` a command that ran and failed gets.
DENIED_PREFIX = "PreToolUse:"
EXIT_CODE_RE = re.compile(r"Exit code \d+")
# Output that says a write did not happen, although the exit code (behind a
# pipe or `; echo`) says nothing: an HTTP error (glab: `422 {message: …}`),
# a GraphQL error, a refusal, or a background run whose output is not in the
# result at all (a Bash call sent or moved to the background, a Monitor).
# `… && echo ok || echo failed`: the call names its own failure message.
# Read from the write onward: quoted arguments (whole, so a `;` in a body
# does not end the write) and redirections (`>/dev/null 2>&1`) may stand
# between the write and its `&&`, another command may not.
ECHO_BRANCHES_RE = re.compile(
    r"(?:\"[^\"\n]*\"|'[^'\n]*'|[^\n;|&\"']|&(?!&))*&&\s*echo(?:\s+-[neE]+)*\s+"
    r"(?P<ok>\"[^\"\n]*\"|'[^'\n]*'|(?:>&|[^;|&\n])+?)"
    r"\s*\|\|\s*\{?\s*echo(?:\s+-[neE]+)*\s+"
    r"(?P<fail>\"[^\"\n]*\"|'[^'\n]*'|(?:>&|[^;|&\n}])+)"
)
# A message's own redirection (`echo failed >&2`) is not part of its text.
ECHO_REDIRECT_RE = re.compile(r"\s*\d*>&?\s*\S+$")
REPORTED_FAILURE_RE = re.compile(
    r"HTTP [45]\d\d|: [45]\d\d \{message|\"status\":\"[45]\d\d\"|\}gh: "
    r"|(?:^|: )GraphQL: "
    r"|^\s*(?:[xX✗]\s|gh: |failed to |Cannot perform)",
    re.MULTILINE,
)
BACKGROUND_RE = re.compile(
    r"Command running in background|moved to the background|^Monitor started \(",
    re.MULTILINE,
)
FAILED_OUTPUT_RE = re.compile(
    f"{REPORTED_FAILURE_RE.pattern}|{BACKGROUND_RE.pattern}", re.MULTILINE
)


# An MCP tool that fails often returns its error as ordinary text with
# is_error unset: "Error: 404 not found", "Issue does not exist".
TOOL_ERROR_TEXT_RE = re.compile(
    r"^\s*(?:error|failed|failure|denied|forbidden|unauthori[sz]ed)\b"
    r"|\b(?:not found|does not exist|permission denied)\b",
    re.IGNORECASE | re.MULTILINE,
)
# A REST endpoint held in a variable: `gh api -X POST "$R/123/replies"`.
VARIABLE_ENDPOINT_RE = re.compile(r"\bapi\b(?:\s+-\S+(?:\s+[^-\s]\S*)?)*\s+[\"']?\$")
REST_KIND_RE = re.compile(
    r"/(?P<kind>pulls|issues|merge_requests)(?:/(?P<number>\d+))?\b"
)
# A line that reports what a write did: a CLI status line (`✓ …`, `! …`,
# `- Creating issue in …`). A URL alone on its line counts too. A link inside
# a PR body, a JSON answer or an error message stands in running text.
STATUS_LINE_RE = re.compile(r"\s*(?:[✓✔!]\s|-\s+(?:Creating|Updating)\b)")
HTML_URL_LINE_RE = re.compile(r'\s*"(?:html_url|web_url)"\s*:\s*"(?P<url>[^"]+)"')
CLOSED_HEREDOC_RE = re.compile(
    r"<<-?\s*\\?(['\"]?)(?P<tag>[\w-]+)\1[^\n]*\n(?P<body>.*?)\n[ \t]*(?P=tag)[ \t]*(?=\n|$)",
    re.DOTALL,
)
GH_API_CREATE_RE = re.compile(
    r"\brepos/(?P<project>[\w.-]+/[\w.-]+)/(?P<kind>pulls|issues)(?![\w/])"
)
GLAB_API_CREATE_RE = re.compile(
    r"\bprojects/(?P<project>[\w.-]*%2F[\w.%-]+|\d+|\$\{?\w+\}?)/"
    r"(?P<kind>merge_requests|issues)(?![\w/])",
    re.IGNORECASE,
)
BARE_REF_RE = re.compile(r"(?<![\w/&])(?P<sep>[#!])(?P<number>\d+)\b")
# git-workflow's merge wrapper: `pr-merge.sh -R owner/repo N`. It reports every
# write on a line of its own — `pr-merge: o/r#N merged (…)`, `… queued (…)`,
# `pr-merge: posted Self-review attestation for <sha> on o/r#N`; `not merging`,
# `failed` and `dry-run` mean nothing was written.
PR_MERGE_WRAPPER_RE = re.compile(r"\bpr-merge\.sh\b")
# Programs that run a program named among their arguments: `bash x.sh`,
# `timeout 60 bash x.sh`, `env -u A x.sh`. A path to `pr-merge.sh` as an
# argument of any other command (`git add …/pr-merge.sh`, `sha256sum …`,
# `cp … …/pr-merge.sh`) is not a run.
RUNNER_PROGRAMS = frozenset(
    {
        "bash",
        "sh",
        "zsh",
        "timeout",
        "env",
        "nohup",
        "nice",
        "exec",
        "command",
        "time",
        "sudo",
        "xargs",
    }
)
# Options under which `pr-merge.sh` writes nothing.
PR_MERGE_NO_WRITE_OPTIONS = frozenset({"--dry-run", "--version", "--help"})
PR_MERGE_REPORT_RE = re.compile(
    r"^pr-merge: (?:posted Self-review attestation for \S+ on )?"
    r"(?P<project>[\w.-]+/[\w.-]+)#(?P<number>\d+)(?: merged| queued|$)",
    re.MULTILINE,
)
PR_MERGE_NO_WRITE_RE = re.compile(
    r"^pr-merge: (?:not merging|dry-run|.*#\d+ failed)", re.MULTILINE
)
# Lines of the wrapper and of the `pr-status.sh` it calls. They can name a PR
# without saying what was written: `pr-merge: waiting on o/r#N — …`,
# `pr-status: could not read the gate for o/r#N; …`.
PR_MERGE_LINE_STARTS = ("pr-merge: ", "pr-status: ")
# `--retarget-stacked` writes to other PRs than the one the run is given.
PR_MERGE_RETARGET_RE = re.compile(r"^pr-merge: retargeted ", re.MULTILINE)
PR_MERGE_VALUE_OPTIONS = frozenset({"-R", "--repo", "--interval", "--max-wait"})
# A heredoc the same call runs: fed to an interpreter (`python3 - <<'PY'`), or
# written to a file (`cat > x.sh <<'EOF'`) that the call then executes.
# A shell runs every line; another interpreter runs a command only through a
# process call. `bump.sh <<` is a file name, not the interpreter `sh`.
INTERPRETER_HEREDOC_RE = re.compile(
    r"(?<![\w.-])(?:(?P<shell>bash|sh|zsh)|python3?|node|ruby|perl)(?![\w.-])"
    r"[^\n|;&]*(?=<<)"
)
SPAWN_RE = re.compile(
    r"\b(?:subprocess|os\.(?:system|popen|exec\w*)|child_process|execSync"
    r"|spawnSync|Open3|system\s*\(|exec\s*\()"
)
# `! Pull request o/r#5 is already queued`: the write found nothing to do.
ALREADY_RE = re.compile(r"^\s*!\s.*?[#!](?P<number>\d+)\b.*\balready\b", re.MULTILINE)
HEREDOC_FILE_RE = re.compile(
    r"\bcat\s*>>?\s*(?P<file>[^\s>]\S*)[^\n]*<<"
    r"|\bcat\s*<<-?\s*\S+\s*>>?\s*(?P<after>\S+)"
    r"|\btee\s+(?:-a\s+)?(?P<tee>[^\s-]\S*)[^\n]*<<"
    r"|<<[^\n]*\|\s*tee\s+(?:-a\s+)?(?P<pipe>[^\s-]\S*)"
)
# A file that is a program: a script suffix, no suffix, or a `#!` line.
SCRIPT_SUFFIXES = (".sh", ".bash", ".zsh", ".py", ".js", ".mjs", ".rb", ".pl")
# A shell or an interpreter given its program inline: `bash -lc '…'`,
# `python3 -c '…'`, `node -e '…'`.
# An option word is `-x` or `--long`, one way only: an ambiguous token
# backtracks exponentially over a run of options. Only the options that take
# a value (`-o pipefail`, `-O extglob`, `--rcfile /tmp/rc`, `--init-file x`)
# are followed by one, a word without a leading dash; so `grep bash -i src -c`
# runs no program. `sort -o sh -o out -c f` still matches: it errs towards
# unresolved.
INLINE_PROGRAM_RE = re.compile(
    r"(?<![\w.-])(?:(?P<shell>bash|sh|zsh)\s+(?:(?:-[oO]|--rcfile|--init-file)\s+[^\s-]\S*\s+|-(?:-[\w-]+|\w+)\s+)*-[a-z]*c[a-z]*"
    r"|python3?\s+(?:-\w+\s+)*-c"
    r"|(?:node|ruby|perl)\s+(?:-\w+\s+)*-[a-z]*e[a-z]*)\s"
)
# A GraphQL write on a review thread names the thread by its node id only
# (`resolveReviewThread(input:{threadId:"PRRT_…"})`); the pull request it
# belongs to is in no text the call carries. The ids are kept so the collector
# can ask the forge — never matched to a PR by what else the session touched.
REVIEW_THREAD_MUTATION_RE = re.compile(
    r"\b(?:resolveReviewThread|unresolveReviewThread|addPullRequestReviewThreadReply)\b"
)
REVIEW_THREAD_ID_RE = re.compile(r"(?<![\w-])PRRT_[A-Za-z0-9_-]+")
# `for t in PRRT_a PRRT_b; do gh api graphql … $t …`: the list a loop variable
# takes its values from.
FOR_LIST_RE = re.compile(r"\bfor\s+(?P<var>\w+)\s+in\s+(?P<list>[^;\n]*)")
# A call in list form, as a script spells it: `subprocess.run(["gh", "pr", …])`.
LIST_CALL_RE = re.compile(r"""\[\s*["'](?:gh|glab)["'][^\]]*\]""")
# MCP tools that write to a PR or issue; their input names owner/repo/number.
MCP_WRITE_RE = re.compile(
    r"github__(?:create_pull_request|update_pull_request|merge_pull_request|"
    r"pull_request_review_write|add_reply_to_pull_request_comment|"
    r"add_comment_to_pending_review|issue_write|add_issue_comment|request_copilot_review"
    r"|sub_issue_write|assign_copilot_to_issue)"
)
# Key-shaped arguments are only reference candidates, never tracker identities.
# Exclude common standards to reduce noise, not to infer a provider by exclusion.
# The set includes jira-integration's NON_JIRA_KEY_PREFIXES (3.34.0): SPDX
# licence ids with a version (`GPL-3` from `GPL-3.0-or-later`), MD5 and the
# documentation placeholders PROJ-/EXAMPLE-. BSD stays: it is a real project key.
TICKET_RE = re.compile(r"\b(?P<key>[A-Z][A-Z0-9]{1,9}-\d+)\b")
NOT_A_TICKET_PREFIX = frozenset(
    {
        "MD5",
        "PROJ",
        "EXAMPLE",
        "GPL",
        "AGPL",
        "LGPL",
        "MPL",
        "EPL",
        "EUPL",
        "CDDL",
        "BSL",
        "BUSL",
        "CVE",
        "CWE",
        "GHSA",
        "UTF",
        "SHA",
        "ISO",
        "RFC",
        "TLS",
        "SSL",
        "HTTP",
        "PSR",
        "PEP",
        "ECMA",
        "WCAG",
        "OWASP",
        "ASD",
        "STE100",
        "X509",
        "AES",
    }
)
QUOTED_RE = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")


def unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def repo_root(path: Path) -> Path | None:
    """The repository a path belongs to, or None.

    Resolved with git rather than by looking for a `.git` entry: `~/p` uses
    bare repositories with worktrees, where a worktree holds a `.git` FILE
    pointing elsewhere and the naive check misses every one of them.

    A path with no work tree still names a repository in that layout: the
    bare repository itself (`<project>/.bare`), the project directory beside
    it, and a worktree removed after its branch merged — whose files the
    transcript still names while the directory is gone. Each resolves to the
    bare repository, where `git worktree list` answers for all of them;
    otherwise a session that ends with a clean merge sweeps nothing. The
    `.bare` is looked for in every directory above the path, not only the
    nearest one that still exists: a worktree of a branch with a slash
    (`fix/x`) lives in `<project>/fix/x`, and removing it leaves the empty
    `fix/` behind. The `.bare` is asked first: a project directory that sits
    inside another work tree would otherwise answer with that outer one; only
    a work tree below the project directory — a live worktree — answers.
    """
    probe = path if path.is_dir() else path.parent
    while not probe.is_dir() and probe != probe.parent:
        probe = probe.parent
    if not probe.is_dir():
        return None
    top = _git_path(probe, "--show-toplevel")
    project = _bare_project(probe)
    if project is not None:
        if top is not None and project.resolve() in top.resolve().parents:
            return top
        return (project / ".bare").resolve()
    if top is not None:
        return top
    if _git_path(probe, "--is-bare-repository") == Path("true"):
        return _git_path(probe, "--path-format=absolute", "--git-dir")
    return None


def _bare_project(directory: Path) -> Path | None:
    """The nearest directory at or above `directory` that holds a bare
    repository named `.bare`, or None."""
    for candidate in (directory, *directory.parents):
        bare = candidate / ".bare"
        if bare.is_dir() and _git_path(bare, "--is-bare-repository") == Path("true"):
            return candidate
    return None


# Variables that choose the repository ahead of `-C`: set by a git hook or by
# the caller's shell, they would make every probe answer for that repository.
GIT_LOCATION_VARS = frozenset(
    {
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_COMMON_DIR",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
    }
)


def _git_path(directory: Path, *query: str) -> Path | None:
    """One `git rev-parse` answer for a directory, or None."""
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCATION_VARS}
    try:
        out = subprocess.run(
            ["git", "-C", str(directory), "rev-parse", *query],
            capture_output=True,
            encoding="utf-8",
            errors="surrogateescape",  # a path can hold bytes that are no UTF-8
            timeout=10,
            check=False,  # a non-repository path is an ordinary answer here
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    answer = out.stdout.strip()
    return Path(answer) if out.returncode == 0 and answer else None


def iter_events(path: Path):
    # `.resolve()` before opening: the path arrives as a CLI argument an agent
    # composed, and canonicalising it collapses any `..` segment rather than
    # following it. The file itself is deliberately unbounded - the opencode
    # adapter writes its transcript to stdout, so a legitimate one lives
    # wherever the operator redirected it.
    with path.resolve().open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            # A line that is valid JSON but not an object (`[1, 2]`, `null`)
            # is no event; every reader below calls `.get` on one.
            if not isinstance(event, dict):
                continue
            # Claude Code's API request logs replay earlier messages, tool
            # calls included; read as conversation they repeat every call.
            if _is_request_log(event):
                continue
            yield conversation_event(event)


#: Event types that log what the harness sent to the API, not the conversation.
REQUEST_LOG_TYPES = frozenset({"api-request", "api-request-blob"})


def _is_request_log(ev: dict) -> bool:
    # `type` can be any JSON value; an unhashable one is simply not a log type.
    kind = ev.get("type")
    return isinstance(kind, str) and kind in REQUEST_LOG_TYPES


def _message(event: dict[str, Any]) -> dict[str, Any]:
    """The event's message, or {} when it is missing, null or not an object."""
    message = event.get("message")
    return message if isinstance(message, dict) else {}


def _tool_inputs(event: dict[str, Any]):
    """Every tool_use input in one transcript event."""
    content = _message(event).get("content")
    for block in content if isinstance(content, list) else []:
        if isinstance(block, dict) and block.get("type") == "tool_use":
            payload = block.get("input") or {}
            if isinstance(payload, dict):
                yield payload


def _absolute_paths(payload: dict[str, Any]) -> set[str]:
    """The absolute paths a tool input names under its path-ish keys."""
    found = set()
    for key in ("file_path", "notebook_path", "path"):
        value = payload.get(key)
        if isinstance(value, str) and value.startswith("/"):
            found.add(value)
    return found


def _day_of(event: dict[str, Any]) -> str | None:
    stamp = event.get("timestamp")
    return stamp[:10] if isinstance(stamp, str) and len(stamp) >= 10 else None


def _read_transcript(
    transcript: Path,
) -> tuple[list[tuple[str, str | None]], set[str], set[str]]:
    """The Bash commands with the directory each ran in, the absolute file
    paths, and the days.

    Claude Code stamps every event with the session's working directory at
    that moment (`cwd`), and it follows the `cd`s of earlier calls. A command
    from a transcript without it — an opencode rendering, an old or hand-made
    one — has no directory, and its relative paths stay unresolved."""
    commands: list[tuple[str, str | None]] = []
    file_paths: set[str] = set()
    days: set[str] = set()
    for event in iter_events(transcript):
        day = _day_of(event)
        if day:
            days.add(day)
        cwd = event.get("cwd")
        cwd = cwd if isinstance(cwd, str) and cwd.startswith("/") else None
        for payload in _tool_inputs(event):
            command = payload.get("command")
            if isinstance(command, str):
                commands.append((command, cwd))
            file_paths |= _absolute_paths(payload)
    return commands, file_paths, days


def _word(shell: _Shell, node) -> str:
    """A command word as written, without its surrounding quotes."""
    return unquote(
        shell.source[shell._char[node.start_byte] : shell._char[node.end_byte]]
    )


def _within(base: str | None, raw: str) -> str:
    """`raw` as an absolute path when it can be one without guessing: as
    written when absolute, joined to `base` when relative and `base` is known.
    Otherwise `raw` itself, which `_resolve_roots` lists as unresolved."""
    if "$" in raw or "`" in raw or raw.startswith("~"):
        return raw
    if raw.startswith("/"):
        return os.path.normpath(raw)
    return os.path.normpath(os.path.join(base, raw)) if base else raw


def _release_tags(args: list[str], value_options: frozenset[str]) -> set[str]:
    """The release tags among a `git tag` / `git push` command's arguments."""
    if NOT_A_RELEASE.intersection(args):
        return set()
    tags, skip = set(), False
    for arg in args:
        if skip:
            skip = False
        elif arg in value_options:
            skip = True
        elif RELEASE_TAG_RE.fullmatch(arg):
            tags.add(arg)
    return tags


def _git_scope(words: list[str], base: str | None) -> tuple[list[str], set[str]]:
    """The `-C` directories and release tags of one git command's words
    (`words[0]` is git). Each `-C` is relative to the one before it."""
    paths: list[str] = []
    index = 1
    while index < len(words) and words[index].startswith("-"):
        option = words[index]
        if option == "-C" and index + 1 < len(words):
            target = _within(base, words[index + 1])
            paths.append(target)
            base = target if target.startswith("/") else None
            index += 2
        elif option in GIT_VALUE_OPTIONS:
            index += 2
        else:
            index += 1
    if index >= len(words):
        return paths, set()
    subcommand, args = words[index], words[index + 1 :]
    if subcommand == "tag":
        return paths, _release_tags(args, TAG_VALUE_OPTIONS)
    if subcommand == "push":
        return paths, _release_tags(args, PUSH_VALUE_OPTIONS)
    return paths, set()


def _command_scope(command: str, cwd: str | None) -> tuple[list[str], set[str]]:
    """The directories one Bash command worked in and the release tags it named.

    Read from the parse tree, so a `cd` on the second line counts as much as
    one after `&&`, and a quoted message is not a command. A relative path is
    joined to the directory the command started in (`cwd`) or, after a `cd`
    earlier in the same command, to that `cd`'s target; with neither known it
    is returned as written and stays unresolved — never joined to the
    directory this script runs in. The commands are followed in the order
    they are written; a `cd` inside `( … )` or `$( … )` is taken as if it
    changed the directory for the rest, since which of them ran is not in the
    transcript. A shell given its program as a string (`bash -c '…'`) is
    read the same way.

    Any other text — a quoted string, a heredoc body — may still be a
    command that runs: `G="git -C /p/.bare"; $G fetch`, a script written by
    `cat > x.sh <<EOF` and run after, `tmux-run.py "cd /p && make"`. Its
    absolute paths are candidates too; its relative paths and tags are not,
    since neither its directory nor whether it ran is known. That recall
    costs some noise from quoted examples and remote `ssh host 'cd /srv/x'`
    paths, which land in `unresolved_paths` when nothing local is there."""
    return _shell_scope(_shell(command), cwd, 0)


def _simple_commands(shell: _Shell, node) -> list[list[Any]]:
    """The word nodes of one `command` node, a list per simple command. The
    grammar glues the lines after `a | b || c` into one command node (see
    `_Shell.misparsed`); a newline between two words starts the next one."""
    nodes = [node.child_by_field_name("name")]
    nodes += node.children_by_field_name("argument")
    groups: list[list[Any]] = []
    for word in (n for n in nodes if n is not None):
        gap = shell._data[groups[-1][-1].end_byte : word.start_byte] if groups else b""
        if not groups or (b"\n" in gap and b"\\\n" not in gap):
            groups.append([word])
        else:
            groups[-1].append(word)
    return groups


# How deep text inside text is read again as a command.
MAX_TEXT_DEPTH = 3
TEXT_SCOPE_NODES = frozenset(["string", "raw_string", "heredoc_body"])
MAY_NAME_A_DIRECTORY_RE = re.compile(r"\b(?:git|cd|pushd)\b")


def _text_scope(shell: _Shell, node, depth: int) -> list[str]:
    """The absolute paths of a text node read again as a command, when it is
    not too deep and may name a directory."""
    text = _word(shell, node)
    if depth >= MAX_TEXT_DEPTH or not MAY_NAME_A_DIRECTORY_RE.search(text):
        return []
    found, _tags = _shell_scope(_Shell(text), None, depth + 1)
    return [p for p in found if p.startswith("/")]


def _unwrapped(
    group: list[Any], words: list[str]
) -> tuple[list[Any], list[str], str] | None:
    """(word nodes, words, head) of one simple command with a leading wrapper
    peeled off: `sudo -u me git …` starts at git, cd or ssh. None when a
    wrapper wraps none of them."""
    head = os.path.basename(words[0])
    if head not in COMMAND_WRAPPERS:
        return group, words, head
    starts = [i for i, w in enumerate(words) if w in ("git", "cd", "ssh")]
    if not starts:
        return None
    return group[starts[0] :], words[starts[0] :], words[starts[0]]


def _cd_step(words: list[str], base: str | None) -> tuple[list[str], str | None]:
    """(paths named, base after it) of one `cd` / `pushd`."""
    targets = [w for w in words[1:] if not w.startswith("-")]
    if not targets:
        return [], None  # `cd` (home) or `cd -` (the previous directory)
    target = _within(base, targets[0])
    return [target], target if target.startswith("/") else None


def _shell_program(shell: _Shell, group: list[Any]):
    """The program string node of a shell given one with `-c`, or None."""
    for flag, program in itertools.pairwise(group[1:]):
        text = _word(shell, flag)
        if (
            text.startswith("-")
            and not text.startswith("--")
            and "c" in text
            and program.type in ("raw_string", "string")
        ):
            return program
    return None


# `$W`, `${W}` and the `$W` of `$W/sub`: the variable forms a path word takes.
# re.ASCII keeps `\w` to the ASCII letters, digits and `_` a bash name allows.
VARIABLE_RE = re.compile(r"\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))", re.ASCII)


def _expanded(word: str, variables: dict[str, str | None]) -> str:
    """`word` with every variable this command assigned a known path replaced
    by that path; anything else keeps its `$` and stays unresolved."""

    def value(match: re.Match[str]) -> str:
        known = variables.get(match.group(1) or match.group(2))
        return known if known is not None else match.group(0)

    return VARIABLE_RE.sub(value, word)


def _word_value(shell: _Shell, node, variables: dict[str, str | None]) -> str:
    """A word as bash reads it: known variables expanded, except inside
    single quotes, where `$W` is the literal text `$W`."""
    if node.type == "raw_string":
        return _word(shell, node)
    if node.type == "concatenation":
        return "".join(_word_value(shell, part, variables) for part in node.children)
    return _expanded(_word(shell, node), variables)


def _assignment(shell: _Shell, node, variables: dict[str, str | None]) -> None:
    """Record `W=/path` (or `export W=/path`) for the words that follow it.

    The value is kept as written: a relative one is joined to the directory
    current where `$W` is used, as bash does. A prefix assignment
    (`W=/x git …`) applies to its own command only and is skipped. A value
    still holding a variable or a command makes the name unknown, so an older
    value is not reused."""
    name, value = node.child_by_field_name("name"), node.child_by_field_name("value")
    if name is None or (node.parent is not None and node.parent.type == "command"):
        return
    raw = _word_value(shell, value, variables) if value is not None else ""
    known = raw and "$" not in raw and "`" not in raw
    variables[_word(shell, name)] = raw if known else None


def _track_variable(shell: _Shell, node, variables: dict[str, str | None]) -> None:
    """Apply one assignment or `unset` to the variables in force. tree-sitter-bash
    gives `unset` a node of its own (`unset_command`), not a `command`."""
    if node.type == "variable_assignment":
        _assignment(shell, node, variables)
        return
    for name in node.children:
        if name.type == "variable_name":
            variables[_word(shell, name)] = None


def _group_scope(
    shell: _Shell,
    group: list[Any],
    base: str | None,
    depth: int,
    programs: set[tuple[int, int]],
    variables: dict[str, str | None],
) -> tuple[list[str], set[str], str | None]:
    """(paths, tags, base after it) of one simple command. A `bash -c`
    program read here is recorded in `programs`, so the text walk skips it."""
    words = [_word_value(shell, w, variables) for w in group]
    unwrapped = _unwrapped(group, words)
    if unwrapped is None:
        return [], set(), base
    group, words, head = unwrapped
    if head in ("cd", "pushd"):
        found, base = _cd_step(words, base)
        return found, set(), base
    if head == "git":
        found, named = _git_scope(words, base)
        return found, named, base
    if head in SHELLS:
        program = _shell_program(shell, group)
        if program is not None:
            programs.add((program.start_byte, program.end_byte))
            found, named = _shell_scope(_Shell(_word(shell, program)), base, depth)
            return found, named, base
    return [], set(), base


SUBSHELL_NODES = frozenset(["subshell", "command_substitution", "process_substitution"])


def _leave_scopes(
    node,
    scopes: list[tuple[int, dict[str, str | None]]],
    variables: dict[str, str | None],
) -> dict[str, str | None]:
    """The variables in force at `node`: each subshell the walk has left since
    the last node gives back the map from before it."""
    while scopes and node.start_byte >= scopes[-1][0]:
        variables = scopes.pop()[1]
    return variables


def _shell_scope(
    shell: _Shell, cwd: str | None, depth: int
) -> tuple[list[str], set[str]]:
    base = cwd
    paths: list[str] = []
    tags: set[str] = set()
    programs: set[tuple[int, int]] = set()  # `bash -c` strings, read as programs
    variables: dict[str, str | None] = {}  # `W=/path` assigned earlier in the command
    # Variables set inside `( … )` or `$( … )` are gone when it ends.
    scopes: list[tuple[int, dict[str, str | None]]] = []
    for node in shell._walk():
        variables = _leave_scopes(node, scopes, variables)
        if node.type in SUBSHELL_NODES:
            scopes.append((node.end_byte, dict(variables)))
        if node.type in TEXT_SCOPE_NODES:
            if (node.start_byte, node.end_byte) not in programs:
                paths += _text_scope(shell, node, depth)
        elif node.type in ("variable_assignment", "unset_command"):
            _track_variable(shell, node, variables)
        elif node.type == "command":
            for group in _simple_commands(shell, node):
                found, named, base = _group_scope(
                    shell, group, base, depth, programs, variables
                )
                paths += found
                tags |= named
    return paths, tags


def _scan_commands(
    commands: list[tuple[str, str | None]],
) -> tuple[set[str], set[str], set[str]]:
    """Candidate paths, forge slugs and release tags named on command lines."""
    candidates: set[str] = set()
    forges: set[str] = set()
    tags: set[str] = set()
    for command, cwd in commands:
        paths, named = _command_scope(command, cwd)
        candidates.update(paths)
        tags |= named
        for match in FORGE_RE.finditer(command):
            forges.add(match.group("slug"))
    return candidates, forges, tags


def _resolve_roots(candidates: set[str]) -> tuple[set[str], set[str]]:
    """Split candidate paths into repository roots and what stayed unresolved."""
    roots: set[str] = set()
    unresolved: set[str] = set()
    for raw in candidates:
        # A path built from a shell variable, or a relative path whose base
        # the transcript does not name, cannot be resolved without running the
        # shell, and guessing at it would put a wrong repository in the scope
        # line, which is worse than a short one. It is listed, not dropped.
        if "$" in raw or "`" in raw or not raw.startswith("/"):
            unresolved.add(raw)
            continue
        root = repo_root(Path(raw))
        if root is not None:
            roots.add(str(root))
        else:
            unresolved.add(raw)
    return roots, unresolved


ORIGIN_RANK = {"mentioned": 0, "acted": 1, "created": 2}


def artefact(host: str, project: str, kind: str, number: int) -> dict[str, Any]:
    """One PR/MR/issue, keyed by its canonical URL."""
    kind = {
        "pull": "pull",
        "issues": "issue",
        "work_items": "issue",
        "merge_requests": "merge_request",
    }.get(kind, kind)
    if host == GITHUB_HOST:
        path = "pull" if kind == "pull" else "issues"
        url = f"https://{GITHUB_HOST}/{project}/{path}/{number}"
    else:
        path = "merge_requests" if kind == "merge_request" else "issues"
        url = f"https://{host}/{project}/-/{path}/{number}"
    return {
        "forge": "github" if host == GITHUB_HOST else "gitlab",
        "host": host,
        "project": project,
        "kind": kind,
        "number": number,
        "url": url,
    }


def artefacts_in_text(text: str) -> list[dict[str, Any]]:
    found = [
        artefact(GITHUB_HOST, m["project"], m["kind"], int(m["number"]))
        for m in GITHUB_URL_RE.finditer(text)
    ]
    found += [
        artefact(m["host"], m["project"], m["kind"], int(m["number"]))
        for m in GITLAB_URL_RE.finditer(text)
    ]
    return found


def _with_origin(found: list[dict[str, Any]], origin: str) -> list[dict[str, Any]]:
    return [dict(a, origin=origin) for a in found]


def _tokens(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError:  # an unbalanced quote: fall back to plain words
        return text.split()


def _kind(cli: str, noun: str, sep: str) -> str:
    if cli == "glab":
        return "merge_request" if sep == "!" or noun == "mr" else "issue"
    # gh says `owner/repo#12` for both; the subcommand tells them apart. A REST
    # call on `issues/N` may address a PR — the collector reads it as one then.
    return "pull" if noun == "pr" else "issue"


def refused(result: str, is_error: bool) -> bool:
    """A call the harness refused, so nothing in it ran."""
    return result.startswith(DENIED_PREFIX) or (
        is_error and not EXIT_CODE_RE.match(result)
    )


def _write_number(command: str, write: re.Match) -> re.Match | None:
    """The number a `gh|glab pr|mr|issue <verb> N` names right after its verb.

    The number must be the whole argument: `123-fix` is a branch, not PR 123."""
    return re.match(
        r"\s+(?P<quote>['\"]?)(?P<number>\d+)(?P=quote)(?=$|[\s;&|)])",
        command[write.end() :],
    )


def _reports_on_status_line(command: str, write: re.Match) -> bool:
    """A gh `ready`/`merge` that names no number (`gh pr ready <branch>`):
    it reports on a status line, never a URL alone on a line, so it takes
    only status lines (every one of its repository: with two such writes
    and two creates on one repository, the second create stays unresolved)."""
    return (
        write.groupdict().get("cli") == "gh"
        and write.groupdict().get("verb") in STATUS_REPORT_VERBS
        and not _write_number(command, write)
    )


def _already(result: str, number: str) -> list[str]:
    """The repositories, in lower case, whose PR of this number the output
    reports as already as wanted; "" for a report that names none."""
    found = []
    for report in ALREADY_RE.finditer(result):
        if report["number"] == number:
            named = SLUG_REF_RE.search(report[0])
            found.append(named["project"].lower() if named else "")
    return found


def _write_order(command: str, write: re.Match) -> int:
    """Every write before the creates, so a create never takes the URL of a
    PR an edit, a comment or a merge in the same call reported. The one
    exception is a write that `_reports_on_status_line`: it cannot take a
    URL line, so it follows the creates in command order and a create in
    `gh pr create … && gh pr ready <branch>` keeps the URL it printed."""
    verb = write.groupdict().get("verb")
    if verb == "create" or _reports_on_status_line(command, write):
        return 1
    return 0


def _segment(command: str, write: re.Match) -> str:
    """The write's own simple command: up to the next newline, `;`, `|` or `&`
    outside quoted text and outside a later `$(…)`, as the parser reads it."""
    return command[write.start() : _shell(command).segment_end(write.start())]


def _named_lines(
    result: str, cli: str, host: str, noun: str = "", form: str = ""
) -> list[tuple[dict[str, Any] | None, str, int]]:
    """What the output's report lines name, in order.

    Each entry is (artefact, "", 0) for a URL, `owner/repo#N` or a JSON
    `html_url`, or (None, sep, N) for a bare `#N` / `!N` on a status line.
    `form` narrows them to what one kind of write prints: "url" keeps URLs
    (alone on a line, a JSON `html_url`, or on a status line such as glab's
    `- Creating issue in g/p https://…`) and drops `o/r#N` / `#N`; "status"
    keeps status lines only; "" keeps everything."""
    found: list[tuple[dict[str, Any] | None, str, int]] = []
    previous = ""
    for line in result.splitlines():
        # `gh pr create` that failed: `a pull request for branch "x" into
        # branch "main" already exists:` and the existing PR's URL below it.
        existing = previous.rstrip().endswith("already exists:")
        previous = line
        text = line.strip().strip("`'\"").rstrip(".,")
        html = HTML_URL_LINE_RE.match(line) or _json_url(line)
        if html:
            text = html["url"]
        if text.startswith("https://") and " " not in text:
            if form != "status" and not (form == "url" and existing):
                found += [(a, "", 0) for a in artefacts_in_text(text)]
            continue
        if not STATUS_LINE_RE.match(line):
            continue
        if line.lstrip().startswith("!") and "already" in line:
            continue  # `! Pull request o/r#5 is already queued`: nothing written
        urls = artefacts_in_text(line)
        found += [(a, "", 0) for a in urls]
        if urls or form == "url":
            continue
        slugs = list(SLUG_REF_RE.finditer(line))
        found += [
            (
                artefact(
                    host, m["project"], _kind(cli, noun, m["sep"]), int(m["number"])
                ),
                "",
                0,
            )
            for m in slugs
        ]
        if not slugs:
            found += [
                (None, m["sep"], int(m["number"])) for m in BARE_REF_RE.finditer(line)
            ]
    return found


def _repo(slug: str, host: str, scheme: bool = False) -> tuple[str, str] | None:
    """(host, project) of a `-R` value: `o/r`, `group/sub/app`, `github.com/o/r`;
    None for a host this run does not know (`https://x.org/g/p`, `gitlab.com/g/p`)."""
    first, _, rest = slug.partition("/")
    if first in (GITHUB_HOST, host) and "/" in rest:
        return first, rest
    if "/" in rest and (scheme or first in PUBLIC_FORGE_HOSTS):
        return None
    return host, slug


def _json_url(line: str) -> dict[str, str] | None:
    """The `html_url` / `web_url` of a one-line JSON object, as a match-like dict."""
    if not line.lstrip().startswith("{"):
        return None
    try:
        data = json.loads(line)
    except ValueError:
        return None
    url = (
        data.get("html_url") or data.get("web_url") if isinstance(data, dict) else None
    )
    return {"url": url} if isinstance(url, str) else None


# Node types whose text is data, not commands, and those that make it code again.
TEXT_NODES = frozenset(
    [
        "string",
        "raw_string",
        "ansi_c_string",
        "translated_string",
        "comment",
        "heredoc_body",
    ]
)
CODE_NODES = frozenset(["command_substitution", "process_substitution"])
LOOP_NODES = frozenset(["for_statement", "c_style_for_statement", "while_statement"])


class _Shell:
    """One command as tree-sitter-bash reads it, with positions in characters.

    The regexes elsewhere find candidate writes in the raw command; this class
    answers the questions a regex cannot: whether a position is text or code,
    where the simple command around it ends, and whether it runs in a loop."""

    def __init__(self, source: str):
        self.source = source
        # A transcript's JSON can hold an unpaired surrogate escape, which a
        # plain encode() refuses; surrogatepass keeps one code unit per char.
        data = self._data = source.encode("utf-8", "surrogatepass")
        self.root = BASH.parse(data).root_node
        # Tree offsets are bytes; every caller works in characters.
        self._byte = [0]
        for ch in source:
            self._byte.append(self._byte[-1] + len(ch.encode("utf-8", "surrogatepass")))
        self._char = [0] * (len(data) + 1)
        for index, offset in enumerate(self._byte):
            self._char[offset] = index
        self.blanked = self._blank()
        self.substitutions = [
            (self._char[n.start_byte], self._char[n.end_byte])
            for n in self._walk()
            if n.type == "command_substitution"
        ]

    def _walk(self):
        stack = [self.root]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(reversed(node.children))

    def _node_at(self, index: int):
        offset = self._byte[min(index, len(self.source))]
        return self.root.descendant_for_byte_range(offset, offset + 1)

    def _blank(self) -> str:
        """The command with its texts blanked, same length: heredoc bodies and
        comments whole, quoted strings with a space in them between their
        quotes (a quoted path or slug stays). A `$(…)` inside a text is code
        and stays."""
        mask = [False] * len(self.source)

        def paint(node, value: bool) -> None:
            start, end = self._char[node.start_byte], self._char[node.end_byte]
            if value and node.type in (
                "string",
                "raw_string",
                "ansi_c_string",
                "translated_string",
            ):
                if " " not in self.source[start:end]:
                    return
                # `$'…'` opens with two characters; keep both quotes whole.
                opening = 2 if self.source[start] == "$" else 1
                start, end = start + opening, end - 1
            for i in range(start, end):
                mask[i] = value

        stack = [(self.root, False)]
        while stack:
            node, in_text = stack.pop()
            if node.type in CODE_NODES:
                paint(node, False)
                in_text = False
            elif node.type in TEXT_NODES:
                paint(node, True)
                in_text = True
            stack.extend((child, in_text) for child in reversed(node.children))
        return "".join(
            " " if hidden and ch != "\n" else ch
            for ch, hidden in zip(self.source, mask)
        )

    def is_text(self, index: int) -> bool:
        """Whether the character at `index` is data: the nearest enclosing text
        or substitution node decides."""
        node = self._node_at(index)
        while node is not None:
            if node.type in CODE_NODES:
                return False
            if node.type in TEXT_NODES:
                # A quoted word without a space is a path or a slug
                # (`"$HOME/…/tracker.py"`), not a text.
                return (
                    node.type in ("comment", "heredoc_body")
                    or " "
                    in (
                        self.source[
                            self._char[node.start_byte] : self._char[node.end_byte]
                        ]
                    )
                )
            node = node.parent
        return False

    def in_loop_body(self, index: int) -> bool:
        node = self._node_at(index)
        while node is not None:
            if (
                node.type == "do_group"
                and node.parent is not None
                and (node.parent.type in LOOP_NODES)
            ):
                return True
            node = node.parent
        return False

    def own_text(self, index: int) -> str:
        """The blanked command, same length, with every `$(…)` that starts
        after `index` blanked too: another command's words, not this one's. A
        `$(` around `index` starts before it and stays."""
        text = list(self.blanked)
        for start, end in self.substitutions:
            if start > index:
                for i in range(start + 2, end - 1):
                    if text[i] != "\n":
                        text[i] = " "
        return "".join(text)

    def _command_around(self, index: int):
        node = self._node_at(index)
        while node is not None and node.type != "command":
            node = node.parent
        return node

    def _word(self, node) -> str:
        return self.source[self._char[node.start_byte] : self._char[node.end_byte]]

    def runs_at(self, index: int) -> bool:
        """Whether the word at `index` may be the program its simple command
        runs: the command name, or any argument of a runner such as `bash`,
        `timeout 600 bash` or `env -u X` (RUNNER_PROGRAMS). Runner options
        are not parsed, so an argument of a runner always counts: a missed run
        would drop a write, an extra one only leaves the call unresolved."""
        node = self._node_at(index)
        while node is not None and node.type != "command":
            if node.type == "command_name":
                return True
            node = node.parent
        if node is None:
            return False
        name = node.child_by_field_name("name")
        if name is None:
            return False
        head = self._word(name).strip("\"'").rsplit("/", 1)[-1]
        return head in RUNNER_PROGRAMS

    def literal_args_after(self, index: int) -> list[str]:
        """The arguments of the simple command around `index` that follow it,
        with their quotes removed; an argument holding a `$(…)` or a
        variable is left out, since its value is unknown here."""
        node = self._command_around(index)
        if node is None:
            return []
        words = []
        for arg in node.children_by_field_name("argument"):
            if self._char[arg.start_byte] <= index:
                continue
            kinds = {n.type for n in self._subtree(arg)}
            if kinds & {"command_substitution", "simple_expansion", "expansion"}:
                continue
            words.append(self._word(arg).strip("\"'"))
        return words

    def _subtree(self, node):
        stack = [node]
        while stack:
            current = stack.pop()
            yield current
            stack.extend(current.children)

    def segment_end(self, index: int) -> int:
        """End of the simple command starting at `index`: the next newline,
        `;`, `|` or `&` outside a text and outside a later `$(…)`."""
        own = self.own_text(index)[index:]
        return index + len(re.split(r"[\n;|&]", own, maxsplit=1)[0])

    def without_substitutions(self) -> str:
        """The blanked command with every `$(…)` body blanked too, same length."""
        return self.own_text(-1)

    @functools.cached_property
    def misparsed(self) -> bool:
        """An ERROR or MISSING node, or two lines glued into one command: the
        grammar joins `a | b` and a following `c | d` line without flagging it."""
        if self.root.has_error:
            return True
        data = self._data
        for node in self._walk():
            if node.type != "command":
                continue
            for a, b in zip(node.children, node.children[1:]):
                gap = data[a.end_byte : b.start_byte]
                if b"\n" in gap and b"\\\n" not in gap:
                    return True
        return False

    @functools.cached_property
    def heredocs_inert(self) -> bool:
        """Whether a call that writes `<<` runs nothing but what it shows.
        A call without `<<` is True, as `main` read it. Otherwise everything
        this cannot prove is False:
        - every command is a plain name from `HEREDOC_CALL_COMMANDS` (`git`
          and `gh` with a listed subcommand, `git` without `-c`), with no
          variable assignment before it; no function, subshell, group,
          process substitution or here-string anywhere in the call;
        - every heredoc's delimiter is written exactly `'X'`, `"X"` or `\\X`
          with no quote or backslash in X, so a `` `cmd` `` or `$(cmd)` in
          the body runs nothing (`'E\\F'` keeps its backslash; not modelled);
        - its end line is the delimiter alone, after leading tabs only under
          `<<-` (the grammar also ends one at `X ` or `  X`).
        Whatever reads a heredoc is then a listed command: none of them runs
        what it reads, except `python3` running its own program."""
        if "<<" not in self.source:
            return True
        data = self._data
        for node in self._walk():
            if node.type in HEREDOC_CALL_UNSAFE:
                return False
            if node.type == "command" and not _plain_safe_command(self, node):
                return False
            if node.type != "heredoc_redirect":
                continue
            kinds = {c.type: c for c in node.children}
            start, end = kinds.get("heredoc_start"), kinds.get("heredoc_end")
            if start is None or end is None:
                return False  # defensive: such a call is `misparsed` already
            quoted = HEREDOC_QUOTED_RE.fullmatch(
                data[start.start_byte : start.end_byte]
            )
            if quoted is None:
                return False
            delimiter = next(g for g in quoted.groups() if g is not None)
            first = data.rfind(b"\n", 0, end.start_byte) + 1
            last = data.find(b"\n", end.end_byte)
            line = data[first : last if last != -1 else len(data)]
            if "<<-" in kinds:
                line = line.lstrip(b"\t")
            if line != delimiter:
                return False
        return True


# What `_Shell.heredocs_inert` accepts as a quoted delimiter.
HEREDOC_QUOTED_RE = re.compile(rb"'([^'\"\\\s]+)'|\"([^'\"\\\s$`]+)\"|\\([^'\"\\\s]+)")
# The only commands a call with a heredoc may hold: none of them runs a
# shell, a file or a command it is given (measured on session e72080f1,
# where they cover 45 of the 46 such calls). `python3` can run anything
# from its own program, as `python3 -c` can on `main`.
HEREDOC_CALL_COMMANDS = frozenset(
    {"gh", "git", "python", "python3", "cat", "echo", "printf", "grep", "cd"}
    | {"head", "tail", "ls", "wc"}
)
HEREDOC_CALL_GIT = frozenset({"fetch", "log", "push", "rev-parse", "show", "status"})
HEREDOC_CALL_GH = frozenset({"pr", "issue", "api", "run", "repo", "release"})
HEREDOC_CALL_UNSAFE = frozenset(
    {
        "process_substitution",
        "subshell",
        "compound_statement",
        "function_definition",
        "herestring_redirect",
        "declaration_command",  # `export GH_PAGER=…`, `declare -x …`
        "unset_command",
    }
)


def _plain_safe_command(shell: _Shell, command) -> bool:
    """Whether `command` is a listed program named by a plain word, with no
    assignment before it, and for `git`/`gh` a listed subcommand."""
    name = command.child_by_field_name("name")
    if name is None or any(c.type == "variable_assignment" for c in command.children):
        return False
    program = _word(shell, name)
    if program not in HEREDOC_CALL_COMMANDS:
        return False  # `$G`, `./cat`, `\cat`, `bash`, `source`, `eval`, …
    words = [_word(shell, a) for a in command.children_by_field_name("argument")]
    if program == "git":
        while words[:1] == ["-C"] and len(words) > 1:
            words = words[2:]
        return bool(words) and words[0] in HEREDOC_CALL_GIT
    if program == "gh":
        return bool(words) and words[0] in HEREDOC_CALL_GH
    return True


@functools.lru_cache(maxsize=256)
def _shell(command: str) -> _Shell:
    return _Shell(command)


def _writes(command: str) -> list[re.Match]:
    found = list(FORGE_WRITE_RE.finditer(command))
    shell = _shell(command)
    for m in API_WRITE_RE.finditer(command):
        call = _segment(command, m)
        # A `-X GET` inside a quoted body or a `$(…)` is not this write's method.
        # From the write onward, so a `$(` around the write is not included; a
        # `$(…)` further along is another command and is blanked before the
        # segment is cut, so a `|` or `;` inside it does not end the segment.
        own = shell.own_text(m.start())[m.start() : shell.segment_end(m.start())]
        if EXPLICIT_GET_RE.search(own):
            continue
        if "graphql" in call and "mutation" not in command and "query=@" not in call:
            continue  # a GraphQL query (a query read from a file may be a mutation)
        found.append(m)
    return found


# An outward HTTP write through curl: no forge artefact can be read from it,
# so it is listed as unresolved with its method and URL (#214). curl sends
# POST for a body (`-d`, `--json`, `-F`) and PUT for an upload (`-T`); `-G`
# turns a body into a query string, and `-I` sends HEAD.
CURL_BODY_OPTIONS = frozenset(
    {"-d", "--data", "--data-raw", "--data-binary", "--data-ascii"}
    | {"--data-urlencode", "--json", "-F", "--form", "--form-string"}
)
CURL_UPLOAD_OPTIONS = frozenset({"-T", "--upload-file"})
CURL_READ_OPTIONS = frozenset({"-G", "--get", "-I", "--head"})
# Options whose value is the next word, so that word is not the URL.
CURL_VALUE_OPTIONS = (
    CURL_BODY_OPTIONS
    | CURL_UPLOAD_OPTIONS
    | {"-X", "--request", "-H", "--header", "-o", "--output", "-u", "--user"}
    | {"-A", "--user-agent", "-e", "--referer", "-b", "--cookie"}
    | {"-c", "--cookie-jar", "-w", "--write-out", "-m", "--max-time"}
    | {"--connect-timeout", "--retry", "-x", "--proxy", "--cacert"}
    | {"-E", "--cert", "--key", "-K", "--config", "--resolve", "--url"}
    | {"-C", "-D", "-P", "-Q", "-r", "-t", "-U", "-y", "-Y", "-z"}
    | {"--dump-header", "--range"}
)
HTTP_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "[::1]", "0.0.0.0"})


def _short_curl_options(word: str, rest: Iterator[str]) -> Iterator[tuple[str, str]]:
    """The short options that share one word (`-sG`), each with its value. The
    first one that takes a value takes the rest of the word (`-sXPOST`) or,
    when nothing is left, the next word."""
    for after, letter in enumerate(word[1:], start=2):
        option = f"-{letter}"
        if option in CURL_VALUE_OPTIONS:
            yield option, word[after:] or next(rest, "")
            return
        yield option, ""


def _curl_option_values(words: list[str]) -> Iterator[tuple[str, str]]:
    """Each option of one curl command with its value, and ("", word) for a
    word that is no option."""
    rest = iter(words)
    for word in rest:
        if not word.startswith("-"):
            yield "", word
        elif word.startswith("--"):
            name, attached, value = word.partition("=")
            if name in CURL_VALUE_OPTIONS:
                yield name, value if attached else next(rest, "")
            else:
                yield word, ""
        else:
            yield from _short_curl_options(word, rest)


def _curl_options(words: list[str]) -> dict[str, Any]:
    """What one curl command's arguments say: the explicit method, whether
    it sends a body, an upload or only reads, the `--url` value and the
    words that are no option and no option's value."""
    seen: dict[str, Any] = {"method": "", "flags": set(), "url": "", "positional": []}
    for option, value in _curl_option_values(words):
        if not option:
            seen["positional"].append(value)
        elif option in ("-X", "--request"):
            seen["method"] = value.upper()
        elif option == "--url":
            seen["url"] = seen["url"] or value
        elif option in CURL_BODY_OPTIONS:
            seen["flags"].add("body")
        elif option in CURL_UPLOAD_OPTIONS:
            seen["flags"].add("upload")
        elif option in CURL_READ_OPTIONS:
            seen["flags"].add("read")
    return seen


def _implied_method(flags: set[str]) -> str:
    """The method curl picks without `-X`: PUT for an upload, POST for a
    body unless `-G`/`-I` reads, otherwise none that writes."""
    if "upload" in flags:
        return "PUT"
    if "body" in flags and "read" not in flags:
        return "POST"
    return ""


def _outward_url(url: str) -> str | None:
    """`url` without query string, fragment and userinfo, since a tracker key
    often travels there; None for a loopback host, which is not outward."""
    if "://" not in url:
        return url.split("?", 1)[0]
    scheme, rest = url.split("://", 1)
    location = rest.split("?", 1)[0].split("#", 1)[0]
    netloc, _, path = location.partition("/")
    host = netloc.rsplit("@", 1)[-1]
    if host.rsplit(":", 1)[0] in LOOPBACK_HOSTS or host in LOOPBACK_HOSTS:
        return None
    return f"{scheme}://{host}/{path}"


def _curl_write(words: list[str]) -> tuple[str, str] | None:
    """The method and URL of one curl command's arguments when it writes.

    The URL is the `--url` value, else the first argument with a scheme,
    else the first one that is no option."""
    seen = _curl_options(words)
    method = seen["method"] or _implied_method(seen["flags"])
    if method not in HTTP_WRITE_METHODS:
        return None
    positional = seen["positional"]
    url = seen["url"] or next((w for w in positional if "://" in w), "")
    url = url or (positional[0] if positional else "")
    if not url:
        return method, "(no URL in the command)"
    outward = _outward_url(url)
    return (method, outward) if outward is not None else None


def _http_writes(command: str) -> list[tuple[str, str]]:
    """Every curl command in the call that sends a write, in order: method
    and URL. A curl in a heredoc body or a quoted text is not a command node
    and is not counted; the call that runs such a text is unresolved already
    when it also holds a forge write."""
    shell = _shell(command)
    found = []
    for node in shell._walk():
        if node.type != "command":
            continue
        name = node.child_by_field_name("name")
        if name is None or _word(shell, name).rsplit("/", 1)[-1] != "curl":
            continue
        words = [_word(shell, a) for a in node.children_by_field_name("argument")]
        write = _curl_write(words)
        if write:
            found.append(write)
    return found


# A push for review to a Gerrit server and a review sent over its SSH command
# line. Gerrit is read by no built-in reader, so both are listed as unresolved.
GERRIT_REF_RE = re.compile(r"refs/(?:for|publish)/[^\s%,'\"]+")
GERRIT_URL_RE = re.compile(r"^remote:\s+(https?://\S+/\+/\d+)", re.MULTILINE)
GERRIT_REVIEW_RE = re.compile(r"\bgerrit\s+review\b(?P<args>.*)", re.DOTALL)
COMMIT_ID_RE = re.compile(r"[0-9a-f]{7,40}")
# The text of a review may name other commits and numbers.
GERRIT_MESSAGE_RE = re.compile(
    r"""(?<!\S)(?:-m|--message)[ =]+(?:"[^"]*"|'[^']*'|\S+)"""
)
# `-n` alone or in a cluster such as `-qn`.
DRY_RUN_FLAG_RE = re.compile(r"-[a-mo-z]*n[a-z]*")
GERRIT_REJECTED_RE = re.compile(r"^ ! \[(?:remote )?rejected\]", re.MULTILINE)


def _gerrit_ref(words: list[str]) -> str:
    """The review ref one git command (`words[0]` is git) pushes to, or an
    empty string."""
    index = 1
    while index < len(words) and words[index].startswith("-"):
        index += 2 if words[index] in GIT_VALUE_OPTIONS | {"-C"} else 1
    if words[index : index + 1] != ["push"]:
        return ""
    args = words[index + 1 :]
    if any(arg == "--dry-run" or DRY_RUN_FLAG_RE.fullmatch(arg) for arg in args):
        return ""
    refs = [m.group(0) for arg in args if (m := GERRIT_REF_RE.search(arg))]
    return refs[0] if refs else ""


def _gerrit_pushes(refs: list[str], result: str) -> list[str]:
    """What the pushes of one call to `refs` wrote: a line per change the
    output names, one without an address when it names none."""
    urls = list(dict.fromkeys(GERRIT_URL_RE.findall(result)))
    if not urls and len(refs) == 1 and GERRIT_REJECTED_RE.search(result):
        return []  # with two pushes the rejection may belong to either
    return [f"git push {ref} {url}" for ref in refs for url in urls or [""]]


def _reviewed_change(arg: str) -> str:
    """The change number of `99110,2` or a commit id, else an empty string. A
    commit id needs a digit, so that no word passes for one."""
    name, _comma, patch_set = arg.strip("'\"").partition(",")
    if name.isdecimal() and patch_set.isdecimal():
        return name
    is_commit = COMMIT_ID_RE.fullmatch(name) and any(c.isdecimal() for c in name)
    return name if is_commit else ""


def _gerrit_review(words: list[str]) -> list[str]:
    """The changes one ssh command (`words[0]` is ssh) reviewed, each as the
    command names it, by number or by commit id, with the server it went to."""
    review = GERRIT_REVIEW_RE.search(" ".join(words[1:]))
    args = GERRIT_MESSAGE_RE.sub("", review["args"]).split() if review else []
    if review is None or "--help" in args:
        return []
    server = next((w.rpartition("@")[2] for w in words if "@" in w), "")
    suffix = f" on {server}" if server else ""
    changes = [change for arg in args if (change := _reviewed_change(arg))]
    # Without a change the command names it by a variable: written, not known.
    return [
        " ".join(filter(None, ("gerrit review", change))) + suffix
        for change in dict.fromkeys(changes or [""])
    ]


def _gerrit_writes(command: str, result: str) -> list[str]:
    """Every write to a Gerrit change the call ran as its own command."""
    shell = _shell(command)
    refs: list[str] = []
    reviews: list[str] = []
    for node in shell._walk():
        if node.type != "command":
            continue
        for group in _simple_commands(shell, node):
            unwrapped = _unwrapped(group, [_word(shell, w) for w in group])
            if unwrapped is None:
                continue
            _nodes, words, head = unwrapped
            if head == "git" and (ref := _gerrit_ref(words)):
                refs.append(ref)
            elif head == "ssh":
                reviews += _gerrit_review(words)
    return [line.rstrip() for line in _gerrit_pushes(refs, result)] + reviews


def _blank_texts(command: str) -> str:
    """The command with heredoc bodies and quoted texts blanked, same length."""
    return _shell(command).blanked


def _in_loop(command: str, index: int) -> bool:
    return _shell(command).in_loop_body(index)


def _is_text(command: str, write: re.Match) -> bool:
    """A write that is part of a text: inside a heredoc body, a quoted string
    or a comment, and not inside a `$(…)` within it."""
    return _shell(command).is_text(write.start())


class _Call:
    """One tool call: its command, its output, and whether it failed."""

    @functools.cached_property
    def holds_text_writes(self) -> bool:
        """Whether the call carries a write as text (a heredoc body, a quoted
        string, a list-form call) or runs a program it carries: bash may run
        such a write (`source /dev/stdin <<'X'`, `eval "$(cat …)"`, a script
        file it writes and runs), so no write of the call prints nothing
        safely."""
        return (
            bool(LIST_CALL_RE.search(self.command))
            or any(_is_text(self.command, w) for w in _writes(self.command))
            or any(
                _is_text(self.command, m)
                for m in PR_MERGE_WRAPPER_RE.finditer(self.command)
            )
            or _runs_a_program(self.command)
        )

    def __init__(self, command: str, result: str, gitlab_host: str, failed: bool):
        self.command = command
        self.result = result
        self.gitlab_host = gitlab_host
        # `_forge_write_artefacts` folds backslash-newlines; inside a quoted
        # heredoc bash keeps them, so the folded text is not what bash read.
        self.folded = False
        # The output says a write failed.
        self.reported_failure = (
            failed
            or bool(REPORTED_FAILURE_RE.search(result))
            or _took_the_failure_branch(command, result)
        )
        # Or it is not in the result at all: the call ran in the background.
        self.failed = self.reported_failure or bool(BACKGROUND_RE.search(result))
        # URLs a create in this call already took: each create takes the next.
        self.claimed: set[str] = set()

    def host(self, cli: str) -> str:
        return GITHUB_HOST if cli == "gh" else self.gitlab_host

    def _claim(self, refs: list[dict[str, Any]], loop: bool) -> list[dict[str, Any]]:
        """The next unclaimed URL for one create; every unclaimed URL of its
        kind for a create that a loop runs once per item."""
        free = [r for r in refs if r["url"] not in self.claimed]
        taken = free if loop else free[:1]
        self.claimed.update(r["url"] for r in taken)
        return taken

    def subcommand_targets(self, write: re.Match) -> list[dict[str, Any]] | None:
        """What `gh|glab pr|mr|issue <verb>` wrote to; None when unknown.

        A create takes only a URL line, the form it prints. A gh write that
        reports on a status line (`STATUS_REPORT_VERBS`) and names no number
        takes only status lines, so a create in the same call keeps its URL."""
        cli, noun, verb = write["cli"], write["noun"], write["verb"]
        segment = _segment(self.command, write)
        slug = FORGE_RE.search(segment)
        number = _write_number(self.command, write)
        form = ""
        if verb == "create":
            form = "url"
        elif _reports_on_status_line(self.command, write):
            form = "status"
        repo = (
            _repo(slug["slug"], self.host(cli), bool(slug["scheme"]))
            if slug
            else (self.host(cli), "")
        )
        if repo is None:
            return None
        host, project = repo
        wanted = _kind(cli, noun, "")
        found = []
        same_number = False  # the output names this write's number at all
        for ref, sep, bare in _named_lines(self.result, cli, host, noun, form):
            if ref is None:
                if not slug:
                    continue  # `#N` needs the repository from this write's `-R`
                ref = artefact(host, project, _kind(cli, noun, sep), bare)
            if number and ref["number"] != int(number["number"]):
                continue
            same_number = True
            if slug and ref["project"].lower() != project.lower():
                continue
            if verb == "create" and ref["kind"] != wanted:
                continue
            found.append(ref)
        if verb == "create":
            found = self._claim(found, _in_loop(self.command, write.start()))
        else:
            self.claimed.update(r["url"] for r in found)
        if found:
            return _with_origin(found, "created" if verb == "create" else "acted")
        if number and (reports := _already(self.result, number["number"])):
            own = any(not project or p in ("", project.lower()) for p in reports)
            return [] if own else None
        # Silent success in the one unambiguous shape: `<verb> N -R repo`, in
        # a call the parser reads whole (an unclosed heredoc, which hides its
        # extent, is an ERROR node) and whose heredocs bash neither expands
        # nor ends elsewhere (`heredocs_inert`). A run in the background
        # names its target the same way; only its output is elsewhere.
        # Never when the output names this number under another repository:
        # then the `-R` was not understood, and a guess would name a wrong one.
        if (
            number
            and slug
            and not same_number
            and not self.reported_failure
            and not _shell(self.command).misparsed
            and _shell(self.command).heredocs_inert
            and not (self.folded and "<<" in self.command)
            and not self.holds_text_writes
            and not _is_text(self.command, write)
        ):
            return [
                dict(
                    artefact(host, project, wanted, int(number["number"])),
                    origin="acted",
                )
            ]
        return None

    def _endpoint_target(self, cli: str, segment: str) -> list[dict[str, Any]] | None:
        plain = _unquoted(segment)
        path = (GH_API_PATH_RE if cli == "gh" else GLAB_API_PATH_RE).search(plain)
        if not path:
            return None
        project = path["project"] if cli == "gh" else unquote_url(path["project"])
        kind = {"pulls": "pull", "issues": "issue"}.get(path["kind"], path["kind"])
        named = HOSTNAME_RE.search(plain)
        host = named["host"] if named and cli == "glab" else self.host(cli)
        return [
            dict(artefact(host, project, kind, int(path["number"])), origin="acted")
        ]

    def _created_by_path(
        self, cli: str, segment: str, loop: bool = False
    ) -> list[dict[str, Any]] | None:
        create = (GH_API_CREATE_RE if cli == "gh" else GLAB_API_CREATE_RE).search(
            _unquoted(segment)
        )
        if not create:
            return None
        project = create["project"] if cli == "gh" else unquote_url(create["project"])
        kind = {"pulls": "pull", "issues": "issue", "merge_requests": "merge_request"}[
            create["kind"].lower()
        ]
        # A numeric GitLab project id or a variable names no path; the created
        # URL does.
        any_project = project.isdigit() or project.startswith("$")
        refs = [
            r
            for r, _, _ in _named_lines(self.result, cli, self.host(cli))
            if r
            and r["kind"] == kind
            and (any_project or r["project"].lower() == project.lower())
        ]
        return _with_origin(self._claim(refs, loop), "created")

    def _rest_fallback(self, cli: str, segment: str) -> list[dict[str, Any]] | None:
        """A REST write on a PR/MR/issue path the literal patterns cannot read:
        the output's report lines, of the path's kind and number when it has them."""
        path = REST_KIND_RE.search(segment)
        noun = (
            {"pulls": "pr", "merge_requests": "mr"}.get(path["kind"], "issue")
            if path
            else ""
        )
        refs = [
            r for r, _, _ in _named_lines(self.result, cli, self.host(cli), noun) if r
        ]
        if path and path["number"]:
            refs = [r for r in refs if r["number"] == int(path["number"])]
        return _with_origin(refs, "acted") if refs else None

    def api_targets(self, write: re.Match) -> list[dict[str, Any]] | None:
        """What a REST or GraphQL write wrote to; [] for an endpoint that is
        not a PR, MR or issue; None when unknown."""
        cli, segment = write["cli"], _segment(self.command, write)
        endpoint = self._endpoint_target(cli, segment)
        if endpoint is not None:
            # The endpoint names the target; the output of a merge or a label
            # change is JSON about something else, or nothing.
            if self.failed:
                return None
            # It claims the URL only in its own report form, a JSON line; a
            # URL alone on a line is what a create in the same call prints.
            # With `--jq .html_url` the call prints that URL alone on a line.
            prints_url = bool(
                re.search(r"--jq[\s=]['\"]?\.(?:html_|web_)?url\b", segment)
            )
            reported = [
                a
                for line in self.result.splitlines()
                if (html := HTML_URL_LINE_RE.match(line) or _json_url(line))
                for a in artefacts_in_text(html["url"])
            ] + (artefacts_in_text(self.result) if prints_url else [])
            keys = {_key(r) for r in endpoint}
            self.claimed.update(a["url"] for a in reported if _key(a) in keys)
            return endpoint
        created = self._created_by_path(
            cli, segment, _in_loop(self.command, write.start())
        )
        if created:
            return created
        about_a_pr = PR_ENDPOINT_RE.search(segment) or VARIABLE_ENDPOINT_RE.search(
            segment
        )
        if not about_a_pr and "graphql" not in segment:
            return []  # an endpoint that is not about a PR, MR or issue
        return self._rest_fallback(cli, segment)


def _echo_text(argument: str) -> str:
    """What an echo argument prints: a quoted one exactly its quoted text (a
    `>` inside `"merge -> failed"` is text), an unquoted one without its own
    redirection (`echo failed >&2`)."""
    argument = argument.strip()
    quoted = QUOTED_RE.match(argument)
    if quoted:
        return quoted.group(0)[1:-1].strip()
    return ECHO_REDIRECT_RE.sub("", argument).strip()


def _took_the_failure_branch(command: str, result: str) -> bool:
    """Whether a write's own `&& echo A || echo B` printed B and not A: the
    write exited non-zero. Only the pair right behind a write counts, so a
    `test -f … && echo … || echo …` elsewhere in the call says nothing."""
    lines = {line.strip() for line in result.splitlines()}
    # A `|` inside a `$(…)` argument is another command's; blanked, same length.
    plain = _shell(command).without_substitutions()
    for write in _writes(command):
        m = ECHO_BRANCHES_RE.match(plain, write.start())
        if not m:
            continue
        ok, fail = (_echo_text(command[m.start(g) : m.end(g)]) for g in ("ok", "fail"))
        if fail and "$" not in fail and fail in lines and ok not in lines:
            return True
    return False


# Options whose value is request data or output formatting, never the
# endpoint or the host: a path or `--hostname` written inside it is text.
API_VALUE_OPTIONS = frozenset(
    {"-f", "-F", "--field", "--raw-field", "--input", "-H", "--header"}
    | {"-q", "--jq", "-t", "--template"}
)


def _unquoted(segment: str) -> str:
    """The call's words as the shell passes them, so that a path quoted in
    parts (`projects/'group%2Fapp'/merge_requests/4`) reads whole, without
    the values of the options in `API_VALUE_OPTIONS`."""
    words: list[str] = []
    skip = False
    for word in _tokens(segment):
        if skip:
            skip = False
        elif word in API_VALUE_OPTIONS:
            skip = True
        elif not (
            word.split("=", 1)[0] in API_VALUE_OPTIONS
            or (word[:2] in ("-f", "-F") and len(word) > 2)
        ):
            words.append(word)
    return " ".join(words)


def _joined(command: str) -> str:
    """Backslash-newline continuations joined, same length."""
    return command.replace("\\\n", "  ")


def _wrapper_words(args: list[str]) -> tuple[str, str]:
    """The `owner/repo` (lower case) and number a `pr-merge.sh` run is given."""
    project = number = ""
    words = iter(args)
    for word in words:
        if word in PR_MERGE_VALUE_OPTIONS:
            value = next(words, "")
            if word in ("-R", "--repo"):
                project = value.lower()
        elif word.isdigit():
            number = word
    return project, number


def _wrapper_mentions(
    runs: list[list[str]], result: str
) -> list[dict[str, Any]] | None:
    """The PR each run is given with `-R owner/repo N`, when a line of its
    output names the same PR; None when one run's words or output do not. The
    words alone prove nothing: a silent run stays unresolved."""
    if PR_MERGE_RETARGET_RE.search(result):
        return None
    named = {
        (m["project"].lower(), m["number"]): m
        for line in result.splitlines()
        if line.startswith(PR_MERGE_LINE_STARTS)
        for m in SLUG_REF_RE.finditer(line)
        if m["sep"] == "#"
    }
    lines = [named.get(_wrapper_words(args)) for args in runs]
    if not all(lines):
        return None
    return [
        dict(
            artefact(GITHUB_HOST, m["project"], "pull", int(m["number"])),
            origin="acted",
        )
        for m in lines
        if m
    ]


def _wrapper_targets(command: str, result: str) -> list[dict[str, Any]] | None:
    """What `pr-merge.sh` merged or commented on, from its own report lines;
    [] when it says it wrote nothing; the PR it was given when its output only
    names that PR (it stopped before a report); None when it says neither."""
    blank = _blank_texts(command)
    shell = _shell(command)
    runs = [
        args
        for m in PR_MERGE_WRAPPER_RE.finditer(blank)
        if shell.runs_at(m.start())
        and _printing_group(shell, m.start()) is None
        and not PR_MERGE_NO_WRITE_OPTIONS.intersection(
            args := shell.literal_args_after(m.start())
        )
    ]
    if not runs:
        return []
    found = [
        dict(
            artefact(GITHUB_HOST, m["project"], "pull", int(m["number"])),
            origin="acted",
        )
        for m in PR_MERGE_REPORT_RE.finditer(result)
    ]
    if found or PR_MERGE_NO_WRITE_RE.search(result):
        return found
    return _wrapper_mentions(runs, result)


def _runs_a_program(command: str) -> bool:
    """Whether the call runs a program it carries: a shell given its program
    (a heredoc, `bash -lc '…'`), another interpreter's heredoc or inline
    program with a process call, or a script file the call writes and names
    again later (`bash x.sh`, `./x.sh`, `timeout 60 x.sh`). Such a program can
    write anywhere; the call is unresolved rather than taken as read-only."""
    # A word in a quoted title (`--title "fix: bash completion"`) is text.
    blank = _blank_texts(command)
    for m in INLINE_PROGRAM_RE.finditer(blank):
        arg = QUOTED_RE.match(command, m.end())
        program = arg.group(0) if arg else _segment(command, m)
        if m["shell"] or SPAWN_RE.search(program):
            return True
    for m in INTERPRETER_HEREDOC_RE.finditer(blank):
        body = CLOSED_HEREDOC_RE.match(command, m.end())
        program = body["body"] if body else command[m.end() :]
        if m["shell"] or SPAWN_RE.search(program):
            return True
    for m in HEREDOC_FILE_RE.finditer(command):
        path = (m["file"] or m["after"] or m["tee"] or m["pipe"]).strip("\"'")
        name = path.rsplit("/", 1)[-1]
        body = CLOSED_HEREDOC_RE.search(command, m.start())
        shebang = body is not None and body["body"].lstrip().startswith("#!")
        if not (shebang or "." not in name or name.endswith(SCRIPT_SUFFIXES)):
            continue  # a body or a note (`cat > pr.md`), not a program
        later = command[body.end() :] if body else command[m.end() :]
        if re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w.-])", later):
            return True
    return False


def _key(ref: dict[str, Any]) -> tuple[str, int]:
    """Repository and number: `o/r#5`, `…/pull/5` and `…/issues/5` are one PR."""
    return ref["project"].lower(), ref["number"]


def _unclaimed(result: str, found: list[dict[str, Any]], text_writes: bool) -> bool:
    """Whether the output names a target no write claimed. With a write inside
    a heredoc or quoted text (a script the call may run), any URL counts, since
    such a script prints what it likes; otherwise only report lines do."""
    claimed = {_key(a) for a in found}
    named = [r for r, _, _ in _named_lines(result, "gh", GITHUB_HOST) if r]
    if text_writes:
        named += artefacts_in_text(result)
    return any(_key(r) not in claimed for r in named)


def _review_thread_ids(command: str, write: re.Match, call: _Call) -> list[str]:
    """The review-thread node ids a successful GraphQL thread mutation names:
    literally in its own command, or as the values of a `for` variable it
    uses. [] for any other write and for a call that failed."""
    segment = _segment(command, write)
    if call.failed or "graphql" not in segment:
        return []
    if not REVIEW_THREAD_MUTATION_RE.search(segment):
        return []
    found = REVIEW_THREAD_ID_RE.findall(segment)
    for loop in FOR_LIST_RE.finditer(command[: write.start()]):
        if re.search(rf"\$\{{?{loop['var']}\b", segment):
            found += REVIEW_THREAD_ID_RE.findall(loop["list"])
    return list(dict.fromkeys(found))


def _names_other_host(command: str, default: str) -> bool:
    """Whether a command names a GitLab host other than the default anywhere.
    A numeric id is valid on every instance, and telling which host reaches a
    write would take a shell, so such a write stays unresolved."""
    mentions = HOST_MENTION_RE.finditer(command)
    return any((m["value"] or m["url"]) != default for m in mentions)


def _project_id_target(
    command: str, write: re.Match, call: _Call
) -> dict[str, Any] | None:
    """What a successful `glab api` write on `projects/<numeric id>/…` names:
    host, project id, kind and number. None for any other write."""
    if write.groupdict().get("verb") or write["cli"] != "glab" or call.failed:
        return None
    plain = _unquoted(_segment(command, write))
    path = GLAB_API_ID_PATH_RE.search(plain)
    if not path:
        return None
    host = call.host("glab")
    if _names_other_host(command, host):
        return None
    return {
        "host": host,
        "project_id": path["project"],
        "kind": path["kind"].lower(),
        "number": int(path["number"]),
    }


# The options a sole shell program may carry: `-c` with `-l` or `-x`. `-x`
# only traces. `-l` reads the login profile first, a plain `bash -c` reads
# `$BASH_ENV` and `zsh -c` reads `~/.zshenv`; a startup file that changes
# directory or defines `gh` is an accepted limit. `-n` runs nothing. `-e` and
# `-u` stop at a failing line and keep the rule on main; a `set -e` inside the
# program is read like the same commands given directly.
SOLE_SHELL_FLAG_RE = re.compile(r"-[clx]+")
# Commands inside a sole shell program that run code they carry; such a
# program is not read as its commands (`bash -c '"/bin/bash" -c "…"'`).
NESTED_PROGRAM_HEADS = SHELLS | {
    "python",
    "python3",
    "node",
    "ruby",
    "perl",
    "eval",
    "source",
    ".",
}


def _sole_shell_program(command: str, gitlab_host: str | None = None) -> str | None:
    """The program of a call that is nothing but one shell given a program in
    single quotes (`bash -c 'cd /x && glab mr note 5 …'`), or None.

    Bash expands nothing inside single quotes, so the program runs exactly as
    written and its writes are read as the commands they are, also with a
    quote inside it, written `'\\''` (`_single_quoted_value`). A program in
    double quotes is expanded by the outer shell first and stays as it is, as
    does a call with anything beside the shell: a redirect, a pipe, a second
    command or an assignment before it. The program must be the last word
    and every word before it one of the options in `SOLE_SHELL_FLAG_RE`, so
    `bash x.sh -c '…'` (a script given two arguments), `bash -n -c '…'`
    (nothing runs), `bash -ec '…'` (may stop before the write) and
    positional arguments after the program stay too.

    One `export` with fixed values may stand before the shell, in front of a
    `;` or on a line of its own (`_starts_with_fixed_export`). A caller that
    attributes a write passes the `gitlab_host` it attributes to."""
    shell = _shell(command)
    if shell.root.has_error:
        return None
    nodes = [n for n in shell.root.named_children if n.type != "comment"]
    if _starts_with_fixed_export(shell, nodes, gitlab_host):
        nodes = nodes[1:]
    if len(nodes) != 1 or nodes[0].type != "command":
        return None
    node = nodes[0]
    if shell.source[shell._char[node.end_byte] :].split("#", 1)[0].strip():
        return None  # `&` (run in the background) or `;` after the shell
    name = node.child_by_field_name("name")
    arguments = node.children_by_field_name("argument")
    if name is None or len(node.children) != len(arguments) + 1:
        return None
    head = shell.source[shell._char[name.start_byte] : shell._char[name.end_byte]]
    if "$" in head or "`" in head:
        return None  # `$(…)/bash`: the name runs a command of its own
    if os.path.basename(_word(shell, name)) not in SHELLS or not arguments:
        return None
    *options, program = arguments
    flags = [_word(shell, o) for o in options]
    text = _single_quoted_value(shell, program)
    if text is None or not _sole_shell_flags(flags):
        return None
    return None if _program_runs_more(text) else text


# What an `export` consists of when bash expands nothing in it.
FIXED_EXPORT_NODES = frozenset(
    ["export", "variable_assignment", "variable_name", "=", "word", "number"]
    + ["raw_string", "string", "string_content", '"', "concatenation"]
)
# Variables that can change which program runs, or the host and the repository
# that a write of gh, glab or git goes to.
MOVES_A_WRITE_RE = re.compile(
    r"PATH|HOME|ENV|ZDOTDIR|PS4|(?:BASH|LD_|XDG_|GIT_|GH_|GITHUB_|GL_|GLAB_|GITLAB_)\w*"
)
GITLAB_HOST_VARIABLES = frozenset({"GITLAB_HOST", "GITLAB_URI", "GL_HOST"})


def _changes_no_target(shell: _Shell, assignment, gitlab_host: str | None) -> bool:
    """Whether a write lands in the same place with this assignment in front: a
    variable that no tool of the write reads, or a host variable whose whole
    value is the host this run knows."""
    name = shell._word(assignment.child_by_field_name("name"))
    known = GITHUB_HOST if name == "GH_HOST" else gitlab_host
    if name == "GH_HOST" or name in GITLAB_HOST_VARIABLES:
        value = assignment.child_by_field_name("value")
        host = _word(shell, value) if value is not None else ""
        host = host.removeprefix("https://").removeprefix("http://").rstrip("/")
        return gitlab_host is None or host == known
    return MOVES_A_WRITE_RE.fullmatch(name) is None


def _starts_with_fixed_export(
    shell: _Shell, nodes: list[Any], gitlab_host: str | None
) -> bool:
    """Whether the first of two commands is an `export A='x' B=y` with a `;` or a
    line break behind it. An option (`-n`), a name without a value, an
    expansion, an `export` in the background (`&`) and a variable that can
    change the target (`_changes_no_target`) do not count. Without a
    `gitlab_host` every host counts as known."""
    if len(nodes) != 2 or nodes[0].type != "declaration_command":
        return False
    export, after = nodes
    for assignment in export.named_children:
        if assignment.type != "variable_assignment" or not _changes_no_target(
            shell, assignment, gitlab_host
        ):
            return False
    stack = list(export.children)
    while stack:
        node = stack.pop()
        if node.type not in FIXED_EXPORT_NODES:
            return False
        stack += node.children
    between = shell.source[shell._char[export.end_byte] : shell._char[after.start_byte]]
    return between.strip(" \t\n") in ("", ";")


def _single_quoted_value(shell: _Shell, node) -> str | None:
    """The value of a word bash expands nothing in: one single-quoted string,
    or single-quoted strings joined by `\\'` (the `'\\''` that puts a quote
    into such a string). None for any other word."""
    if node.type == "raw_string":
        return _word(shell, node)
    if node.type != "concatenation":
        return None
    parts = []
    for child in node.children:
        text = shell._word(child)
        if child.type == "raw_string":
            parts.append(text[1:-1])
        elif text == "\\'":
            parts.append("'")
        else:
            return None
    return "".join(parts)


def _sole_shell_flags(flags: list[str]) -> bool:
    """Whether the words before a shell's program are `-c` and the options
    `SOLE_SHELL_FLAG_RE` allows, `-c` last."""
    return (
        bool(flags)
        and all(SOLE_SHELL_FLAG_RE.fullmatch(f) for f in flags)
        and "c" in flags[-1]
    )


# A forge command given to one of these as an argument is printed, not run;
# also behind one of the wrappers and by path (`/bin/echo`).
PRINTING_COMMANDS = frozenset({"echo", "printf"})
PRINTING_WRAPPERS = frozenset({"builtin", "command"})
# Commands that run text they are given: on stdin, as an argument or in a file.
TEXT_RUNNERS = NESTED_PROGRAM_HEADS | {"dash", "ksh", "fish"}
TEXT_RUNNERS |= {"ssh", "su", "parallel", "at"}
# Commands that start the shell or interpreter named among their arguments.
# Words such as `.` or `at` are ordinary arguments there (`sudo cp x .`).
STARTERS = RUNNER_PROGRAMS | {"docker", "podman", "kubectl", "ddev", "uv"}
STARTERS |= {"docker-compose", "oc", "lxc", "wsl", "wsl.exe", "vagrant", "busybox"}
STARTERS |= {"setsid", "stdbuf", "chroot", "nsenter", "flock", "doas", "runuser"}
STARTERS |= {"gosu", "sshpass", "poetry", "pipenv", "systemd-run", "ionice", "unbuffer"}
STARTED = TEXT_RUNNERS - {".", "source", "eval", "at"}
# Of these, the ones that read stdin as data once they have a program of their
# own (`python3 hook.py`, `bash x.sh`); the options that take a value; and the
# shell flags after which stdin or an argument is the program.
STDIN_PROGRAMS = SHELLS | {"dash", "ksh", "fish"}
STDIN_PROGRAMS |= {"python", "node", "ruby", "perl"}
# An option that takes the next word; also a cluster such as `-euo pipefail`,
# see `_takes_a_value`.
PROGRAM_VALUE_OPTIONS = frozenset({"--rcfile", "--init-file", "-X", "-W"})
STDIN_PATHS = frozenset({"-", "/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"})
EXPANSION_NODES = frozenset(["simple_expansion", "expansion", "command_substitution"])


# What holds printed text for another command of the call. A `<(…)` is one when
# it is a redirect (`read -r X < <(…)`), not an argument.
KEEPING_NODES = frozenset(
    ["variable_assignment", "function_definition"]
    + ["file_redirect", "herestring_redirect", "heredoc_body"]
)
# A file with one of these holds a note or data, never a program the call runs.
NOTE_SUFFIXES = (".md", ".rst", ".log", ".json", ".jsonl", ".yml", ".yaml")
DEVICES = frozenset({"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty"})


def _head(shell: _Shell, node) -> str:
    return os.path.basename(_word(shell, node))


def _is_expansion(node) -> bool:
    """Whether a word is a variable or a substitution alone, quoted or not."""
    while node.type in ("string", "command_name") and node.named_child_count == 1:
        node = node.named_children[0]
    return node.type in EXPANSION_NODES


# What a redirect behind its last command is attached to as a whole.
LIST_NODES = frozenset(["list", "pipeline", "negated_command"])


def _commands(shell: _Shell, command) -> list[list[Any]]:
    """`_simple_commands` with the words behind a redirect: the grammar puts
    them into it (`echo >&2 gh pr close 5`, `tee >/dev/null x.sh`), and they
    are arguments of the command before it."""
    groups = _simple_commands(shell, command)
    node = command
    while node.parent is not None and node.parent.type in LIST_NODES:
        if node.parent.named_children[-1] != node:
            return groups
        node = node.parent
    if node.parent is not None and node.parent.type == "redirected_statement":
        for redirect in node.parent.named_children:
            if redirect.type == "file_redirect":
                words = redirect.children_by_field_name("destination")[1:]
                groups[-1] = [*groups[-1], *words]
    return groups


def _groups_around(shell: _Shell, index: int) -> list[list[Any]]:
    """The simple commands around `index`, also when it is behind a redirect."""
    node = shell._node_at(index)
    while node is not None and node.type not in ("command", "file_redirect"):
        node = node.parent
    if node is not None and node.type == "file_redirect":
        statement = node.parent
        node = statement.child_by_field_name("body") if statement else None
        while node is not None and node.type in LIST_NODES:
            node = node.named_children[-1]
    if node is None or node.type != "command":
        return []
    return _commands(shell, node)


def _printing_group(shell: _Shell, index: int) -> list[Any] | None:
    """The words of the `echo` or `printf` that has the text at `index` among
    its arguments, from that command's name on; None for any other command."""
    offset = shell._byte[index]
    for group in _groups_around(shell, index):
        if not group[0].end_byte <= offset < group[-1].end_byte:
            continue
        if _head(shell, group[0]) in PRINTING_WRAPPERS:
            group = group[1:]
        if _head(shell, group[0]) in PRINTING_COMMANDS and group[0].end_byte <= offset:
            return group
    return None


def _is_cluster(word: str, flags: str) -> bool:
    """Whether a word is a cluster of short options (`-euo`) with one of these."""
    return (
        word[:1] in ("-", "+") and word[1:].isalpha() and any(f in word for f in flags)
    )


def _takes_a_value(word: str) -> bool:
    return word in PROGRAM_VALUE_OPTIONS or (
        _is_cluster(word, "oO") and word[-1] in "oO"
    )


def _has_a_program(head: str, args: list[str]) -> bool:
    """Whether an interpreter or a shell is given its program as an argument,
    so that its stdin is data. Unclear cases count as no."""
    if head not in STDIN_PROGRAMS:
        return False
    words = iter(args)
    for word in words:
        # `bash -s` reads stdin, and `bash -c` may run what it reads there.
        if word in STDIN_PATHS or (head != "python" and _is_cluster(word, "cs")):
            return False
        if _takes_a_value(word):
            next(words, None)
        elif word[:1] not in ("-", "+"):
            return True
    return False


def _program_name(shell: _Shell, word) -> str:
    """The base name of a command word, `python3.13` as `python`."""
    name = _head(shell, word)
    return name.rstrip("0123456789.") if name.startswith("python") else name


def _reads_as_data(shell: _Shell, group: list[Any], at: int) -> bool:
    """Whether the word at `at` is an interpreter or a shell with a program of
    its own. Behind a starter the program must look like one, an option, a
    path, a script or a variable: in `docker exec -u node app tee x` the word
    is a user."""
    after = group[at + 1 :]
    args = [_word(shell, w) for w in after]
    if at and _word(shell, group[at - 1]) in ("-u", "--user"):
        return False
    if not _has_a_program(_program_name(shell, group[at]), args):
        return False
    return (
        at == 0
        or args[0].startswith("-")
        or "/" in args[0]
        or args[0].endswith(SCRIPT_SUFFIXES)
        or _is_expansion(after[0])
    )


def _group_runs_text(shell: _Shell, group: list[Any], piped: bool) -> bool:
    """`_runs_text` for one simple command."""
    name = _head(shell, group[0])
    words = group if name in STARTERS else group[:1]
    data = {
        at for at in range(len(words)) if piped and _reads_as_data(shell, group, at)
    }
    if 0 in data:
        return False
    # Not the end of the search: `docker exec -u node -w /x app sh`.
    heads = [_program_name(shell, w) for at, w in enumerate(words) if at not in data]
    if heads[0] in TEXT_RUNNERS or any(h in STARTED for h in heads[1:]):
        return True
    unknown = words if name in RUNNER_PROGRAMS and not data else words[:1]
    return any(_is_expansion(w) for w in unknown)


def _runs_text(shell: _Shell, node, piped: bool = False) -> bool:
    """Whether a command in the tree under `node` may run text it is given: its
    name is in `TEXT_RUNNERS` or unknown (`$X`), or a command such as `sudo` or
    `docker` starts one of them. With `piped` the text comes on stdin."""
    return any(
        _group_runs_text(shell, group, piped)
        for command in shell._subtree(node)
        if command.type == "command"
        for group in _commands(shell, command)
    )


def _ends_the_text(shell: _Shell, stage) -> bool:
    """Whether a pipeline stage reads the text as data: what comes out of it is
    the output of its own program."""
    if stage.type == "redirected_statement":
        stage = stage.child_by_field_name("body")
    if stage is None or stage.type != "command":
        return False
    group = _commands(shell, stage)[0]
    words = group if _head(shell, group[0]) in STARTERS else group[:1]
    return any(_reads_as_data(shell, group, at) for at in range(len(words)))


def _keeps_text(shell: _Shell, node, parent) -> bool:
    """Whether `parent` holds the printed text of `node` for another command."""
    if parent.type == "command":  # `printf -v X "$(echo …)"`
        words = _commands(shell, parent)[0]
        return [_word(shell, w) for w in words[:2]] == ["printf", "-v"]
    if parent.type == "for_statement":
        return node.type != "do_group"  # its value list
    return parent.type in KEEPING_NODES


def _given_to_a_runner(shell: _Shell, node, parent) -> bool:
    """Whether `parent` runs the printed text of `node`: as an argument, or as
    the command itself (`$(echo …)`)."""
    if parent.type == "command_name":
        return node.type in CODE_NODES
    return (
        parent.type == "command"
        and node.type != "command_name"
        and _runs_text(shell, parent)
    )


def _printed_text_may_run(shell: _Shell, group: list[Any]) -> bool:
    """Whether the text a printing command writes may be run by the same call.

    The text is followed outwards: into the later stages of a pipeline, into
    the command a `$(…)` or `<(…)` around it belongs to, and into what keeps it:
    a variable (also of a `for` loop), a `< <(…)`, a function or a file. For
    these, any command of the call that runs text counts, for a file only when
    the call names it again. An extra hit leaves the call unresolved, a missed
    one would drop a write. `exec > x.sh` is not followed."""
    kept = _word(shell, group[1]) == "-v"  # `printf -v X` sets X
    files: list[Any] = []
    node = group[0]
    while (parent := node.parent) is not None:
        if parent.type == "pipeline":
            later = [c for c in parent.named_children if c.start_byte > node.start_byte]
            if any(_runs_text(shell, c, piped=True) for c in later):
                return True
            text = list(
                itertools.takewhile(lambda c: not _ends_the_text(shell, c), later)
            )
            files += [w for c in text for w in _written_files(shell, c)]
            if len(text) < len(later):
                break
        elif parent.type == "redirected_statement":
            files += _written_files(shell, parent)
        elif _given_to_a_runner(shell, node, parent):
            return True
        kept = kept or _keeps_text(shell, node, parent)
        node = parent
    return (kept and _runs_text(shell, shell.root)) or any(
        _file_may_run(shell, word) for word in files
    )


def _written_files(shell: _Shell, node) -> list[Any]:
    """The words that name a file written under `node`: redirects and `tee`,
    without a descriptor (`2>&1`) and a device (`/dev/null`)."""
    found = []
    for n in shell._subtree(node):
        if n.type == "file_redirect" and not any(c.type == "<" for c in n.children):
            # The words after the first are arguments, see `_commands`.
            found += n.children_by_field_name("destination")[:1]
        elif n.type == "command":
            words = _commands(shell, n)[0]
            tee = [i for i, w in enumerate(words) if _head(shell, w) == "tee"]
            found += words[tee[0] + 1 :] if tee else []
    return [w for w in found if w.type != "number" and _word(shell, w) not in DEVICES]


def _file_may_run(shell: _Shell, word) -> bool:
    """Whether the call names a file it wrote again, and holds a command that
    runs text, a runner (`timeout 60 ./x.sh`) or the file itself (`./x.sh`).
    A file named by a variable counts as named again; a note (`x.md`) is no
    program."""
    if word.type == "process_substitution":  # `> >(bash)`
        return _runs_text(shell, word)
    if _is_expansion(word):
        return _runs_text(shell, shell.root)
    name = _head(shell, word)
    later = shell._data[word.end_byte :].decode("utf-8", "surrogatepass")
    if name.endswith(NOTE_SUFFIXES):
        return False
    if not name or not re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w.-])", later):
        return False
    if _runs_text(shell, shell.root):
        return True
    heads = {
        _head(shell, group[0])
        for n in shell._walk()
        if n.type == "command"
        for group in _commands(shell, n)
    }
    return bool(heads & (STARTERS | {name}))


def _program_runs_more(text: str) -> bool:
    """Whether a shell program holds a write in text, or runs a shell, an
    interpreter, `eval` or `source` of its own: then the strict rule reads
    the call around it, not its commands."""
    if (
        LIST_CALL_RE.search(text)
        or any(_is_text(text, w) for w in _writes(text))
        or any(_is_text(text, m) for m in PR_MERGE_WRAPPER_RE.finditer(text))
    ):
        return True
    inner = _Shell(text)
    for node in inner._walk():
        head = node.child_by_field_name("name") if node.type == "command" else None
        if head is not None and (
            os.path.basename(_word(inner, head)) in NESTED_PROGRAM_HEADS
        ):
            return True
    return False


def _forge_write_artefacts(
    command: str,
    result: str,
    gitlab_host: str,
    failed: bool = False,
    folded: bool = False,
) -> tuple[list[dict[str, Any]], bool, list[str], list[dict[str, Any]]]:
    """What a command's forge writes wrote to, as their output names it.

    Each write is matched with the report lines its output carries: its own
    number and `-R`, a URL alone on a line or a CLI status line — never a
    link standing in running text. A refused call ran nothing. A write whose
    target stays unknown is reported as unresolved, not guessed.

    The third value lists the review-thread node ids of GraphQL thread
    mutations whose target is otherwise unknown. Such a write does not make
    the call unresolved by itself; the caller reports the call as unresolved
    until the forge has named each thread's pull request.

    The fourth value does the same for GitLab REST writes that name their
    project only by its numeric id (`_project_id_target`). A call that holds
    both kinds stays unresolved."""
    if refused(result, failed):
        return [], False, [], []
    # `folded` is passed in for a sole shell program: its text was folded
    # with the call around it, so folding it again finds nothing.
    folded = folded or _joined(command) != command
    command = _joined(command)
    program = _sole_shell_program(command, gitlab_host)
    if program is not None:
        return _forge_write_artefacts(program, result, gitlab_host, failed, folded)
    call = _Call(command, result, gitlab_host, failed)
    call.folded = folded
    writes = sorted(_writes(command), key=lambda w: _write_order(command, w))
    wrapper = _wrapper_targets(command, result)
    found: list[dict[str, Any]] = list(wrapper or [])
    threads: list[str] = []
    by_id: list[dict[str, Any]] = []
    unresolved = wrapper is None
    about_prs = bool(wrapper) or wrapper is None  # a write concerning a PR, MR or issue
    # A call in list form (`["gh", "pr", …]`) only occurs inside a script.
    text_writes = bool(LIST_CALL_RE.search(command))
    about_prs = about_prs or text_writes
    # `pr-merge.sh` written into a heredoc or a quoted text is a write in text.
    if any(_is_text(command, m) for m in PR_MERGE_WRAPPER_RE.finditer(command)):
        about_prs = text_writes = True
    shell = _shell(command)
    for write in [*writes, *PR_MERGE_WRAPPER_RE.finditer(command)]:
        printing = _printing_group(shell, write.start())
        if printing is None:
            continue
        about_prs = True  # a report in the output says that more than echo ran
        if _printed_text_may_run(shell, printing):
            unresolved = True
    for write in writes:
        if not _is_text(command, write) and _printing_group(shell, write.start()):
            continue  # printed as plain words
        if _is_text(command, write):
            # Written into a heredoc or a quoted text: a heredoc may be a
            # script the same call runs, so it is never attributed.
            about_prs = text_writes = True
            continue
        if write.groupdict().get("verb"):
            targets = call.subcommand_targets(write)
        else:
            targets = call.api_targets(write)
        about_prs = about_prs or targets != []
        if targets is None and (ids := _review_thread_ids(command, write, call)):
            threads += ids
        elif targets is None and (numeric := _project_id_target(command, write, call)):
            by_id.append(numeric)
        elif targets is None:
            unresolved = True
        else:
            found += targets
    # Every gh/glab/api/MCP/pr-merge.sh write lands in one of three places —
    # attributed, unresolved, or refused. A target the output names that no
    # write claimed means some write was not understood: the call is unresolved.
    # A script the call runs can write anywhere and print nothing about it;
    # its writes are never attributed, so the call is unresolved.
    if text_writes and _runs_a_program(command):
        unresolved = True
    # A command the parser could not read whole (truncated, not shell, or two
    # lines the grammar glues together) may hide a write it reports as text.
    if (writes or text_writes or wrapper) and _shell(command).misparsed:
        unresolved = True
    if about_prs and not unresolved:
        unresolved = _unclaimed(result, found, text_writes)
    return found, unresolved, list(dict.fromkeys(threads)), by_id


def command_reference_candidates(
    command: str, result: str, is_error: bool = False
) -> set[str]:
    """Find literal key arguments corroborated by a successful tool result.

    The shell parser, not executable names, separates arguments from quoted
    prose and heredocs. These remain hints: a successful command may merely
    print a key; it proves neither an issue's existence nor its provider.
    """
    if is_error or refused(result, is_error) or FAILED_OUTPUT_RE.search(result):
        return set()
    shell = _shell(_joined(command))
    if shell.misparsed:
        return set()
    result_keys = tickets_in(result)
    found = set()
    for node in shell._walk():
        if node.type != "command":
            continue
        for arg in node.children_by_field_name("argument"):
            # Do not interpret substitutions, expansions or concatenations as
            # literal IDs. Commands inside substitutions are visited separately.
            if arg.type not in {"word", "string", "raw_string"}:
                continue
            text = shell.source[shell._char[arg.start_byte] : shell._char[arg.end_byte]]
            key = unquote(text)
            if TICKET_RE.fullmatch(key) and key in result_keys:
                found.add(key)
    return found


def payload_reference_candidates(payload: dict[str, Any]) -> set[str]:
    """Hints from explicit reference fields; no MCP tool-name assumptions."""
    found = set()
    for field in ("ticket", "issue_key", "work_item", "reference"):
        value = payload.get(field)
        if isinstance(value, str) and TICKET_RE.fullmatch(value):
            found |= tickets_in(value)
    return found


def _mcp_write_artefacts(
    payload: dict[str, Any], result: str, is_error: bool = False
) -> list[dict[str, Any]]:
    """The PR/issue an MCP GitHub write addressed.

    The input's owner/repo/number is the identity when present; a create names
    its result by the `html_url` field. A URL echoed from a body is neither.
    A call the harness refused, or one that failed, wrote nothing."""
    if is_error:
        return []
    owner, repo = payload.get("owner"), payload.get("repo")
    number = payload.get("pullNumber") or payload.get("issue_number")
    if isinstance(owner, str) and isinstance(repo, str) and str(number or "").isdigit():
        is_issue = (
            "issue" in str(payload.get("method", "")) or "issue_number" in payload
        )
        kind = "issue" if is_issue else "pull"
        return [
            dict(
                artefact(GITHUB_HOST, f"{owner}/{repo}", kind, int(str(number))),
                origin="acted",
            )
        ]
    try:
        data = json.loads(result)
    except ValueError:
        data = None
    link = data.get("html_url") or data.get("url") if isinstance(data, dict) else None
    named = (
        artefacts_in_text(link) if isinstance(link, str) else artefacts_in_text(result)
    )
    return _with_origin(named[:1], "created")


def _result_text(block: dict[str, Any]) -> str:
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    return ""


def tickets_in(text: str) -> set[str]:
    return {
        m["key"]
        for m in TICKET_RE.finditer(text)
        if m["key"].split("-", 1)[0] not in NOT_A_TICKET_PREFIX
    }


#: The tool that runs a Code Mode script; its text stands in `code`.
CODE_MODE_TOOL = "REPL"
# `gh api graphql -F query=@refs.gql`: the query stands in a file.
# Only a whole shell argument counts: `query=@'/a/refs.gql'.mut` names another file,
# and `query=@'/a'/refs.gql` names /a/refs.gql. A part with a blank is none: the
# quote can be the end of an outer string.
WORD_PART = r"""(?:'[^'\s]*'|"[^"$`\\\s]*"|[^\s'"$`\\;|&<>()])"""
QUERY_FILE_RE = re.compile(
    rf"""(?:"query=@[^"$`\\\n]+"{WORD_PART}*|'query=@[^'\n]+'{WORD_PART}*"""
    rf"""|(?<!["'\w-])query=@{WORD_PART}+)(?=[\s;|&<>)]|$)"""
)
# The same argument in the text of a Code Mode script: `query=@` and a variable
# before the name.
CODE_QUERY_FILE_RE = re.compile(r"query=@(?:\$\{\w+\}|[\w./-])+")


def _query_file(argument: str) -> str:
    """The path in a match of QUERY_FILE_RE, without the quotes."""
    word = re.sub(r"""(["'])(.*?)\1""", r"\2", argument)
    return word.removeprefix("query=@")


class _QueryFiles:
    """Files the session wrote with `Write`, so that a GraphQL call reading its
    query from one of them can be told from a mutation.

    Only a file whose text the transcript shows is known. A later call that
    names the file for anything but `query=@`, or one of its directories as a
    whole, may have changed it, so the file is unknown again from there on.

    The text of a Code Mode script is no call where the transcript records the
    calls of such scripts: a directory in it changes nothing. A file name in it
    still counts, because the records of a script come only when it ends."""

    def __init__(self) -> None:
        self.texts: dict[str, str] = {}
        self.calls_recorded = False

    def note_record(self, event: dict[str, Any], block: dict[str, Any]) -> None:
        """A tool call made inside a Code Mode script has a record of its own."""
        inside = event.get("isVirtual") is True
        if inside and block.get("name") not in {None, CODE_MODE_TOOL}:
            self.calls_recorded = True

    def note(self, name: str, payload: dict[str, Any], failed: bool) -> None:
        path, text = payload.get("file_path"), payload.get("content")
        script_text = name == CODE_MODE_TOOL and self.calls_recorded
        argument = CODE_QUERY_FILE_RE if script_text else QUERY_FILE_RE
        named = "\n".join(
            argument.sub("", v if isinstance(v, str) else json.dumps(v))
            for v in payload.values()
        )
        for known in list(self.texts):
            parents = [str(p) for p in Path(known).parents if len(p.parts) > 1]
            whole = "|".join(map(re.escape, parents)) or "(?!)"
            if known.rsplit("/", 1)[-1] in named or (
                not script_text
                and re.search(rf"(?:{whole})(?:/[*.]?)?(?=[\s'\";|&)`]|$)", named)
            ):
                del self.texts[known]
        written = isinstance(path, str) and isinstance(text, str)
        if name == "Write" and not failed and written:
            self.texts[path] = text

    def without_reads(self, command: str) -> str:
        """`command` with each known file that holds no mutation replaced by
        a plain query, which `_writes` skips."""

        def known_query(match: re.Match[str]) -> str:
            text = self.texts.get(_query_file(match.group(0)))
            if text is None or "mutation" in text:
                return match.group(0)
            return "query=QUERY"

        return QUERY_FILE_RE.sub(known_query, command)


class _ArtefactScan:
    """State of one pass over a transcript: pending tool calls and what they named."""

    def __init__(self, gitlab_host: str, context: str) -> None:
        self.gitlab_host = gitlab_host
        self.context = context
        self.reference_candidates: list[dict[str, str]] = []
        self.pending: dict[str, tuple[str, dict[str, Any]]] = {}
        self.by_url: dict[str, dict[str, Any]] = {}
        self.tickets: set[str] = set()
        self.unresolved: list[str] = []
        self.review_thread_writes: list[dict[str, Any]] = []
        self.project_id_writes: list[dict[str, Any]] = []
        self.query_files = _QueryFiles()

    def keep(self, found: list[dict[str, Any]]) -> None:
        for item in found:
            have = self.by_url.get(item["url"])
            if not have or ORIGIN_RANK[item["origin"]] > ORIGIN_RANK[have["origin"]]:
                self.by_url[item["url"]] = item

    def mention(self, text: str) -> None:
        self.keep(_with_origin(artefacts_in_text(text), "mentioned"))

    def outward_writes(self, command: str, result: str, is_error: bool) -> None:
        """The target of a curl write or a Gerrit write is not a native
        artefact: unknown, never silence. A refused call ran nothing."""
        if refused(result, is_error):
            return
        command = _joined(command)
        command = _sole_shell_program(command) or command
        self.unresolved += [
            squeeze(f"curl -X {method} {url}", 200)
            for method, url in _http_writes(command)
        ]
        # Every patch set is a push of its own; the change is listed once.
        for line in _gerrit_writes(command, result):
            if (line := squeeze(line, 200)) not in self.unresolved:
                self.unresolved.append(line)

    def tool_use(self, block: dict[str, Any]) -> None:
        payload = block.get("input") or {}
        if not isinstance(payload, dict):
            return
        self.pending[block.get("id", "")] = (block.get("name", ""), payload)

    def tool_result(self, block: dict[str, Any]) -> None:
        name, payload = self.pending.pop(block.get("tool_use_id", ""), ("", {}))
        result = _result_text(block)
        command = payload.get("command")
        failed = refused(result, bool(block.get("is_error")))
        self.query_files.note(name, payload, failed)
        if isinstance(command, str):
            found, lost, threads, by_id = _forge_write_artefacts(
                self.query_files.without_reads(command),
                result,
                self.gitlab_host,
                bool(block.get("is_error")),
            )
            self.keep(found)
            if lost or threads or by_id:
                self.unresolved.append(squeeze(command, 200))
            if threads:
                # The full command is read here; the squeezed one above may
                # end before the ids do.
                self.review_thread_writes.append(
                    {
                        "command": self.unresolved[-1],
                        "thread_ids": threads,
                        "only_review_threads": not lost and not by_id,
                    }
                )
            if by_id:
                self.project_id_writes.append(
                    {
                        "command": self.unresolved[-1],
                        "targets": by_id,
                        "only_project_ids": not lost and not threads,
                    }
                )
            self.outward_writes(command, result, bool(block.get("is_error")))
        elif MCP_WRITE_RE.search(name):
            self.keep(
                _mcp_write_artefacts(payload, result, bool(block.get("is_error")))
            )
        if not block.get("is_error") and not refused(result, False):
            if isinstance(command, str):
                refs = command_reference_candidates(command, result)
            elif FAILED_OUTPUT_RE.search(result) or TOOL_ERROR_TEXT_RE.search(result):
                # A tool that reports an error in its text proves no reference,
                # even when the harness did not flag the result as an error.
                refs = set()
            else:
                refs = payload_reference_candidates(payload)
            context = f"{self.context}#tool={block.get('tool_use_id', '')}"
            self.tickets |= refs
            self.reference_candidates += [
                {"ref": ref, "context": context, "source": "tool-result", "tool": name}
                for ref in sorted(refs)
            ]
        self.mention(result)

    def event(self, event: dict[str, Any]) -> None:
        content = _message(event).get("content")
        if isinstance(content, str):
            self.mention(content)
            return
        if not isinstance(content, list):
            return
        handlers = {
            "tool_use": self.tool_use,
            "tool_result": self.tool_result,
            "text": lambda block: self.mention(block.get("text", "")),
        }
        for block in content or []:
            if isinstance(block, dict) and block.get("type") in handlers:
                self.query_files.note_record(event, block)
                handlers[block["type"]](block)


def event_time(event: dict[str, Any]) -> datetime | None:
    """The event's top-level `timestamp`, or None when it has none or it is
    not ISO 8601. A time without an offset is taken as UTC."""
    stamp = event.get("timestamp")
    if not isinstance(stamp, str):
        return None
    try:
        moment = datetime.fromisoformat(stamp.strip())
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _before(event: dict[str, Any], cutoff: datetime | None) -> bool:
    """True only for an event whose own timestamp is older than `cutoff`.
    An event without a readable timestamp is never before it."""
    if cutoff is None:
        return False
    moment = event_time(event)
    return moment is not None and moment < cutoff


def _registers_calls_only(scan: _ArtefactScan, event: dict[str, Any]) -> None:
    """An event before the scan cutoff: keep its tool calls pending and drop
    the pending call its results answer, nothing else. A call made before the
    cutoff whose result arrives after it is still read, by its result."""
    content = _message(event).get("content")
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "tool_use":
            scan.query_files.note_record(event, block)
            scan.tool_use(block)
        elif block.get("type") == "tool_result":
            name, payload = scan.pending.pop(block.get("tool_use_id", ""), ("", {}))
            failed = refused(_result_text(block), bool(block.get("is_error")))
            scan.query_files.note(name, payload, failed)


def collect_artefacts(
    transcript: Path, gitlab_host: str = "", scan_since: datetime | None = None
) -> dict[str, Any]:
    """Native artifacts plus unassigned, context-preserving reference hints.

    `origin` says how much the transcript supports the link: `created` (the
    command's own output printed the URL), `acted` (a write command named it),
    `mentioned` (a URL appeared somewhere, which includes documentation
    placeholders such as `OWNER/REPO` — a reader weighs those, a fetch skips them).

    With `scan_since`, an event whose timestamp is older is not read
    (`events_before_scan_since` counts them). Each line is checked on its own:
    timestamps in a transcript are not in order.
    """
    scan = _ArtefactScan(gitlab_host, transcript.resolve().as_uri())
    before = 0
    for event in iter_events(transcript):
        if _before(event, scan_since):
            before += 1
            _registers_calls_only(scan, event)
            continue
        scan.event(event)
    items = sorted(
        scan.by_url.values(), key=lambda a: (-ORIGIN_RANK[a["origin"]], a["url"])
    )
    return {
        "artefacts": items,
        # Compatibility projection only; never sufficient to select a tracker.
        "tickets": sorted(scan.tickets),
        "reference_candidates": scan.reference_candidates,
        "unresolved_forge_commands": scan.unresolved,
        # Calls among them that wrote to a review thread named by node id:
        # `thread_ids`, and whether those threads are all the call left
        # unresolved (`only_review_threads`). collect-review-findings.py asks
        # the forge which pull request each thread belongs to.
        "review_thread_writes": scan.review_thread_writes,
        "project_id_writes": scan.project_id_writes,
        "events_before_scan_since": before,
    }


SESSION_ID_RE = re.compile(
    r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE
)


def subagent_transcripts(transcript: Path) -> list[Path]:
    """The session's subagent transcripts: Claude Code keeps each at
    `<session id>/subagents/agent-<agent id>.jsonl` beside `<session id>.jsonl`
    (agents an agent started included, in the same directory), and a Workflow's
    agents one level deeper, at `subagents/workflows/wf_*/agent-*.jsonl`. The
    `.meta.json` files and a workflow's `journal.jsonl` are no transcripts.
    Resolved first: a symlink to the session file names the real directory.

    Only a session file named by its UUID has subagents: a converted transcript
    at a fixed path (`/tmp/retro-codex-session.jsonl`) must not pick up a
    `subagents/` directory somebody else created beside it."""
    session = transcript.resolve()
    if not SESSION_ID_RE.fullmatch(session.stem):
        return []
    directory = session.with_suffix("") / "subagents"
    if not directory.is_dir():
        return []
    # A symlink out of the directory (another session's transcript) is not
    # this session's; it would file that session's writes under this one.
    return sorted(
        p
        for p in directory.rglob("agent-*.jsonl")
        if p.is_file() and p.resolve().is_relative_to(directory)
    )


def session_transcripts(transcript: Path) -> list[Path]:
    """The transcript and its subagents', the main one first."""
    return [transcript, *subagent_transcripts(transcript)]


def _written_before(path: Path, cutoff: datetime) -> bool:
    """The file was last written before `cutoff`, so no event in it is newer:
    the harness appends each event when it happens. Checked on the session of
    2026-11-22: in 1,091 subagent transcripts no event was newer than its file.
    A file copied later only reads as newer, and is then scanned line by line."""
    return path.stat().st_mtime < cutoff.timestamp()


def scan_transcripts(
    paths: list[Path], gitlab_host: str, scan_since: datetime | None = None
) -> dict[str, Any]:
    """`collect_artefacts` over several transcripts of one session.

    An artefact named in more than one keeps its strongest origin, so a PR a
    subagent created and the main loop only mentioned counts as created.

    With `scan_since`, a subagent transcript last written before it is not
    opened (`transcripts_before_scan_since`), and every other transcript is
    read from its events at or after it. The main transcript (`paths[0]`) is
    always read. `transcripts_read` lists the files read, main first."""
    by_url: dict[str, dict[str, Any]] = {}
    merged: dict[str, Any] = {
        "tickets": set(),
        "reference_candidates": [],
        "unresolved_forge_commands": [],
        "review_thread_writes": [],
        "project_id_writes": [],
        "transcripts_read": [],
        "transcripts_before_scan_since": [],
        "events_before_scan_since": 0,
    }
    for index, path in enumerate(paths):
        if index and scan_since is not None and _written_before(path, scan_since):
            merged["transcripts_before_scan_since"].append(path)
            continue
        merged["transcripts_read"].append(path)
        data = collect_artefacts(path, gitlab_host, scan_since)
        merged["events_before_scan_since"] += data["events_before_scan_since"]
        for item in data["artefacts"]:
            have = by_url.get(item["url"])
            if not have or ORIGIN_RANK[item["origin"]] > ORIGIN_RANK[have["origin"]]:
                by_url[item["url"]] = item
        merged["tickets"] |= set(data["tickets"])
        merged["reference_candidates"] += data["reference_candidates"]
        merged["unresolved_forge_commands"] += [
            line
            for line in data["unresolved_forge_commands"]
            # A change that a subagent pushed as well is still one change.
            if not line.startswith(("git push refs/", "gerrit review"))
            or line not in merged["unresolved_forge_commands"]
        ]
        merged["review_thread_writes"] += data["review_thread_writes"]
        merged["project_id_writes"] += data["project_id_writes"]
    merged["tickets"] = sorted(merged["tickets"])
    merged["artefacts"] = sorted(
        by_url.values(), key=lambda a: (-ORIGIN_RANK[a["origin"]], a["url"])
    )
    return merged


def collect(transcript: Path, gitlab_host: str = "") -> dict[str, Any]:
    """The scope of the session `transcript` belongs to: its own events and
    every subagent's (`session_transcripts`)."""
    transcripts = session_transcripts(transcript)
    commands: list[tuple[str, str | None]] = []
    file_paths: set[str] = set()
    days: set[str] = set()
    for path in transcripts:
        more, paths, dates = _read_transcript(path)
        commands += more
        file_paths |= paths
        days |= dates
    candidates, forges, tags = _scan_commands(commands)
    roots, unresolved = _resolve_roots(candidates | file_paths)
    forge_artefacts = scan_transcripts(transcripts, gitlab_host)
    # Without a scan cutoff every transcript is read; `transcripts` names them.
    for key in (
        "transcripts_read",
        "transcripts_before_scan_since",
        "events_before_scan_since",
    ):
        forge_artefacts.pop(key)

    return {
        "transcript": str(transcript),
        # The population the lists below were derived from, the main
        # transcript first, so "no repository" and "the transcript that named
        # it was not read" stay apart. Masked like the collector's.
        "transcripts": [mask(str(p)) for p in transcripts],
        "repositories": sorted(roots),
        "days": sorted(days),
        "forge_slugs": sorted(forges),
        "tags": sorted(tags),
        # Not truncated. This is the list whose whole purpose is "read these,
        # a missing repository hides here", and a silent [:20] would drop the
        # entries a long session most needs to see.
        # Raw transcript text, so masked like every other snippet.
        "unresolved_paths": sorted(mask(p) for p in unresolved),
        "commands_scanned": len(commands),
        # Native artifacts, opaque references and unresolved writes stay distinct.
        **forge_artefacts,
    }


# How many unresolved paths the text rendering shows before pointing at the
# JSON. The JSON is never truncated.
TEXT_UNRESOLVED_LIMIT = 20


def contexts_text(contexts: list[str]) -> str:
    """Where a reference was seen, for one line of text output. The JSON output
    holds every context."""
    if len(contexts) == 1:
        return f"context: {contexts[0]}"
    return (
        f"{len(contexts)} contexts, first: {contexts[0]};"
        " --output-format json lists them"
    )


def _written_lines(scope: dict[str, Any], owned: list[dict[str, Any]]) -> list[str]:
    if not owned and not scope["tickets"]:
        return []
    lines = ["", "PRs, MRs and issues this session created or wrote to:"]
    lines += [f"  {a['origin']:<8} {a['url']}" for a in owned]
    if scope["tickets"]:
        lines.append("  Unresolved reference candidates (not tracker identities):")
        contexts: dict[str, list[str]] = {}
        for ref in scope.get("reference_candidates", []):
            contexts.setdefault(ref["ref"], []).append(ref["context"])
        lines += [
            f"    {ref} ({contexts_text(seen)})" for ref, seen in contexts.items()
        ]
    return lines


def render_text(scope: dict[str, Any]) -> str:
    repos = scope["repositories"]
    lines = [
        f"Scope: {len(repos)} repositories · {', '.join(scope['days']) or 'no timestamps'}"
        + (f" · tags {', '.join(scope['tags'])}" if scope["tags"] else ""),
        "",
    ]
    lines += [f"  {r}" for r in repos] or ["  (none found — check the transcript path)"]
    if scope["forge_slugs"]:
        lines += ["", "Forge repositories addressed by slug (may have no local clone):"]
        lines += [f"  {s}" for s in scope["forge_slugs"]]
    owned = [a for a in scope["artefacts"] if a["origin"] != "mentioned"]
    lines += _written_lines(scope, owned)
    mentioned = len(scope["artefacts"]) - len(owned)
    if mentioned:
        lines.append(
            f"  (+{mentioned} only mentioned — --output-format json lists them)"
        )
    if scope["unresolved_forge_commands"]:
        lines.append(
            f"  {len(scope['unresolved_forge_commands'])} forge or HTTP writes named"
            " no resolvable target — --output-format json lists them"
        )
    unresolved = scope["unresolved_paths"]
    if unresolved:
        shown = unresolved[:TEXT_UNRESOLVED_LIMIT]
        lines += [
            "",
            f"{len(unresolved)} paths could not be resolved to a repository — read these,",
            "they are where a missing entry hides (a shell variable, a relative path",
            "whose directory the transcript does not record, or a directory since",
            "removed):",
        ]
        lines += [f"  {p}" for p in shown]
        if len(unresolved) > len(shown):
            # Named, not silent. The JSON carries all of them; a text list that
            # quietly stopped at twenty would hide exactly what this section is
            # for on the long sessions that need it most.
            lines.append(
                f"  … showing {len(shown)} of {len(unresolved)};"
                " --output-format json has the rest"
            )
    transcripts = scope["transcripts"]
    line = f"transcripts read: 1 main + {len(transcripts) - 1} subagent"
    if len(transcripts) > 1:
        line += " (--output-format json lists them)"
    lines += [
        "",
        line,
        f"({scope['commands_scanned']} Bash commands scanned. Complete where the transcripts are:",
        "a repository reached only through a tool that took no path cannot appear here.)",
    ]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    use_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transcript-file", required=True, type=Path)
    parser.add_argument("--output-format", choices=("text", "json"), default="text")
    parser.add_argument(
        "--gitlab-host",
        default=os.environ.get("GITLAB_HOST", "gitlab.com"),
        help="host for a `glab ... -R group/project` that names no host (default: $GITLAB_HOST)",
    )
    args = parser.parse_args(argv[1:])

    if not args.transcript_file.is_file():
        print(f"no such transcript: {args.transcript_file}", file=sys.stderr)
        return 2

    scope = collect(args.transcript_file, args.gitlab_host)
    if args.output_format == "json":
        print(json.dumps(scope, indent=2))
    else:
        print(render_text(scope))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
