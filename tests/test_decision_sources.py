# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""Replay public decision sources offline at their original line numbers.

The fixture contains excerpts by Lufox Digital GmbH (CC-BY-SA-4.0), keyed by
first line in each file at the linked revision. Omitted lines stay blank.
"conditions" maps each decision heading line to required reconsideration
phrases. Links to the same decision must not add another record.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from test_check_decision_records import cdr

FIXTURE = Path(__file__).parent / "fixtures" / "decision-sources.json"


def replay(root: Path, files: dict) -> dict:
    expected = {}
    for path, sample in files.items():
        lines = []
        for start, excerpt in sorted(
            sample["excerpts"].items(), key=lambda p: int(p[0])
        ):
            lines.extend([""] * (int(start) - 1 - len(lines)))
            lines.extend(excerpt.splitlines())
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        for heading, phrases in sample.get("conditions", {}).items():
            line = int(heading)
            expected[path, line] = (lines[line - 1].lstrip("# "), phrases)
    return expected


class DecisionSourcesTest(unittest.TestCase):
    def test_published_decisions(self):
        cases = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual(len(cases), 7)
        count = 0
        for repo, case in cases.items():
            with self.subTest(repo=repo), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                expected = replay(root, case["files"])
                count += len(expected)
                report = cdr.build_report(root, [])
                self.assertEqual(report["findings"], [])
                self.assertEqual(report["summary"]["adr_records"], len(expected))
                records = report["records"]
                self.assertCountEqual(
                    [(r["path"], r.get("line")) for r in records], expected.keys()
                )
                for record in records:
                    path, line = record["path"], record["line"]
                    title, phrases = expected[path, line]
                    with self.subTest(title=title):
                        self.assertEqual(record["title"], title)
                        accepted = repo == "automated-assessment"
                        status = "Accepted" if accepted else "Proposed"
                        self.assertRegex(record["status"], rf"^{status}\b")
                        self.assertIs(record["active"], accepted)
                        for phrase in phrases:
                            self.assertIn(phrase, record["revisit"])
                        if repo == "jira" and line == 64:
                            text = (root / path).read_text(encoding="utf-8")
                            section = "\n".join(text.splitlines()[line - 1 :]).split(
                                "\n### "
                            )[0]
                            self.assertIn("63,119 to 76,175 (+20.7%)", section)
                            self.assertIn("late correction", section)
        self.assertEqual(count, 13)
