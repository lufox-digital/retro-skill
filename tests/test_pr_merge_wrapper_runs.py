#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""A path to `pr-merge.sh` is a merge only where the command runs it.

The first cases are commands from session 42ab393e (2026-12-12), with the home directory renamed: `git add`,
`sha256sum`, `cp` and `shellcheck` on the script's own path. The collector
listed each as an unresolved forge write and set `complete` false. Beside
them, runs of the script that print no report line stay unresolved.
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "skills" / "retro" / "scripts"


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


dss = _load("derive_session_scope", "derive-session-scope.py")

ARGUMENT = [
    "git -C /home/u/projects/git-workflow-skill/fix-self-review-wait-checks add skills/git-workflow/scripts/pr-merge.sh",
    "sha256sum '/home/u/projects/git-workflow-skill/fix-self-review-wait-checks/skills/git-workflow/scripts/pr-merge.sh'",
    "cp '/tmp/s/scratchpad'/r2_pr-merge.fixed.orig '/home/u/projects/git-workflow-skill/fix-self-review-wait-checks/skills/git-workflow/scripts/pr-merge.sh'",
    "cd '/home/u/projects/t3x-rte_ckeditor_image/release-13.12.0' && cd '/home/u/projects/git-workflow-skill/fix-self-review-wait-checks' && shellcheck skills/git-workflow/scripts/pr-merge.sh",
]

RUNS = [
    "'/x/skills/git-workflow/scripts/pr-merge.sh' -R o/r 5 --wait",
    "/x/pr-merge.sh -R o/r 5 --self-reviewed",
    "timeout 600 /x/pr-merge.sh -R o/r 5",
    "bash /x/pr-merge.sh -R o/r 5",
    "env GH_TOKEN=1 /x/pr-merge.sh -R o/r 5",
    "env -u GH_DEBUG /x/pr-merge.sh -R o/r 5",
    "bash -o pipefail /x/pr-merge.sh -R o/r 5",
    "timeout 600 bash /x/pr-merge.sh -R o/r 5",
]

NO_WRITE_RUNS = [
    "/x/pr-merge.sh --version",
    "/x/pr-merge.sh --help",
    "/x/pr-merge.sh -R o/r 5 --dry-run",
    '/x/pr-merge.sh -R o/r 5 "--dry-run"',
]


def _unresolved(command: str, result: str = "") -> bool:
    return dss._forge_write_artefacts(command, result, "gitlab.example")[1]


class PrMergeWrapperRuns(unittest.TestCase):
    def test_path_as_argument_is_no_write(self):
        for command in ARGUMENT:
            with self.subTest(command=command[:60]):
                self.assertFalse(_unresolved(command))

    def test_run_without_report_stays_unresolved(self):
        for command in RUNS:
            with self.subTest(command=command):
                self.assertTrue(_unresolved(command))

    def test_run_with_report_names_the_pr(self):
        found, unresolved, *_ = dss._forge_write_artefacts(
            RUNS[1], "pr-merge: o/r#5 merged (merge commit abc1234)\n", "gitlab.example"
        )
        self.assertFalse(unresolved)
        self.assertEqual([a["url"] for a in found], ["https://github.com/o/r/pull/5"])

    def test_option_inside_a_substitution_does_not_count(self):
        found, unresolved, *_ = dss._forge_write_artefacts(
            "/x/pr-merge.sh -R o/r 5 $(echo --version)",
            "pr-merge: o/r#5 merged (merge commit abc1234)\n",
            "gitlab.example",
        )
        self.assertFalse(unresolved)
        self.assertEqual([a["url"] for a in found], ["https://github.com/o/r/pull/5"])

    def test_options_that_write_nothing(self):
        for command in NO_WRITE_RUNS:
            with self.subTest(command=command):
                self.assertFalse(_unresolved(command))


if __name__ == "__main__":
    unittest.main()
