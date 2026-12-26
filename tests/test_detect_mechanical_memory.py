# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""A21 (a write into a personal store) and the request-log events that
replay earlier messages in a Claude Code transcript."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from outside_repository import temp_parent
from test_detect_mechanical import detect, tool_use_pair, write_jsonl

# Case 1: the Edit a real session made to a memory note on 2026-11-04,
# copied from its transcript.
REAL_EDIT = {
    "replace_all": False,
    "file_path": "/home/cybot/.claude/projects/-home-cybot-projects/memory/feedback_matrix_jira_reactions.md",
    "old_string": '- always 🤖 next to it, so humans see an agent set the reaction (user rule 2026-10-31: "only ONE of ▶️ or 🩹 or ✅")',
    "new_string": '- always 🤖 next to it: an agent works or worked on this ticket (user correction 2026-11-04: it marks the ticket as agent work, NOT "an agent set this reaction" and NOT the generic read-receipt meaning of 🤖 in matrix-communication\'s messaging-guide). User rule 2026-10-31: "only ONE of ▶️ or 🩹 or ✅"',
}


def a21(events):
    path = write_jsonl(events)
    try:
        return detect.signal_memory_store_write(
            detect.extract_tool_uses(detect.load_jsonl(path))
        )
    finally:
        path.unlink(missing_ok=True)


class MemoryStoreWriteTest(unittest.TestCase):
    def test_real_edit_of_a_memory_note_fires(self):
        out = a21(tool_use_pair("t1", "Edit", REAL_EDIT, "updated"))
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["signal"], "A21")
        self.assertEqual(out[0]["slug"], "-home-cybot-projects")
        self.assertFalse(out[0]["index"])

    def test_project_store_write_fires(self):
        path = "/home/u/.claude/projects/-home-u-projects-go-cron/memory/adr.md"
        out = a21(
            tool_use_pair("t1", "Write", {"file_path": path, "content": "x"}, "ok")
        )
        self.assertEqual([f["slug"] for f in out], ["-home-u-projects-go-cron"])

    def test_one_finding_per_file_with_every_turn(self):
        events = []
        for n in range(3):
            events += tool_use_pair(f"t{n}", "Edit", REAL_EDIT, "ok")
        out = a21(events)
        self.assertEqual(len(out), 1)
        self.assertEqual(len(out[0]["turns"]), 3)

    def test_index_file_is_marked(self):
        path = "/home/u/.claude/projects/-p/memory/MEMORY.md"
        out = a21(tool_use_pair("t1", "Edit", {"file_path": path}, "ok"))
        self.assertTrue(out[0]["index"])

    def test_tombstone_and_other_paths_do_not_fire(self):
        events = tool_use_pair(
            "t1",
            "Write",
            {"file_path": "/home/u/.claude/projects/-p/memory/.promoted/x.md"},
            "ok",
        )
        events += tool_use_pair(
            "t2", "Write", {"file_path": "/home/u/.claude/projects/-p/abc.jsonl"}, "ok"
        )
        events += tool_use_pair("t3", "Edit", {"file_path": "/repo/AGENTS.md"}, "ok")
        self.assertEqual(a21(events), [])

    def test_windows_paths_fire(self):
        # Paths as native Windows Claude Code wrote them (2026-07).
        note = "C:\\Users\\live\\.claude\\projects\\F--foo\\memory\\wsl-mcp-oom-2026-07-01.md"
        index = "C:\\Users\\live\\.claude\\projects\\F--foo\\memory\\MEMORY.md"
        tomb = "C:\\Users\\live\\.claude\\projects\\F--foo\\memory\\.promoted\\x.md"
        events = tool_use_pair("t1", "Write", {"file_path": note}, "ok")
        events += tool_use_pair("t2", "Edit", {"file_path": index}, "ok")
        events += tool_use_pair("t3", "Write", {"file_path": tomb}, "ok")
        out = a21(events)
        self.assertEqual(
            [(f["slug"], f["index"]) for f in out],
            [("F--foo", False), ("F--foo", True)],
        )

    def test_fixture_store_outside_a_home_does_not_fire(self):
        paths = (
            "/tmp/tmpab12/.claude/projects/-p/memory/note.md",
            "/home/u/projects/retro/tests/fixtures/.claude/projects/-p/memory/note.md",
        )
        events = []
        for n, path in enumerate(paths):
            events += tool_use_pair(f"t{n}", "Write", {"file_path": path}, "ok")
        self.assertEqual(a21(events), [])

    def test_other_home_layouts_fire(self):
        paths = (
            "/Users/u/.claude/projects/-p/memory/a.md",
            "/root/.claude/projects/-p/memory/b.md",
            "/mnt/c/Users/live/.claude/projects/F--foo/memory/c.md",
        )
        events = []
        for n, path in enumerate(paths):
            events += tool_use_pair(f"t{n}", "Write", {"file_path": path}, "ok")
        self.assertEqual(len(a21(events)), 3)

    def test_rejected_write_does_not_fire(self):
        out = a21(
            tool_use_pair("t1", "Edit", REAL_EDIT, "String not found", is_error=True)
        )
        self.assertEqual(out, [])

    def test_bash_write_before_a_failing_command_fires(self):
        # The append ran; only the commit after it failed.
        command = "printf x >> ~/.claude/CLAUDE.md && git commit -S -m x"
        out = a21(
            tool_use_pair(
                "t1", "Bash", {"command": command}, "error: ssh_askpass", is_error=True
            )
        )
        self.assertEqual([f["store"] for f in out], ["global-rules"])

    def test_bash_write_a_hook_refused_does_not_fire(self):
        command = "printf x >> ~/.claude/CLAUDE.md"
        denial = "PreToolUse:Bash hook error: blocked by policy"
        out = a21(
            tool_use_pair("t1", "Bash", {"command": command}, denial, is_error=True)
        )
        self.assertEqual(out, [])

    def test_bash_write_claude_code_did_not_start_does_not_fire(self):
        command = "printf x >> ~/.claude/CLAUDE.md"
        events = []
        for n, result in enumerate(
            (
                "The command was not started: this computer's disk is full (ENOSPC)",
                "<tool_use_error>No such tool available: Bash.</tool_use_error>",
                "command contains control characters that would be hidden",
                (
                    "The working directory no longer leads where it did when this"
                    " call was permission-checked, so the call was not run"
                ),
                (
                    "the directory the REPL call started in, /x, is missing or"
                    " not a directory, so the command did not run"
                ),
            )
        ):
            events += tool_use_pair(
                f"t{n}", "Bash", {"command": command}, result, is_error=True
            )
        self.assertEqual(a21(events), [])

    def test_bash_write_that_ran_and_failed_fires_whatever_it_quotes(self):
        command = "printf x >> ~/.claude/CLAUDE.md; false"
        result = "Exit code 1\nPreToolUse:Bash hook error: quoted in the output"
        out = a21(
            tool_use_pair("t1", "Bash", {"command": command}, result, is_error=True)
        )
        self.assertEqual([f["store"] for f in out], ["global-rules"])

    def test_bash_write_claude_code_refused_does_not_fire(self):
        command = "printf x >> ~/.claude/CLAUDE.md"
        refusals = (
            (
                "The user doesn't want to proceed with this tool use. The tool "
                "use was rejected (eg. if it was a file edit, the new_string was "
                "NOT written to the file)."
            ),
            (
                "Permission to use Bash has been denied because Claude Code is "
                "running in don't ask mode."
            ),
            "Permission for this tool use was denied. The tool use was rejected.",
            (
                "Permission for this command was denied by a built-in Claude "
                "Code safety check."
            ),
            (
                "Permission for this action was denied by the Claude Code auto "
                "mode classifier."
            ),
        )
        for refusal in refusals:
            with self.subTest(refusal=refusal[:40]):
                out = a21(
                    tool_use_pair(
                        "t1", "Bash", {"command": command}, refusal, is_error=True
                    )
                )
                self.assertEqual(out, [])

    def test_token_in_path_is_masked(self):
        token = "ghp_" + "Ab1" * 12
        path = f"/home/u/.claude/projects/-p-{token}/memory/{token}.md"
        out = a21(tool_use_pair("t1", "Write", {"file_path": path}, "ok"))
        self.assertEqual(len(out), 1)
        self.assertNotIn(token, out[0]["file"])
        self.assertNotIn(token, out[0]["slug"])

    def test_reading_a_note_does_not_fire(self):
        self.assertEqual(
            a21(tool_use_pair("t1", "Read", {"file_path": REAL_EDIT["file_path"]}, "")),
            [],
        )


# Case 1 of the wider scope: a Code Mode script that edited ~/.claude/CLAUDE.md,
# shaped as a real session recorded it on 2026-12 (dispatched script, a Poll,
# then the script's own call as an isVirtual Edit). The rule text is replaced.
def code_mode_events(code, inner=None, inner_error=False):
    events = tool_use_pair("toolu_01", "REPL", {"code": code}, "(dispatched #1)")
    events += tool_use_pair("toolu_02", "Poll", {}, "settled")
    if inner is not None:
        name, input_ = inner
        for event in tool_use_pair(
            "repl_068b2eef",
            name,
            input_,
            "denied" if inner_error else "ok",
            is_error=inner_error,
        ):
            event["isVirtual"] = True
            events.append(event)
    return events


class PersonalStoreWriteTest(unittest.TestCase):
    def stores(self, events):
        return [(f["store"], f["file"]) for f in a21(events)]

    def test_memory_finding_keeps_its_fields(self):
        out = a21(tool_use_pair("t1", "Edit", REAL_EDIT, "updated"))
        self.assertEqual(out[0]["store"], "memory")
        self.assertEqual(out[0]["name"], "memory_store_write")
        self.assertEqual(out[0]["slug"], "-home-cybot-projects")
        self.assertIn("drain the note with /retro promote", out[0]["hint"])

    def test_every_store_hint_hands_a_chat_decision_to_b25(self):
        edits = (
            REAL_EDIT,
            {
                "file_path": "/home/cybot/.claude/CLAUDE.md",
                "old_string": "a",
                "new_string": "b",
            },
        )
        for inp in edits:
            with self.subTest(path=inp["file_path"]):
                out = a21(tool_use_pair("t1", "Edit", inp, "updated"))
                self.assertIn("is B25", out[0]["hint"])

    def test_real_code_mode_edit_of_global_rules_fires_once(self):
        path = "/home/cybot/.claude/CLAUDE.md"
        events = code_mode_events(
            f"await edit('{path}', 'old rule', 'new rule');",
            ("Edit", {"file_path": path, "old_string": "a", "new_string": "b"}),
        )
        out = a21(events)
        self.assertEqual(
            [(f["store"], len(f["turns"])) for f in out], [("global-rules", 1)]
        )
        self.assertNotIn("slug", out[0])

    def test_refused_code_mode_write_does_not_fire(self):
        path = "/home/cybot/.claude/CLAUDE.md"
        events = code_mode_events(
            f"await write('{path}', text);",
            ("Write", {"file_path": path, "content": "x"}),
            inner_error=True,
        )
        self.assertEqual(a21(events), [])

    def test_code_mode_script_that_errored_does_not_fire(self):
        # Error results of real scripts: refused by a hook, not parsed, or
        # stopped at the write itself.
        code = 'await write("~/.claude/rules/inbox.md", text);'
        for result in (
            "PreToolUse:REPL hook error: This REPL script starts a chain",
            "Syntax error, so nothing ran",
            "Nothing ran: it uses a variable that has no value",
            "Error: write /home/u/.claude/rules/inbox.md: Permission denied",
        ):
            with self.subTest(result=result):
                events = tool_use_pair(
                    "toolu_01", "REPL", {"code": code}, result, is_error=True
                )
                self.assertEqual(a21(events), [])

    def test_code_mode_literal_without_recorded_call_fires(self):
        events = code_mode_events('await write("~/.claude/rules/inbox.md", text);')
        self.assertEqual(
            self.stores(events), [("global-rules", "~/.claude/rules/inbox.md")]
        )

    def test_code_mode_edit_literal_without_recorded_call_fires(self):
        events = code_mode_events('await edit("~/.claude/CLAUDE.md", a, b);')
        self.assertEqual(self.stores(events), [("global-rules", "~/.claude/CLAUDE.md")])

    def test_literal_in_a_recorded_script_is_text_not_a_write(self):
        # The script's own Write went elsewhere; the rule path is in its text.
        events = code_mode_events(
            'await write("/tmp/t.py", \'await write("~/.claude/rules/inbox.md", x)\');',
            ("Write", {"file_path": "/tmp/t.py", "content": "x"}),
        )
        self.assertEqual(a21(events), [])

    def test_code_mode_path_built_at_runtime_does_not_fire(self):
        events = code_mode_events(
            "await write(`${DA}/claude/CLAUDE.md`, text); log.write('/home/u/.claude/CLAUDE.md');"
            " await edit(`${HOME}/.claude/CLAUDE.md`, a, b);"
        )
        self.assertEqual(a21(events), [])

    def test_write_tools_on_rule_files_fire_with_their_store(self):
        paths = {
            "/home/u/.claude/CLAUDE.md": "global-rules",
            "/home/u/.claude/rules/plannotator-inbox.md": "global-rules",
            "/home/u/.claude/docs/timetracker.md": "global-rules",
            "/home/u/.codex/AGENTS.md": "codex-rules",
        }
        events = []
        for n, path in enumerate(paths):
            events += tool_use_pair(f"t{n}", "Write", {"file_path": path}, "ok")
        self.assertEqual(self.stores(events), [(s, p) for p, s in paths.items()])

    def test_other_files_under_the_home_dirs_do_not_fire(self):
        events = []
        for n, path in enumerate(
            (
                "/home/u/.claude/settings.json",
                "/home/u/.codex/config.toml",
                "/tmp/x/.claude/CLAUDE.md",
            )
        ):
            events += tool_use_pair(f"t{n}", "Write", {"file_path": path}, "ok")
        self.assertEqual(a21(events), [])

    def test_bash_writes_with_a_literal_path_fire(self):
        commands = {
            "cat >> ~/.claude/CLAUDE.md <<'EOF'\n- a rule\nEOF": "global-rules",
            'echo x | tee -a "$HOME/.claude/rules/a.md" >/dev/null': "global-rules",
            "sed -i 's/a/b/' ~/.claude/docs/a.md": "global-rules",
            "python3 fix.py /home/u/.codex/AGENTS.md": "codex-rules",
            "uv run python fix.py ~/.claude/rules/b.md": "global-rules",
            "printf x > /home/u/.claude/projects/-p/memory/n.md": "memory",
            "echo x &> ~/.claude/rules/c.md": "global-rules",
            "echo x &>> ~/.claude/rules/d.md": "global-rules",
            "echo x >| ~/.claude/rules/e.md": "global-rules",
            "sed --in-place 's/a/b/' ~/.claude/docs/f.md": "global-rules",
            "sed --in-place=.bak 's/a/b/' ~/.claude/docs/g.md": "global-rules",
            "echo x | /usr/bin/tee ~/.claude/rules/h.md": "global-rules",
            "python3.12 fix.py ~/.claude/docs/i.md": "global-rules",
            "printf x > /home/u/.claude/rules/sub/j.md": "global-rules",
        }
        events = []
        for n, command in enumerate(commands):
            events += tool_use_pair(f"t{n}", "Bash", {"command": command}, "")
        self.assertEqual([f["store"] for f in a21(events)], list(commands.values()))

    def test_bash_reads_and_runtime_paths_do_not_fire(self):
        events = []
        for n, command in enumerate(
            (
                "cat ~/.claude/CLAUDE.md > /tmp/x",
                "grep -n rule ~/.claude/rules/a.md",
                "sed -n 1p ~/.claude/docs/a.md",
                'echo x > "$DIR/.claude/CLAUDE.md"',
                "diff ~/.codex/AGENTS.md /tmp/y 2>&1",
            )
        ):
            events += tool_use_pair(f"t{n}", "Bash", {"command": command}, "")
        self.assertEqual(a21(events), [])

    def test_one_finding_per_file_across_spellings(self):
        events = tool_use_pair(
            "t1", "Bash", {"command": "echo x >> ~/.claude/CLAUDE.md"}, ""
        )
        events += tool_use_pair(
            "t2", "Edit", {"file_path": "/home/u/.claude/CLAUDE.md"}, "ok"
        )
        out = a21(events)
        self.assertEqual(
            [(f["store"], len(f["turns"])) for f in out], [("global-rules", 2)]
        )

    def test_projects_root_named_from_home_fires(self):
        with tempfile.TemporaryDirectory(dir=temp_parent()) as tmp:
            root = Path(tmp)
            for name in ("a", "b"):
                (root / name / ".git").mkdir(parents=True)
            events = (
                tool_use_pair(
                    "t0", "Bash", {"command": "printf x >> ~/AGENTS.md"}, "ok"
                )
                + tool_use_pair(
                    "t1", "Write", {"file_path": str(root / "AGENTS.md")}, "ok"
                )
                + tool_use_pair(
                    "t2", "Bash", {"command": "printf x >> $HOME/AGENTS.md"}, "ok"
                )
                + tool_use_pair(
                    "t3", "Bash", {"command": "printf x >> ${HOME}/AGENTS.md"}, "ok"
                )
            )
            with mock.patch.dict(os.environ, {"HOME": tmp}):
                out = a21(events)
        self.assertEqual(
            [(f["store"], len(f["turns"])) for f in out], [("projects-root", 4)]
        )

    def test_projects_root_of_bare_layout_projects_fires(self):
        with tempfile.TemporaryDirectory(dir=temp_parent()) as tmp:
            root = Path(tmp)
            for name in ("a", "b"):
                (root / name / ".bare").mkdir(parents=True)
            events = tool_use_pair(
                "t0", "Write", {"file_path": str(root / "AGENTS.md")}, "ok"
            )
            self.assertEqual([f["store"] for f in a21(events)], ["projects-root"])

    def test_a_directory_inside_a_repository_is_no_projects_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            mono = Path(tmp) / "mono"
            for name in ("x", "y"):
                (mono / "pkgs" / name / ".git").mkdir(parents=True)
            (mono / ".git").mkdir()
            events = tool_use_pair(
                "t0", "Write", {"file_path": str(mono / "pkgs" / "AGENTS.md")}, "ok"
            )
            self.assertEqual(a21(events), [])

    def test_projects_root_rules_file_fires(self):
        with tempfile.TemporaryDirectory(dir=temp_parent()) as tmp:
            root = Path(tmp)
            (root / "a" / ".git").mkdir(parents=True)
            (root / "b" / ".bare").mkdir(parents=True)
            (root / "lonely").mkdir()
            (root / "single" / "r" / ".git").mkdir(parents=True)
            for name in ("x", "y"):  # a repository holding two checkouts
                (root / "mono" / name / ".git").mkdir(parents=True)
            (root / "mono" / ".git").mkdir()
            for name in (".bare", "main", "feat"):  # a bare-layout project
                (root / "proj" / name).mkdir(parents=True)
            for name in ("main", "feat"):
                (root / "proj" / name / ".git").write_text("gitdir: ../.bare\n")
            events = []
            for n, path in enumerate(
                (
                    root / "AGENTS.md",  # the projects root
                    root / "CLAUDE.md",
                    root / "a" / "AGENTS.md",  # a repository's own file
                    root / "lonely" / "AGENTS.md",  # holds no repositories
                    root / "single" / "AGENTS.md",  # holds one
                    root / "mono" / "AGENTS.md",  # is a repository itself
                    root / "proj" / "AGENTS.md",  # a bare-layout project
                )
            ):
                events += tool_use_pair(
                    f"t{n}", "Write", {"file_path": str(path)}, "ok"
                )
            out = a21(events)
        self.assertEqual(
            [(f["store"], Path(f["file"]).name) for f in out],
            [("projects-root", "AGENTS.md"), ("projects-root", "CLAUDE.md")],
        )


class RequestLogEventsTest(unittest.TestCase):
    """`api-request-blob` replays messages; it must not count a call twice."""

    def test_replayed_call_is_counted_once(self):
        events = tool_use_pair("t1", "Edit", REAL_EDIT, "ok")
        # The blob carries the same message again, as Claude Code writes it.
        events += [
            {
                "type": "api-request-blob",
                "message": {
                    "role": e["message"].get("role", e["type"]),
                    "content": e["message"]["content"],
                },
            }
            for e in events
        ]
        events.append({"type": "api-request", "message": events[0]["message"]})
        path = write_jsonl(events)
        try:
            loaded = detect.load_jsonl(path)
            self.assertEqual(len(loaded), len(events))  # positions kept
            self.assertEqual(len(detect.extract_tool_uses(loaded)), 1)
        finally:
            path.unlink(missing_ok=True)
        self.assertEqual(len(a21(events)[0]["turns"]), 1)

    def test_replayed_user_text_is_not_a_repetition(self):
        msg = {
            "type": "user",
            "message": {
                "content": [{"type": "text", "text": "please fix the reaction rule"}]
            },
        }
        events = [msg, {"type": "api-request-blob", "message": msg["message"]}]
        path = write_jsonl(events)
        try:
            texts = detect.extract_user_texts(detect.load_jsonl(path))
        finally:
            path.unlink(missing_ok=True)
        self.assertEqual(len(texts), 1)
        self.assertEqual(detect.signal_prompt_repetition(texts), [])


class DetectorRegistryTest(unittest.TestCase):
    def test_a21_runs_by_default(self):
        self.assertIs(detect.SIGNAL_FUNCS["A21"], detect.signal_memory_store_write)

    def test_cli_reports_a21(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.jsonl"
            path.write_text(
                "\n".join(
                    json.dumps(e) for e in tool_use_pair("t1", "Edit", REAL_EDIT, "ok")
                ),
                encoding="utf-8",
            )
            import contextlib
            import io
            import sys

            argv, out = sys.argv, io.StringIO()
            sys.argv = [
                "detect-mechanical.py",
                "--transcript-file",
                str(path),
                "--signals",
                "A21",
            ]
            try:
                with contextlib.redirect_stdout(out):
                    rc = detect.main()
            finally:
                sys.argv = argv
        self.assertEqual(rc, 0)
        self.assertEqual(
            [f["signal"] for f in json.loads(out.getvalue())["findings"]], ["A21"]
        )


if __name__ == "__main__":
    unittest.main()
