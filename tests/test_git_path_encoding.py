# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
"""A repository path that is not UTF-8 is read from git without loss."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from git_env import clean_git_env

SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "skills/retro/scripts/derive-session-scope.py"
)
_spec = importlib.util.spec_from_file_location("scope_git_path", SCRIPT)
assert _spec is not None
assert _spec.loader is not None
scope = importlib.util.module_from_spec(_spec)
sys.modules["scope_git_path"] = scope
_spec.loader.exec_module(scope)


@unittest.skipUnless(sys.platform == "linux", "needs a file system that takes any byte")
class GitPathEncoding(unittest.TestCase):
    def test_a_path_with_a_latin1_byte_names_the_same_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(os.path.realpath(tmp)) / os.fsdecode(b"J\xfcrg")
            repo.mkdir()
            subprocess.run(
                ["git", "init", "-q", str(repo)], check=True, env=clean_git_env()
            )
            found = scope._git_path(repo, "--show-toplevel")
            self.assertEqual(found, repo)
            self.assertTrue(found.is_dir())


if __name__ == "__main__":
    unittest.main()
