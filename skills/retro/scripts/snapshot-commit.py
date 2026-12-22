#!/usr/bin/env -S uv run --script
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
#
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///

"""Copy raw Git blobs for ADR checks without checkout filters or archive rules.

Usage: snapshot-commit.py ABSOLUTE_REPO FULL_COMMIT_ID
Run in a private temporary directory. The caller removes it after checking ./tree.
"""

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import IO

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utf8_stdio import use_utf8_output

ROOT = Path("tree")


def copy_blob(source: IO[bytes], path: Path, size: int) -> None:
    with path.open("xb") as out:
        while size:
            chunk = source.read(min(size, 1024 * 1024))
            if not chunk:
                sys.exit(f"truncated blob for {path!r}")
            out.write(chunk)
            size -= len(chunk)


def tree_path(name: bytes) -> Path:
    relative = Path(os.fsdecode(name))
    if relative.anchor or ".." in relative.parts:
        sys.exit(f"invalid tree path: {name!r}")
    return ROOT / relative


def unpack(
    tree: bytes, requests: IO[bytes], blobs: IO[bytes]
) -> list[tuple[Path, str]]:
    links = []
    for entry in tree.split(b"\0"):
        if not entry:
            continue
        metadata, name = entry.split(b"\t", 1)
        mode, kind, oid = metadata.split()
        path = tree_path(name)
        if mode == b"160000":  # Unpopulated submodule.
            path.mkdir(parents=True)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        requests.write(oid + b"\n")
        requests.flush()
        header = blobs.readline().split()
        if kind != b"blob" or len(header) != 3 or header[:2] != [oid, kind]:
            sys.exit(f"expected a blob for {name!r}")
        size = int(header[2])
        if mode == b"120000":
            links.append((path, os.fsdecode(blobs.read(size))))
        else:
            copy_blob(blobs, path, size)
        if blobs.read(1) != b"\n":
            sys.exit(f"missing blob terminator for {name!r}")
    return links


def snapshot(repo: Path, revision: str) -> None:
    if not repo.is_absolute():
        sys.exit("expected an absolute repository path")
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", revision):
        sys.exit("expected a full commit ID")
    commit = bytes.fromhex(revision).hex() + "^{commit}"
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    tree = subprocess.check_output(
        ["git", "--no-replace-objects", "ls-tree", "--full-tree", "-rz", commit],
        cwd=repo,
        env=env,
    )
    ROOT.mkdir(mode=0o700)
    with subprocess.Popen(
        ["git", "--no-replace-objects", "cat-file", "--batch"],
        cwd=repo,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as batch:
        assert batch.stdin and batch.stdout
        links = unpack(tree, batch.stdin, batch.stdout)
        batch.stdin.close()
        if batch.wait():
            sys.exit("git cat-file failed")
    # All parent directories already exist. Never write through a tracked link.
    for path, target in links:
        path.symlink_to(target)


if __name__ == "__main__":
    use_utf8_output()
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    snapshot(Path(sys.argv[1]), sys.argv[2])
