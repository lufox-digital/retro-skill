# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
"""UTF-8 for what a script prints, whatever the locale of the machine.

A redirected stdout takes the locale's encoding, on Windows the ANSI code page
(cp1252), which holds neither `✓` nor most other non-ASCII text a transcript
quotes. The scripts' readers expect UTF-8.
"""

from __future__ import annotations

import sys


def use_utf8_output() -> None:
    """Switch stdout and stderr to UTF-8, also against PYTHONIOENCODING.

    Call it before the argument parser runs: --help prints the docstring. A lone
    surrogate, which UTF-8 cannot encode, is written as its `\\udXXX` escape;
    inside a JSON string that is the JSON escape. A stream without
    `reconfigure` (a StringIO in a test) is left as it is.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="backslashreplace")
