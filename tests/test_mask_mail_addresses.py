# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
"""`--mask-mail-addresses`: no mail address in the pre-pass output.

A finding quotes tool output, and `git log` prints the address of each author.
A report that is stored or passed on must not carry those addresses.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "retro" / "scripts"
_spec = importlib.util.spec_from_file_location(
    "mask_secrets", SCRIPTS / "mask-secrets.py"
)
assert _spec is not None and _spec.loader is not None
ms = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ms)

# The snippet of a tool error is cut at 200 characters.
SNIPPET = 200


def _failed_call(tool_id: str, output: str) -> list[dict]:
    """A Bash call and its failed result, as Claude Code records them."""
    call = {"type": "tool_use", "id": tool_id, "name": "Bash"}
    result = {"type": "tool_result", "tool_use_id": tool_id, "is_error": True}
    return [
        {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [{**call, "input": {"command": f"git log -1 {tool_id}"}}],
            },
        },
        {
            "type": "user",
            "message": {"role": "user", "content": [{**result, "content": output}]},
        },
    ]


class MaskMailTests(unittest.TestCase):
    def test_an_address_is_masked(self):
        for text, masked in (
            (
                "9f2 G Jane Doe <jane.doe@example.org> fix",
                "9f2 G Jane Doe <[MAIL]> fix",
            ),
            ("Signed-off-by: J <j+x@mail.example.co.uk>", "Signed-off-by: J <[MAIL]>"),
            ("info@müller.example, a@b.de.", "[MAIL], [MAIL]."),
            ("mailto:jane@example.org?subject=x", "mailto:[MAIL]?subject=x"),
            ("https://jane@example.org/x", "https://[MAIL]/x"),
        ):
            with self.subTest(text=text):
                self.assertEqual(ms.mask_mail(text), masked)

    def test_an_address_without_its_end_is_masked(self):
        for text in ("by <jane.doe@exam", "by <jane.doe@", "by <jane.doe@example."):
            with self.subTest(text=text):
                self.assertEqual(ms.mask_mail(text), "by <[MAIL]")
        self.assertEqual(ms.mask_mail("by jane@exam… (cut)"), "by [MAIL]… (cut)")
        self.assertEqual(ms.mask_mail("by jane@exam... (cut)"), "by [MAIL] (cut)")
        self.assertEqual(ms.mask_mail("uses: a/b@main… x"), "uses: a/b@main… x")

    def test_other_text_with_an_at_sign_stays(self):
        for text in (
            "git@github.com:owner/repo.git",
            "npm install lodash@4.17.21",
            "npx @scope/tool@latest",
            "uses: actions/checkout@main",
            "uses: actions/checkout@v7 # v7",
            "@jane:example.org",
            "a @ b",
        ):
            with self.subTest(text=text):
                self.assertEqual(ms.mask_mail(text), text)

    def test_a_long_run_without_an_address_is_fast(self):
        text = "a" * 200_000
        self.assertEqual(ms.mask_mail(text), text)


class DetectorOptionTests(unittest.TestCase):
    def run_detector(self, *options: str) -> str:
        cut = "x" * (SNIPPET - len("Exit code 1 ") - 10) + " joe@example.org"
        events = [
            *_failed_call("t1", "Exit code 1 by <jane.doe@example.org>"),
            *_failed_call("t2", "Exit code 1 by <john.doe@example.org>"),
            *_failed_call("t3", f"Exit code 1 {cut}"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            transcript = Path(tmp) / "session.jsonl"
            transcript.write_text(
                "\n".join(json.dumps(e) for e in events), encoding="utf-8"
            )
            result = subprocess.run(
                [sys.executable, str(SCRIPTS / "detect-mechanical.py")]
                + ["--transcript-file", str(transcript), *options],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_without_the_option_the_addresses_stay(self):
        out = self.run_detector()
        self.assertIn("jane.doe@example.org", out)
        self.assertIn(" joe@", out)
        self.assertNotIn(ms.MAIL_MARKER, out)

    def test_no_address_is_printed_in_either_format(self):
        for fmt in ("json", "text"):
            with self.subTest(format=fmt):
                out = self.run_detector("--mask-mail-addresses", "--output-format", fmt)
                self.assertIn(ms.MAIL_MARKER, out)
                self.assertNotIn("@", out)
                self.assertNotIn("joe", out)

    def test_the_path_is_masked_when_no_analysis_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            present = Path(tmp) / "jane.doe@example.org.jsonl"
            present.write_text('{"type": "other"}\n', encoding="utf-8")
            user = {"role": "user", "content": [{"type": "text", "text": "hi"}]}
            chat = Path(tmp) / "john.doe@example.org.jsonl"
            chat.write_text(
                json.dumps({"type": "user", "message": user}), encoding="utf-8"
            )
            for path, options in (
                (Path(tmp) / "joe@example.org.jsonl", []),
                (present, []),
                (present, ["--output-format", "text"]),
                (chat, ["--since-command", "retro"]),
                (chat, ["--scan-since", "2099-01-01T00:00:00"]),
            ):
                with self.subTest(path=path.name, options=options):
                    result = subprocess.run(
                        [sys.executable, str(SCRIPTS / "detect-mechanical.py")]
                        + ["--transcript-file", str(path), *options]
                        + ["--mask-mail-addresses"],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        check=False,
                    )
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn(ms.MAIL_MARKER, result.stdout + result.stderr)
                    self.assertNotIn("@", result.stdout + result.stderr)

    def test_the_findings_and_their_counts_stay_the_same(self):
        plain = json.loads(self.run_detector())
        masked = json.loads(self.run_detector("--mask-mail-addresses"))
        for key in ("findings_total", "findings_by_signal"):
            self.assertEqual(masked[key], plain[key])
        self.assertEqual(len(masked["findings"]), len(plain["findings"]))
        self.assertGreaterEqual(plain["findings_by_signal"]["A1"], 3)


if __name__ == "__main__":
    unittest.main()
