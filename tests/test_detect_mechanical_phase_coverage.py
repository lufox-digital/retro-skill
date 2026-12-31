# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
"""A22: the retro run's phase coverage, checked by Phase 11.

An audit of 102 retro runs found find-org-skills.py uncalled in 35 of 101
Sweep and Spotlight runs, and Phase 11 flagged it once; 43 of 100 reports
held neither "B21: none" nor a B21 table. A22 reads both from the transcript
of the run that starts at the last /retro invocation.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "retro"
    / "scripts"
    / "detect-mechanical.py"
)
BACKTICK = chr(96)
SCRIPTS = "$" + "{CLAUDE_PLUGIN_ROOT}/skills/retro/scripts"
UV = 'env -u VIRTUAL_ENV uv run --python "$PY" '


def _command(args: str = "") -> dict:
    """A /retro expansion as Claude Code records it."""
    text = "<command-message>retro:retro</command-message>\n<command-name>/retro:retro</command-name>"
    if args:
        text += f"\n<command-args>{args}</command-args>"
    return {"type": "user", "message": {"role": "user", "content": text}}


def _text(text: str) -> dict:
    return {
        "type": "assistant",
        "message": {"role": "assistant", "content": [{"type": "text", "text": text}]},
    }


def _call(
    tool_id: str, inp: dict, name: str = "Bash", result: str = "ok"
) -> list[dict]:
    return [
        {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [
                    {"type": "tool_use", "id": tool_id, "name": name, "input": inp}
                ],
            },
        },
        {
            "type": "user",
            "message": {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": tool_id,
                        "content": result,
                        "is_error": False,
                    }
                ],
            },
        },
    ]


def _bash(tool_id: str, command: str) -> list[dict]:
    return _call(tool_id, {"command": command})


def _script(tool_id: str, script: str, args: str = "") -> list[dict]:
    runner = "bash " if script.endswith(".sh") else UV
    return _bash(tool_id, f"{runner}{SCRIPTS}/{script} {args}".strip())


PHASE_1 = _script(
    "p1", "detect-mechanical.py", "--transcript-file t.jsonl --output-format json"
)
PHASE_1B = _script(
    "p1b",
    "collect-review-findings.py",
    "--transcript-file t.jsonl --output-format json",
)
PHASE_2B = _script("p2b", "find-installed-skills.sh")
PHASE_4 = _script("p4", "find-org-skills.py")
PHASE_4B = _script("p4b", "steering-size.py", "--repo /r")
SWEEP_CALLS = PHASE_1 + PHASE_1B + PHASE_2B + PHASE_4 + PHASE_4B
WORK = _bash("w1", "make build")
# A file that holds the calls of several phases, as a Code Mode run wrote it.
RUN_FILE = "/tmp/claude-1001/s/1/scratchpad/rt1.sh"
RUN_TEXT = f"""set -uo pipefail
PY=$(env -u VIRTUAL_ENV uv python find --system --directory "{SCRIPTS}/.." ">=3.11")
R="env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python $PY"
SINCE=$1
$R {SCRIPTS}/detect-mechanical.py --transcript-file t.jsonl --scan-since "$SINCE" > /tmp/m.json 2> /tmp/m.err; echo "mech $?"
$R {SCRIPTS}/collect-review-findings.py --transcript-file t.jsonl > /tmp/r.json; echo "rev $?"
$R {SCRIPTS}/find-org-skills.py > /tmp/o.json; echo "org $?"
$R {SCRIPTS}/steering-size.py --repo /r 2>/dev/null | head -20
"""
# The same with one shell function around the launcher (run of 2026-12-31).
FUNCTION_TEXT = f"""set -u
cd {SCRIPTS}/..
PY=$(env -u VIRTUAL_ENV -u CONDA_PREFIX uv python find --system --directory "{SCRIPTS}/.." ">=3.11")
run() {{ env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "$@"; }}
run scripts/detect-mechanical.py --transcript-file t.jsonl > /tmp/m.json 2> /tmp/m.err; echo "mech rc=$?"
run scripts/collect-review-findings.py --transcript-file t.jsonl > /tmp/r.json; echo "review rc=$?"
run scripts/find-org-skills.py > /tmp/s.json; echo "skills rc=$?"
run scripts/steering-size.py --repo /r > /tmp/st.txt 2>&1; echo "steering rc=$?"
"""
FILE_SCRIPTS = [
    "collect-review-findings.py",
    "detect-mechanical.py",
    "find-org-skills.py",
    "steering-size.py",
]
WRITE: list[dict] = []  # stands for the Write call in _with_file


def _run(events: list[dict], *extra: str) -> subprocess.CompletedProcess:
    tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False)  # noqa: SIM115 -- path returned; unlinked below
    tmp.write("\n".join(json.dumps(e) for e in events) + "\n")
    tmp.close()
    try:
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--transcript-file",
                tmp.name,
                "--signals",
                "A22",
                *extra,
            ],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def _findings(events: list[dict], *extra: str) -> list[dict]:
    out = _run(events, "--since-command", "retro", *extra)
    if out.returncode != 0:
        raise AssertionError(out.stderr)
    report = json.loads(out.stdout)
    assert report["coverage"]["status"] == "supported", report["coverage"]
    return report["findings"]


def _missing(findings: list[dict]) -> list[str]:
    return sorted(
        f["script"] for f in findings if f["name"] == "retro_script_not_called"
    )


def _b21(findings: list[dict]) -> bool:
    return any(f["name"] == "b21_statement_missing" for f in findings)


class PhaseCoverage(unittest.TestCase):
    def test_a_complete_sweep_has_no_finding(self):
        events = WORK + [_command()] + SWEEP_CALLS + [_text("Report\n\nB21: none\n")]
        self.assertEqual(_findings(events), [])

    def test_each_finding_names_signal_mode_phase_and_the_run_start(self):
        events = (
            WORK
            + [_command()]
            + PHASE_1
            + PHASE_1B
            + PHASE_2B
            + PHASE_4B
            + [_text("B21: none")]
        )
        (finding,) = _findings(events)
        self.assertEqual(finding["signal"], "A22")
        self.assertEqual(finding["mode"], "sweep")
        self.assertEqual(finding["script"], "find-org-skills.py")
        self.assertEqual(finding["phase"], "Phase 4")
        self.assertEqual(finding["turn"], len(WORK))

    def test_a_named_phase_4_skip_is_still_a_finding(self):
        # The deviation line explains the skip; it does not replace the catalogue.
        report = "Phase 4 (skill discovery): skipped - owning skill obvious\nB21: none"
        events = (
            [_command()] + PHASE_1 + PHASE_1B + PHASE_2B + PHASE_4B + [_text(report)]
        )
        self.assertEqual(_missing(_findings(events)), ["find-org-skills.py"])

    def test_every_sweep_script_is_required(self):
        events = [_command()] + [_text("B21: none")]
        self.assertEqual(
            _missing(_findings(events)),
            [
                "collect-review-findings.py",
                "detect-mechanical.py",
                "find-installed-skills.sh",
                "find-org-skills.py",
                "steering-size.py",
            ],
        )

    def test_the_catalogue_of_an_earlier_call_in_the_session_counts(self):
        # skill-discovery.md: "Cache the catalogue per session".
        events = (
            PHASE_4
            + WORK
            + [_command()]
            + PHASE_1
            + PHASE_1B
            + PHASE_2B
            + PHASE_4B
            + [_text("B21: none")]
        )
        self.assertEqual(_findings(events), [])

    def test_only_the_catalogue_may_come_from_earlier_in_the_session(self):
        events = (
            PHASE_1B
            + PHASE_4B
            + [_command()]
            + PHASE_1
            + PHASE_2B
            + PHASE_4
            + [_text("B21: none")]
        )
        self.assertEqual(
            _missing(_findings(events)),
            ["collect-review-findings.py", "steering-size.py"],
        )

    def test_the_fast_exit_skips_phases_2_to_9(self):
        report = (
            "Fast exit: t.jsonl; findings_total 0, complete true, 2 user messages, 6 tool uses.\n"
            "Phases 2-9: skipped - fast exit (ADR-004).\n"
            "B21: none (fast exit)\n"
        )
        events = [_command()] + PHASE_1 + PHASE_1B + [_text(report)]
        self.assertEqual(_findings(events), [])

    def test_a_failed_fast_exit_condition_is_no_fast_exit(self):
        report = "No fast exit: tool_uses - 31\nB21: none"
        events = [_command()] + PHASE_1 + PHASE_1B + [_text(report)]
        self.assertEqual(
            _missing(_findings(events)),
            ["find-installed-skills.sh", "find-org-skills.py", "steering-size.py"],
        )

    def test_the_fast_exit_still_needs_phases_1_and_1b(self):
        events = (
            [_command()]
            + PHASE_1
            + [_text("Fast exit: t.jsonl; ...\nB21: none (fast exit)")]
        )
        self.assertEqual(_missing(_findings(events)), ["collect-review-findings.py"])

    def test_a_report_without_a_b21_form_is_a_finding(self):
        events = [_command()] + SWEEP_CALLS + [_text("Phase 4b (harness): nothing")]
        findings = _findings(events)
        self.assertTrue(_b21(findings))
        self.assertEqual(len(findings), 1)

    def test_a_b21_line_quoted_in_prose_does_not_count(self):
        events = (
            [_command()]
            + SWEEP_CALLS
            + [_text("The report should state B21: none here.")]
        )
        self.assertTrue(_b21(_findings(events)))

    def test_a_b21_table_counts(self):
        table = "| Fact | Starting point | Searched | Content / usage | Action |\n|---|---|---|---|---|\n| x | y | z | w | v |"
        events = [_command()] + SWEEP_CALLS + [_text(table)]
        self.assertEqual(_findings(events), [])

    def test_list_and_bold_forms_of_the_line_count(self):
        for line in (
            "- B21: none. Nothing was dug out.",
            "**B21:** none",
            "> B21: none (fast exit)",
        ):
            with self.subTest(line=line):
                events = [_command()] + SWEEP_CALLS + [_text("Report\n" + line)]
                self.assertEqual(_findings(events), [])

    def test_a_b21_line_in_another_language_counts(self):
        for line in ("B21: keine", "- **B21:** keine Fundstelle", "B21: aucun"):
            with self.subTest(line=line):
                events = [_command()] + SWEEP_CALLS + [_text(f"Bericht\n\n{line}\n")]
                self.assertFalse(_b21(_findings(events)))

    def test_a_translated_b21_table_counts_by_its_state_value(self):
        table = "| Fakt | Ausgangspunkt | Gesucht | Zustand | Aktion |\n|---|---|---|---|---|\n| X | README | wiki | found-unreachable | Link |\n"
        events = [_command()] + SWEEP_CALLS + [_text(table)]
        self.assertFalse(_b21(_findings(events)))

    def test_an_empty_b21_label_is_no_statement(self):
        events = [_command()] + SWEEP_CALLS + [_text("B21:\n")]
        self.assertTrue(_b21(_findings(events)))

    def test_a_quoted_script_path_is_a_call(self):
        quoted = _bash(
            "q",
            "bash '/home/u/.claude/plugins/cache/m/retro/3.8.0/skills/retro'/scripts/find-installed-skills.sh",
        )
        events = (
            [_command()]
            + PHASE_1
            + PHASE_1B
            + PHASE_4
            + PHASE_4B
            + quoted
            + [_text("B21: none")]
        )
        self.assertEqual(_findings(events), [])

    def test_a_script_named_to_a_wrapper_is_a_call(self):
        # Case one is the wrapper call of a real run (2026-12-23).
        for call in (
            "bash '/tmp/claude-1001/s/1/scratchpad/retro'/run.sh find-org-skills.py 2>/tmp/e >/tmp/o",
            "/tmp/retro/run.sh find-org-skills.py --offline",
        ):
            with self.subTest(call=call):
                events = (
                    [_command()]
                    + PHASE_1
                    + PHASE_1B
                    + PHASE_2B
                    + PHASE_4B
                    + _bash("wr", call)
                    + [_text("B21: none")]
                )
                self.assertEqual(_findings(events), [])

    def test_a_script_name_that_no_wrapper_runs_is_no_call(self):
        for call in (
            "cat /tmp/retro/run.sh find-org-skills.py",
            "bash /tmp/retro/run.sh --note find-org-skills.py",
            "python3 /tmp/retro/read.py find-org-skills.py",
            "python3 /tmp/retro/run.sh find-org-skills.py",
            "bash -n /tmp/retro/run.sh find-org-skills.py",
        ):
            with self.subTest(call=call):
                events = (
                    [_command()]
                    + PHASE_1
                    + PHASE_1B
                    + PHASE_2B
                    + PHASE_4B
                    + _bash("wr", call)
                    + [_text("B21: none")]
                )
                self.assertEqual(_missing(_findings(events)), ["find-org-skills.py"])

    def test_the_self_check_through_a_wrapper_is_not_phase_1(self):
        call = _bash(
            "sc",
            "bash /tmp/run.sh detect-mechanical.py --signals A22 --since-command retro",
        )
        events = (
            [_command()]
            + PHASE_1B
            + PHASE_2B
            + PHASE_4
            + PHASE_4B
            + call
            + [_text("B21: none")]
        )
        self.assertEqual(_missing(_findings(events)), ["detect-mechanical.py"])

    def _with_file(self, content: str, *steps: list[dict]) -> list[dict]:
        """A sweep whose Phases 1, 1b, 4 and 4b can only come from a file."""
        write = _call("wf", {"file_path": RUN_FILE, "content": content}, name="Write")
        ran = [event for step in steps for event in (step or write)]
        return [_command()] + PHASE_2B + ran + [_text("B21: none")]

    def test_the_calls_in_a_written_file_that_ran_count(self):
        # Case one is the file and the call of a real run (2026-12-30).
        for call in (
            "bash '/tmp/claude-1001/s/1/scratchpad'/rt1.sh 2026-12-29T12:59:10",
            f"{RUN_FILE} 2026-12-29T12:59:10",
            f"timeout 500 bash -e {RUN_FILE} | tail -3",
            f"bash -c 'bash {RUN_FILE} 2026-12-29T12:59:10'",
            f"bash -o pipefail {RUN_FILE}",
            f"bash -euo pipefail {RUN_FILE} 2026-12-29T12:59:10",
            f"bash -O extglob -e {RUN_FILE}",
            f"bash -euo pipefail -c 'bash {RUN_FILE}'",
        ):
            with self.subTest(call=call):
                events = self._with_file(RUN_TEXT, WRITE, _bash("rf", call))
                self.assertEqual(_findings(events), [])

    def test_a_written_file_that_did_not_run_is_no_call(self):
        run = _bash("rf", f"bash {RUN_FILE}")
        for name, steps in {
            "never run": (WRITE,),
            "written after the run": (run, WRITE),
            "only read": (WRITE, _bash("rf", f"cat {RUN_FILE}")),
            "only checked": (WRITE, _bash("rf", f"bash -n {RUN_FILE}")),
            "checked with -e": (WRITE, _bash("rf", f"bash -en {RUN_FILE}")),
            "checked with -o": (WRITE, _bash("rf", f"bash -o noexec {RUN_FILE}")),
            "checked in -c": (WRITE, _bash("rf", f"bash -n -c 'bash {RUN_FILE}'")),
            "another file": (WRITE, _bash("rf", f"bash /other{RUN_FILE}")),
            "replaced before the run": (
                WRITE,
                _call("w2", {"file_path": RUN_FILE, "content": "date"}, name="Write"),
                run,
            ),
        }.items():
            with self.subTest(name):
                found = _missing(_findings(self._with_file(RUN_TEXT, *steps)))
                self.assertEqual(found, FILE_SCRIPTS)

    def test_a_call_through_a_shell_function_counts(self):
        run = _bash("rf", f"bash {RUN_FILE}")
        launcher = 'env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "$@"'
        for text in (
            FUNCTION_TEXT,
            FUNCTION_TEXT.replace("run() {", "function run {"),
            FUNCTION_TEXT.replace(launcher, 'python3 "${@}"'),
            'run() { echo "$@"; }\n' + FUNCTION_TEXT,
        ):
            with self.subTest(text=text):
                self.assertEqual(_findings(self._with_file(text, WRITE, run)), [])
        # One command line can hold the function too.
        events = [_command(), *PHASE_2B, *_bash("rf", FUNCTION_TEXT)]
        self.assertEqual(_findings([*events, _text("B21: none")]), [])

    def test_a_shell_function_that_starts_no_script_is_no_call(self):
        run = _bash("rf", f"bash {RUN_FILE}")
        launcher = 'env -u VIRTUAL_ENV -u CONDA_PREFIX uv run --python "$PY" "$@"'
        for name, text in {
            "prints its arguments": FUNCTION_TEXT.replace(launcher, 'echo "$@"'),
            "drops its arguments": FUNCTION_TEXT.replace(launcher, "python3 x.py"),
            "another name": FUNCTION_TEXT.replace("run() {", "start() {"),
            "only looks the name up": FUNCTION_TEXT.replace(
                launcher, 'command -v "$@"'
            ),
            "defined again for a dry run": FUNCTION_TEXT.replace(
                launcher + "; }", launcher + '; }\nrun() { echo "$@"; }'
            ),
        }.items():
            with self.subTest(name):
                found = _missing(_findings(self._with_file(text, WRITE, run)))
                self.assertEqual(found, FILE_SCRIPTS)

    def test_the_self_check_through_a_function_is_not_phase_1(self):
        text = FUNCTION_TEXT.replace("t.jsonl", "t.jsonl --since-command retro", 1)
        events = self._with_file(text, WRITE, _bash("rf", f"bash {RUN_FILE}"))
        self.assertEqual(_missing(_findings(events)), ["detect-mechanical.py"])

    def test_a_file_with_unknown_text_is_named_in_the_hint(self):
        run = _bash("rf", f"bash {RUN_FILE}")
        directory, name = RUN_FILE.rsplit("/", 1)
        for target in (f" {RUN_FILE} ", f" '{directory}'/{name} ", RUN_FILE):
            heredoc = _bash("wf", f"cat >{target}<<'E'\n{RUN_TEXT}E")
            found = _findings(self._with_file(RUN_TEXT, heredoc, run))
            self.assertEqual(_missing(found), FILE_SCRIPTS)
            for finding in found:
                self.assertIn(f"does not read: {RUN_FILE}. Look", finding["hint"])
        # A file that is known, that was only checked, or that the run did not write.
        for steps in (
            (WRITE,),
            (heredoc, _bash("rf", f"bash -n {RUN_FILE}")),
            (_bash("rf", "bash /p/pr-status.sh > /p/pr-status.sh.log"),),
        ):
            found = _findings(self._with_file(RUN_TEXT, *steps))
            self.assertEqual(_missing(found), FILE_SCRIPTS)
            for finding in found:
                self.assertNotIn("does not read", finding["hint"])

    def test_a_parallel_write_counts_from_where_it_was_issued(self):
        run = _bash("rf", f"bash {RUN_FILE}")
        write = _call("wf", {"file_path": RUN_FILE, "content": RUN_TEXT}, name="Write")
        for name, calls, expected in (
            # Both are issued before a result arrives; the second result is first.
            ("run issued first", (run, write), FILE_SCRIPTS),
            ("write issued first", (write, run), []),
        ):
            with self.subTest(name):
                (first, first_result), (second, second_result) = calls
                events = [_command(), *PHASE_2B, first, second]
                events += [second_result, first_result, _text("B21: none")]
                self.assertEqual(_missing(_findings(events)), expected)

    def test_a_refused_write_is_no_file(self):
        events = self._with_file(RUN_TEXT, WRITE, _bash("rf", f"bash {RUN_FILE}"))
        for event in events:
            for block in event["message"]["content"]:
                if isinstance(block, dict) and block.get("tool_use_id") == "wf":
                    block["is_error"] = True
        self.assertEqual(_missing(_findings(events)), FILE_SCRIPTS)

    def test_a_written_file_that_only_names_the_scripts_is_no_call(self):
        text = "".join(f"# {s}\necho {SCRIPTS}/{s}\n" for s in FILE_SCRIPTS)
        events = self._with_file(text, WRITE, _bash("rf", f"bash {RUN_FILE}"))
        self.assertEqual(_missing(_findings(events)), FILE_SCRIPTS)

    def test_the_self_check_in_a_written_file_is_not_phase_1(self):
        text = RUN_TEXT.replace("--scan-since", "--since-command")
        events = self._with_file(text, WRITE, _bash("rf", f"bash {RUN_FILE}"))
        self.assertEqual(_missing(_findings(events)), ["detect-mechanical.py"])

    def test_a_written_file_counts_for_the_run_it_ran_in(self):
        write = _call("wf", {"file_path": RUN_FILE, "content": RUN_TEXT}, name="Write")
        run = _bash("rf", f"bash {RUN_FILE}")
        rest = [_command()] + PHASE_2B
        end = [_text("B21: none")]
        self.assertEqual(_findings(write + rest + run + end), [])
        # The catalogue alone may come from before the run.
        self.assertEqual(
            _missing(_findings(write + run + rest + end)),
            [s for s in FILE_SCRIPTS if s != "find-org-skills.py"],
        )

    def test_a_b21_statement_in_the_report_file_counts(self):
        write = _call(
            "rw",
            {
                "file_path": "/home/u/.claude/retro/reports/s-20261219T080000Z.md",
                "content": "# Report\n\nB21: none\n",
            },
            name="Write",
        )
        events = (
            [_command()]
            + SWEEP_CALLS
            + write
            + [_text("Report: /home/u/.claude/retro/reports/s.md")]
        )
        self.assertEqual(_findings(events), [])

    def test_a_b21_statement_before_the_run_does_not_count(self):
        events = [_text("B21: none")] + [_command()] + SWEEP_CALLS + [_text("done")]
        self.assertTrue(_b21(_findings(events)))

    def test_a_spotlight_needs_no_phase_1_but_phase_2b(self):
        events = (
            [_command('"the assistant kept using npm"')]
            + PHASE_1B
            + PHASE_4
            + PHASE_4B
            + [_text("B21: none")]
        )
        findings = _findings(events)
        self.assertEqual(_missing(findings), ["find-installed-skills.sh"])
        self.assertTrue(all(f["mode"] == "spotlight" for f in findings))

    def test_a_spotlight_report_needs_a_b21_form(self):
        events = (
            [_command("why did the push fail")]
            + PHASE_1B
            + PHASE_2B
            + PHASE_4
            + PHASE_4B
            + [_text("report")]
        )
        self.assertTrue(_b21(_findings(events)))

    def test_full_with_an_answer_word_is_a_sweep(self):
        events = (
            [_command("--full komplett")]
            + PHASE_1B
            + PHASE_2B
            + PHASE_4
            + PHASE_4B
            + [_text("B21: none")]
        )
        self.assertEqual(_missing(_findings(events)), ["detect-mechanical.py"])

    def test_an_answer_word_alone_is_a_sweep(self):
        events = (
            [_command("komplett")]
            + PHASE_1B
            + PHASE_2B
            + PHASE_4
            + PHASE_4B
            + [_text("B21: none")]
        )
        self.assertEqual(_missing(_findings(events)), ["detect-mechanical.py"])

    def test_an_answer_word_with_a_fast_exit_needs_phases_1_and_1b_only(self):
        report = "Fast exit: t.jsonl; ...\nB21: none (fast exit)"
        events = [_command("komplett")] + PHASE_1 + PHASE_1B + [_text(report)]
        self.assertEqual(_findings(events), [])

    def test_full_with_a_one_word_problem_is_a_spotlight(self):
        events = (
            [_command("--full npm")]
            + PHASE_1B
            + PHASE_2B
            + PHASE_4
            + PHASE_4B
            + [_text("B21: none")]
        )
        findings = _findings(events)
        self.assertEqual(_missing(findings), [])
        self.assertTrue(all(f["mode"] == "spotlight" for f in findings))

    def test_other_modes_are_not_checked(self):
        for args in (
            "done",
            "outcome abc",
            "audit --scope skill",
            "promote --project=-x",
        ):
            with self.subTest(args=args):
                self.assertEqual(_findings([_command(args)] + [_text("report")]), [])

    def test_a_skill_call_without_arguments_is_a_sweep(self):
        skill = _call("sk", {"skill": "retro:retro"}, name="Skill")
        findings = _findings(WORK + skill + SWEEP_CALLS)
        self.assertTrue(_b21(findings))
        self.assertEqual(_missing(findings), [])

    def test_a_skill_call_with_a_mode_argument_is_that_mode(self):
        skill = _call("sk", {"skill": "retro", "args": "done"}, name="Skill")
        self.assertEqual(_findings(WORK + skill + [_text("gates")]), [])

    def test_the_phase_11_call_is_not_the_phase_1_call(self):
        selfcheck = _script(
            "p11",
            "detect-mechanical.py",
            "--transcript-file t.jsonl --signals A1,A2,A22 --since-command retro",
        )
        events = (
            [_command()]
            + PHASE_1B
            + PHASE_2B
            + PHASE_4
            + PHASE_4B
            + [_text("B21: none")]
            + selfcheck
        )
        self.assertEqual(_missing(_findings(events)), ["detect-mechanical.py"])

    def test_a_command_that_only_names_the_script_is_no_call(self):
        mention = _bash(
            "m",
            f"grep -n main {SCRIPTS}/find-org-skills.py; cat {SCRIPTS}/find-org-skills.py; "
            f"cat {SCRIPTS}/find-installed-skills.sh {SCRIPTS}/find-org-skills.py; "
            f"python3 -m py_compile {SCRIPTS}/find-org-skills.py",
        )
        events = (
            [_command()]
            + PHASE_1
            + PHASE_1B
            + PHASE_2B
            + PHASE_4B
            + mention
            + [_text("B21: none")]
        )
        self.assertEqual(_missing(_findings(events)), ["find-org-skills.py"])

    def test_a_code_mode_script_counts(self):
        # Code Mode: the shell commands sit in input.code of a REPL call.
        code = (
            "const a = await $"
            + BACKTICK
            + UV
            + SCRIPTS
            + "/find-org-skills.py"
            + BACKTICK
            + ".text();\n"
            "const b = await $"
            + BACKTICK
            + "bash $"
            + "{R}/skills/retro/scripts/find-installed-skills.sh"
            + BACKTICK
            + ".text();\n"
        )
        repl = _call("c1", {"code": code}, name="REPL")
        events = (
            [_command()] + PHASE_1 + PHASE_1B + PHASE_4B + repl + [_text("B21: none")]
        )
        self.assertEqual(_findings(events), [])

    def test_without_since_command_a22_reports_nothing(self):
        # Phase 1 runs every signal; the run it would check has not happened yet.
        out = _run([_command()] + [_text("x")])
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout)["findings"], [])


class CallReading(unittest.TestCase):
    """Second review round: a call is a command of the shell syntax tree."""

    def _without_phase_4(self, *extra: list[dict]) -> list[dict]:
        events = [_command()] + PHASE_1 + PHASE_1B + PHASE_2B + PHASE_4B
        for part in extra:
            events += part
        return events + [_text("B21: none")]

    def test_a_windows_path_is_a_call(self):
        for command in (
            "python 'C:\\r\\skills\\retro\\scripts\\find-org-skills.py'",
            "python C:\\r\\skills\\retro\\scripts\\find-org-skills.py",
        ):
            with self.subTest(command=command):
                events = self._without_phase_4(_bash("win", command))
                self.assertEqual(_missing(_findings(events)), [])

    def test_recorded_calls_replace_the_script_text(self):
        # Claude Code recorded the shell calls of this session's scripts, so
        # the script text is not read: its find-org-skills.py call never ran.
        code = (
            "if (x) await $"
            + BACKTICK
            + UV
            + SCRIPTS
            + "/find-org-skills.py"
            + BACKTICK
            + ";\n"
        )
        repl = _call("c1", {"code": code}, name="REPL")
        recorded = _call(
            "repl_1", {"command": "bash " + SCRIPTS + "/find-installed-skills.sh"}
        )
        for ev in recorded:
            ev["isVirtual"] = True
        events = (
            [_command()]
            + PHASE_1
            + PHASE_1B
            + repl
            + recorded
            + PHASE_4B
            + [_text("B21: none")]
        )
        self.assertEqual(_missing(_findings(events)), ["find-org-skills.py"])

    def test_the_self_check_script_text_is_read_before_its_records(self):
        # The Phase 11 script runs steering-size.py beside the self-check; its
        # records do not exist yet, while an earlier script's do.
        code = (
            "await Promise.all([$"
            + BACKTICK
            + UV
            + SCRIPTS
            + "/detect-mechanical.py --since-command retro"
            + BACKTICK
            + ", $"
            + BACKTICK
            + UV
            + SCRIPTS
            + "/steering-size.py --repo /r"
            + BACKTICK
            + "]);\n"
        )
        earlier = _call(
            "repl_1", {"command": "bash " + SCRIPTS + "/find-installed-skills.sh"}
        )
        for ev in earlier:
            ev["isVirtual"] = True
        events = (
            [_command()]
            + PHASE_1
            + PHASE_1B
            + earlier
            + PHASE_4
            + _call("c9", {"code": code}, name="REPL")
            + [_text("B21: none")]
        )
        self.assertEqual(_missing(_findings(events)), [])

    def test_the_detector_defines_each_function_once(self):
        # A second definition replaces the first for every caller, also for
        # another signal's code.
        tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
        names = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
        self.assertEqual(sorted({n for n in names if names.count(n) > 1}), [])

    def test_a_report_that_names_the_script_is_no_call(self):
        heredoc = _bash(
            "h",
            "cat > ~/.claude/retro/reports/s.md <<'EOF'\n"
            "Phase 4: skipped - opened skills by path instead of "
            + BACKTICK
            + "find-org-skills.py"
            + BACKTICK
            + "\nEOF",
        )
        unquoted = _bash(
            "u",
            "cat > /tmp/r.md <<EOF\n"
            + BACKTICK
            + SCRIPTS
            + "/find-org-skills.py"
            + BACKTICK
            + " was not run\nEOF",
        )
        echo = _bash(
            "e",
            'echo "Phase 4: skipped (find-org-skills.py not run)" '
            ">> ~/.claude/retro/reports/s.md",
        )
        write = _call(
            "w",
            {
                "code": "await write('/home/u/r.md', "
                + BACKTICK
                + "find-org-skills.py was not run\n"
                + BACKTICK
                + ");"
            },
            name="REPL",
        )
        for name, part in (
            ("heredoc", heredoc),
            ("unquoted", unquoted),
            ("echo", echo),
            ("write", write),
        ):
            with self.subTest(name=name):
                findings = _findings(self._without_phase_4(part))
                self.assertEqual(_missing(findings), ["find-org-skills.py"])

    def test_a_tool_that_only_reads_the_script_is_no_call(self):
        for command in (
            f"uv run ruff check {SCRIPTS}/find-org-skills.py",
            f"uv run python -m py_compile {SCRIPTS}/find-org-skills.py",
            "find-org-skills.py --help",
        ):
            with self.subTest(command=command):
                findings = _findings(self._without_phase_4(_bash("t", command)))
                self.assertEqual(_missing(findings), ["find-org-skills.py"])

    def test_wrapper_forms_of_a_call_count(self):
        for command in (
            f'"$PY" {SCRIPTS}/find-org-skills.py',
            f'timeout 60 "$PY" {SCRIPTS}/find-org-skills.py',
            f"env -u VIRTUAL_ENV python3 -I {SCRIPTS}/find-org-skills.py",
            f"bash -c 'uv run {SCRIPTS}/find-org-skills.py'",
            f"cd /r && PY=x {UV}{SCRIPTS}/find-org-skills.py | jq .",
        ):
            with self.subTest(command=command):
                findings = _findings(self._without_phase_4(_bash("t", command)))
                self.assertEqual(_missing(findings), [])

    def test_a_spotlight_needs_no_review_collector(self):
        events = (
            [_command('"the assistant kept using npm"')]
            + PHASE_2B
            + PHASE_4
            + PHASE_4B
            + [_text("B21: none")]
        )
        self.assertEqual(_missing(_findings(events)), [])

    def test_a_codex_catalogue_call_covers_phase_2b(self):
        codex = _script("c", "find-org-skills.py", "--host codex")
        events = (
            [_command()] + PHASE_1 + PHASE_1B + codex + PHASE_4B + [_text("B21: none")]
        )
        self.assertEqual(_missing(_findings(events)), [])

    def test_a_bold_label_before_the_colon_counts(self):
        events = [_command()] + SWEEP_CALLS + [_text("- **B21**: none")]
        self.assertFalse(_b21(_findings(events)))

    def test_a_b21_label_with_a_parenthetical_counts(self):
        for line in (
            "**B21 (documentation):** none",
            "B21 (Dokumentation): keine",
            "- **B21 (docs)**: none",
        ):
            with self.subTest(line=line):
                events = [_command()] + SWEEP_CALLS + [_text("Report\n" + line)]
                self.assertFalse(_b21(_findings(events)))

    def test_a_b21_heading_with_a_colon_counts(self):
        for report in (
            "## B21: knowledge that had to be dug out\n\n| Fact | Where a reader starts |\n|---|---|\n| X | Y |\n",
            "## B21: none",
            "### B21 (documentation): keine",
        ):
            with self.subTest(report=report):
                events = [_command()] + SWEEP_CALLS + [_text(report)]
                self.assertFalse(_b21(_findings(events)))

    def test_a_b21_label_before_a_table_counts(self):
        report = "**B21:**\n\n| Fakt | Quelle |\n|---|---|\n| X | Y |\n"
        events = [_command()] + SWEEP_CALLS + [_text(report)]
        self.assertFalse(_b21(_findings(events)))

    def test_a_labelled_b21_table_without_a_colon_counts(self):
        # Labels and headers as real German and English reports wrote them.
        table = "\n\n| Fakt | Startpunkt des Lesers | Gesucht in | Ergebnis |\n|---|---|---|---|\n| X | Y | Z | W |\n"
        for label in (
            "## B21 (Wissen, das ich mühsam herausfinden musste)",
            "**B21 (Wissen, das in einer Doku hätte stehen sollen)**",
            "**Dokumentation (B21)**",
            "## Documentation lookup (B21)",
            "## Dokumentations-Lookup (B21)",
            "**Dokumentation, Kategorie B21** (Wissen, das in der Team-Doku hätte stehen sollen):",
            "**B21, einzige gesuchte Information**",
        ):
            with self.subTest(label=label):
                events = [_command()] + SWEEP_CALLS + [_text(label + table)]
                self.assertFalse(_b21(_findings(events)))

    def test_b21_in_prose_before_a_table_does_not_count(self):
        table = "\n\n| Datei | Zeilen |\n|---|---|\n| a | 1 |\n"
        for report in (
            "Ein Fund (B21) zur Frage, ob der Workflow merged." + table,
            "**Phase 4c (Doku):** Ein Fund (B21) zur Frage." + table,
            "**Steering-Größen**" + table,
        ):
            with self.subTest(report=report):
                events = [_command()] + SWEEP_CALLS + [_text(report)]
                self.assertTrue(_b21(_findings(events)))

    def test_a_link_target_in_a_heading_is_no_label(self):
        table = "\n\n| Fakt | Startpunkt |\n|---|---|\n| X | Y |\n"
        for label in (
            "## [Documentation](#B21)",
            '## [Docs](https://x.example/ "B21")',
        ):
            with self.subTest(label=label):
                events = [_command()] + SWEEP_CALLS + [_text(label + table)]
                self.assertTrue(_b21(_findings(events)))

    def test_nested_bold_in_a_label_keeps_the_label_whole(self):
        table = "\n\n| Fakt | Startpunkt |\n|---|---|\n| X | Y |\n"
        events = (
            [_command()]
            + SWEEP_CALLS
            + [_text("**Documentation __lookup__ (B21)**" + table)]
        )
        self.assertFalse(_b21(_findings(events)))

    def test_a_labelled_table_written_by_shell_or_code_mode_counts(self):
        table = "\n\n| Fakt | Startpunkt |\n|---|---|\n| X | Y |\n"
        heredoc = _bash(
            "h",
            "cat > ~/.claude/retro/reports/s.md <<'EOF'\n"
            "**Dokumentation (B21)**" + table + "EOF",
        )
        write = _call(
            "w",
            {
                "code": "await write('/home/u/.claude/retro/reports/s-1.md', "
                "'**Dokumentation (B21)**" + table.replace("\n", "\\n") + "');"
            },
            name="REPL",
        )
        for name, part in (("heredoc", heredoc), ("write", write)):
            with self.subTest(name=name):
                events = [_command()] + SWEEP_CALLS + part + [_text("Report written.")]
                self.assertFalse(_b21(_findings(events)))

    def test_a_label_written_to_another_file_does_not_count(self):
        table = "\\n\\n| Fakt | Startpunkt |\\n|---|---|\\n| X | Y |\\n"
        write = _call(
            "w",
            {
                "code": "await write('/home/u/notes.md', '**Dokumentation (B21)**"
                + table
                + "'); await write('/home/u/.claude/retro/reports/s.md', 'Report');"
            },
            name="REPL",
        )
        events = [_command()] + SWEEP_CALLS + write + [_text("Report written.")]
        self.assertTrue(_b21(_findings(events)))

    def test_a_code_mode_report_write_with_escaped_newlines_counts(self):
        write = _call(
            "w",
            {
                "code": "await write('/home/u/.claude/retro/reports/s-1.md', "
                "'# Report\\n\\nB21: none\\n');"
            },
            name="REPL",
        )
        events = [_command()] + SWEEP_CALLS + write + [_text("Report written.")]
        self.assertFalse(_b21(_findings(events)))


if __name__ == "__main__":
    unittest.main()
