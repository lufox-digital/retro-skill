# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""T3 Code activity conversion: real item shapes, wrapper stripping, pairing."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills" / "retro" / "scripts" / "t3code-transcript.py"
DETECTOR = ROOT / "skills" / "retro" / "scripts" / "detect-mechanical.py"
#: Redacted items of real T3 threads (v0.1.16-nightly.20261210.6030): ids,
#: timestamps, statuses and output shapes as T3 wrote them; commands, paths
#: and prose replaced.
FIXTURES = ROOT / "tests" / "fixtures" / "t3"
spec = importlib.util.spec_from_file_location("t3code_transcript", SCRIPT)
assert spec is not None and spec.loader is not None
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


def fixture(name: str = "activity.jsonl") -> list[dict]:
    path = FIXTURES / name
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def blocks(lines: list[str], kind: str) -> list[dict]:
    return [
        block
        for line in lines
        for block in json.loads(line)["message"]["content"]
        if block["type"] == kind
    ]


def detect(lines: list[str]) -> dict:
    with tempfile.TemporaryDirectory() as directory:
        session = Path(directory) / "session.jsonl"
        session.write_text("\n".join(lines) + "\n", encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                str(DETECTOR),
                "--transcript-file",
                str(session),
                "--output-format",
                "json",
            ],
            capture_output=True,
            check=True,
        )
    return json.loads(result.stdout)


class RealActivityTest(unittest.TestCase):
    def test_detection_is_specific_to_t3_rows(self) -> None:
        self.assertTrue(adapter.is_t3_rows(fixture()))
        self.assertFalse(adapter.is_t3_rows([{"type": "user", "message": {}}]))
        self.assertFalse(
            adapter.is_t3_rows([{"type": "USER_INPUT", "step_index": 1}])
        )
        self.assertFalse(adapter.is_t3_rows([]))

    def test_human_text_is_unwrapped_and_metadata_dropped(self) -> None:
        events = [json.loads(line) for line in adapter.render(fixture())]
        users = [
            e["message"]["content"][0]["text"]
            for e in events
            if e["type"] == "user" and not e.get("isMeta") and e["message"]["content"]
        ]
        self.assertEqual(
            users,
            ["Find the failing test and fix it.", "Actually, I meant the other test file."],
        )

    def test_shell_line_is_reduced_to_its_command(self) -> None:
        uses = blocks(adapter.render(fixture()), "tool_use")
        self.assertIn({"command": "npm test -- --runInBand"}, [u["input"] for u in uses])

    def test_exit_code_decides_the_error(self) -> None:
        lines = adapter.render(fixture())
        results = {r["tool_use_id"]: r for r in blocks(lines, "tool_result")}
        self.assertTrue(results["exec-1"]["is_error"])
        self.assertEqual(results["exec-1"]["content"].splitlines()[0], "FAIL src/app.test.ts")
        self.assertFalse(results["exec-2"]["is_error"])

    def test_failed_status_is_an_error_with_the_masked_text(self) -> None:
        results = {
            r["tool_use_id"]: r for r in blocks(adapter.render(fixture()), "tool_result")
        }
        self.assertTrue(results["call-1"]["is_error"])
        self.assertIn("repository not tracked", results["call-1"]["content"])

    def test_a_running_call_gets_no_result(self) -> None:
        lines = adapter.render(fixture())
        self.assertIn("call-2", {u["id"] for u in blocks(lines, "tool_use")})
        self.assertNotIn("call-2", {r["tool_use_id"] for r in blocks(lines, "tool_result")})

    def test_reasoning_is_not_conversation(self) -> None:
        text = json.dumps([json.loads(line) for line in adapter.render(fixture())])
        self.assertNotIn("The sign operator is the likely cause.", text)

    def test_detector_accepts_the_output(self) -> None:
        report = detect(adapter.render(fixture()))
        self.assertEqual(report["coverage"]["status"], "supported")
        # The running call stays unpaired and is not counted as a call.
        self.assertEqual(report["tool_uses"], 3)
        self.assertIn("A1", [f["signal"] for f in report["findings"]])


class RefusalTest(unittest.TestCase):
    def test_no_activity_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "no T3 Code activity"):
            adapter.render([{"type": "reasoning", "text": "x"}])

    def test_match_ignores_metadata_and_tool_output(self) -> None:
        with self.assertRaisesRegex(ValueError, "no human user message"):
            adapter.render(fixture(), "thread title: redacted")
        with self.assertRaisesRegex(ValueError, "no human user message"):
            adapter.render(fixture(), "expected 3, received 4")


class CommandLineTest(unittest.TestCase):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            check=False,
        )

    def test_cli_reads_a_file(self) -> None:
        result = self.run_cli(
            "--transcript-file",
            str(FIXTURES / "activity.jsonl"),
            "--match",
            "Find the failing test",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.decode("utf-8").splitlines()
        self.assertEqual(detect(lines)["tool_uses"], 3)

    def test_cli_refusal_exits_2_with_the_reason(self) -> None:
        result = self.run_cli(
            "--transcript-file",
            str(FIXTURES / "activity.jsonl"),
            "--match",
            "a phrase nobody typed",
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"no human user message", result.stderr)

    def test_cli_reads_the_database_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "state.sqlite"
            connection = sqlite3.connect(db)
            connection.execute(
                "create table orchestration_v2_projection_turn_items"
                " (thread_id text, ordinal integer, payload_json text)"
            )
            for row in fixture():
                connection.execute(
                    "insert into orchestration_v2_projection_turn_items values (?,?,?)",
                    (row.get("threadId", "thread-1"), row.get("ordinal") or 0, json.dumps(row)),
                )
            connection.commit()
            before = db.read_bytes(), db.stat().st_mtime_ns
            connection.close()
            result = self.run_cli("--db", str(db), "--thread", "thread-1")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(db.read_bytes(), before[0])
            self.assertEqual(db.stat().st_mtime_ns, before[1])

    def test_cli_needs_a_source(self) -> None:
        result = self.run_cli()
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
