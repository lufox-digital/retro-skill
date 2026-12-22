#!/usr/bin/env -S uv run --script
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
#
# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "markdown-it-py==4.3.0",
#     "mdit-py-plugins==0.7.0",
# ]
# ///

"""
scan-memory-inventory.py — inventory already-written local memory stores and emit promotable findings.

Front-end for the `/retro promote` mode. Where detect-mechanical.py reads a
session transcript (the "flow"), this scans the accumulated, cwd-scoped memory
files (the "stock") that Claude Code's default memory behaviour writes to
~/.claude/projects/<slug>/memory/, and emits findings the existing retro
pipeline (classify -> approve -> materialize) can promote upward to their
correct destination (skill-update > project-rule > personal-rule; never
project-local memory). A separate `drain` subcommand tombstones a source file
AFTER its upward write has been confirmed — it never deletes.

MEMORY.md is read twice: as the index of the note files, and for the knowledge
written into it directly. Older stores keep their notes as `## ` sections of
MEMORY.md with no note files at all, so each such section (and the text before
the first one, the "preamble") is emitted as its own C3 finding with
current_location "project-local-memory-inline". Lines that link to a note file
present in the store are that note's index entries and stay out of the unit.
`drain MEMORY.md --expect-sha256 <unit sha>` moves one unit into
.promoted/MEMORY-inline-<date>.md; MEMORY.md itself is never tombstoned whole.

The output envelope mirrors detect-mechanical.py so pipeline stages 4-10 consume
it unchanged. Each finding carries an existing classification-heuristic signal
(C3 memory_drift for memory-store files, B8 wrong_destination for opt-in flagged
project-local stores) plus the verbatim Why / How-to-apply prose and a
content_sha256 used as both an idempotency key and a drain race-check.

Promote checks ALL memories: by default every project slug under the memory
root is scanned, not just the current one.

A second source, on by default, enumerates the `## ` sections of the
always-loaded global rules file (~/.claude/CLAUDE.md), and the text before the
first one, as C2 cross-project-pattern findings, so rules that outgrew the personal scope can be
promoted into the owning skill. Each finding carries `section_chars`, the
section's size, so a run can start with the largest sections. Pass
--exclude-global-rules to leave the file out; --include-global-rules, the
former opt-in, is still accepted and changes nothing. This source is
scan-only: the `drain` subcommand keeps refusing anything outside a
<slug>/memory/ store — a global-rule drain is an approval-gated agent edit that
removes the section only after the upward write is verified (see
references/promote-mode.md).

A third source, on by default, reads the other files that load for this user
only: ~/.claude/rules/**/*.md, ~/.claude/docs/*.md, ~/.codex/AGENTS.md and the
AGENTS.md or CLAUDE.md of a projects root (a directory outside any repository
that holds several). Each `## ` section, the text before the first one, or a
file without one as a whole, is a C2 finding whose current_location names the
store and whose `unit` says which part it is; a unit that touches a block a
tool manages carries `managed_block`. Pass
--exclude-personal-stores to leave them out. Like the global rules file, this
source is scan-only.

Usage:
    uv run scan-memory-inventory.py [--project SLUG] [--memory-root PATH] \
        [--include-flagged-locations] [--project-dir PATH] \
        [--exclude-global-rules] [--global-rules-file PATH] \
        [--exclude-personal-stores] [--claude-dir PATH] [--codex-rules-file PATH] \
        [--projects-root PATH ...] [--output-format json|text]
    uv run scan-memory-inventory.py drain PATH [--memory-root PATH] [--expect-sha256 HEX]
        (PATH = MEMORY.md drains the one inline unit whose content_sha256 is HEX;
        --expect-sha256 is then required)
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

# The tests load this script by path, so its directory is not on sys.path there.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from utf8_stdio import use_utf8_output

try:
    from markdown_it import MarkdownIt
    from markdown_it.rules_block import StateBlock, html_block
    from markdown_it.token import Token
    from mdit_py_plugins.front_matter import front_matter_plugin
except ImportError:  # pragma: no cover - depends on how the script is started
    sys.exit(
        "scan-memory-inventory.py reads Markdown with markdown-it-py and "
        "mdit-py-plugins, and one of them is not installed here. Run it with "
        "`uv run <path>/scan-memory-inventory.py` (the dependencies are declared "
        "in the script header)."
    )


def _load_sibling(filename: str):
    """A sibling script, loaded by path: its name is hyphenated like ours."""
    path = Path(__file__).resolve().parent / filename
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_masking = _load_sibling("mask-secrets.py")
_projects_root = _load_sibling("projects-root.py")

CLAUDE_DIR_NAME = ".claude"
CLAUDE_MD = "CLAUDE.md"
DEFAULT_PROJECTS_DIR = Path.home() / CLAUDE_DIR_NAME / "projects"
INDEX_FILE = "MEMORY.md"
TOMBSTONE_DIR = ".promoted"
WHY_MARKER = "**Why:**"
HOWTO_MARKER = "**How to apply:**"
SECTION_MARKER = re.compile(r"^\*\*[A-Za-z].*?:\*\*", re.MULTILINE)
# Files inside a memory/ dir that are never themselves promotable stock.
SKIP_NAMES = {INDEX_FILE}

# Language that asserts a PENDING state: something still open, not yet done,
# waiting on someone. A note carrying it was true when written and turns false
# the moment the awaited thing happens, without a word of its text changing -
# so it is the one class of note that has to be re-verified rather than merely
# promoted. The index line matters most: MEMORY.md is loaded into every
# session, so a stale pending claim there misleads each one.
#
# Chosen by reading, not by listing likely words. The first version flagged 51
# of 335 notes on a real multi-project store, 7 of them genuinely pending: 14%.
# Reading every hit showed where the noise came from. `blocked`/`blocks` gave
# ~15 hits and not one pending claim - `mergeState=BLOCKED`, a status enum,
# `content-blocks`, "composer blocks ^12" are mechanisms. Bare `waiting` and
# `pending` were exit codes and API states. And 125 of the 335 notes are German,
# where the English pattern saw nothing; German state words were 6 of 8
# correct. This version flags 19, 13 of them pending (68%), missing none of the
# 13 the first one or this one found. Those numbers come from the same notes
# the words were chosen on, so expect lower precision on notes not yet seen.
#
# `unreleased` stays - it is the word the note that prompted this carried on
# its index line - but not as `[Unreleased]` (a CHANGELOG heading) or as the
# tail of a compound like `merged-but-unreleased` (a past event).
PENDING_STATE_RE = re.compile(
    r"(?:\b(?:still open|remains open|not yet|waits? on|waiting (?:on|for)|"
    r"until (?:it|they|then)|pending (?:user|review|approval|decision|choice)|"
    r"steht aus|stehen aus|ausstehend|noch nicht|noch offen|bleibt offen|"
    r"wartet auf|warten auf)\b"
    r"|(?<![\[\w-])(?:unreleased|unveröffentlicht)\b)",
    re.IGNORECASE,
)

# A feedback note states a rule, and a rule speaks in conditionals - "until the
# gate is green", "not yet merged means…". None of that is a claim that
# something is open now, and feedback notes carried most of the noise in both
# languages, so they are not examined for pending state at all.
PENDING_STATE_SKIP_TYPES = {"feedback"}


def _pending_state_phrases(text: str) -> list[str]:
    """The distinct pending-state phrases in `text`, lower-cased and sorted."""
    return sorted({m.group(0).lower() for m in PENDING_STATE_RE.finditer(text)})


def _iter_slug_dirs(memory_root: Path, project: str | None) -> list[tuple[str, Path]]:
    """Return [(slug, memory_dir)] to scan.

    Promote's aim is to check ALL memories, so by default every project slug
    that has a memory/ dir is scanned (de-siloing the worktree-vs-parent split).
    --project narrows to one explicit slug.
    """
    if project:
        slugs = [project]
    elif memory_root.exists():
        slugs = sorted(
            p.name
            for p in memory_root.iterdir()
            if p.is_dir() and (p / "memory").is_dir()
        )
    else:
        slugs = []
    return [(slug, memory_root / slug / "memory") for slug in slugs]


def _parse_frontmatter(text: str) -> dict[str, Any]:
    """Tolerant reader of the frontmatter's YAML lines (no PyYAML).

    Returns the top-level key/value pairs; a key with an empty value followed by
    indented `key: value` lines (e.g. `metadata:`) becomes a nested dict.
    """
    block = _front_matter(text)
    if block is None:
        return {}
    fm: dict[str, Any] = {}
    last_map_key: str | None = None
    for line in block[0].split("\n"):
        content = line.strip()
        if not content or content[0] == "#" or ":" not in content:
            continue
        key, _, value = content.partition(":")
        key = key.strip()
        if not key:
            continue
        value = value.strip().strip("\"'")
        indent = line[:1] in (" ", "\t")
        if indent and last_map_key and isinstance(fm.get(last_map_key), dict):
            fm[last_map_key][key] = value
        elif value == "":
            fm[key] = {}
            last_map_key = key
        else:
            fm[key] = value
            last_map_key = None
    return fm


def _frontmatter_end(text: str) -> int:
    """Index of the first character after the closing frontmatter fence."""
    block = _front_matter(text)
    return block[1] if block else 0


def _extract_section(body: str, marker: str) -> str | None:
    """Return the prose of a `**Marker:**` section up to the next bold marker."""
    idx = body.find(marker)
    if idx == -1:
        return None
    start = idx + len(marker)
    nxt = SECTION_MARKER.search(body, start)
    end = nxt.start() if nxt else len(body)
    section = body[start:end].strip()
    return section or None


def _read_finding(
    path: Path, slug: str, index_path: Path | None
) -> dict[str, Any] | None:
    """Build one C3 promotable-memory finding from a memory file, or None."""
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    text = raw.decode("utf-8", errors="replace")
    fm = _parse_frontmatter(text)
    body = text[_frontmatter_end(text) :].strip()
    metadata = fm.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    description = str(fm.get("description", ""))
    note_type = str(metadata.get("type") or fm.get("type") or "")
    if note_type in PENDING_STATE_SKIP_TYPES:
        pending, pending_in_index = [], False
    else:
        pending = _pending_state_phrases(body + "\n" + description)
        pending_in_index = bool(_pending_state_phrases(description))
    return {
        "signal": "C3",
        "name": "memory_drift",
        "source_path": str(path),
        "source_slug": slug,
        "index_path": str(index_path) if index_path else None,
        "content_sha256": hashlib.sha256(raw).hexdigest(),
        "title": fm.get("name") or fm.get("description") or path.stem,
        "description": fm.get("description", ""),
        "why": _extract_section(body, WHY_MARKER) or "",
        "how_to_apply": _extract_section(body, HOWTO_MARKER) or "",
        "origin_session_id": metadata.get("originSessionId", ""),
        "current_location": "project-local-memory",
        # Re-verify before promoting. `pending_state_in_index` is the sharper
        # of the two: a match in the description is a match in MEMORY.md.
        "pending_state": pending,
        "pending_state_in_index": pending_in_index,
    }


def _flagged_findings(cwd: Path) -> list[dict[str, Any]]:
    """Opt-in B8 findings for deprecated project-local rule stores."""
    findings: list[dict[str, Any]] = []
    candidates: list[tuple[Path, str]] = [(cwd / CLAUDE_MD, "project-CLAUDE.md")]
    feedback_dir = cwd / "docs" / "feedback"
    if feedback_dir.is_dir():
        candidates += [(p, "docs/feedback") for p in sorted(feedback_dir.glob("*.md"))]
    for path, which in candidates:
        if not path.is_file():
            continue
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        text = raw.decode("utf-8", errors="replace")
        body = text[_frontmatter_end(text) :].strip()
        fm = _parse_frontmatter(text)
        findings.append(
            {
                "signal": "B8",
                "name": "wrong_destination_materialization",
                "source_path": str(path),
                "which_wrong_file": which,
                "content_sha256": hashlib.sha256(raw).hexdigest(),
                "title": fm.get("name") or path.stem,
                "description": fm.get("description", ""),
                "why": _extract_section(body, WHY_MARKER) or "",
                "how_to_apply": _extract_section(body, HOWTO_MARKER) or "",
                "current_location": "project-local-rule",
            }
        )
    return findings


# CommonMark with its HTML blocks, so that a comment is a block of its own,
# and the frontmatter a note or a rules file can start with.
_MD = MarkdownIt("commonmark").use(front_matter_plugin)


def _comment_block(state: StateBlock, start: int, end: int, silent: bool) -> bool:
    """CommonMark's HTML block, for a comment only. Any other HTML line, such
    as an XML-like tag a rules file wraps its sections in, is read as text, so
    a `## ` line after it is still a heading."""
    if not state.src.startswith("<!--", state.bMarks[start] + state.tShift[start]):
        return False
    return html_block(state, start, end, silent)


_MD.block.ruler.at(
    "html_block", _comment_block, {"alt": ["paragraph", "reference", "blockquote"]}
)
# Markdown ends a line at LF, CR or CRLF only. str.splitlines also ends one at
# a form feed or U+2028, which would put the parser's line numbers off.
_LINE = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")


def _split_lines(text: str) -> list[str]:
    """The lines of `text` with their line ends, as the parser counts them."""
    return _LINE.findall(text)


def _line_starts(lines: list[str]) -> list[int]:
    """The offset of each line, then the offset of the end of the text."""
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))
    return starts


def _front_matter(text: str) -> tuple[str, int] | None:
    """The content of a leading frontmatter block and the offset after its
    closing line, or None; a block left open is no frontmatter."""
    tokens = _MD.parse(text)
    if not tokens or tokens[0].type != "front_matter" or tokens[0].map is None:
        return None
    return tokens[0].content, _line_starts(_split_lines(text))[tokens[0].map[1]]


def _is_boundary(token: Token) -> bool:
    """A `#` or `##` heading outside any list or quote, the headings that
    bound a unit. A `###` stays inside its section, and a line over a run of
    `-` or `=` (a setext heading) is text: the stores write headings with `#`.
    A `#` line inside a code block, an HTML comment or the frontmatter is
    no heading; a comment left open swallows every later heading. A comment
    that opens after other text on its line is no HTML block, so a `## ` line
    in it still counts."""
    return (
        token.type == "heading_open"
        and token.level == 0
        and token.markup in ("#", "##")
    )


def _code_lines(token: Token) -> list[tuple[int, str]]:
    """(line number, text) of each content line of a fence or an indented code
    block; the lines that open and close a fence are not among them."""
    if token.map is None:
        return []
    content = token.content.split("\n")
    if content[-1] == "":
        content.pop()
    first = token.map[0] + (token.type == "fence")
    return [
        (first + n, line) for n, line in enumerate(content) if first + n < token.map[1]
    ]


def _prose_lines(text: str) -> list[str]:
    """Lines a reader reads: no leading frontmatter, no heading, no line that
    opens or closes a fence, no HTML comment, no blank. Inside a code block
    every other line is content, a `# ` comment or a shorter fence run too."""
    lines = [line.strip() for line in _split_lines(text)]
    for at, token in enumerate(_MD.parse(text)):
        if token.map is None:
            continue
        start, end = token.map
        if token.type in ("fence", "code_block"):
            lines[start:end] = [""] * (end - start)
            for number, line in _code_lines(token):
                lines[number] = line.strip()
        elif (
            # The plugin also reads a list item whose text starts with three
            # dashes, as in "- `--quick`", as frontmatter: only the first
            # token is.
            (token.type == "front_matter" and at == 0)
            or (token.type == "heading_open" and token.markup.startswith("#"))
            or token.type == "html_block"  # a comment (_comment_block)
        ):
            lines[start:end] = [""] * (end - start)
    return [line for line in lines if line]


# A block a tool writes and removes itself, as Plannotator does:
# <!-- name:start ... --> ... <!-- name:end -->
MANAGED_START = re.compile(r"<!--\s*([\w.-]+):start\b")
MANAGED_END = re.compile(r"<!--\s*([\w.-]+):end\b")


def _managed_block(text: str, start: int, end: int) -> str | None:
    """The name of a tool-managed block that the unit [start, end) touches."""
    open_at: dict[str, int] = {}
    blocks: list[tuple[str, int, int]] = []
    for m in sorted(
        [*MANAGED_START.finditer(text), *MANAGED_END.finditer(text)],
        key=lambda m: m.start(),
    ):
        if m.re is MANAGED_START:
            # The block includes its marker lines: a unit that holds one,
            # also at its end, is marked, so no removal cuts a marker pair.
            open_at.setdefault(m.group(1), m.start())
        elif m.group(1) in open_at:
            blocks.append((m.group(1), open_at.pop(m.group(1)), m.end()))
    blocks += [(name, at, len(text)) for name, at in open_at.items()]
    for name, b_start, b_end in blocks:
        if b_start < end and start < b_end:
            return name
    return None


def _section_spans(text: str) -> list[tuple[str, int, int]]:
    """(title, start, end) of each `## ` section; a `# ` heading ends one
    (see _is_boundary for what counts as a heading)."""
    starts = _line_starts(_split_lines(text))
    tokens = _MD.parse(text)
    spans: list[tuple[str, int, int]] = []
    section_start: int | None = None
    title = ""
    for at, token in enumerate(tokens):
        if not _is_boundary(token) or token.map is None:
            continue
        offset = starts[token.map[0]]
        if section_start is not None:
            spans.append((title, section_start, offset))
            section_start = None
        if token.markup == "##":
            section_start, title = offset, tokens[at + 1].content
    if section_start is not None:
        spans.append((title, section_start, len(text)))
    return spans


def _first_prose_line(body: str) -> str:
    """The first line a reader reads, so a fence's opening line is no
    description; a body of headings only falls back to its first line."""
    prose = _prose_lines(body)
    return prose[0] if prose else body.splitlines()[0]


def _preamble_unit(
    rules_file: Path, head: str, has_sections: bool, location: str
) -> dict[str, Any] | None:
    """The text before the first section, or a file without one, as a unit
    when it holds more than headings and comments."""
    prose = _prose_lines(head)
    if not prose:
        return None
    tokens = _MD.parse(head)
    first = next(
        (
            tokens[at + 1].content
            for at, token in enumerate(tokens)
            if _is_boundary(token) and token.markup == "#"
        ),
        rules_file.name,
    )
    return {
        "signal": "C2",
        "name": "cross_project_pattern",
        "source_path": str(rules_file),
        "section_title": None,
        "unit": "preamble" if has_sections else "file",
        "content_sha256": hashlib.sha256(head.encode("utf-8")).hexdigest(),
        "section_chars": len(head),
        "title": first,
        # Masked before it is cut, as in _section_unit.
        "description": _masking.mask(prose[0])[:200],
        "why": _extract_section(head, WHY_MARKER) or "",
        "how_to_apply": _extract_section(head, HOWTO_MARKER) or "",
        "current_location": location,
    }


def _section_unit(
    rules_file: Path, title: str, raw_section: str, location: str
) -> dict[str, Any] | None:
    """One `## ` section as a finding, or None when it has no body."""
    # Hash the exact slice, un-normalized — same race-check semantics as the
    # raw-byte hashing of memory files (a whitespace-only edit is an edit).
    body = raw_section.strip().partition("\n")[2].strip()
    if not body:
        return None
    return {
        "signal": "C2",
        "name": "cross_project_pattern",
        "source_path": str(rules_file),
        "section_title": title,
        "content_sha256": hashlib.sha256(raw_section.encode("utf-8")).hexdigest(),
        "section_chars": len(raw_section),
        "title": title,
        # Masked before it is cut: a token cut short does not match
        # its pattern, and its head would be printed.
        "description": _masking.mask(_first_prose_line(body))[:200],
        "why": _extract_section(body, WHY_MARKER) or "",
        "how_to_apply": _extract_section(body, HOWTO_MARKER) or "",
        "current_location": location,
    }


def _section_findings(
    rules_file: Path, location: str, whole_file: bool = False
) -> list[dict[str, Any]]:
    """C2 findings: one per `## ` section of a rules file that loads for this
    user only. `whole_file` also makes the text before the first section, or
    a file without one, a finding of its own, and marks a unit that touches a
    tool-managed block."""
    if not rules_file.is_file():
        return []
    try:
        text = rules_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    spans = _section_spans(text)
    units: list[tuple[dict[str, Any], int, int]] = []
    if whole_file:
        head_end = spans[0][1] if spans else len(text)
        pre = _preamble_unit(rules_file, text[:head_end], bool(spans), location)
        if pre is not None:
            units.append((pre, 0, head_end))
    for title, start, end in spans:
        finding = _section_unit(rules_file, title, text[start:end], location)
        if finding is None:
            continue
        if whole_file:
            finding["unit"] = "section"
        units.append((finding, start, end))
    if whole_file:
        _mark_managed(text, units)
    return [finding for finding, _start, _end in units]


def _mark_managed(text: str, units: list[tuple[dict[str, Any], int, int]]) -> None:
    """Name the tool-managed block a unit touches, as `managed_block`."""
    for finding, start, end in units:
        if managed := _managed_block(text, start, end):
            finding["managed_block"] = managed


def _global_rules_findings(rules_file: Path) -> list[dict[str, Any]]:
    """C2 findings, on by default: one per `## ` section of the global rules file,
    and one for the text before the first section, as in the personal stores.

    The global rules file is a *destination* for personal preferences, and it
    is also the largest always-loaded memory. It is scanned by default for the
    one legitimate upward move out of it: a rule whose content generalizes
    beyond the person — a tool gotcha, a workflow recipe, domain facts —
    belongs in the owning skill (team-shared), and this source surfaces each
    section so the classifier can judge it. Always-on behavioral rules must NOT
    leave the file (a skill loads only on trigger); that filter is the
    classifier's call, not this scanner's, so the same sections reappear on
    every run. `section_chars` is the length of the slice `content_sha256`
    covers, so a run can rank sections by size.
    """
    return _section_findings(rules_file, "global-claude-md", whole_file=True)


# The other files that load for this user only (ADR-017, ADR-021): what A21
# reports as a new write, Promote lists as stock. rules/ is read recursively and
# docs/ one level deep, as A21 reads them.
PERSONAL_STORE_LOCATIONS = {
    "rules": "global-rules-dir",
    "docs": "global-docs",
    "codex": "codex-agents-md",
    "projects-root": "projects-root-rules",
}


def _is_projects_root(path: Path) -> bool:
    """A directory outside any git repository that holds two or more of them,
    by the test that detect-mechanical.py's A21 uses too (projects-root.py)."""
    return _projects_root.is_projects_root(path)


def _owned_by_user(path: Path) -> bool:
    """False for a directory that another user owns or anyone can write to,
    such as /tmp: a file another user put there is not this user's rule."""
    try:
        st = path.stat()
    except OSError:
        return False
    if hasattr(os, "getuid") and st.st_uid != os.getuid():
        return False
    return not st.st_mode & 0o002


def _projects_roots(memory_root: Path) -> list[Path]:
    """Projects roots above the working directories the slugs encode.

    A slug replaces each `/` of the directory with `-`, so a hyphen in a
    directory name cannot be told apart; each ancestor of the decoded path is
    tested instead, and a root with a hyphen anywhere in its path is missed
    (pass it with --projects-root)."""
    roots: list[Path] = []
    if not memory_root.is_dir():
        return roots
    try:
        slugs = sorted(memory_root.iterdir())
    except OSError:
        return roots
    for slug in slugs:
        if not slug.is_dir():
            continue
        root = _nearest_root(Path("/" + slug.name[1:].replace("-", "/")))
        if root is not None and root not in roots:
            roots.append(root)
    return roots


def _nearest_root(guess: Path) -> Path | None:
    """The nearest ancestor of `guess` (itself included) that is a projects
    root this user owns, or None."""
    for candidate in (guess, *guess.parents):
        if candidate == candidate.parent:
            return None
        if _is_projects_root(candidate) and _owned_by_user(candidate):
            return candidate
    return None


def _personal_store_findings(
    claude_dir: Path | None, codex_rules: Path | None, roots: list[Path]
) -> list[dict[str, Any]]:
    files: list[tuple[Path, str]] = []
    if claude_dir is not None:
        rules = claude_dir / "rules"
        if rules.is_dir():
            files += [
                (p, PERSONAL_STORE_LOCATIONS["rules"])
                for p in sorted(rules.rglob("*.md"))
                if p.is_file()
            ]
        docs = claude_dir / "docs"
        if docs.is_dir():
            files += [
                (p, PERSONAL_STORE_LOCATIONS["docs"])
                for p in sorted(docs.glob("*.md"))
                if p.is_file()
            ]
    if codex_rules is not None and codex_rules.is_file():
        files.append((codex_rules, PERSONAL_STORE_LOCATIONS["codex"]))
    for root in roots:
        for name in ("AGENTS.md", CLAUDE_MD):
            if (root / name).is_file():
                files.append((root / name, PERSONAL_STORE_LOCATIONS["projects-root"]))
    findings: list[dict[str, Any]] = []
    for path, location in files:
        findings.extend(_section_findings(path, location, whole_file=True))
    return findings


# A link to a file beside MEMORY.md; when that file is a note in the store, the
# line holding the link is the note's index entry, wherever the link sits.
NOTE_LINK = re.compile(r"\]\((?:\./)?([^)\s/\\]+\.md)\)")


def _is_index_entry(line: str, memory_dir: Path) -> bool:
    """Whether `line` links to a note file present in the store.

    Such a line is the note's pointer in MEMORY.md, often with a pending
    handoff after it ("See [x](x.md) for ... · Handoff ...: <PR>"). It stays
    with the note: an inline drain must not take the only pointer to a live
    note. Its prose is not lost - a note drain prunes the link and keeps the
    text, which the next scan reads as unit content."""
    return any(
        name != INDEX_FILE and (memory_dir / name).is_file()
        for name in NOTE_LINK.findall(line)
    )


def _inline_units(text: str, memory_dir: Path) -> list[dict[str, Any]]:
    """Split MEMORY.md into the units of knowledge written into it directly.

    A unit is each `## ` section (a later `# ` heading also opens one), plus
    the text before the first heading other than a leading `# ` title, the
    "preamble". Headings are read as _is_boundary says. A line outside a fence
    that links to a note file present in the store is that note's index entry: it
    belongs to the note, not to the unit, and a drain of the unit leaves it in
    place. A link to a note that no longer exists is content - its hook text
    is the last copy of what the note said.

    Each unit's `content` is its heading plus its other lines, verbatim; that
    is the text a drain moves and the text `content_sha256` covers."""
    lines = _split_lines(text)
    spans, text_lines = _heading_spans(lines)
    result: list[dict[str, Any]] = []
    for heading, members in spans:
        index_lines = [
            n
            for n in members
            if n in text_lines and _is_index_entry(lines[n], memory_dir)
        ]
        body = "".join(lines[n] for n in members if n not in index_lines)
        if not body.strip():
            continue
        head = lines[heading] if heading is not None else ""
        result.append(
            {
                "unit": head.rstrip("\r\n") if heading is not None else "preamble",
                "title": head.lstrip("#").strip() if head else "preamble",
                "heading_line": heading,
                # A heading that links to a live note is that note's pointer
                # too: a drain keeps it, like an index entry in the body.
                "heading_is_index": heading is not None
                and _is_index_entry(head, memory_dir),
                "lines": members,
                "index_lines": index_lines,
                "content": head + body,
                "body": body,
            }
        )
    return result


def _heading_spans(
    lines: list[str],
) -> tuple[list[tuple[int | None, list[int]]], set[int]]:
    """Group line numbers under the `#`/`## ` heading above them (_is_boundary).

    Returns [(heading line or None for the preamble, member lines)] and the
    set of lines outside any fence. A `# ` on the first line is the file's
    title: neither a unit nor part of the preamble."""
    headings: dict[int, str] = {}
    fenced: set[int] = set()
    for token in _MD.parse("".join(lines)):
        if token.map is None:
            continue
        if token.type == "fence":
            fenced.update(range(*token.map))
        elif _is_boundary(token):
            headings[token.map[0]] = token.markup
    spans: list[tuple[int | None, list[int]]] = []
    heading: int | None = None
    members: list[int] = []
    for number in range(len(lines)):
        if number not in headings:
            members.append(number)
        elif number == 0 and headings[number] == "#":
            continue
        else:
            spans.append((heading, members))
            heading, members = number, []
    spans.append((heading, members))
    return spans, set(range(len(lines))) - fenced


def _inline_findings(index_path: Path, slug: str) -> list[dict[str, Any]]:
    """One C3 finding per inline unit of a store's MEMORY.md."""
    try:
        text = index_path.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return []
    findings: list[dict[str, Any]] = []
    for ordinal, unit in enumerate(_inline_units(text, index_path.parent)):
        body = unit["body"].strip()
        first = next((ln for ln in body.splitlines() if ln.strip()), "")
        pending = _pending_state_phrases(unit["content"])
        findings.append(
            {
                "signal": "C3",
                "name": "memory_drift",
                "source_path": str(index_path),
                "source_slug": slug,
                "index_path": str(index_path),
                # Drain selects the unit by this hash: a title is masked in
                # the output and an ordinal moves after each drain.
                "content_sha256": hashlib.sha256(
                    unit["content"].encode("utf-8")
                ).hexdigest(),
                "title": unit["title"],
                "inline_unit": unit["unit"],
                "inline_ordinal": ordinal,
                "content": unit["content"],
                # Masked before it is cut, like the global-rules description.
                "description": _masking.mask(first)[:200],
                "why": _extract_section(body, WHY_MARKER) or "",
                "how_to_apply": _extract_section(body, HOWTO_MARKER) or "",
                "origin_session_id": "",
                "current_location": "project-local-memory-inline",
                # Inline text IS the index every session loads, so any
                # pending-state phrase in it is an index-line claim.
                "pending_state": pending,
                "pending_state_in_index": bool(pending),
            }
        )
    return findings


def cmd_scan(args) -> int:
    memory_root: Path = args.memory_root
    slug_dirs = _iter_slug_dirs(memory_root, args.project)

    slugs_scanned: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    for slug, memory_dir in slug_dirs:
        present = memory_dir.is_dir()
        items = 0
        inline: list[dict[str, Any]] = []
        if present:
            index_path = memory_dir / INDEX_FILE
            index = index_path if index_path.is_file() else None
            for md in sorted(memory_dir.glob("*.md")):
                if md.name in SKIP_NAMES:
                    continue
                finding = _read_finding(md, slug, index)
                if finding:
                    findings.append(finding)
                    items += 1
            if index:
                inline = _inline_findings(index, slug)
                findings.extend(inline)
                items += len(inline)
        slugs_scanned.append(
            {
                "slug": slug,
                "path": str(memory_dir),
                "present": present,
                "items": items,
                "inline_units": len(inline),
            }
        )

    if args.include_flagged_locations:
        project_dir = Path(args.project_dir) if args.project_dir else Path(os.getcwd())
        findings.extend(_flagged_findings(project_dir))

    if not getattr(args, "exclude_global_rules", False):
        findings.extend(_global_rules_findings(args.global_rules_file))

    # Set by the argument parser; a caller that builds its own namespace
    # without these fields reads no personal store.
    if not getattr(args, "exclude_personal_stores", False):
        # A root named on the command line is added to the derived ones, so
        # naming a root with a hyphen in its path drops none of the others. A
        # root is read by the path as given, so `..` after a link leaves the
        # link's target, and two roots whose real paths match are one.
        named = [Path(r).absolute() for r in getattr(args, "projects_root", None) or ()]
        derived = _projects_roots(memory_root) if hasattr(args, "projects_root") else []
        roots: list[Path] = []
        seen: set[Path] = set()
        for root in [*named, *derived]:
            if root.resolve() not in seen:
                seen.add(root.resolve())
                roots.append(root)
        findings.extend(
            _personal_store_findings(
                getattr(args, "claude_dir", None),
                getattr(args, "codex_rules_file", None),
                list(roots),
            )
        )

    findings = [_masked_finding(f) for f in findings]

    if not findings and not any(s["present"] for s in slugs_scanned):
        envelope: dict[str, Any] = {
            "available": False,
            "reason": "no project-scoped memory files found",
            "slugs_scanned": slugs_scanned,
        }
    else:
        envelope = {
            "available": True,
            "source": "memory-inventory",
            "memory_root": str(memory_root),
            "slugs_scanned": slugs_scanned,
            "items_total": sum(s["items"] for s in slugs_scanned),
            "findings_total": len(findings),
            "findings": findings,
        }

    if args.output_format == "text":
        _print_text(envelope)
    else:
        print(json.dumps(envelope, indent=2, ensure_ascii=False))
    return 0


# A finding's own file paths are printed as they are, like
# `slugs_scanned[].path`: `drain` takes `source_path` back, and both name a
# file the reader has to find. Only a finding's top-level fields
# qualify: a key of the same name inside a note's frontmatter is note text.
PATH_FIELDS = frozenset({"source_path", "index_path"})


def _masked_finding(finding: dict[str, Any]) -> dict[str, Any]:
    return {
        key: item if key in PATH_FIELDS else _masked(item)
        for key, item in finding.items()
    }


def _masked(value: Any) -> Any:
    """Mask every string in a value: all of its text comes from a note."""
    if isinstance(value, str):
        return _masking.mask(value)
    if isinstance(value, dict):
        masked: dict[Any, Any] = {}
        for key, item in value.items():
            name = _masked(key)
            # Two keys can mask to the same text; number the later ones so
            # no entry is dropped.
            unique, n = name, 2
            while unique in masked:
                unique, n = f"{name} ({n})", n + 1
            masked[unique] = _masked(item)
        return masked
    if isinstance(value, list):
        return [_masked(item) for item in value]
    return value


def _print_text(envelope: dict[str, Any]) -> None:
    if not envelope.get("available"):
        print(f"available: false — {envelope.get('reason')}")
    for s in envelope.get("slugs_scanned", []):
        flag = "" if s["present"] else "  (no memory/ dir)"
        print(f"slug {s['slug']}: {s['items']} item(s){flag}")
    for f in envelope.get("findings", []):
        print(f"  [{f['signal']}] {f['title']} <- {f['source_path']}")


INDEX_MARKER = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
INDEX_SEPARATOR = " · "


def _prune_segment(segment: str, link: re.Pattern[str]) -> str:
    """Remove the target link from one " · "-separated segment.

    A link that opens the segment (optionally after a ``label:``) is an index
    entry: it goes together with its trailing hook text, up to the segment's
    end. A link inside prose goes alone — with the parentheses when it is
    their only content — so the surrounding sentence survives.
    """
    while (m := link.search(segment)) is not None:
        before = segment[: m.start()]
        if not before.strip() or before.rstrip().endswith(":"):
            segment = before.rstrip()
            continue
        start, end = m.start(), m.end()
        if segment[start - 1 : start] == "(" and segment[end : end + 1] == ")":
            start, end = start - 1, end + 1
        if segment[start - 1 : start] == " ":
            start -= 1
        segment = segment[:start] + segment[end:]
    return segment


def _prune_index_line(line: str, name: str) -> str | None:
    """Remove one note's entry from an index line; None drops the whole line.

    MEMORY.md lines are often grouped bullets holding several links separated
    by " · ", or a rule written in prose followed by a link to its note. Only
    the target link goes, with its own hook text and one adjacent separator;
    the bullet marker, a leading label, sibling links and any text outside the
    link stay. The line itself goes only when nothing but the marker, a label
    and separators remains.
    """
    eol = "\n" if line.endswith("\n") else ""
    content = line.rstrip("\n")
    marker_match = INDEX_MARKER.match(content)
    marker = marker_match.group(0) if marker_match else ""
    body = content[len(marker) :]
    link = re.compile(r"\[[^\]]*\]\(" + re.escape(name) + r"\)")

    segments: list[str] = []
    bare_label = False
    for index, segment in enumerate(body.split(INDEX_SEPARATOR)):
        if not link.search(segment):
            segments.append(segment)
            continue
        pruned = _prune_segment(segment, link)
        if not pruned.strip():
            continue
        if pruned.rstrip().endswith(":"):
            if index > 0:
                continue  # a mid-line label with nothing left to introduce
            bare_label = True
        segments.append(pruned)

    if bare_label:
        # A label whose first link went ("**G**: [one](a.md) · [two](b.md)")
        # joins the next entry with a space rather than a separator, and a
        # label with nothing left to introduce goes with the line.
        if len(segments) == 1:
            return None
        segments[:2] = [segments[0].rstrip() + " " + segments[1].lstrip()]
    if not "".join(segments).strip():
        return None
    return marker + INDEX_SEPARATOR.join(segments) + eol


def _tombstone_names(tombstone_dir: Path, source: Path, sha: str):
    """The file's own name, then names disambiguated by content hash."""
    yield tombstone_dir / source.name
    yield tombstone_dir / f"{source.stem}.{sha[:12]}{source.suffix}"
    n = 1
    while True:
        yield tombstone_dir / f"{source.stem}.{sha[:12]}.{n}{source.suffix}"
        n += 1


def _place(path: Path, names) -> Path | None:
    """Move `path` to the first of `names` that does not exist yet.

    A hard link fails when its target exists, so a file another process put
    there in the meantime is never replaced; where hard links are not
    supported, the name is claimed with an exclusive create first. Returns None when every name is
    taken (only a finite list can run out)."""
    for name in names:
        try:
            os.link(path, name)
        except FileExistsError:
            continue
        except OSError:
            # A file system without hard links: claim the name by creating it
            # exclusively, then move the file over the placeholder.
            try:
                os.close(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            except FileExistsError:
                continue
            os.replace(path, name)
            return name
        os.unlink(path)
        return name
    return None


def _rewrite_index(index_path: Path, name: str) -> None:
    """Drop the entry for `name` from MEMORY.md and replace the file in one step.

    The new index is written to a temporary file beside it and renamed over it,
    so a reader sees the old or the new index, never a partial one. If the
    index changed while it was being rewritten, the rewrite starts again from
    the new text. A write that lands between the last check and the rename is
    still lost; there is no lock against a concurrent writer."""
    for _attempt in range(5):
        before = index_path.read_bytes()
        kept = []
        for line in before.decode("utf-8", errors="replace").splitlines(keepends=True):
            if f"]({name})" not in line:
                kept.append(line)
                continue
            pruned = _prune_index_line(line, name)
            if pruned is not None:
                kept.append(pruned)
        fd, tmp = tempfile.mkstemp(prefix=f".{INDEX_FILE}.", dir=index_path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write("".join(kept))
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, index_path.stat().st_mode & 0o7777)
            if index_path.read_bytes() != before:
                continue
            os.replace(tmp, index_path)
            return
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    raise RuntimeError(
        f"{index_path} kept changing; the entry for {name} is still in it"
    )


def _without_unit(lines: list[str], unit: dict[str, Any]) -> str:
    """MEMORY.md with the unit's content lines taken out, all else verbatim.

    Index entries of live notes stay, and so does the heading when any are
    left, with the blank line that separated the section from the next one."""
    removed = set(unit["lines"]) - set(unit["index_lines"])
    if unit["index_lines"]:
        last = unit["lines"][-1]
        if not lines[last].strip():
            removed.discard(last)
    elif unit["heading_line"] is not None and not unit["heading_is_index"]:
        removed.add(unit["heading_line"])
    return "".join(line for n, line in enumerate(lines) if n not in removed)


def _tombstone_block(sha: str, content: str) -> str:
    """One drained unit as it is appended: its hash line, then its text."""
    if not content.endswith("\n"):
        content += "\n"
    return f"<!-- retro promote drain: sha256={sha} -->\n{content}"


def _inline_tombstone(tombstone_dir: Path, block: str) -> tuple[Path, bool]:
    """The tombstone file for an inline unit, and whether it already holds it.

    A retry after a failed replace finds the whole block in an earlier
    tombstone and must not append it a second time. The hash line alone does
    not count: a write cut short leaves it in front of a partial copy."""
    for path in sorted(tombstone_dir.glob("MEMORY-inline-*.md")):
        # newline="": a CRLF block must be found as written, not translated.
        with open(path, encoding="utf-8", errors="replace", newline="") as handle:
            if block in handle.read():
                return path, True
    return tombstone_dir / f"MEMORY-inline-{date.today().isoformat()}.md", False


def _append_tombstone(tombstone: Path, block: str, mode: int = 0o600) -> None:
    """Append one unit's block, and put it on disk.

    The tombstone holds MEMORY.md text verbatim, so it is never more readable
    than MEMORY.md (`mode`): created with it, and narrowed when it exists."""
    lead = "\n" if tombstone.is_file() and tombstone.stat().st_size else ""
    fd = os.open(tombstone, os.O_WRONLY | os.O_APPEND | os.O_CREAT, mode & 0o666)
    os.fchmod(fd, os.fstat(fd).st_mode & mode & 0o7777)
    with os.fdopen(fd, "a", encoding="utf-8", newline="") as handle:
        handle.write(lead + block)
        handle.flush()
        os.fsync(handle.fileno())


def _find_inline_unit(
    raw: bytes, memory_dir: Path, sha: str
) -> tuple[dict[str, Any] | None, str]:
    """The inline unit of MEMORY.md whose content has hash `sha`, or None and
    the reason. No unit with that hash means the text changed since the scan."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None, "not valid UTF-8"
    for unit in _inline_units(text, memory_dir):
        if hashlib.sha256(unit["content"].encode("utf-8")).hexdigest() == sha:
            return unit, ""
    return None, f"source changed since scan (no inline unit has sha256 {sha[:12]})"


def _drain_inline(index_path: Path, expect_sha256: str | None) -> int:
    """Move one inline unit out of MEMORY.md into `.promoted/`.

    The unit is selected by its `content_sha256` from the scan, which doubles
    as the race-check: if no unit has that hash any more, the text changed and
    nothing moves. The unit's heading and content lines go; index entries of
    live notes inside it stay, and so does the heading when any are left. The
    text is appended to `.promoted/MEMORY-inline-<date>.md` and written to disk
    before MEMORY.md is replaced, so a failure in between leaves the text in
    both places rather than in neither; a retry that finds the complete block
    in a tombstone does not append it twice."""
    if not expect_sha256:
        print(
            f"drain refused: {index_path} is the index; drain one inline unit "
            "with --expect-sha256 <content_sha256 from the scan>",
            file=sys.stderr,
        )
        return 2
    expect_sha256 = expect_sha256.lower()
    memory_dir = index_path.parent
    for _attempt in range(5):
        before = index_path.read_bytes()
        unit, refusal = _find_inline_unit(before, memory_dir, expect_sha256)
        if unit is None:
            print(f"drain refused: {index_path}: {refusal}", file=sys.stderr)
            return 2
        kept = _without_unit(_split_lines(before.decode("utf-8")), unit)
        (memory_dir / TOMBSTONE_DIR).mkdir(exist_ok=True)
        block = _tombstone_block(expect_sha256, unit["content"])
        tombstone, written = _inline_tombstone(memory_dir / TOMBSTONE_DIR, block)
        fd, tmp = tempfile.mkstemp(prefix=f".{INDEX_FILE}.", dir=memory_dir)
        try:
            # newline="": the kept lines go back byte for byte, on any OS.
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(kept)
                handle.flush()
                os.fsync(handle.fileno())
            index_mode = index_path.stat().st_mode & 0o7777
            os.chmod(tmp, index_mode)
            if not written:
                _append_tombstone(tombstone, block, index_mode)
            # Checked directly before the replace, after the tombstone fsync:
            # a memory another session saved meanwhile is re-read on the next
            # attempt, which finds the block already copied.
            if index_path.read_bytes() != before:
                continue
            os.replace(tmp, index_path)
        except OSError as exc:
            print(
                f"drain: {index_path} was not replaced ({exc}) and is "
                "unchanged; run the drain again - a unit already copied to "
                f"{tombstone} is not appended twice",
                file=sys.stderr,
            )
            return 1
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        print(
            json.dumps(
                {
                    "drained": True,
                    "source": str(index_path),
                    # Masked like the scan's title: drain output enters the
                    # agent's context too.
                    "inline_unit": _masking.mask(unit["unit"]),
                    "content_sha256": expect_sha256,
                    "tombstone": str(tombstone),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0
    print(f"drain: {index_path} kept changing; nothing was moved", file=sys.stderr)
    return 1


def cmd_drain(args) -> int:
    path: Path = args.path
    try:
        resolved = path.resolve()
    except OSError:
        print(f"drain: cannot resolve {path}", file=sys.stderr)
        return 2
    if not resolved.is_file():
        print(f"drain: not a file: {resolved}", file=sys.stderr)
        return 2
    # Refuse anything not shaped like <memory-root>/<slug>/memory/<file>, so a
    # drain can only ever touch a genuine project-memory store.
    memory_root = args.memory_root.resolve()
    if resolved.parent.name != "memory" or resolved.parent.parent.parent != memory_root:
        print(
            f"drain refused: {resolved} is not inside a "
            "<memory-root>/<slug>/memory/ store",
            file=sys.stderr,
        )
        return 2
    if resolved.name == INDEX_FILE:
        return _drain_inline(resolved, args.expect_sha256)
    try:
        raw = resolved.read_bytes()
    except OSError:
        print(f"drain refused: cannot read source {resolved}", file=sys.stderr)
        return 2
    source_sha = hashlib.sha256(raw).hexdigest()
    if args.expect_sha256 and source_sha != args.expect_sha256:
        print(
            "drain refused: source changed since scan "
            f"(expected {args.expect_sha256[:12]}, found {source_sha[:12]})",
            file=sys.stderr,
        )
        return 2

    memory_dir = resolved.parent
    tombstone_dir = memory_dir / TOMBSTONE_DIR
    tombstone_dir.mkdir(exist_ok=True)
    # Take the file out of the store first, into a directory of its own, and
    # judge the bytes that were taken: a check of the path followed by a move
    # of the path could move something written in between.
    staging = Path(tempfile.mkdtemp(prefix=".drain-", dir=tombstone_dir))
    taken = staging / resolved.name
    try:
        os.rename(resolved, taken)
    except OSError:
        staging.rmdir()
        print(f"drain refused: cannot move source {resolved}", file=sys.stderr)
        return 2
    taken_sha = hashlib.sha256(taken.read_bytes()).hexdigest()
    if args.expect_sha256 and taken_sha != args.expect_sha256:
        restored = _place(taken, [resolved])
        if restored is not None:
            staging.rmdir()
        print(
            "drain refused: source changed since scan "
            f"(expected {args.expect_sha256[:12]}, found {taken_sha[:12]})"
            + ("" if restored else f"; the file is kept at {taken}"),
            file=sys.stderr,
        )
        return 2
    tombstone = _place(taken, _tombstone_names(tombstone_dir, resolved, taken_sha))
    staging.rmdir()

    index_path = memory_dir / INDEX_FILE
    index_pruned = False
    if index_path.is_file():
        try:
            _rewrite_index(index_path, resolved.name)
        except RuntimeError as exc:
            print(f"drain: tombstoned to {tombstone}, but {exc}", file=sys.stderr)
            return 1
        index_pruned = True

    print(
        json.dumps(
            {
                "drained": True,
                "source": str(resolved),
                "tombstone": str(tombstone),
                "index_pruned": index_pruned,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


def main() -> int:
    use_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command")

    parser.add_argument(
        "--project", default=None, help="Scan one explicit slug instead of all"
    )
    parser.add_argument("--memory-root", type=Path, default=DEFAULT_PROJECTS_DIR)
    parser.add_argument("--include-flagged-locations", action="store_true")
    parser.add_argument(
        "--project-dir",
        default=None,
        help="Project dir checked for deprecated local rule stores "
        "(with --include-flagged-locations); default cwd",
    )
    parser.add_argument(
        "--include-global-rules",
        action="store_true",
        help="Accepted for compatibility and ignored: the global rules file "
        "is scanned by default",
    )
    parser.add_argument(
        "--exclude-global-rules",
        action="store_true",
        help="Do not emit the C2 findings of the global "
        "rules file (scanned by default; scan-only, a drain stays an agent "
        "edit). Wins over --include-global-rules",
    )
    parser.add_argument(
        "--global-rules-file",
        type=Path,
        default=Path.home() / CLAUDE_DIR_NAME / CLAUDE_MD,
        help="Global rules file scanned unless --exclude-global-rules is given",
    )
    parser.add_argument(
        "--exclude-personal-stores",
        action="store_true",
        help="Do not emit the C2 findings for ~/.claude/rules/, ~/.claude/docs/, "
        "~/.codex/AGENTS.md and the AGENTS.md or CLAUDE.md of a projects root "
        "(scanned by default; scan-only, a drain stays an agent edit)",
    )
    parser.add_argument(
        "--claude-dir",
        type=Path,
        default=Path.home() / CLAUDE_DIR_NAME,
        help="Directory whose rules/ and docs/ are scanned",
    )
    parser.add_argument(
        "--codex-rules-file",
        type=Path,
        default=Path.home() / ".codex" / "AGENTS.md",
    )
    parser.add_argument(
        "--projects-root",
        type=Path,
        action="append",
        default=None,
        help="A directory outside any repository that holds several; repeatable. "
        "Added to the projects roots above the directories the slugs encode",
    )
    parser.add_argument("--output-format", choices=["json", "text"], default="json")

    drain = sub.add_parser(
        "drain", help="Tombstone one materialized source (never deletes)"
    )
    drain.add_argument("path", type=Path)
    drain.add_argument("--memory-root", type=Path, default=DEFAULT_PROJECTS_DIR)
    drain.add_argument(
        "--expect-sha256",
        default=None,
        help="Abort if source bytes differ; for MEMORY.md, required, and it "
        "selects the inline unit to drain",
    )

    args = parser.parse_args()
    if args.command == "drain":
        return cmd_drain(args)
    return cmd_scan(args)


if __name__ == "__main__":
    sys.exit(main())
