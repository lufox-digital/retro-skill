# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""
personal-stores.py — whether a path is a file that loads for this user only.

Not a command. detect-mechanical.py (signal A21) and the plugin's
hooks/personal-store-advice.py load it by path, so the advice at a write and
the finding after the session mean the same files.
"""

from __future__ import annotations

import functools
import re
import sys
from pathlib import Path

# A caller loads this file by path, so its directory is not on sys.path there.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sibling_loader import load_sibling

_projects_root = load_sibling(__file__, "projects-root.py")

# Either separator: native Windows Claude Code writes `C:\Users\…\.claude\…`.
# Anchored to a home directory (/home/<u>, /Users/<u>, /root, a Windows or
# WSL-mounted C:\Users\<u>): a fixture tree such as
# /tmp/x/.claude/projects/-p/memory/ in retro's own tests is not a store.
HOME_ANCHOR = (
    r"(?:~|\$HOME|\$\{HOME\}|(?:[A-Za-z]:|/mnt/[A-Za-z])?[/\\]"
    r"(?:(?:home|Users)[/\\][^/\\]+|root))"
)
MEMORY_STORE_PATH = re.compile(
    r"^" + HOME_ANCHOR + r"[/\\]\.claude[/\\]projects[/\\](?P<slug>[^/\\]+)"
    r"[/\\]memory[/\\](?P<rel>.+)$"
)
GLOBAL_RULES_PATH = re.compile(
    r"^" + HOME_ANCHOR + r"[/\\]\.claude[/\\]"
    r"(?P<rel>CLAUDE\.md|rules[/\\](?:[^/\\]+[/\\])*[^/\\]+\.md|docs[/\\][^/\\]+\.md)$"
)
CODEX_RULES_PATH = re.compile(
    r"^" + HOME_ANCHOR + r"[/\\]\.codex[/\\](?P<rel>AGENTS\.md)$"
)
ROOT_RULES_FILE = re.compile(r"^/(?:[^/]+/)*(?:AGENTS|CLAUDE)\.md$")
HOME_PREFIX = re.compile(r"^(?:~|\$HOME|\$\{HOME\})(?=/)")


@functools.cache
def is_projects_root(directory: str) -> bool:
    """A directory outside any git repository that holds two or more of them.

    Read from the file system of the machine the detector runs on: where the
    directory does not exist (another machine, a fixture path), it is not one.
    """
    return _projects_root.is_projects_root(Path(directory))


def personal_store(path: str) -> tuple[str, str, re.Match | None] | None:
    """(store kind, key, match) of a path in a personal store, else None.

    The key ignores how the home directory was spelled, so ~/.claude/CLAUDE.md
    in a Bash call and /home/<u>/.claude/CLAUDE.md in an Edit are one file.
    """
    m = MEMORY_STORE_PATH.search(path)
    if m:
        rel = m.group("rel").replace("\\", "/")
        # A tombstone is what /retro promote leaves behind after draining.
        if rel.startswith(".promoted/"):
            return None
        return "memory", f"memory:{m.group('slug')}/{rel}", m
    for kind, pattern in (
        ("global-rules", GLOBAL_RULES_PATH),
        ("codex-rules", CODEX_RULES_PATH),
    ):
        m = pattern.search(path)
        if m:
            rel = m.group("rel").replace("\\", "/")
            return kind, f"{kind}:{rel}", m
    # A Bash call names the projects root as ~/… or $HOME/… as often as an
    # Edit names it absolutely; both are the same file.
    path = HOME_PREFIX.sub(lambda _: str(Path.home()), path)
    if ROOT_RULES_FILE.match(path) and is_projects_root(str(Path(path).parent)):
        return "projects-root", f"projects-root:{path}", None
    return None
