# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""Every script writes UTF-8 to a redirected stdout and stderr (#315).

On Windows a redirected stream takes the ANSI code page. Each case runs a
script with that code page forced, over input that holds a character cp1252
lacks, and reads the captured bytes as UTF-8. The transcript adapters and
detect-mechanical.py have such tests in their own files too.
"""

from __future__ import annotations

import ast
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from git_env import clean_git_env

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "skills" / "retro" / "scripts"
# cp1252 holds the umlaut and the euro sign, not the check mark.
TEXT = "ü€✓"


def run(
    script: Path, *args: str | Path, stdin: bytes = b"", **env: str
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), *map(str, args)],
        env={**clean_git_env(), "PYTHONIOENCODING": "cp1252:strict", **env},
        input=stdin,
        capture_output=True,
        check=False,
        timeout=120,
    )


class Utf8OutputTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def stdout(self, name: str, *args: str | Path) -> str:
        out = run(SCRIPTS / name, *args)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.decode("utf-8")

    def transcript(self) -> Path:
        """A session in one repository, with one write that names no target."""
        repo = self.tmp / TEXT
        subprocess.run(
            ["git", "init", "-q", str(repo)], check=True, env=clean_git_env()
        )
        call = {
            "type": "tool_use",
            "id": "t0",
            "name": "Bash",
            "input": {"command": f"cd {repo} && gh pr create --title '{TEXT}'"},
        }
        result = {"type": "tool_result", "tool_use_id": "t0", "content": ""}
        rows = [
            {"type": "user", "message": {"role": "user", "content": f"bitte {TEXT}"}},
            {"type": "assistant", "message": {"role": "assistant", "content": [call]}},
            {"type": "user", "message": {"role": "user", "content": [result]}},
        ]
        for row in rows:
            row |= {"timestamp": "2026-12-13T09:00:00.000Z", "cwd": str(repo)}
        path = self.tmp / "projects" / "-p" / "s.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(
            "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
            encoding="utf-8",
        )
        return path

    def test_derive_session_scope(self) -> None:
        out = self.stdout(
            "derive-session-scope.py", "--transcript-file", self.transcript()
        )
        self.assertIn(TEXT, out)

    def test_collect_review_findings(self) -> None:
        out = self.stdout(
            "collect-review-findings.py", "--transcript-file", self.transcript()
        )
        self.assertIn(TEXT, out)

    def test_scan_cross_session(self) -> None:
        projects = self.transcript().parent.parent
        out = self.stdout(
            "scan-cross-session.py", "--projects-dir", projects, "--pattern=bitte"
        )
        self.assertIn(TEXT, out)

    def test_find_org_skills(self) -> None:
        plugins = self.tmp / "plugins"
        manifest = plugins / "mp" / ".claude-plugin" / "marketplace.json"
        manifest.parent.mkdir(parents=True)
        plugin = {"name": "x", "description": TEXT, "source": "./x"}
        manifest.write_text(
            json.dumps({"name": "mp", "plugins": [plugin]}), encoding="utf-8"
        )
        known = {"mp": {"source": {}, "installLocation": str(plugins / "mp")}}
        (plugins / "known_marketplaces.json").write_text(
            json.dumps(known), encoding="utf-8"
        )
        for fmt in ("json", "text"):
            with self.subTest(fmt=fmt):
                out = self.stdout(
                    "find-org-skills.py",
                    "--claude-home",
                    self.tmp,
                    "--offline",
                    "--output-format",
                    fmt,
                )
                self.assertIn(TEXT, out)

    def test_scan_memory_inventory(self) -> None:
        note = self.tmp / "-p" / "memory" / f"{TEXT}.md"
        note.parent.mkdir(parents=True)
        note.write_text("body\n", encoding="utf-8")
        for fmt in ("json", "text"):
            with self.subTest(fmt=fmt):
                out = self.stdout(
                    "scan-memory-inventory.py",
                    "--memory-root",
                    self.tmp,
                    "--exclude-global-rules",
                    "--exclude-personal-stores",
                    "--output-format",
                    fmt,
                )
                self.assertIn(TEXT, out)

    def test_check_decision_records(self) -> None:
        repo = self.tmp / TEXT
        repo.mkdir()
        (repo / "docs" / "adr").mkdir(parents=True)
        for name, text in (
            ("AGENTS.md", "## Key Decisions\n\n- **ADRs:** yes — `docs/adr/`\n"),
            ("docs/adr/AGENTS.md", "# ADRs\n"),
            (
                "docs/adr/ADR-001-x.md",
                f"# ADR-001: {TEXT}\n\n**Status:** Accepted\n**Touches:** `a.py`\n",
            ),
            ("a.py", ""),
        ):
            (repo / name).write_text(text, encoding="utf-8")
        for fmt in ("json", "text"):
            with self.subTest(fmt=fmt):
                out = self.stdout(
                    "check-decision-records.py",
                    "--repo",
                    repo,
                    "--changed-file",
                    "a.py",
                    "--output-format",
                    fmt,
                )
                self.assertIn(TEXT, out)

    def test_check_decision_records_reads_paths_from_stdin(self) -> None:
        out = run(
            SCRIPTS / "check-decision-records.py",
            "--repo",
            self.tmp,
            "--changed-files-from",
            "-",
            stdin=f"/abs/{TEXT}.py\n".encode(),
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(f"/abs/{TEXT}.py", out.stdout.decode("utf-8"))

    def test_check_upstream_sources(self) -> None:
        (self.tmp / "SKILL.md").write_text("# x\n", encoding="utf-8")
        out = self.stdout(
            "check-upstream-sources.py",
            "--skill-dir",
            self.tmp,
            "--offline",
            "--output-format",
            "text",
        )
        self.assertIn("—", out)

    def test_validate_evals(self) -> None:
        evals = self.tmp / TEXT
        evals.mkdir()
        (evals / "a.md").write_text(
            "---\nid: a\ntrigger: t\nexpected:\n  - e\nnegative_expected:\n  - n\n---\nWhy.\n",
            encoding="utf-8",
        )
        out = self.stdout(
            "validate-evals.py", "--evals-dir", evals, "--min-scenarios", "1"
        )
        self.assertIn(TEXT, out)

    def test_opencode_transcript(self) -> None:
        db = self.tmp / "opencode.db"
        conn = sqlite3.connect(db)
        conn.execute(
            "CREATE TABLE message"
            " (id TEXT, session_id TEXT, time_created INTEGER, data TEXT)"
        )
        conn.execute(
            "CREATE TABLE part (id TEXT, message_id TEXT, session_id TEXT,"
            " time_created INTEGER, data TEXT)"
        )
        conn.execute(
            "INSERT INTO message VALUES ('m', 's', 1, ?)",
            (json.dumps({"role": "user"}),),
        )
        conn.execute(
            "INSERT INTO part VALUES ('p', 'm', 's', 1, ?)",
            (json.dumps({"type": "text", "text": TEXT}),),
        )
        conn.commit()
        conn.close()
        out = self.stdout("opencode-transcript.py", "--db", db, "--session", "s")
        self.assertIn(TEXT, out)

    def test_check_eval_samples_names_the_eval_on_stderr(self) -> None:
        subprocess.run(
            ["git", "init", "-q", str(self.tmp)], check=True, env=clean_git_env()
        )
        record = {
            "eval_name": TEXT,
            "prompt": "p",
            "assertions": [{"type": "content", "pattern": "x"}],
        }
        (self.tmp / "evals.json").write_text(
            json.dumps({"skill_name": "d", "evals": [record]}), encoding="utf-8"
        )
        out = run(SCRIPTS / "check-eval-samples.py", "--repo", self.tmp, "evals.json")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn(TEXT, out.stderr.decode("utf-8"))

    def test_the_output_of_a_cli_keeps_its_characters(self) -> None:
        answer = self.tmp / "answer.json"
        answer.write_text(json.dumps(TEXT, ensure_ascii=False), encoding="utf-8")
        program = self.tmp / "program.py"
        program.write_text(
            "import runpy, sys\n"
            "script = runpy.run_path(sys.argv[1])\n"
            "script['use_utf8_output']()\n"
            "print(script['default_runner'](['cat', sys.argv[2]]))\n",
            encoding="utf-8",
        )
        # The C locale without its UTF-8 mode decodes as ASCII.
        out = run(
            program,
            SCRIPTS / "collect-review-findings.py",
            answer,
            LC_ALL="C",
            PYTHONUTF8="0",
            PYTHONCOERCECLOCALE="0",
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.decode("utf-8"), TEXT + "\n")

    def test_an_argument_quoted_on_stderr(self) -> None:
        out = run(SCRIPTS / "steering-size.py", "--proposed", TEXT)
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn(TEXT, out.stderr.decode("utf-8"))

    def test_find_copies(self) -> None:
        out = run(REPO_ROOT / "scripts" / "find-copies.py", "Schicht A")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("—", out.stdout.decode("utf-8"))

    def test_the_help_text_of_every_command(self) -> None:
        for script in commands():
            if script.name == "snapshot-commit.py":
                continue  # takes no options
            with self.subTest(script=script.name):
                out = run(script, "--help")
                self.assertEqual(out.returncode, 0, out.stderr)
                out.stdout.decode("utf-8")


def commands() -> list[Path]:
    """The scripts that run as a command: those with a PEP 723 block."""
    return [
        path
        for path in sorted(SCRIPTS.glob("*.py"))
        if re.search(r"(?m)^# /// script$", path.read_text(encoding="utf-8"))
    ]


class EveryCommandTest(unittest.TestCase):
    def test_each_command_writes_utf8(self) -> None:
        for path in commands():
            with self.subTest(script=path.name):
                self.assertRegex(
                    path.read_text(encoding="utf-8"),
                    r"(?m)^(?:def main\(.*|if __name__ == .*)\n    use_utf8_output\(\)$",
                )

    def test_each_captured_output_is_decoded_as_utf8(self) -> None:
        # Decoded with the code page, a git path or a gh comment is printed as
        # its UTF-8 bytes read one by one.
        for path in sorted(SCRIPTS.glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call):
                    continue
                given = {k.arg: k.value for k in node.keywords}
                as_text = {"text", "universal_newlines", "encoding"} & given.keys()
                if "capture_output" not in given and not as_text:
                    continue
                with self.subTest(script=path.name, line=node.lineno):
                    encoding = given.get("encoding")
                    self.assertIsInstance(encoding, ast.Constant)
                    self.assertEqual(getattr(encoding, "value", None), "utf-8")


if __name__ == "__main__":
    unittest.main()
