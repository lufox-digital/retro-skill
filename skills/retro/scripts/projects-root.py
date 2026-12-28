# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""
projects-root.py — whether a directory is a projects root.

Not a command. personal-stores.py (signal A21 and the plugin's hook) and
scan-memory-inventory.py (Promote mode) load it by path, so both take the same directories as projects
roots. A projects root is a directory outside any git repository that holds
two or more of them; a bare-layout project (`.bare` beside its worktrees)
counts as a repository.
"""

from __future__ import annotations

from pathlib import Path

REPO_MARKERS = (".git", ".bare")


def is_projects_root(path: Path) -> bool:
    """Read from the file system of the machine the caller runs on: where the
    directory does not exist (another machine, a fixture path), it is not one."""
    try:
        if not path.is_dir():
            return False
        if any(
            (p / marker).exists()
            for p in (path, *path.parents)
            for marker in REPO_MARKERS
        ):
            return False
        repos = 0
        for child in path.iterdir():
            if child.is_dir() and any(
                (child / marker).exists() for marker in REPO_MARKERS
            ):
                repos += 1
                if repos >= 2:
                    return True
    except OSError:
        return False
    return False
