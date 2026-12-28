# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""The advice at a write into a personal store (ADR-024).

Each case starts the hook as Claude Code does: a process that reads one JSON
object from standard input. The marker files go to a directory of the test.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from git_env import clean_git_env

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOK = REPO_ROOT / "hooks" / "personal-store-advice.py"
HOOKS_JSON = REPO_ROOT / "hooks" / "hooks.json"
RULES = "/home/u/.claude/CLAUDE.md"


class PersonalStoreAdvice(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)

    def run_hook(self, stdin: str, **variables: str) -> str:
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, "TMPDIR": str(self.tmp), **variables},
            check=False,
        )
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return result.stdout

    def write(self, path: str, tool: str = "Write", session: str = "s1") -> str:
        field = "notebook_path" if tool == "NotebookEdit" else "file_path"
        return self.run_hook(
            json.dumps(
                {"session_id": session, "tool_name": tool, "tool_input": {field: path}}
            )
        )

    def test_every_personal_store_gets_the_question(self):
        for path in (
            RULES,
            "/home/u/.claude/rules/python/style.md",
            "/home/u/.claude/docs/vault.md",
            "/home/u/.claude/projects/-home-u-p/memory/feedback_x.md",
            "/home/u/.claude/projects/-home-u-p/memory/MEMORY.md",
            "/home/u/.codex/AGENTS.md",
        ):
            with self.subTest(path):
                output = json.loads(self.write(path))["hookSpecificOutput"]
                self.assertEqual(output["hookEventName"], "PreToolUse")
                self.assertIn(path, output["additionalContext"])
                self.assertIn(
                    "Which skill or which AGENTS.md owns this text?",
                    output["additionalContext"],
                )

    def test_it_never_decides_a_permission(self):
        output = json.loads(self.write(RULES))
        self.assertEqual(list(output), ["hookSpecificOutput"])
        self.assertEqual(
            sorted(output["hookSpecificOutput"]), ["additionalContext", "hookEventName"]
        )

    def test_the_variable_switches_it_off(self):
        call = json.dumps(
            {
                "session_id": "s1",
                "tool_name": "Write",
                "tool_input": {"file_path": RULES},
            }
        )
        self.assertEqual(self.run_hook(call, RETRO_STORE_ADVICE_OFF="1"), "")
        self.assertNotEqual(self.run_hook(call, RETRO_STORE_ADVICE_OFF="0"), "")

    def test_a_shared_file_gets_no_advice(self):
        for path in (
            "/home/u/projects/app/AGENTS.md",
            "/home/u/projects/app/.claude/CLAUDE.md",
            "/home/u/.claude/settings.json",
            "/home/u/.claude/projects/-home-u-p/memory/.promoted/feedback_x.md",
            "",
        ):
            with self.subTest(path):
                self.assertEqual(self.write(path), "")

    def test_once_for_each_file_in_a_session(self):
        self.assertNotEqual(self.write(RULES), "")
        self.assertEqual(self.write(RULES, tool="Edit"), "")
        self.assertNotEqual(self.write("/home/u/.claude/docs/vault.md"), "")
        self.assertNotEqual(self.write(RULES, session="s2"), "")

    def test_every_write_tool_and_no_other(self):
        for tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            with self.subTest(tool):
                self.assertNotEqual(self.write(RULES, tool, session=tool), "")
        self.assertEqual(self.write(RULES, "Read", session="r"), "")

    def test_an_input_it_cannot_read_stops_nothing(self):
        for stdin in ("", "no json", "[]", '{"tool_name": "Write", "tool_input": 3}'):
            with self.subTest(stdin):
                self.assertEqual(self.run_hook(stdin), "")

    def test_a_marker_that_cannot_be_written_keeps_the_advice(self):
        spec = importlib.util.spec_from_file_location("advice_hook", HOOK)
        assert spec is not None
        assert spec.loader is not None
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        with unittest.mock.patch.object(tempfile, "tempdir", str(self.tmp / "absent")):
            self.assertTrue(hook.first_time("s1", "global-rules:CLAUDE.md"))
        with unittest.mock.patch.object(tempfile, "tempdir", str(self.tmp)):
            self.assertTrue(hook.first_time("s1", "global-rules:CLAUDE.md"))
            self.assertFalse(hook.first_time("s1", "global-rules:CLAUDE.md"))

    def test_the_plugin_registers_the_hook_for_the_same_tools(self):
        hooks = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))["hooks"]
        self.assertEqual(list(hooks), ["PreToolUse"])
        (entry,) = hooks["PreToolUse"]
        self.assertEqual(entry["matcher"], "Write|Edit|MultiEdit|NotebookEdit")
        (hook,) = entry["hooks"]
        self.assertIn(f"${{CLAUDE_PLUGIN_ROOT}}/hooks/{HOOK.name}", hook["command"])
        self.assertEqual(hook["onFailure"], "continue")

    def test_a_command_that_cannot_start_refuses_nothing(self):
        # uv exits with code 2 without the plugin directory or a Python, and
        # Claude Code refuses the call on code 2.
        hooks = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))["hooks"]
        command = hooks["PreToolUse"][0]["hooks"][0]["command"]
        result = subprocess.run(
            ["bash", "-c", command],
            input="{}",
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**clean_git_env(), "CLAUDE_PLUGIN_ROOT": str(self.tmp / "absent")},
            check=False,
        )
        self.assertEqual((result.returncode, result.stdout), (0, ""))
        self.assertIn("uv run --offline", command)


if __name__ == "__main__":
    unittest.main()
