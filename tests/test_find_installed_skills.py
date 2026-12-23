# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""Tests for skills/retro/scripts/find-installed-skills.sh.

The script runs for real against a temporary CLAUDE_HOME. Descriptions come
from find-org-skills.py's frontmatter parser, so the shapes below are the
ones the old awk extraction returned wrongly: a block scalar came back as
`>-`, single quotes and `\\"` escapes stayed in the text.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import fake_uv
from git_env import clean_git_env

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "skills" / "retro" / "scripts" / "find-installed-skills.sh"

SKILLS = {
    "folded": "description: >-\n  Use when folded\n  across lines",
    "single": "description: 'Use when ''quoted'' twice'",
    "escaped": 'description: "Use when \\"escaped\\" quotes"',
    "plain": "description: Use when plain",
}


class FindInstalledSkillsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        for name, line in SKILLS.items():
            skill = self.home / "skills" / name
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text(
                f"---\nname: {name}\n{line}\nmetadata:\n  author: a\n---\n# {name}\n",
                encoding="utf-8",
            )

    def _run(self, path: str | None = None, **extra: str):
        env = {**clean_git_env(), "CLAUDE_HOME": str(self.home), **extra}
        # bash sources it before the script, and it can put a removed tool back on PATH.
        env.pop("BASH_ENV", None)
        if path is not None:
            env["PATH"] = path
        return subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True, check=False, env=env
        )

    def test_descriptions_are_parsed_as_yaml_scalars(self):
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        skills = {s["name"]: s for s in json.loads(result.stdout)}
        self.assertEqual(
            {name: s["description"] for name, s in skills.items()},
            {
                "folded": "Use when folded across lines",
                "single": "Use when 'quoted' twice",
                "escaped": 'Use when "escaped" quotes',
                "plain": "Use when plain",
            },
        )
        self.assertEqual(
            sorted(skills["plain"]), ["description", "name", "path", "repo_url"]
        )

    def test_remote_url_is_printed_without_credentials(self):
        skill = self.home / "skills" / "plain"
        token = "x-access-token:" + "ghs_" + "Tk5" * 12
        for command in (
            ["git", "init", "-q", str(skill)],
            [
                "git",
                "-C",
                str(skill),
                "remote",
                "add",
                "origin",
                f"https://{token}@github.com/acme/plain-skill.git",
            ],
        ):
            subprocess.run(
                command, check=True, capture_output=True, env=clean_git_env()
            )
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Tk5Tk5", result.stdout)
        skills = {s["name"]: s for s in json.loads(result.stdout)}
        self.assertEqual(
            skills["plain"]["repo_url"], "https://github.com/acme/plain-skill.git"
        )

    def test_an_at_sign_after_the_host_is_not_userinfo(self):
        skill = self.home / "skills" / "plain"
        url = "https://git.example.org?ref=a@b"
        for command in (
            ["git", "init", "-q", str(skill)],
            ["git", "-C", str(skill), "remote", "add", "origin", url],
        ):
            subprocess.run(
                command, check=True, capture_output=True, env=clean_git_env()
            )
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        skills = {s["name"]: s for s in json.loads(result.stdout)}
        self.assertEqual(skills["plain"]["repo_url"], url)
        # A git hook's GIT_DIR names another repository.
        hooked = self._run(GIT_DIR=str(self.home))
        skills = {s["name"]: s for s in json.loads(hooked.stdout)}
        self.assertEqual(skills["plain"]["repo_url"], url)

    def test_uv_never_runs_an_interpreter_it_was_not_given(self):
        """A .venv of the caller, or the one VIRTUAL_ENV names, must not pick
        the interpreter (skill-repo-skill#518, CWE-427)."""
        bin_dir = self.home / "fakebin"
        extra = fake_uv.install(bin_dir)
        result = self._run(path=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", **extra)
        self.assertEqual(fake_uv.unsafe(bin_dir), [])
        finds = [a for _, a in fake_uv.calls(bin_dir) if a[:2] == ["python", "find"]]
        self.assertEqual(len(finds), 1)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)), len(SKILLS))

    def test_the_interpreter_uv_found_fills_the_descriptions(self):
        """The resolved path, not a python3 from PATH, runs the description
        pass, isolated with -I, which ignores PYTHONUTF8."""
        bin_dir = self.home / "fakebin"
        extra = fake_uv.install(bin_dir, interpreter=True)
        result = self._run(path=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", **extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)), len(SKILLS))
        self.assertEqual(fake_uv.unsafe(bin_dir), [])
        filled = [
            a[:4]
            for a in fake_uv.interpreter_calls(bin_dir)
            if a and a[-1].endswith("/find-org-skills.py")
        ]
        self.assertEqual(filled, [["-I", "-X", "utf8", "-c"]])

    def test_a_module_in_the_working_directory_is_not_imported(self):
        """python -c puts the working directory first on sys.path, so a json.py
        there would replace the standard library module without -I."""
        work = self.home / "work"
        work.mkdir()
        (work / "json.py").write_text(
            'raise SystemExit("shadowed json imported")\n', encoding="utf-8"
        )
        result = subprocess.run(
            ["bash", str(SCRIPT)],
            capture_output=True,
            text=True,
            check=False,
            env={**clean_git_env(), "CLAUDE_HOME": str(self.home)},
            cwd=work,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("shadowed", result.stderr)
        self.assertEqual(len(json.loads(result.stdout)), len(SKILLS))

    def test_missing_jq_is_an_error_not_an_empty_list(self):
        """`[]` with exit 0 would read as "no skills installed"."""
        bin_dir = self.home / "bin"
        bin_dir.mkdir()
        for tool in ("bash", "dirname", "basename", "readlink", "uv", "git"):
            found = shutil.which(tool)
            if found is None:
                self.fail(tool)
            (bin_dir / tool).symlink_to(found)
        result = self._run(path=str(bin_dir))
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("jq is required", result.stderr)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
