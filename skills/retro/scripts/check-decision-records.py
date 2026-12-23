#!/usr/bin/env -S uv run --script
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
#
# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "markdown-it-py==4.3.0",
#     "mdit-py-plugins==0.7.0",
#     "PyYAML==6.0.4",
# ]
# ///

"""
check-decision-records.py — read a repository's decision-record declaration and anchors.

The root AGENTS.md of a project must state whether the project keeps decision
records (ADRs) and where: an undefined state is a finding (signal E7). This
script reads that declaration, lists the records in declared sources and
in AGENTS.md, and checks the paths each record names in its Touches field:

- E7 decision_policy_undefined — AGENTS.md states no ADR position, or states
  one that the repository contradicts (the directory is missing, it has no
  AGENTS.md of its own, "no" names no other place for decisions, or two lines
  disagree).
- E8 decision_anchor_missing — a binding record names a path that no longer
  exists. The record may describe code that has moved or gone.
- E1 decision_record_crossed — with --changed-file, a changed path lies under
  the anchor of a binding record. This is a candidate only: the
  reading pass decides whether the change contradicts the decision.

Only paths are matched. Names in a record's prose are not compared with the
code: Trail-Code measured that approach on 2026-10-29 and 9 of the 10 records
it flagged still matched the code (trailhq/Trail-Code, learning l-3cfeb3b1).
A record without a Touches field is reported as unanchored, not as an error.
Frontmatter that is not valid YAML (a glob starting with * must be quoted
there) is reported in the record as frontmatter_error.

Numbered TYPO3 reStructuredText ADRs appear in the read-only inventory.
Their presence alone does not declare a policy or supply verified anchors.

Accepted declaration lines in AGENTS.md (list markers and bold are ignored):

    ADRs: yes — `docs/adr/`
    ADRs: no separate directory. See [decisions](docs/architecture.md#decisions).
    ADRs: no — decisions are recorded in the PR description
    Before making architectural changes, read the relevant ADRs in `docs/adr/`.

Accepted anchors in a record (an ADR file, or a section of any AGENTS.md in
the repository), on one line, wrapped, or as a list below the field:

    **Touches:** `src/retry.py`, `config/`
    touches:            (YAML frontmatter list)
      - src/retry.py

A path is relative to the repository root, also with a leading slash. It may
name a file, a directory (everything below it) or a glob, where * and ? stay
within one directory and ** spans directories. An existing path takes priority
over glob expansion and a legacy `#Symbol` suffix. Otherwise that suffix is
ignored, as is a YAML comment. An ADR needs a recognized binding status.
An AGENTS.md
rule binds unless its status starts with superseded,
deprecated, rejected, withdrawn, retired, proposed or draft, or a German
form of these. Lines inside
fenced code blocks are examples, not declarations or records. The status is
read from a bold or frontmatter field, or from a "## Status" heading and the
text after it (the adr-tools layout). Markdown is parsed by markdown-it-py
(CommonMark) and frontmatter by PyYAML; only the field names inside a line of
text are matched with patterns here. Changed paths are relative to --repo; an
absolute one inside it is made relative, one outside it is listed as ignored.

Usage:
    uv run check-decision-records.py [--repo DIR] [--changed-file PATH ...]
        [--changed-files-from FILE|-] [--output-format json|text]

    uv run check-decision-records.py [--repo DIR] --verify-anchors PLAN
        [--output-format json|text]

Verification compares selected new ADRs against independently chosen files
and unrelated controls in a UTF-8 JSON plan. It requires exact file anchors.
Exit status: 0 for a normal report (even with findings) or successful
verification, 1 for failed verification, 2 for usage or input errors.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote

import yaml
import yaml.constructor
from markdown_it import MarkdownIt
from markdown_it.token import Token
from mdit_py_plugins.front_matter import front_matter_plugin

# The tests load this script by path, so its directory is not on sys.path there.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from utf8_stdio import use_utf8_output

AGENTS_MD = "AGENTS.md"
INACTIVE_STATUSES = (
    "superseded",
    "deprecated",
    "rejected",
    "withdrawn",
    "retired",
    "abgelöst",
    "ersetzt",
    "verworfen",
    "zurückgezogen",
)
NON_RECORD_NAMES = {"agents.md", "readme.md", "index.md", "claude.md"}
GLOB_CHARS = "*?["

# The field patterns match one line of text that the Markdown parser has
# already taken out of its block. Each has one unbounded group at its end, so
# no input backtracks super-linearly; separators after it are stripped in Python.
_BOLD = r"(?:\*\*|__)?"
_DECL = re.compile(
    rf"^{_BOLD}ADRs?{_BOLD}\s*:{_BOLD}\s*(yes|no|ja|nein)\b(.*)$", re.IGNORECASE
)
_READ_ADRS = re.compile(
    r"^(?:\*\*important:\*\*\s+)?(?:before making architectural changes,\s+)?"
    r"(?:read|review) (?:the )?(?:relevant )?ADRs in `([^`\n]+)`(?:[.!](?=\s|$)|$)",
    re.IGNORECASE,
)
_FIELD = re.compile(rf"^{_BOLD}(status|touches){_BOLD}\s*:{_BOLD}(.*)$", re.IGNORECASE)
_BARE_STATUS = re.compile(r"^(?:\*\*Status\*\*|__Status__)\s+(.+)$", re.IGNORECASE)
_ANY_FIELD = re.compile(r"^(?:\*\*|__)?[\w-]+(?: [\w-]+)*(?:\*\*|__)?:")
_SEPARATORS = " \t—–:-"
_STATUS_SEPARATORS = tuple("—–-,(·:/")
NON_BINDING_STATUSES = ("proposed", "draft", "vorgeschlagen", "entwurf")
_MD = MarkdownIt("commonmark").use(front_matter_plugin)

Line = tuple[str, list[str], list[str], bool]


def _lines(inline: Token) -> list[Line]:
    """The source lines of a block's text, each with its code spans, link
    targets and whether it is indented. The text is taken as written, so a
    path keeps its __ and **."""
    raw = inline.content.split("\n")
    groups: list[tuple[list[str], list[str]]] = [([], [])]
    codes: list[str] = []
    links: list[tuple[str, str]] = []
    for child in inline.children or []:
        if child.type in ("softbreak", "hardbreak"):
            groups.append(([], []))
        elif child.type == "code_inline":
            groups[-1][0].append(child.content)
            codes.append(child.content)
        elif child.type == "link_open":
            href = str(child.attrs.get("href", ""))
            groups[-1][1].append(href)
            links.append((href, unquote(href)))
    if len(groups) != len(raw):
        # A code span runs across a line break, so the breaks no longer
        # number the lines: give each line the spans and link targets
        # written whole on it.
        groups = [
            (
                [c for c in codes if f"`{c}`" in r],
                [h for h, u in links if f"]({h}" in r or f"]({u}" in r],
            )
            for r in raw
        ]
    return [(r.strip(), c, ls, r[:1] in (" ", "\t")) for r, (c, ls) in zip(raw, groups)]


def _inside(repo: Path, rel: str) -> Path | None:
    """The path below the repository root, or None when it leaves the root."""
    if "\0" in rel or rel.startswith(("//", "\\")) or (os.name == "nt" and ":" in rel):
        return None
    try:
        p = (repo / rel).resolve()
    except (OSError, RuntimeError):
        return None
    return p if p == repo or p.is_relative_to(repo) else None


class _Declaration(NamedTuple):
    line: int
    answer: str
    rest: str
    directory: str
    links: list[str]


def _declarations(text: str) -> list[_Declaration]:
    """Only links in a no-directory declaration's own paragraph are sources."""
    decls = []
    for tok in _MD.parse(text):
        if tok.type != "inline" or not tok.map:
            continue
        lines = _lines(tok)
        for i, (line, codes, links, _) in enumerate(lines):
            m = _DECL.match(line)
            if not m:
                continue
            answer = "yes" if m[1].lower() in ("yes", "ja") else "no"
            rest = m[2].strip(_SEPARATORS)
            sources = []
            if answer == "no":
                parts = [rest]
                sources = links.copy()
                for continuation, _, more, _ in lines[i + 1 :]:
                    if _DECL.match(continuation) or (
                        _ANY_FIELD.match(continuation)
                        and not re.match(
                            r"^see(?: also)?:", continuation, re.IGNORECASE
                        )
                    ):
                        break
                    # A directory disclaimer may introduce the actual
                    # alternative on the next line. A complete answer ends
                    # the declaration, even if it mentions decisions.
                    if parts[-1].endswith((".", "!", "?")) and not re.fullmatch(
                        r"(?:separate|dedicated) directory\.",
                        " ".join(parts).strip(),
                        re.IGNORECASE,
                    ):
                        break
                    parts.append(continuation)
                    sources.extend(more)
                if rest or sources:
                    rest = " ".join(parts).strip()
            decls.append(
                _Declaration(
                    tok.map[0] + i + 1,
                    answer,
                    rest,
                    _dir_key(rest, codes, links),
                    sources,
                )
            )
        # A soft wrap belongs to the same instruction, including any leading
        # negation. Matching from the start of each physical line loses that.
        paragraph = " ".join(line.strip() for line in tok.content.splitlines())
        directive = _READ_ADRS.match(paragraph)
        if directive and any(
            child.type == "code_inline" and child.content == directive[1]
            for child in tok.children or []
        ):
            target = _strip_dot_slash(directive[1]).rstrip("/")
            decls.append(_Declaration(tok.map[0] + 1, "yes", directive[1], target, []))
    return decls


def _dir_key(rest: str, codes: list[str], links: list[str]) -> str:
    """The directory a yes-declaration names: code span, link target or first word."""
    if codes:
        first = codes[0]
    elif links:
        first = unquote(links[0])
    else:
        first = (rest.split() or [""])[0]
    return _strip_dot_slash(first.strip().rstrip(".,;")).rstrip("/")


def _decision_entries(
    repo: Path, directory: Path, problems: list[str]
) -> list[Path] | None:
    """Missing optional roots are normal. Report an inaccessible root once."""
    try:
        return sorted(directory.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as exc:
        rel = directory.relative_to(repo).as_posix()
        problem = f"could not list ADR directory {rel}/ ({type(exc).__name__})"
        if problem not in problems:
            problems.append(problem)
        return None


def _check_adr_dir(target: str, repo: Path) -> tuple[str | None, list[str]]:
    """The directory a yes-declaration names, and what the repository says about it."""
    if not target:
        return None, ["'ADRs: yes' names no directory"]
    adr_dir = target.rstrip("/") + "/"
    d = _inside(repo, target)
    if d is None:
        return adr_dir, [
            f"the declared ADR directory {adr_dir} lies outside the repository"
        ]
    problems: list[str] = []
    entries = _decision_entries(repo, d, problems)
    if entries is None:
        return adr_dir, problems or [
            f"the declared ADR directory {adr_dir} does not exist"
        ]
    if not any(p.name.lower() == "agents.md" for p in entries):
        return adr_dir, [
            f"the declared ADR directory {adr_dir} has no {AGENTS_MD} of its own"
        ]
    return adr_dir, []


def _link_parts(link: str) -> tuple[str, str]:
    # An encoded hash belongs to the filename, not the fragment delimiter.
    path, _, fragment = link.partition("#")
    return unquote(path), unquote(fragment)


def _local_markdown(link: str) -> bool:
    path, _ = _link_parts(link)
    return (
        path.lower().endswith(".md")
        and not path.startswith("/")
        and not any(c in path for c in ("?", ":", "\\", "\0"))
        and ".." not in Path(path).parts
        and _is_record_file(Path(path))
    )


def read_policy(text: str | None, repo: Path) -> dict:
    """The ADR declaration of a root AGENTS.md, checked against the repository."""
    policy = {
        "status": "undefined",
        "adr_dir": None,
        "alternative": None,
        "lines": [],
        "problems": [],
    }
    if text is None:
        policy["problems"].append(f"the repository has no root {AGENTS_MD}")
        return policy
    decls = _declarations(text)
    if not decls:
        policy["problems"].append(
            f"{AGENTS_MD} does not say whether the project keeps ADRs"
        )
        return policy
    policy["lines"] = [d.line for d in decls]
    yes_dirs = {d.directory for d in decls if d.answer == "yes"}
    if len({d.answer for d in decls}) > 1 or len(yes_dirs) > 1:
        policy["status"] = "inconsistent"
        lines = ", ".join(str(d.line) for d in decls)
        policy["problems"].append(
            f"{AGENTS_MD} gives disagreeing ADR declarations (lines {lines})"
        )
        return policy
    _, answer, rest, target, _ = decls[0]
    policy["status"] = answer
    if answer == "no":
        policy["alternative"] = rest or None
        links = [link for d in decls for link in d.links if _local_markdown(link)]
        if links:
            policy["links"] = list(dict.fromkeys(links))
        if not rest:
            policy["problems"].append(
                "'ADRs: no' names no place where decisions are recorded instead"
            )
    else:
        policy["adr_dir"], problems = _check_adr_dir(target, repo)
        policy["problems"] += problems
    if policy["problems"]:
        policy["status"] = "inconsistent"
    return policy


def _split_paths(value: str, codes: list[str]) -> list[str]:
    """The paths of a Touches value: its code spans, else its comma- or
    space-separated words."""
    items = codes or re.split(r"[,\s]+", value.strip().strip("[]"))
    return [i.strip().strip("'\"`") for i in items if i.strip().strip("'\"`")]


class _StrictLoader(yaml.BaseLoader):
    """A YAML loader that keeps every scalar as written (no dates, no numbers,
    so 001 stays 001) and rejects a repeated key."""

    def construct_mapping(self, node, deep=False):
        seen: set[str] = set()
        for key_node, _ in node.value:
            key = str(self.construct_scalar(key_node)).lower()
            if key in seen:
                raise yaml.constructor.ConstructorError(
                    None, None, f"repeated key {key!r}", key_node.start_mark
                )
            seen.add(key)
        return super().construct_mapping(node, deep)


def _frontmatter(
    tokens: list[Token], *, verify: bool = False
) -> tuple[str | None, list[str], str | None]:
    """status, touches and a parse error from a record's YAML frontmatter."""
    if not tokens or tokens[0].type != "front_matter":
        return None, [], None
    try:
        # BaseLoader builds strings, lists and mappings only; it resolves no tag
        # to a Python object, so this is no less safe than safe_load.
        data = yaml.load(tokens[0].content, Loader=_StrictLoader)  # NOSONAR
    except yaml.YAMLError as e:
        problem = getattr(e, "problem", None) or e
        return None, [], f"frontmatter is not valid YAML: {problem}"
    if not isinstance(data, dict):
        return None, [], None
    fields = {str(k).lower(): v for k, v in data.items()}
    if verify and "touches" in fields:
        return None, [], "write Touches in the decision metadata, not frontmatter"
    status, touches = fields.get("status"), fields.get("touches") or []
    if isinstance(touches, list):
        paths = [t.strip() for t in touches if isinstance(t, str) and t.strip()]
    else:
        paths = _split_paths(str(touches), [])
    if "status" in fields and (not isinstance(status, str) or not status.strip()):
        return None, paths, "frontmatter status is not a nonempty string"
    return status, paths, None


def _continues_status(status: str, text: str) -> bool:
    # A wrapped "Superseded: ..." looks like a field, but still qualifies
    # the previous status. Other fields, including Touches, end it.
    if _REVOKED.match(text):
        return True
    if _ANY_FIELD.match(text) or _BARE_STATUS.match(text):
        return False
    return status.endswith(_STATUS_SEPARATORS) or text.startswith(_STATUS_SEPARATORS)


class _RecordReader:
    """title, status and touches from the parsed blocks of a record: bold or
    plain fields, a "## Status" heading with the text after it (adr-tools),
    and a Touches field continued by a list or by a line after a comma."""

    def __init__(self, *, adr: bool) -> None:
        self.adr = adr
        self.title: str | None = None
        self.status: str | None = None
        self.conflict = False
        self.touches: list[str] = []
        self.await_list = False  # an empty Touches field: the next list holds it
        self.status_next = False  # a Status heading: the next text holds it

    def read(self, tokens: list[Token]) -> None:
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if self.await_list and tok.type in (
                "bullet_list_open",
                "ordered_list_open",
            ):
                i = self._list(tokens, i)
            elif tok.type == "heading_open":
                self._heading(tok.tag, tokens[i + 1].content.strip())
                i += 3
            else:
                if tok.type == "inline":
                    self._text(tok)
                i += 1

    def _list(self, tokens: list[Token], start: int) -> int:
        """Read the list that starts at tokens[start]; the index after it. An
        item that is a field ends the paths; it and the rest are read as text."""
        self.await_list = False
        depth, paths = 0, True
        for j in range(start, len(tokens)):
            depth += tokens[j].nesting
            if tokens[j].type == "inline":
                lines = _lines(tokens[j])
                paths = paths and not _ANY_FIELD.match(lines[0][0])
                if paths:
                    for text, codes, _, _ in lines:
                        self.touches += _split_paths(text, codes)
                else:
                    self._text(tokens[j])
            if depth == 0:
                return j + 1
        return len(tokens)

    def _heading(self, tag: str, text: str) -> None:
        self.await_list = False
        if tag == "h1" and self.title is None:
            self.title = text
        self.status_next = text.lower() == "status" and (
            tag != "h1" if self.adr else tag in ("h2", "h3")
        )

    def _text(self, inline: Token) -> None:
        lines = _lines(inline)
        after_status = self.status_next
        if self.status_next:
            self.status_next = False
            self._field("status", lines[0][0], [])
            lines = lines[1:]
        wrap = False
        for text, codes, _, indented in lines:
            self.await_list = False
            if (
                self.adr
                and after_status
                and self.status
                and _continues_status(self.status, text)
            ):
                self.status += " " + text
                continue
            after_status = False
            continued = indented or text.startswith("`")
            if wrap and continued and not _ANY_FIELD.match(text):
                self.touches += _split_paths(text, codes)
                wrap = text.endswith(",")
                continue
            wrap = False
            if self.adr and (bare := _BARE_STATUS.match(text)):
                after_status = True
                self._field("status", bare[1], [])
                continue
            m = _FIELD.match(text)
            if m:
                after_status = m[1].lower() == "status"
                wrap = self._field(m.group(1).lower(), m.group(2).strip(), codes)

    def _field(self, key: str, val: str, codes: list[str]) -> bool:
        """Record one field; whether the next line continues it."""
        if key == "status":
            if self.status is None and (val or self.adr):
                self.status = val
            elif self.adr and self.status != val:
                self.conflict = True
            return False
        self.touches += _split_paths(val, codes)
        self.await_list = not val
        return val.endswith(",")


def _read_blocks(tokens: list[Token], *, adr: bool) -> dict:
    reader = _RecordReader(adr=adr)
    reader.read(tokens)
    return {
        "title": reader.title,
        "status": reader.status,
        "touches": reader.touches,
        **({"status_conflict": True} if reader.conflict else {}),
    }


def parse_record(text: str) -> dict:
    """Title, status and Touches of one record (frontmatter or fields in the body)."""
    return _parse_tokens(_MD.parse(text))


def _parse_tokens(tokens: list[Token], *, verify: bool = False) -> dict:
    fm_status, fm_touches, fm_error = _frontmatter(tokens, verify=verify)
    body = _read_blocks(tokens, adr=True)
    rec = {
        "title": body["title"],
        "status": fm_status or body["status"],
        "touches": list(dict.fromkeys(fm_touches + body["touches"])),
    }
    if body.get("status_conflict") or (
        fm_status
        and body["status"] is not None
        and fm_status.lower() != body["status"].lower()
    ):
        rec["status_conflict"] = True
    if fm_error:
        rec["frontmatter_error"] = fm_error
    return rec


def _is_active(status: str | None) -> bool:
    """Whether a record binds: not superseded or retired, and not merely proposed."""
    s = (status or "").strip().lower()
    return not s.startswith(INACTIVE_STATUSES + NON_BINDING_STATUSES)


def _strip_dot_slash(path: str) -> str:
    """The path without leading "./" segments; "../" and dotfiles stay as written."""
    while path.startswith(("./", "/")):
        path = path[2:] if path.startswith("./") else path[1:]
    return path


def _anchor_path(touch: str) -> str:
    return _strip_dot_slash(touch.split("#", 1)[0].strip()) or touch


def _glob_regex(pattern: str) -> re.Pattern:
    """A glob as a regular expression with Path.glob's meaning: * and ? stay
    within one path segment, ** spans segments."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        elif pattern[i] == "[" and "]" in pattern[i + 1 :]:
            j = pattern.index("]", i + 1)
            body = pattern[i + 1 : j].replace("\\", "\\\\").replace("[", "\\[")
            out.append(
                "[^" + body[1:] + "]" if body.startswith("!") else "[" + body + "]"
            )
            i = j + 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    try:
        return re.compile("".join(out) + r"\Z")
    except re.error:
        # An unbalanced character class: match the pattern as written.
        return re.compile(re.escape(pattern) + r"\Z")


def _glob_matches(repo: Path, pattern: str) -> bool:
    """Whether a glob matches a path below the root, without leaving it."""
    try:
        matches = repo.glob(pattern)
        return any(_inside(repo, str(m.relative_to(repo))) is not None for m in matches)
    except (ValueError, NotImplementedError):
        # Path.glob refuses some patterns (** inside a segment on 3.11); match
        # the walked tree with the same meaning instead.
        rx = _glob_regex(pattern)
        for root, dirs, files in os.walk(repo):
            dirs[:] = [d for d in dirs if d != ".git"]
            base = Path(root).relative_to(repo)
            for name in dirs + files:
                if rx.match((base / name).as_posix()):
                    return True
        return False


def _exists_as_written(repo: Path, touch: str) -> bool:
    """Whether the complete path exists without fragment or glob expansion."""
    p = _strip_dot_slash(touch) or touch
    if ".." in Path(p).parts:
        return False
    target = _inside(repo, p)
    return target is not None and target.exists()


def _literal_anchor(repo: Path, touch: str) -> str | None:
    """Prefer a real hash in the name, then try the legacy fragment target."""
    if _exists_as_written(repo, touch):
        return touch
    if "#" in touch and _exists_as_written(repo, _anchor_path(touch)):
        return _anchor_path(touch)
    return None


def anchor_exists(repo: Path, touch: str) -> bool:
    """Resolve literal anchors inside the root before attempting a glob."""
    return _literal_anchor(repo, touch) is not None or _glob_exists(repo, touch)


def _glob_exists(repo: Path, touch: str) -> bool:
    p = _anchor_path(touch)
    if ".." in Path(p).parts:
        return False
    return any(c in p for c in GLOB_CHARS) and _glob_matches(repo, p)


def anchor_covers(touch: str, changed: str, literal: bool = False) -> bool:
    """Whether a changed path is the anchor, lies below it, or lies below a
    directory its glob names."""
    p = (_strip_dot_slash(touch) if literal else _anchor_path(touch)).rstrip("/")
    c = _strip_dot_slash(changed)
    if p in ("", ".") or c == p or c.startswith(p + "/"):
        return True
    if literal or not any(ch in p for ch in GLOB_CHARS):
        return False
    rx = _glob_regex(p)
    parts = c.split("/")
    return any(rx.match("/".join(parts[:i])) for i in range(1, len(parts) + 1))


def agents_sections(text: str) -> list[tuple[str, list[Token]]]:
    """The ## / ### sections of AGENTS.md as (heading, parsed blocks) pairs."""
    tokens = _MD.parse(text)
    sections: list[tuple[str, list[Token]]] = []
    head, start = None, 0
    for i, tok in enumerate(tokens):
        if tok.type == "heading_open" and tok.level == 0 and tok.tag in ("h2", "h3"):
            if head is not None:
                sections.append((head, tokens[start:i]))
            head, start = tokens[i + 1].content.strip(), i + 3
    if head is not None:
        sections.append((head, tokens[start:]))
    return sections


SKIP_DIRS = {".git", "node_modules", "vendor", ".venv"}


def _agents_files(repo: Path) -> list[Path]:
    """Every AGENTS.md below the root, the root file first."""
    found = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        if AGENTS_MD in files:
            found.append(Path(root) / AGENTS_MD)
    return found


def _rule_records(repo: Path) -> list[dict]:
    """Sections with a Touches field in any AGENTS.md of the repository."""
    records = []
    for path in _agents_files(repo):
        if (
            _inside(repo, path.relative_to(repo).as_posix()) is None
            or not path.is_file()
        ):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for head, blocks in agents_sections(text):
            rec = _read_blocks(blocks, adr=False)
            if rec["touches"]:
                records.append(
                    {
                        "path": path.relative_to(repo).as_posix(),
                        "kind": "rule",
                        **rec,
                        "title": head,
                    }
                )
    return records


def _is_record_file(f: Path) -> bool:
    name = f.name.lower()
    return (
        f.suffix.lower() == ".md"
        and name not in NON_RECORD_NAMES
        and "template" not in name
    )


_NUMBERED_ADR = re.compile(r"^ADR[- ]?\d+\b", re.IGNORECASE)
_BINDING_NAMES = r"accepted|approved|active|implemented|akzeptiert|angenommen|genehmigt|aktiv|umgesetzt"
_BINDING = re.compile(
    rf"^(?:{_BINDING_NAMES})"
    r"(?=$|[.,:(·—–]|\s+(?:in\b|on\b|by\b|[(*·—–-]|\d))",
    re.IGNORECASE,
)
# Revocations can occur anywhere in the status, with modifiers before
# or after them. Only discount references explicitly about another choice.
_INACTIVE = r"\b(?:" + "|".join(INACTIVE_STATUSES) + r")\b"
_OTHER_CHOICE = r"\b(?:alternatives?|approaches|approach|options?)\b"
_OTHER_STATUS = re.compile(
    rf"{_INACTIVE}\s+{_OTHER_CHOICE}|{_OTHER_CHOICE}\s+{_INACTIVE}", re.IGNORECASE
)
_REVOKED = re.compile(
    _INACTIVE + r"|(?:^|[(.,·—–:/;-])\s*(?:" + "|".join(NON_BINDING_STATUSES) + r")\b",
    re.IGNORECASE,
)
_CUE = re.compile(
    r"(?:(?:if|when|once|unless)\b[^,]+,\s*)?(?:revisit|reopen|reconsider)\b",
    re.IGNORECASE,
)
_DECISION = re.compile(rf"^{_BOLD}decision{_BOLD}\s*:{_BOLD}\s*\S", re.IGNORECASE)


def _revisit(tokens: list[Token]) -> str | None:
    """Quote cue sentences, including separate conditions in different bullets."""
    cues = []
    heading = ""
    for i, tok in enumerate(tokens):
        if tok.type != "inline":
            continue
        if tokens[i - 1].type == "heading_open":
            heading = tok.content if _CUE.match(tok.content) else ""
            continue
        # A soft wrap is not a sentence boundary ("Do not\nrevisit ...").
        # Skip metadata lines before joining a paragraph's continuation.
        text = "".join(
            c.content
            if c.type in ("text", "code_inline")
            else "\n"
            if c.type.endswith("break")
            else ""
            for c in tok.children or []
        )
        lines = [line for line in text.splitlines() if not _FIELD.match(line)]
        paragraph = " ".join((heading + " " + " ".join(lines)).split())
        heading = ""
        for sentence in re.split(r"(?<=[.!?])\s+", paragraph):
            if _CUE.match(sentence):
                cues.append(sentence)
    excerpt = "\n".join(cues)
    if len(excerpt) > 480:
        return excerpt[:479] + "…"
    return excerpt or None


def _headings(tokens: list[Token]) -> list[tuple[int, str]]:
    """Top-level Markdown headings and their GitHub-style fragments."""
    result = []
    used: dict[str, int] = {}
    for i, tok in enumerate(tokens):
        if tok.type != "heading_open" or tok.level:
            continue
        text = "".join(
            c.content
            for c in tokens[i + 1].children or []
            if c.type in ("text", "code_inline")
        )
        base = re.sub(r"[^\w -]", "", text.lower()).replace(" ", "-")
        slug = base
        while slug in used:
            used[base] += 1
            slug = f"{base}-{used[base]}"
        used[slug] = 0
        result.append((i, slug))
    return result


def _section_ends(
    tokens: list[Token], headings: list[tuple[int, str]]
) -> dict[int, int]:
    """A heading's scope ends at the next heading of equal or higher rank."""
    stack: list[int] = []
    ends = {}
    for start, _ in reversed(headings):
        while stack and tokens[stack[-1]].tag > tokens[start].tag:
            stack.pop()
        ends[start] = stack[-1] if stack else len(tokens)
        stack.append(start)
    return ends


_REASON = re.compile(rf"^{_BOLD}No governed file{_BOLD}:{_BOLD}(.*)$", re.IGNORECASE)


def _raw_touches(tokens: list[Token], i: int, value: str, rest: list[str]) -> list[str]:
    """Keep every character, including text the legacy code-span reader drops."""
    if value:
        for line in rest:
            if _ANY_FIELD.match(line):
                break
            value += " " + line
        return [value]
    # The paragraph closes after the inline token. An empty field needs a list.
    if (
        rest
        or i + 2 >= len(tokens)
        or tokens[i + 2].type not in ("bullet_list_open", "ordered_list_open")
    ):
        return [""]
    items = []
    for token in tokens[i + 3 :]:
        if not token.level:
            break
        if token.type == "inline":
            items.append(token.content)
    return items or [""]


def _metadata_blocks(tokens: list[Token]) -> tuple[list[Token], list[tuple[int, bool]]]:
    """Collect opening tokens and mark which paragraphs can supply metadata."""
    paragraphs = []
    # Only the opening paragraphs belong to the decision. A quoted example
    # or subsection cannot supply its fields, even in a one-record file.
    own = []
    depth = headings = 0
    for i, token in enumerate(tokens):
        if token.type in ("blockquote_open", "blockquote_close"):
            depth += token.nesting
            continue
        if depth:
            continue
        if token.type == "heading_open" and not token.level:
            headings += 1
        if headings <= 1:
            own.append(token)
        if token.type != "inline" or tokens[i - 1].type != "paragraph_open":
            continue
        paragraphs.append((i, headings <= 1 and token.level == 1))
    return own, paragraphs


def _paragraph_fields(
    tokens: list[Token], i: int, opening: bool, verify: bool
) -> tuple[list[str], list[list[str]]]:
    reasons = []
    fields = []
    lines = [line.strip() for line in tokens[i].content.splitlines()]
    for j, line in enumerate(lines):
        if opening and (reason := _REASON.match(line)):
            reasons.append(" ".join(reason[1].split()))
        if verify and (field := _FIELD.match(line)) and field[1].lower() == "touches":
            fields.append(
                _raw_touches(tokens, i, field[2].strip(), lines[j + 1 :])
                if opening
                else [""]
            )
    return reasons, fields


def _adr_metadata(tokens: list[Token], verify: bool) -> dict:
    rec = _parse_tokens(tokens, verify=verify)
    own, paragraphs = _metadata_blocks(tokens)
    reasons = []
    fields = []
    for i, opening in paragraphs:
        explanations, touches = _paragraph_fields(tokens, i, opening, verify)
        reasons.extend(explanations)
        fields.extend(touches)
    if verify:
        if len(own) != len(tokens) and _parse_tokens(own, verify=True) != rec:
            rec["status_conflict"] = True
        rec["touch_fields"] = fields
    rec["reasons"] = reasons
    return rec


def _linked_records(
    tokens: list[Token],
    fragments: set[str],
    problems: list[str],
    rel: str,
    verify: bool,
) -> list[dict]:
    """Choose records by their own metadata before reading their subsections.
    A linked parent selects its descendants, but never inherits their fields.
    """
    headings = _headings(tokens)
    ends = _section_ends(tokens, headings)
    for missing in sorted(fragments - {""} - {slug for _, slug in headings}):
        problems.append(f"the declared ADR section {rel}#{missing} does not exist")
    selected_until = len(tokens) if "" in fragments else 0
    candidates = []
    skip_until = 0
    for j, (start, slug) in enumerate(headings):
        if start < skip_until:
            continue
        title = tokens[start + 1].content.strip()
        if title.lower() in ("example", "examples", "template"):
            # Keep the boundary so an enclosing decision also skips the
            # example's prose, even when it contains no status field.
            skip_until = ends[start]
            candidates.append((start, "", False, None))
            continue
        if slug and slug in fragments:
            selected_until = max(selected_until, ends[start])
        if start >= selected_until or title.lower() == "status":
            continue
        begin = 0 if j == 0 and tokens[start].tag == "h1" else start
        # Fields belong to the heading's opening text or an immediately
        # following Status section (adr-tools), never an arbitrary child.
        own_end = headings[j + 1][0] if j + 1 < len(headings) else len(tokens)
        child = tokens[own_end + 1].content.lower() if own_end < ends[start] else ""
        if child == "status":
            own_end = headings[j + 2][0] if j + 2 < len(headings) else len(tokens)
        rec = _adr_metadata(tokens[begin:own_end], verify)
        numbered = bool(_NUMBERED_ADR.match(title))
        if (
            numbered
            or rec["status"]
            or rec.get("frontmatter_error")
            or child == "decision"
        ):
            own_decision = any(
                _DECISION.match(line.strip())
                for token in tokens[begin:own_end]
                if token.type == "inline"
                for line in token.content.splitlines()
            )
            candidates.append((start, title, numbered or own_decision, rec))

    records = []
    for j, (start, title, explicit, rec) in enumerate(candidates):
        if rec is None:
            continue
        # Omit each nested decision but resume at its next sibling.
        blocks = []
        cursor = start
        for k in range(j + 1, len(candidates)):
            child_start = candidates[k][0]
            if child_start >= ends[start]:
                break
            if child_start >= cursor:
                blocks.extend(tokens[cursor:child_start])
                cursor = ends[child_start]
        blocks.extend(tokens[cursor : ends[start]])
        revisit = _revisit(blocks)
        decision = any(
            t.type == "heading_open" and blocks[i + 1].content.lower() == "decision"
            for i, t in enumerate(blocks)
        )
        if explicit or revisit or rec["touches"] or decision or rec.get("reasons"):
            records.append(
                {
                    **rec,
                    "title": title,
                    "line": (tokens[start].map or [0])[0] + 1,
                    "revisit": revisit,
                }
            )
    return records


def _standalone_records(tokens: list[Token], verify: bool) -> list[dict]:
    """Dedicated ADR directories keep the one-file convention, including YAML
    records without headings. Line 1 is the fallback for a headingless file."""
    rec = _adr_metadata(tokens, verify)
    line = next(
        (
            t.map[0] + 1
            for t in tokens
            if t.type == "heading_open" and t.tag == "h1" and t.map
        ),
        1,
    )
    return [{**rec, "line": line, "revisit": _revisit(tokens)}]


def _directory_sources(repo: Path, policy: dict) -> dict[Path, set[str]]:
    # A missing guide does not hide records. Conflicts leave both sources unset.
    sources: dict[Path, set[str]] = {}
    directory = _inside(repo, policy["adr_dir"]) if policy["adr_dir"] else None
    if directory:
        for path in _decision_entries(repo, directory, policy["problems"]) or []:
            if not _is_record_file(path):
                continue
            target = _inside(repo, path.relative_to(repo).as_posix())
            if target:
                sources[target] = {""}
    return sources


def _adr_sources(repo: Path, policy: dict) -> dict[Path, set[str]]:
    sources = _directory_sources(repo, policy)
    for link in policy.get("links", []):
        name, fragment = _link_parts(link)
        target = _inside(repo, name)
        if not target or not target.is_file() or not _is_record_file(target):
            policy["problems"].append(
                f"the declared ADR file {name} is unavailable in the repository"
            )
        else:
            sources.setdefault(target, set()).add(fragment)
    return sources


def _adr_records(repo: Path, policy: dict, *, verify: bool = False) -> list[dict]:
    records = []
    for path, fragments in _adr_sources(repo, policy).items():
        if not _is_record_file(path) or not path.is_file():
            continue
        rel = path.relative_to(repo).as_posix()
        tokens = _MD.parse(path.read_text(encoding="utf-8", errors="replace"))
        found = (
            _standalone_records(tokens, verify)
            if policy["adr_dir"]
            else _linked_records(tokens, fragments, policy["problems"], rel, verify)
        )
        for rec in found:
            if not verify:
                rec.pop("reasons")
            records.append({"path": rel, "kind": "adr", **rec})
    if policy["problems"] and policy["status"] == "no":
        policy["status"] = "inconsistent"
    return records


def _binding_adr(rec: dict, status: str) -> bool:
    return (
        not rec.get("frontmatter_error")
        and not rec.get("status_conflict")
        and bool(_BINDING.match(status.strip()))
        and not _REVOKED.search(_OTHER_STATUS.sub(" ", status))
    )


def _check_record(repo: Path, rec: dict) -> None:
    rec["active"] = (
        _is_active(rec["status"])
        if rec["kind"] == "rule"
        else _binding_adr(rec, rec["status"] or "")
    )
    rec["missing"] = []
    rec["literal"] = []
    for touch in rec["touches"]:
        path = _literal_anchor(repo, touch)
        if path is not None:
            rec["literal"].append(touch)
            if "#" in path:
                rec.setdefault("literal_hash_paths", []).append(touch)
        elif not _glob_exists(repo, touch):
            rec["missing"].append(touch)


_RST_ADR = re.compile(r"adr-?(\d+)", re.IGNORECASE | re.ASCII)
_RST_TITLE = re.compile(r"ADR-(?a:(\d+)):\s+\S", re.IGNORECASE)


def _rst_paragraph(lines: list[str]) -> str | None:
    paragraph = []
    for part in lines:
        if part.strip():
            paragraph.append(part.strip())
        elif paragraph:
            break
    return " ".join(paragraph) or None


def _rst_status(lines: list[str]) -> str | None:
    """Read the status field or first section. Never expand RST directives."""
    for i, line in enumerate(lines):
        if line.startswith(":Status:"):
            return line.removeprefix(":Status:").strip() or None
        if not line or line.startswith((" ", "..", ":")):
            continue
        if line != "Status" or lines[i + 1 : i + 2] != ["======"]:
            break
        return _rst_paragraph(lines[i + 2 :])
    return None


def _rst_record(repo: Path, path: Path) -> dict | None:
    number = _RST_ADR.match(path.stem)
    if not number or path.is_symlink() or not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for i, line in enumerate(lines[:-1]):
        heading = _RST_TITLE.match(line)
        if not heading or not re.fullmatch(r"={3,}", lines[i + 1]):
            continue
        if heading[1] != number[1]:
            return None
        return {
            "kind": "adr",
            "path": path.relative_to(repo).as_posix(),
            "line": i + 1,
            "title": line,
            "status": _rst_status(lines[i + 2 :]),
            "touches": [],
            "revisit": None,
        }
    return None


def _rst_roots(policy: dict) -> list[str]:
    """Only fall back to TYPO3 conventions in the absence of a policy."""
    if policy["adr_dir"]:
        return [policy["adr_dir"]]
    if policy["status"] == "undefined":
        return ["Documentation/Adr", "Documentation/Developer/Adr"]
    return []


def _rst_records(repo: Path, policy: dict) -> list[dict]:
    """Inventory numbered records without changing the project's chosen destination."""
    roots = _rst_roots(policy)
    records = []
    directories = {_inside(repo, root) for root in roots}
    for directory in sorted(d for d in directories if d):
        for path in _decision_entries(repo, directory, policy["problems"]) or []:
            if path.suffix.lower() != ".rst":
                continue
            try:
                record = _rst_record(repo, path)
            except OSError as exc:
                rel = path.relative_to(repo).as_posix()
                policy["problems"].append(
                    f"could not read RST decision {rel} ({type(exc).__name__})"
                )
                continue
            if record:
                records.append(record)
    return records


def collect_records(repo: Path, policy: dict) -> list[dict]:
    records = (
        _rule_records(repo) + _adr_records(repo, policy) + _rst_records(repo, policy)
    )
    for rec in records:
        _check_record(repo, rec)
    return records


def _record_covers(record: dict, changed: str) -> bool:
    hashes = record.get("literal_hash_paths", ())
    for touch in record["touches"]:
        path = touch if touch in hashes else _anchor_path(touch)
        if anchor_covers(path, changed, touch in record.get("literal", ())):
            return True
    return False


def changed_hits(records: list[dict], changed: list[str]) -> list[dict]:
    hits = []
    for c in changed:
        hit = [r for r in records if r["active"] and _record_covers(r, c)]
        if hit:
            hits.append(
                {
                    "file": c,
                    "records": [
                        {
                            key: r[key]
                            for key in ("path", "line", "title", "status")
                            if key in r
                        }
                        for r in hit
                    ],
                }
            )
    return hits


def findings_for(policy: dict, records: list[dict], hits: list[dict]) -> list[dict]:
    findings = []
    if policy["status"] in ("undefined", "inconsistent"):
        findings.append(
            {
                "signal": "E7",
                "name": "decision_policy_undefined",
                "status": policy["status"],
                "problems": policy["problems"],
            }
        )
    findings += [
        {
            "signal": "E8",
            "name": "decision_anchor_missing",
            "record": r["path"],
            **({"line": r["line"]} if "line" in r else {}),
            "title": r["title"],
            "missing": r["missing"],
        }
        for r in records
        if r["active"] and r["missing"]
    ]
    findings += [
        {
            "signal": "E1",
            "name": "decision_record_crossed",
            "file": h["file"],
            "records": h["records"],
            "candidate": True,
        }
        for h in hits
    ]
    return findings


def _git_unquote(path: str) -> str:
    """A path as git prints it with core.quotePath: "src/\\303\\274ber.py" -> src/über.py."""
    if not (len(path) >= 2 and path[0] == path[-1] == '"'):
        return path
    inner = path[1:-1]
    try:
        raw = inner.encode("ascii").decode("unicode_escape")
        return raw.encode("latin-1").decode("utf-8")
    except UnicodeError:
        # Not git's escaped ASCII form (quotePath=false leaves UTF-8 as is).
        return inner


def _relative_changes(repo: Path, changed: list[str]) -> tuple[list[str], list[str]]:
    """Changed paths relative to the root; an absolute path inside the root is
    made relative, one outside it is listed as ignored."""
    kept, ignored = [], []
    for c in map(_git_unquote, changed):
        if Path(c).is_absolute():
            try:
                kept.append(Path(c).resolve().relative_to(repo).as_posix())
            except ValueError:
                ignored.append(c)
        else:
            kept.append(c)
    return kept, ignored


def _repo_policy(repo: Path) -> tuple[dict, str | None]:
    agents = _inside(repo, AGENTS_MD)
    agents_text = (
        agents.read_text(encoding="utf-8", errors="replace")
        if agents and agents.is_file()
        else None
    )
    return read_policy(
        agents_text, repo
    ), AGENTS_MD if agents_text is not None else None


def build_report(repo: Path, changed: list[str]) -> dict:
    policy, agents_name = _repo_policy(repo)
    records = collect_records(repo, policy)
    changed, ignored = _relative_changes(repo, changed)
    hits = changed_hits(records, changed)
    findings = findings_for(policy, records, hits)
    adr = [r for r in records if r["kind"] == "adr"]
    return {
        "script": "check-decision-records.py",
        "repo": str(repo),
        "agents_md": agents_name,
        "policy": policy,
        "summary": {
            "adr_records": len(adr),
            "anchored_records": sum(1 for r in records if r["touches"]),
            "unanchored_adr_records": sum(1 for r in adr if not r["touches"]),
            "records_with_missing_anchors": sum(
                1 for r in records if r["active"] and r["missing"]
            ),
            "changed_files": len(changed),
        },
        "records": records,
        "changed_hits": hits,
        "ignored_changed_files": ignored,
        "findings_total": len(findings),
        "findings": findings,
    }


def _nonempty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _plan_file(repo: Path, name: str) -> str:
    """Use one unambiguous repository spelling for both sides of the test."""
    if _nonempty(name) and "\\" not in name:
        target = _inside(repo, name)
        if target and target.is_file() and target.relative_to(repo).as_posix() == name:
            return name
    raise ValueError(f"expected an existing repository-relative file, got {name!r}")


def _plan_scope(
    repo: Path, item: dict, key: tuple[str, str]
) -> tuple[set[str], str | None]:
    files = item.get("files")
    if set(item) == {"path", "title", "files"} and isinstance(files, list) and files:
        return {_plan_file(repo, name) for name in files}, None
    if set(item) == {"path", "title", "reason"} and _nonempty(item["reason"]):
        return set(), " ".join(item["reason"].split())
    raise ValueError(f"{key}: supply either nonempty files or a nonempty reason")


def _read_plan(repo: Path, plan: dict) -> tuple[dict, dict, list[str]]:
    if not isinstance(plan, dict) or set(plan) - {"records", "controls"}:
        raise ValueError("expected an object with records and optional controls")
    items = plan.get("records")
    controls = plan.get("controls", [])
    if not isinstance(items, list) or not items or not isinstance(controls, list):
        raise ValueError("expected a nonempty records list and a controls list")
    expected = {}
    reasons = {}
    governed = set()
    for item in items:
        if not isinstance(item, dict) or not _nonempty(item.get("title")):
            raise ValueError("each record needs a path and a nonempty title")
        key = (_plan_file(repo, item.get("path")), item["title"])
        if key in expected:
            raise ValueError(f"duplicate record {key}")
        expected[key], reason = _plan_scope(repo, item, key)
        governed.update(expected[key])
        if reason:
            reasons[key] = [reason]
    controls = [_plan_file(repo, name) for name in controls]
    if governed and (not controls or governed.intersection(controls)):
        raise ValueError(
            "controls must include at least one file and exclude all governed files"
        )
    return expected, reasons, controls


def _verify_fields(
    record: dict, files: set[str], reasons: list[str], label: str, errors: list[str]
) -> None:
    if record["reasons"] != reasons:
        errors.append(f"{label}: No governed file field does not match the plan reason")
    fields = record["touch_fields"]
    if files and (
        len(fields) != 1
        or any(
            not re.fullmatch(r"`[^`]+`(?:\s*,\s*`[^`]+`)*", item) for item in fields[0]
        )
        or re.findall(r"`([^`]+)`", ",".join(fields[0])) != record["touches"]
    ):
        errors.append(
            f"{label}: use one Touches field with exact backticked files before subheadings"
        )
    if not files and (fields or record["touches"]):
        errors.append(f"{label}: exception conflicts with Touches")


def _verification_record(
    record: dict, files: set[str], label: str, result: dict
) -> dict | None:
    """Simulate only proposals and check the anchors of each binding decision."""
    errors = result["errors"]
    if not record["active"]:
        status = (record["status"] or "").strip()
        accepted = re.sub(
            r"^(proposed|vorgeschlagen)\b", "Accepted", status, flags=re.IGNORECASE
        )
        if (
            accepted == status
            or not _binding_adr(record, accepted)
            or re.search(rf"\b(?:{_BINDING_NAMES})\b", status, re.IGNORECASE)
        ):
            errors.append(
                f"{label}: invalid or inactive status {status!r}, check for conflicting fields or invalid frontmatter"
            )
            return None
        result["simulated"].append({"path": record["path"], "title": record["title"]})
        record = {**record, "active": True}
    if record["missing"]:
        errors.append(f"{label}: E8 missing anchors {record['missing']}")
    for touch in record["touches"]:
        if touch not in files or touch not in record["literal"]:
            errors.append(
                f"{label}: unexpected Touches {touch!r}, use exact planned files"
            )
    return record


def _verify_hits(
    selected: list[dict], hits: list[dict], expected: dict, errors: list[str]
) -> None:
    for record in selected:
        path, title = record["path"], record["title"]
        actual = {
            h["file"]
            for h in hits
            if any((r["path"], r["title"]) == (path, title) for r in h["records"])
        }
        files = expected[path, title]
        for name in sorted(files ^ actual):
            problem = "missing" if name in files else "unexpected"
            errors.append(f"{path} ({title}): {problem} E1 hit for {name}")


def verify_anchors(repo: Path, plan: dict) -> dict:
    """Check each selected ADR independently, including other ADRs' files as negatives."""
    errors: list[str] = []
    result = {"errors": errors, "changed_hits": [], "simulated": [], "controls": []}
    try:
        expected, reasons, controls = _read_plan(repo, plan)
    except ValueError as exc:
        errors.append(f"invalid plan: {exc}")
        return result
    result["controls"] = controls
    policy, _ = _repo_policy(repo)
    records = _adr_records(repo, policy, verify=True)
    for finding in findings_for(policy, [], []):
        errors.append("E7: " + ", ".join(finding["problems"]))
    selected = []
    for (path, title), files in expected.items():
        label = f"{path} ({title})"
        matches = [r for r in records if (r["path"], r["title"]) == (path, title)]
        if len(matches) != 1:
            errors.append(
                f"{label}: expected exactly one declared ADR, found {len(matches)}"
            )
            continue
        record: dict = matches[0]
        _check_record(repo, record)
        _verify_fields(record, files, reasons.get((path, title), []), label, errors)
        active = _verification_record(record, files, label, result)
        if active is not None:
            selected.append(active)

    probes = sorted(set(controls).union(*expected.values()))
    hits = changed_hits(selected, probes)
    result["changed_hits"] = hits
    _verify_hits(selected, hits, expected, errors)
    return result


def _text(report: dict) -> str:
    p = report["policy"]
    out = [
        "ADR declaration: {}{}".format(
            p["status"], " ({})".format(p["adr_dir"]) if p["adr_dir"] else ""
        )
    ]
    out += [f"  problem: {x}" for x in p["problems"]]
    s = report["summary"]
    out.append(
        f"records: {s['adr_records']} ADRs, {s['anchored_records']} anchored, "
        f"{s['records_with_missing_anchors']} with missing anchors"
    )
    for r in report["records"]:
        if r["kind"] == "adr":
            out.append(
                f"{r['path']}:{r['line']} {r['title']} [{r['status'] or 'unknown'}]"
            )
            if r["revisit"]:
                out.append("  " + r["revisit"].replace("\n", "\n  "))
    for f in report["findings"]:
        detail = f.get("missing") or f.get("file") or f.get("status")
        out.append("{} {}: {}".format(f["signal"], f["name"], detail))
    return "\n".join(out)


def _read_changed_list(source: str) -> str:
    """The changed-path list named by --changed-files-from, or stdin for "-"."""
    if source == "-":
        return sys.stdin.buffer.read().decode("utf-8")
    # S8707: an explicit caller-selected list, read-only at the caller's
    # privilege; no path read from repository content is opened here.
    # See docs/SECURITY-ASSURANCE.md.
    return Path(source).read_text(encoding="utf-8")  # NOSONAR


def _unique_keys(pairs: list[tuple[str, object]]) -> dict:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate key in verification plan")
    return data


def main(argv: list[str] | None = None) -> int:
    use_utf8_output()
    ap = argparse.ArgumentParser(
        description="Read the decision-record declaration and anchors of a repository."
    )
    ap.add_argument(
        "--repo", default=".", help="repository root (default: current directory)"
    )
    ap.add_argument(
        "--changed-file",
        action="append",
        default=[],
        help="a path the session changed, relative to the repository root (repeatable)",
    )
    ap.add_argument(
        "--changed-files-from",
        help="file with one changed path per line, or - for stdin",
    )
    ap.add_argument(
        "--verify-anchors",
        metavar="PLAN",
        help="verify selected ADRs against a UTF-8 JSON plan",
    )
    ap.add_argument("--output-format", choices=("json", "text"), default="json")
    args = ap.parse_args(argv)
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        print(
            f"check-decision-records.py: not a directory: {repo}",
            file=sys.stderr,
        )
        return 2
    if args.verify_anchors is not None:
        if args.changed_file or args.changed_files_from is not None:
            ap.error("--verify-anchors cannot be combined with changed paths")
        try:
            plan = json.loads(
                _read_changed_list(args.verify_anchors), object_pairs_hook=_unique_keys
            )
            verification = verify_anchors(repo, plan)
        except (OSError, ValueError) as exc:
            ap.error(f"cannot verify anchors: {exc}")
        if args.output_format == "json":
            print(json.dumps(verification, indent=2))
        else:
            print("\n".join(verification["errors"]) or "ADR anchor verification passed")
        return int(bool(verification["errors"]))
    changed = list(args.changed_file)
    if args.changed_files_from:
        try:
            src = _read_changed_list(args.changed_files_from)
        except OSError as e:
            print(
                f"check-decision-records.py: cannot read {args.changed_files_from}: {e}",
                file=sys.stderr,
            )
            return 2
        changed += [l.strip() for l in src.splitlines() if l.strip()]
    report = build_report(repo, list(dict.fromkeys(changed)))
    print(
        json.dumps(report, indent=2, ensure_ascii=False)
        if args.output_format == "json"
        else _text(report)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
