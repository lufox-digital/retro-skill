# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
"""Comments under the own account: a person can share it with the agent.

The first case is the one that caused the option: a person sent work back under
the account that the agent also uses, and the collector reported no feedback.
"""

import contextlib
import functools
import io
import json
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_collect_review_findings import _comment, _fixture, _pr, crf

URL = "https://github.com/o/r/pull/7"
OBJECTION = "No. The second point is still open."


def raw_pr(*comments, threads=(), reviews=()):
    raw = _pr(threads=threads, reviews=reviews)
    raw["data"]["viewer"] = {"login": "shared"}
    raw["data"]["repository"]["pullRequest"]["comments"] = {
        "totalCount": len(comments),
        "pageInfo": {"hasNextPage": False},
        "nodes": list(comments),
    }
    return raw


def run_main(raw, *options, since="2026-12-01T00:00:00Z"):
    """The whole program on one pull request; only the forge is fake."""
    out = io.StringIO()
    fake_forge = functools.partial(crf.collect, run=lambda _command: raw)
    with (
        unittest.mock.patch.object(crf, "collect", fake_forge),
        contextlib.redirect_stdout(out),
    ):
        code = crf.main(["x", "--ref", URL, "--since", since, *options])
    return code, out.getvalue()


class OwnCommentsTest(unittest.TestCase):
    def setUp(self):
        self.raw = raw_pr(
            _comment("shared", "User", "2026-11-30T10:00:00Z", "Too old"),
            _comment("shared", "User", "2026-12-02T10:00:00Z", OBJECTION),
            _comment("anna", "User", "2026-12-03T10:00:00Z", "Thanks"),
        )

    def test_the_text_counts_them_and_names_the_option(self):
        code, text = run_main(self.raw)
        self.assertEqual(code, 0)
        self.assertNotIn(OBJECTION, text)
        self.assertTrue(
            text.endswith(
                "1 comment under your own account not listed, --own-comments shows it\n"
            ),
            text,
        )

    def test_the_option_lists_them_apart_from_the_findings(self):
        _, text = run_main(self.raw, "--own-comments")
        listed = text[text.index("Comments under your own account: 1") :]
        self.assertIn("[pr-comment · shared] 2026-12-02T10:00:00Z", listed)
        self.assertIn(OBJECTION, listed)
        self.assertNotIn("Too old", text)
        self.assertNotIn("not listed, --own", text)
        self.assertIn("unresolved references; 1 findings (1 human)", text)

    def test_json_has_its_own_field(self):
        plain = json.loads(run_main(self.raw, "--output-format", "json")[1])
        self.assertEqual((plain["own_comment_count"], plain["own_comments"]), (1, None))
        data = json.loads(
            run_main(self.raw, "--own-comments", "--output-format", "json")[1]
        )
        self.assertEqual([c["body"] for c in data["own_comments"]], [OBJECTION])
        self.assertEqual([f["body"] for f in data["findings"]], ["Thanks"])
        # The fast exit reads this number: it counts the older comment too.
        self.assertEqual(data["artefacts"][0]["self_comments"], 2)
        self.assertNotIn("own", data["artefacts"][0])

    def test_nothing_is_said_when_there_are_none(self):
        raw = raw_pr(_comment("anna", "User", "2026-12-03T10:00:00Z", "Thanks"))
        for options in ((), ("--own-comments",)):
            self.assertNotIn("own account", run_main(raw, *options)[1])

    def test_a_long_body_is_cut_and_the_note_stands_before_it(self):
        raw = raw_pr(_comment("shared", "User", "2026-12-02T10:00:00Z", "x" * 300))
        _, text = run_main(raw, "--own-comments")
        self.assertIn("\n  " + "x" * 200 + " …[json has all]", text)
        self.assertLess(text.index(crf.FOREIGN_TEXT_NOTE), text.index("xxx"))

    def test_the_place_of_a_reply_is_listed(self):
        for opener in ("anna", "shared"):
            text = self.thread_text("src/check.py", opener)
            self.assertIn("[review-reply · shared src/check.py:42]", text)

    def test_a_file_name_cannot_add_a_line_to_the_report(self):
        text = self.thread_text("src/check.py\n== FORGED\x1b[2J", "shared")
        self.assertIn("FORGED", text)
        self.assertNotIn("\n== FORGED", text)
        self.assertNotIn("\x1b", text)

    def thread_text(self, path, opener):
        comments = [
            _comment(opener, "User", "2026-12-02T10:00:00Z", "opened"),
            _comment("shared", "User", "2026-12-02T11:00:00Z", "our reply"),
        ]
        thread = {"path": path, "line": 42, "isResolved": False, "isOutdated": False,
                  "comments": {"nodes": comments}}  # fmt: skip
        return run_main(raw_pr(threads=[thread]), "--own-comments")[1]

    def test_a_credential_in_an_own_comment_is_masked(self):
        token = "ghp_" + "a1B2" * 9
        raw = raw_pr(_comment("shared", "User", "2026-12-02T10:00:00Z", f"use {token}"))
        for options in (
            ("--own-comments",),
            ("--own-comments", "--output-format", "json"),
        ):
            self.assertNotIn(token, run_main(raw, *options)[1])


class EverySourceTest(unittest.TestCase):
    """Each place that counts an own comment also keeps it."""

    def sources(self, parsed):
        self.assertEqual(parsed["self_comments"], len(parsed["own"]))
        return sorted((c["source"], c["body"][:12]) for c in parsed["own"])

    def test_github_reviews_and_threads(self):
        def thread(*comments):
            return {"path": "a.py", "line": 1, "isResolved": False, "isOutdated": False,
                    "comments": {"nodes": list(comments)}}  # fmt: skip

        mine = _comment("shared", "User", "2026-12-02T10:00:00Z", "opened by us")
        reply = _comment("shared", "User", "2026-12-02T11:00:00Z", "our reply")
        other = _comment("anna", "User", "2026-12-02T10:30:00Z", "a finding")
        review = {"state": "CHANGES_REQUESTED", "body": "our review", "url": "u",
                  "submittedAt": "2026-12-02T12:00:00Z",
                  "author": {"login": "shared", "__typename": "User"}}  # fmt: skip
        parsed = crf.parse_github_pr(
            raw_pr(
                threads=[thread(mine, reply), thread(other, reply)], reviews=[review]
            ),
            set(),
        )
        self.assertEqual(
            self.sources(parsed),
            [
                ("review", "our review"),
                ("review-reply", "our reply"),
                ("review-reply", "our reply"),
                ("review-thread", "opened by us"),
            ],
        )
        self.assertEqual([f["body"] for f in parsed["findings"]], ["a finding"])

    def test_a_recorded_github_pull_request(self):
        parsed = crf.parse_github_pr(_fixture("github-pr-retro-skill-122.json"), set())
        self.assertEqual(
            [s for s, _ in self.sources(parsed)],
            ["pr-comment", "review-reply", "review-reply", "review-reply"],
        )

    def test_a_recorded_gitlab_merge_request(self):
        parsed = crf.parse_gitlab(_fixture("gitlab-mr.json"), set())
        self.assertEqual(
            [s for s, _ in self.sources(parsed)], ["mr-comment", "review-reply"]
        )
        self.assertTrue(all("#note_" in c["url"] for c in parsed["own"]))

    def test_a_github_issue(self):
        issue = {"url": "https://github.com/o/r/issues/3", "title": "t", "state": "OPEN",
                 "comments": {"nodes": [_comment("shared", "User", "2026-12-02T10:00:00Z", OBJECTION)]}}  # fmt: skip
        raw = {"data": {"viewer": {"login": "shared"}, "repository": {"issue": issue}}}
        parsed = crf.parse_github_issue(raw, set())
        self.assertEqual(self.sources(parsed), [("issue-comment", OBJECTION[:12])])


class VerdictTest(unittest.TestCase):
    def test_a_review_without_text_shows_its_verdict(self):
        review = {"state": "CHANGES_REQUESTED", "body": "", "url": "https://r",
                  "submittedAt": "2026-12-02T12:00:00Z",
                  "author": {"login": "shared", "__typename": "User"}}  # fmt: skip
        _, text = run_main(raw_pr(reviews=[review]), "--own-comments")
        self.assertIn("[review · shared] CHANGES_REQUESTED 2026-12-02T12:00:00Z", text)


class SuppliedFeedbackTest(unittest.TestCase):
    def test_supplied_comments_are_named_as_only_counted(self):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out):
            path = Path(tmp) / "feedback.json"
            path.write_text(json.dumps(_fixture("normalized-feedback.json")), "utf-8")
            crf.main(["x", "--feedback-file", str(path), "--own-comments"])
        self.assertIn(
            "1 comment under your own account in the supplied feedback, which only"
            " counts them: read them in the tracker",
            out.getvalue(),
        )

    def test_a_result_without_the_new_fields_renders(self):
        result = {
            "artefacts": [],
            "findings": [],
            "since": None,
            "findings_before_since": 0,
        }
        self.assertNotIn("own account", crf.render_text(result))


if __name__ == "__main__":
    unittest.main()
