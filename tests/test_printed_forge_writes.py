# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""A forge write that is only an argument of echo or printf (#311).

The command prints the words and runs no forge CLI, so nothing is attributed.
When the same call may run the printed text (a pipe into a shell, "eval", a
script file), the call is unresolved, never read as "nothing happened".
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "retro" / "scripts"
SPEC = importlib.util.spec_from_file_location(
    "derive_session_scope", SCRIPTS / "derive-session-scope.py"
)
assert SPEC is not None
assert SPEC.loader is not None
dss = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dss)

WRITE = "gh pr close 5 -R o/r"
PULL = "https://github.com/o/r/pull/5"


def read(command: str, result: str = "") -> tuple[list[str], bool]:
    """(URLs attributed, whether the call is unresolved)."""
    found, unresolved, _threads, _ids = dss._forge_write_artefacts(command, result, "")
    return [a["url"] for a in found], unresolved


class PrintedForgeWriteTest(unittest.TestCase):
    def assert_all(self, commands: tuple[str, ...], expected: tuple[list[str], bool]):
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(read(command), expected)

    def test_a_printed_write_is_nothing(self) -> None:
        self.assert_all(
            (
                f"echo {WRITE}",
                f"echo -n {WRITE}",
                f"printf '%s ' {WRITE}",
                f"builtin echo {WRITE}",
                f"command echo {WRITE}",
                f"/bin/echo {WRITE}",
                f"echo {WRITE} > /dev/null",
                f"echo {WRITE} >&2",
                f"echo >&2 {WRITE}",
                f"test -f x || echo >&2 {WRITE}",
                f"echo > notes.md {WRITE}",
                f"command echo >&2 {WRITE}",
                f"true && false || echo >&2 {WRITE}",
                f"cat x | echo >&2 {WRITE}",
                f"! echo >&2 {WRITE}",
                f"if true; then echo >&2 {WRITE}; fi",
                f"echo {WRITE} | tee run.log",
                f"echo {WRITE} | grep close",
                f"echo '{WRITE}' | jq -R .",
                f"echo '{WRITE}' | grep -v bash",
                f"for n in 5 6; do echo '{WRITE}'; done; python3 build.py",
                f'echo {WRITE} | grep "$PATTERN"',
                f"echo '{WRITE}' > notes.md; python3 build.py",
                f"echo '{WRITE}' > /dev/null; timeout 60 make > /dev/null",
                f"echo '{WRITE}' 2>&1; timeout 60 head -n 1 x",
                "echo gh api -X PUT repos/o/r/pulls/5/merge",
                "echo glab mr merge 5 -R g/p",
                "echo pr-merge.sh -R o/r 5",
                "command echo pr-merge.sh -R o/r 5",
                f"bash -c 'echo {WRITE}'",
            ),
            ([], False),
        )

    def test_its_own_output_is_no_report(self) -> None:
        self.assertEqual(read(f"echo {WRITE}", WRITE), ([], False))

    def test_a_report_no_write_claimed_is_unresolved(self) -> None:
        for report in (PULL, "✓ Closed pull request o/r#5 (t)"):
            for text in (WRITE, "pr-merge.sh -R o/r 5"):
                with self.subTest(report=report, text=text):
                    self.assertEqual(
                        read(f"echo {text} | ./run.sh", report), ([], True)
                    )

    def test_a_write_beside_a_printed_one_counts(self) -> None:
        self.assert_all(
            (
                WRITE,
                f"echo hi; {WRITE}",
                f"echo hi && {WRITE}",
                f"echo {WRITE}; {WRITE}",
                f"echo gh pr merge 6 -R o/r; {WRITE}",
                f"echo {WRITE}\n{WRITE}",
            ),
            ([PULL], False),
        )

    def test_a_substitution_in_the_printed_text_runs(self) -> None:
        self.assert_all(
            (
                f"echo $({WRITE})",
                f'echo "closed: $({WRITE})"',
                f"echo >&2 $({WRITE})",
                f"printf '%s' \"$({WRITE})\"",
                f"echo `{WRITE}`",
            ),
            ([PULL], False),
        )

    def test_printed_text_a_shell_may_run_is_unresolved(self) -> None:
        for text in (WRITE, f'"{WRITE}"', "pr-merge.sh -R o/r 5"):
            self.assert_all(
                (
                    f"echo {text} | bash",
                    f"printf '%s\\n' {text} | sh",
                    f"/bin/echo {text} | sudo bash -s",
                    f"echo {text} | bash -euo pipefail",
                    f"echo {text} | sudo -u me bash -eo pipefail -s",
                    f"echo {text} | bash +e /dev/fd/0",
                    f'echo {text} | "$SHELL"',
                    f"echo {text} | sudo $SHELL",
                    f"echo {text} | docker exec -i c bash",
                    f"echo {text} | docker exec -i -u node app bash",
                    f"echo {text} | sudo -u python bash",
                    f"echo {text} | docker-compose exec -T app bash",
                    f"echo {text} | sshpass -p x ssh h",
                    f'docker exec c bash -c "$(echo {text})"',
                    f'docker exec -i c bash <<< "$(echo {text})"',
                    f"for n in 5 6; do echo {text}; done | bash",
                    f'printf -v X "%s " "$(echo {text})"; $X',
                    f"echo {text} | uv run python3.13 -",
                    f'echo {text} | while read -r a b; do "$a" $b; done',
                    f"echo {text} | tee run.log | /bin/sh",
                    f"echo {text} | tee x.sh | python3 hook.py; bash x.sh",
                    f"{{ echo {text}; }} | bash",
                    f"(echo {text}) | bash",
                    f"echo {text} | while read -r line; do $line; done",
                    f'bash <<< "$(echo {text})"',
                    f'eval "$(echo {text})"',
                    f"$(echo {text})",
                    f"source <(echo {text})",
                    f"bash <(echo {text})",
                    f"X=$(echo {text}); $X",
                    f'printf -v X "%s " {text}; eval "$X"',
                    f'for c in "$(echo {text})"; do $c; done',
                    f"read -r X < <(echo {text}); $X",
                    f"while read -r line; do $line; done < <(echo {text})",
                    f"bash < <(echo {text})",
                    f'while read -r l; do eval "$l"; done <<< "$(echo {text})"',
                    f"bash <<EOF\n$(echo {text})\nEOF",
                    f'mapfile -t c < <(echo {text}); eval "$' + '{c[0]}"',
                    f"echo {text} > >(bash)",
                    f"f() {{ echo {text}; }}; f | bash",
                    f"echo {text} > x.sh; bash x.sh",
                    f"echo > x.sh {text}; bash x.sh",
                    f"echo 2> err {text} | bash",
                    f"echo {text} | tee > /dev/null x.sh; bash x.sh",
                    f"echo {text} | sudo tee > /dev/null /a/x.sh && bash /a/x.sh",
                    f"echo {text} | sudo 2> /dev/null bash",
                    f"echo {text} > x.sh && chmod +x x.sh && ./x.sh",
                    f"echo {text} | tee x.sh; timeout 60 ./x.sh",
                    f"echo {text} | sudo tee x.sh; bash x.sh",
                    f"echo {text} | sudo -u node tee x.sh; bash x.sh",
                    f"echo {text} | docker exec -i -u node app $SHELL",
                    f"echo {text} | docker exec -u node -i app tee x.sh; bash x.sh",
                    f"echo {text} | sudo -u node /usr/bin/tee x.sh; bash x.sh",
                    f"echo {text} | sudo -u node $SHELL",
                    f"echo {text} > c.txt; while read -r l; do $l; done < c.txt",
                    f"echo {text} > x.tmp && mv x.tmp x.sh && bash x.sh",
                    f"echo {text} > x.sh; docker exec c ./x.sh",
                    f"echo {text} > /dev/shm/x.sh; bash /dev/shm/x.sh",
                    f"F=x.sh; echo {text} > $F; bash x.sh",
                    f"bash -c 'echo {text} | bash'",
                ),
                ([], True),
            )

    def test_a_program_with_its_own_script_reads_the_text_as_data(self) -> None:
        # The first shape is a hook probe, seen in recorded sessions.
        text = f'\'{{"tool_input":{{"command":"{WRITE}"}}}}\''
        for program in (
            "env -u GATE python3 '/x/hook.py'",
            "/usr/bin/python3 -I -S $HOME/hook.py --fail-closed",
            "python3 -c 'import json, sys; json.load(sys.stdin)'",
            "bash hook.sh",
            'bash "$HOOK"',
            'bash hooks/x.sh "$ARG" python3',
            'timeout 10 python3 "$HOOK"',
            'env A=1 python3 "$HOOK"',
        ):
            with self.subTest(program=program):
                self.assertEqual(read(f"printf '%s' {text} | {program}"), ([], False))
        # Its output is not the text, wherever it goes.
        for command in (
            f'X=$(echo {text} | python3 hook.py); echo "$X"',
            f'out=$(echo {text} | bash hook.sh 2>&1); echo "$out"',
            f"echo {text} | python3 hook.py > out.sh; cat out.sh",
            f"check() {{ echo {text} | python3 hook.py; }}; check",
            f'echo {text} | timeout "$T" python3 hook.py',
            f"echo {text} >> notes.md; docker cp notes.md c:/; python3 b.py",
        ):
            with self.subTest(command=command):
                self.assertEqual(read(command), ([], False))
        for program in ("python3", "python3 -", "python3 -X utf8 -", "bash -s x"):
            with self.subTest(program=program):
                self.assertEqual(read(f"echo {text} | {program}"), ([], True))

    def test_a_here_string_into_a_shell_is_unresolved(self) -> None:
        self.assert_all((f'bash <<< "{WRITE}"', f"sh <<< '{WRITE}'"), ([], True))


if __name__ == "__main__":
    unittest.main()
