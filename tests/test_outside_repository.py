# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""Unit tests for tests/outside_repository.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from outside_repository import in_repository, temp_parent


class TempParentTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(dir=temp_parent())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_the_usual_directory_is_kept_outside_a_repository(self) -> None:
        with mock.patch.object(tempfile, "tempdir", str(self.root)):
            self.assertEqual(temp_parent(), str(self.root))

    def test_a_directory_inside_a_repository_is_left(self) -> None:
        for marker in (".git", ".bare"):
            with self.subTest(marker=marker):
                inner = self.root / f"outer{marker}" / "tmp"
                inner.mkdir(parents=True)
                (inner.parent / marker).mkdir()
                with mock.patch.object(tempfile, "tempdir", str(inner)):
                    found = temp_parent()
                self.assertNotEqual(found, str(inner))
                self.assertFalse(in_repository(Path(found)))


if __name__ == "__main__":
    unittest.main()
