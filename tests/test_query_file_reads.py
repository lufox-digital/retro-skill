#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""A GraphQL query read from a file is not a write (session e53abdc4).

That session read the branches of about 280 repositories with
`gh api graphql … -F query=@refs.gql`. Each call stood in
`unresolved_forge_commands`, so `complete` was false for reads only. The file
came from a `Write` call in the same transcript.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "retro"
    / "scripts"
    / "derive-session-scope.py"
)
spec = importlib.util.spec_from_file_location("derive_session_scope", SCRIPT)
assert spec is not None and spec.loader is not None
dss = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dss)

FILE = "/tmp/s/refs.gql"
# As recorded, with the scratch directory shortened.
CALL = "gh api graphql -F o=lufox-digital -F r='t3x-nr-llm'  -F query=@'/tmp/s/refs.gql' 2>/dev/null"
QUERY = "query($o:String!,$r:String!){repository(owner:$o,name:$r){id}}"
MUTATION = "mutation($t:ID!){resolveReviewThread(input:{threadId:$t}){thread{id}}}"
ANSWER = '{"data":{"repository":{"id":"R_1"}}}'


def _write(text: str, failed: bool = False) -> tuple:
    return "Write", {"file_path": FILE, "content": text}, "ok", failed


def _bash(command: str, result: str = ANSWER) -> tuple:
    return "Bash", {"command": command}, result, False


def _unresolved(*calls: tuple, since: str | None = None) -> list[str]:
    lines = []
    for i, (name, payload, result, failed, *recorded) in enumerate(calls):
        stamp = f"2026-12-26T1{i}:00:00Z"
        use = {"type": "tool_use", "id": f"t{i}", "name": name, "input": payload}
        answer = {
            "type": "tool_result",
            "tool_use_id": f"t{i}",
            "content": result,
            "is_error": failed,
        }
        lines += [
            {"type": "assistant", "timestamp": stamp, "message": {"content": [use]}},
            {"type": "user", "timestamp": stamp, "message": {"content": [answer]}},
        ]
        if recorded:  # Claude Code recorded the call of a Code Mode script
            for event in lines[-2:]:
                event["isVirtual"] = True
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "t.jsonl"
        path.write_text("\n".join(map(json.dumps, lines)), encoding="utf-8")
        cutoff = dss.event_time({"timestamp": since}) if since else None
        data = dss.collect_artefacts(path, scan_since=cutoff)
    return data["unresolved_forge_commands"]


class RecordedCallTest(unittest.TestCase):
    """The calls of session dddb6ceb (2026-12-31), with a short directory.

    108 of the 111 unresolved commands named a query file."""

    THREADS = "/tmp/x/threads.graphql"
    THREADS_CALL = (
        f"gh api graphql -F query=@{THREADS} --jq "
        "'[.data.repository.pullRequest.reviewThreads.nodes[]|select(.isResolved|not)]|length'"
    )
    # The quotes end inside the path: the harness quotes the directory alone.
    SEARCH_CALL = (
        "gh api graphql --paginate --slurp -F query=@'/tmp/x'/search.gql "
        "-f q='org:lufox-digital is:pr is:open'"
    )
    # The script before the call: it names the directory and reads the query.
    CODE = (
        "var S='/tmp/x';\nawait g(`gh api graphql -F query=@$" + "{S}/threads.graphql "
        "--jq '.data'`)"
    )

    @staticmethod
    def _file(path: str, text: str) -> tuple:
        return "Write", {"file_path": path, "content": text}, "", False, "recorded"

    def _calls(self, text: str, code: str) -> list[tuple]:
        script = "REPL", {"code": code}, "(dispatched #2)", False
        call = "Bash", {"command": self.THREADS_CALL}, ANSWER, False, "recorded"
        return [self._file(self.THREADS, text), call, script, call]

    def test_the_real_calls_are_reads(self):
        self.assertEqual(_unresolved(*self._calls(QUERY, self.CODE)), [])
        for call in (
            self.SEARCH_CALL,
            self.SEARCH_CALL.replace("'/tmp/x'/search.gql", "'/tmp/x/search.gql'"),
            self.SEARCH_CALL.replace("'/tmp/x'/search.gql", '"/tmp/x"/search.gql'),
            self.SEARCH_CALL.replace("'/tmp/x'/search.gql", "/tmp/'x/search'.gql"),
        ):
            with self.subTest(call=call):
                write = self._file("/tmp/x/search.gql", QUERY)
                self.assertEqual(_unresolved(write, _bash(call), _bash(call)), [])

    def test_the_same_calls_with_a_mutation_stay_listed(self):
        self.assertEqual(len(_unresolved(*self._calls(MUTATION, self.CODE))), 2)
        write = self._file("/tmp/x/search.gql", MUTATION)
        self.assertEqual(len(_unresolved(write, _bash(self.SEARCH_CALL))), 1)

    def test_a_change_between_two_strings_is_seen(self):
        for quote in ("'", '"'):
            change = (
                f"echo {quote}reads query=@{self.THREADS}{quote}; "
                f"cp /tmp/m {self.THREADS}; echo {quote}done now{quote}"
            )
            with self.subTest(quote=quote):
                calls = self._file(self.THREADS, QUERY), _bash(change, "")
                self.assertEqual(len(_unresolved(*calls, _bash(self.THREADS_CALL))), 1)

    def test_a_script_that_may_write_the_file_makes_it_unknown(self):
        for code in (
            "await write(S+'/threads.graphql', m)",
            "await $`cp /tmp/m $" + "{S}/threads.graphql`",
            self.CODE + "; await $`cp /tmp/m $" + "{S}/threads.graphql`",
        ):
            with self.subTest(code=code):
                self.assertEqual(len(_unresolved(*self._calls(QUERY, code))), 1)

    def test_a_script_without_recorded_calls_can_change_the_directory(self):
        calls = [call[:4] for call in self._calls(QUERY, "await $`rm -rf /tmp/x`")]
        self.assertEqual(len(_unresolved(*calls)), 1)
        calls = [call[:4] for call in self._calls(QUERY, self.CODE)]
        self.assertEqual(len(_unresolved(*calls)), 1)


class QueryFileTest(unittest.TestCase):
    def test_a_query_file_written_in_the_session_is_a_read(self):
        for command in (
            CALL,
            f"gh api graphql -F query=@{FILE} -F o=x",
            f'gh api graphql -F query=@"{FILE}" -F o=x',
            f'gh api graphql -F "query=@{FILE}" -F o=x',
            f"gh api graphql -F 'query=@{FILE}' -F o=x",
        ):
            with self.subTest(command=command):
                self.assertEqual(_unresolved(_write(QUERY), _bash(command)), [])

    def test_a_mutation_file_stays_unresolved(self):
        self.assertEqual(len(_unresolved(_write(MUTATION), _bash(CALL))), 1)

    def test_an_unknown_file_stays_unresolved(self):
        self.assertEqual(len(_unresolved(_bash(CALL))), 1)
        self.assertEqual(len(_unresolved(_write(QUERY, True), _bash(CALL))), 1)

    def test_a_file_that_a_later_call_names_is_unknown_again(self):
        edit = "Edit", {"file_path": FILE, "new_string": MUTATION}, "ok", False
        for change in (
            _bash(f"cp /tmp/other {FILE}", ""),
            _bash("cd /tmp/s; ./w refs.gql", ""),
            edit,
        ):
            with self.subTest(change=change[1]):
                self.assertEqual(
                    len(_unresolved(_write(QUERY), change, _bash(CALL))), 1
                )

    def test_a_longer_argument_names_another_file(self):
        for argument in (
            f"query=@'{FILE}'.mut",
            f'query=@"{FILE}".mut',
            f"'query=@{FILE}'.mut",
            f"'query=@{FILE} 2'",
            "'query=@/tmp/s/refs .gql'",
            f"query=@{FILE}$X",
        ):
            with self.subTest(argument=argument):
                call = _bash(f"gh api graphql -F {argument}")
                self.assertEqual(len(_unresolved(_write(QUERY), call)), 1)

    def test_a_replaced_directory_makes_the_file_unknown(self):
        for command in (
            "rm -rf /tmp/s; cp -r /tmp/o /tmp/s",
            "tar xf a.tar -C /tmp",
            "rm /tmp/s/*",
        ):
            with self.subTest(command=command):
                calls = _write(QUERY), _bash(command, ""), _bash(CALL)
                self.assertEqual(len(_unresolved(*calls)), 1)
        # Another file in the same directory is no change.
        calls = _write(QUERY), _bash("cat /tmp/s/q.json", ""), _bash(CALL)
        self.assertEqual(_unresolved(*calls), [])

    def test_a_refused_write_is_no_known_text(self):
        write = _write(QUERY)[:2] + ("PreToolUse:Write hook error: refused", False)
        self.assertEqual(len(_unresolved(write, _bash(CALL))), 1)

    def test_a_second_read_of_the_same_file_is_a_read_too(self):
        self.assertEqual(_unresolved(_write(QUERY), _bash(CALL), _bash(CALL)), [])

    def test_the_last_text_counts(self):
        self.assertEqual(
            len(_unresolved(_write(QUERY), _write(MUTATION), _bash(CALL))), 1
        )
        self.assertEqual(_unresolved(_write(MUTATION), _write(QUERY), _bash(CALL)), [])

    def test_a_file_written_before_the_cutoff_is_known(self):
        calls = _write(QUERY), _bash(CALL)
        self.assertEqual(_unresolved(*calls, since="2026-12-26T10:30:00Z"), [])

    def test_another_write_in_the_call_is_still_read(self):
        both = f"{CALL}; gh api graphql -F query=@/tmp/s/other.gql"
        self.assertEqual(len(_unresolved(_write(QUERY), _bash(both, ""))), 1)


if __name__ == "__main__":
    unittest.main()
