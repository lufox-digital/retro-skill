# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""A logging `uv` for the shell-script tests (skill-repo-skill#518, CWE-427).

`uv run` without an interpreter path takes the .venv of the working directory
or a parent, or the one VIRTUAL_ENV names, and runs its interpreter. The
scripts must find a system interpreter first and hand its path to `uv run`.
The fake `uv` records each call (arguments and whether VIRTUAL_ENV or
CONDA_PREFIX were set) and then runs the real uv, so the scripts still work.
"""

from __future__ import annotations

import shlex
import shutil
import sys
from pathlib import Path

# One record per call: "<VIRTUAL_ENV set>|<CONDA_PREFIX set>|" and the
# arguments, each ended by \x1f; records are ended by \x1e, because the
# arguments can hold newlines (Python source given to `python -c`).
FAKE_UV = """\
#!/bin/sh
{
  printf '%s|%s|' "${VIRTUAL_ENV+set}" "${CONDA_PREFIX+set}"
  printf '%s\\037' "$@"
  printf '\\036'
} >> "$UV_LOG"
# With FAKE_UV_PYTHON set, `uv python find` answers with that interpreter.
if [ -n "${FAKE_UV_PYTHON:-}" ] && [ "$1" = python ] && [ "$2" = find ]; then
  printf '%s\\n' "$FAKE_UV_PYTHON"
  exit 0
fi
exec "$REAL_UV" "$@"
"""


# The interpreter `uv python find` names with `interpreter=True`: it logs its
# arguments in the format above and runs the interpreter of the test run.
WRAPPER = """\
#!/bin/sh
{{
  printf '%s\\037' "$@"
  printf '\\036'
}} >> {log}
exec {python} "$@"
"""


def install(bin_dir: Path, *, interpreter: bool = False) -> dict[str, str]:
    """Write the fake `uv` into `bin_dir`; return the variables it needs,
    with decoy VIRTUAL_ENV and CONDA_PREFIX values the scripts must drop.
    With `interpreter`, `uv python find` answers with a logging wrapper
    (see `interpreter_calls`) instead of asking the real uv."""
    real = shutil.which("uv")
    if real is None:
        raise RuntimeError("uv is not on PATH")
    bin_dir.mkdir(parents=True, exist_ok=True)
    fake = bin_dir / "uv"
    fake.write_text(FAKE_UV, encoding="utf-8")
    fake.chmod(0o755)
    log = bin_dir / "uv.log"
    log.unlink(missing_ok=True)
    decoy = bin_dir / "decoy-venv"
    env = {
        "REAL_UV": real,
        "UV_LOG": str(log),
        "VIRTUAL_ENV": str(decoy),
        "CONDA_PREFIX": str(decoy),
    }
    if interpreter:
        # In a directory of its own, never on PATH, and under a name no script
        # calls: only the path `uv python find` returns reaches it.
        wrapper_dir = bin_dir / "interpreter"
        wrapper_dir.mkdir(exist_ok=True)
        wrapper = wrapper_dir / "logging-interpreter"
        py_log = wrapper_dir / "interpreter.log"
        py_log.unlink(missing_ok=True)
        wrapper.write_text(
            WRAPPER.format(
                log=shlex.quote(str(py_log)), python=shlex.quote(sys.executable)
            ),
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
        env["FAKE_UV_PYTHON"] = str(wrapper)
    return env


def interpreter_calls(bin_dir: Path) -> list[list[str]]:
    """The arguments of each run of the wrapper `install(interpreter=True)`
    wrote. uv runs it too, to query it, so count calls by their content."""
    log = bin_dir / "interpreter" / "interpreter.log"
    if not log.exists():
        return []
    return [
        record.split("\x1f")[:-1]
        for record in log.read_text(encoding="utf-8").split("\x1e")[:-1]
    ]


def calls(bin_dir: Path) -> list[tuple[str, list[str]]]:
    """Each logged call as (the environment flags, the arguments)."""
    log = bin_dir / "uv.log"
    if not log.exists():
        return []
    found = []
    for record in log.read_text(encoding="utf-8").split("\x1e")[:-1]:
        venv, conda, rest = record.split("|", 2)
        found.append((venv + conda, rest.split("\x1f")[:-1]))
    return found


def unsafe(bin_dir: Path) -> list[str]:
    """The calls that could run a foreign interpreter. Two shapes pass:
    `python find --system ...` and `run --python <absolute path> <x.py> ...`,
    each without VIRTUAL_ENV or CONDA_PREFIX in its environment."""
    bad = []
    for env, args in calls(bin_dir):
        shown = " ".join(args)[:120]
        if env:
            bad.append(f"VIRTUAL_ENV/CONDA_PREFIX set: uv {shown}")
        if args[:2] == ["python", "find"]:
            if "--system" not in args:
                bad.append(f"python find without --system: uv {shown}")
        elif args[:1] == ["run"]:
            python = args[2] if len(args) > 2 and args[1] == "--python" else ""
            script = args[3] if len(args) > 3 else ""
            if not (Path(python).is_absolute() and Path(python).is_file()):
                bad.append(f"run without --python <interpreter path>: uv {shown}")
            elif not script.endswith(".py"):
                bad.append(f"run of something other than a script: uv {shown}")
        else:
            bad.append(f"unexpected uv call: uv {shown}")
    return bad
