# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""A temporary directory that lies in no repository.

For a test whose expected answer is "no repository": where TMPDIR itself lies
inside one, the scripts rightly answer with that repository instead.
GIT_CEILING_DIRECTORIES would stop git alone, not the scripts' own search for
`.git` or `.bare` in the directories above.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

REPO_MARKERS = (".git", ".bare")


def in_repository(directory: Path) -> bool:
    directory = directory.resolve()
    return any(
        (parent / marker).exists()
        for parent in (directory, *directory.parents)
        for marker in REPO_MARKERS
    )


def temp_parent() -> str:
    """The `dir` for a tempfile call: the usual one if it lies in no repository."""
    candidates = (tempfile.gettempdir(), "/tmp", "/var/tmp", "/dev/shm")
    for candidate in candidates:
        if os.access(candidate, os.W_OK | os.X_OK) and not in_repository(
            Path(candidate)
        ):
            return candidate
    raise RuntimeError(f"every temporary directory lies in a repository: {candidates}")
