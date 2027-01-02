#!/usr/bin/env -S uv run --script
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Persist one local improvement history. Never installs or merges changes."""

import argparse
import fcntl
import json
import os
import runpy
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utf8_stdio import use_utf8_output

NEXT = {
    "new": ["observed"],
    "observed": ["triaged"],
    "triaged": ["rejected", "consolidated", "proposed"],
    "proposed": ["validating"],
    "validating": ["blocked", "proposed", "validated"],
    "blocked": ["validating", "proposed"],
    "validated": ["integrated", "proposed"],
    "integrated": ["observing"],
    "observing": ["effective", "inconclusive", "regressed"],
    "inconclusive": ["observing", "proposed"],
    "regressed": ["proposed"],
    "effective": ["retired", "regressed"],
}


def transition(data, args):
    history = data["history"]
    prev = history[-1]["state"] if history else "new"
    if not args.evidence.strip():
        raise ValueError("evidence reference required")
    if args.state == "duplicate" and prev != "new":
        data.setdefault("observations", []).append(args.evidence)
        return {"linked": data["id"]}
    if args.state not in NEXT.get(prev, []):
        raise ValueError(f"{prev} cannot become {args.state}")
    entry = {"state": args.state, "evidence": args.evidence, "at": time.time()}
    if args.state in ("validated", "integrated"):
        verify_suite(data, args, history, entry)
    if args.state in ("effective", "regressed", "inconclusive"):
        assess(data, args, history, entry)
    data["status"] = args.state
    history.append(entry)
    return entry


def verify_suite(data, args, history, entry):
    targets = data["finding"].get("targets", [])
    if len(targets) > 1:
        raise ValueError("use linked per-repository candidates for validation")
    if not (args.suite and args.repo and os.environ.get("LUFOX_SKILL_REPO")):
        raise ValueError("supply suite, repository and trusted validator")
    validator = (
        Path(os.environ["LUFOX_SKILL_REPO"]).resolve(strict=True)
        / "skills/skill-repo/scripts/validate-agent-evidence.py"
    )
    if not validator.is_absolute() or validator.is_symlink():
        raise ValueError("invalid trusted validator")
    suite = args.suite.resolve(strict=True)
    evaluate = runpy.run_path(str(validator)).get("suite_result")
    if not callable(evaluate):
        raise TypeError("validator lacks suite_result, update skill-repo")
    result = evaluate(
        json.loads(suite.read_text(encoding="utf-8")),
        suite.parent,
        args.repo.resolve(strict=True),
    )
    if targets and targets[0]["baseline_revision"] != result["base"]:
        raise ValueError("baseline changed")
    if result["verdict"] != "pass" or result["candidate"] != data["id"]:
        raise ValueError("wrong candidate or failed evidence")
    if (
        args.state == "integrated"
        and history[-1]["validation"]["suite"] != result["suite"]
    ):
        raise ValueError("suite changed")
    entry["validation"] = {
        k: result[k]
        for k in (
            "tested",
            "harness",
            "head",
            "base",
            "suite",
            "patch",
            "original",
            "installed",
        )
    }


def assess(data, args, history, entry):
    if not args.outcome:
        raise ValueError("post-integration observation required")
    outcome = json.loads(args.outcome.read_text(encoding="utf-8"))
    integrated = next(e for e in reversed(history) if e["state"] == "integrated")
    if (
        outcome["head"] != integrated["validation"]["head"]
        or outcome["candidate"] != data["id"]
        or outcome["result"] != args.state
        or not integrated["at"] < outcome["at"] <= entry["at"]
        or not outcome["measurement"].strip()
    ):
        raise ValueError("unrelated or premature outcome")
    entry["outcome"] = outcome
    compare(args, outcome, entry)


def compare(args, outcome, entry):
    opportunities = [o for o in outcome["opportunities"] if o["eligible"] is True]
    applied = [
        o for o in opportunities if o["available"] is True and o["applied"] is True
    ]
    if not opportunities and args.state != "inconclusive":
        raise ValueError("no eligible opportunities")
    if args.state == "effective" and (
        not applied
        or not any(o["benefit"] is True for o in applied)
        or any(
            o["regression"] is not False or o["recurred"] is not False for o in applied
        )
    ):
        raise ValueError("benefit not demonstrated")
    if args.state == "regressed" and not any(
        o["regression"] is True for o in opportunities
    ):
        raise ValueError("no regression")
    entry["comparison"] = {
        "eligible": len(opportunities),
        "unavailable": sum(o["available"] is False for o in opportunities),
        "ignored": sum(
            o["available"] is True and o["applied"] is False for o in opportunities
        ),
        "applied": len(applied),
        "configurations": sorted(
            {(o["model"], o["environment"]) for o in opportunities}
        ),
        "cost_changes": [o["cost_delta"] for o in opportunities],
        "causality": "unproven",
    }


def load_candidate(path, args):
    if path.is_symlink():
        raise ValueError("invalid path")
    if path.exists():
        if path.stat().st_mode & 0o077:
            raise ValueError("private storage required")
        data = json.loads(path.read_text(encoding="utf-8"))
        if args.id and data["id"] != args.id:
            raise ValueError("wrong id")
    else:
        if not args.id:
            raise ValueError("supply --id")
        data = {
            "schema_version": 1,
            "id": args.id,
            "history": [],
            "finding": json.loads(args.finding.read_text(encoding="utf-8"))
            if args.finding
            else {},
        }
        if (
            data["finding"].get("targets")
            and len(data["finding"]["targets"]) > 1
            and not data["finding"].get("children")
        ):
            raise ValueError("link one child candidate per repository")
    return data


def private_file(path, root):
    resolved = path.resolve()
    if (
        not resolved.is_relative_to(root)
        or resolved.parent != root
        or path.is_symlink()
    ):
        raise ValueError("use private file under LUFOX_STATE_DIR")
    return resolved


def main():
    use_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("state")
    parser.add_argument("evidence")
    parser.add_argument("--id")
    parser.add_argument("--finding", type=Path)
    for option in ("repo", "suite", "outcome"):
        parser.add_argument("--" + option, type=Path)
    args = parser.parse_args()
    root = Path(
        os.environ.get("LUFOX_STATE_DIR", Path.home() / ".local/state/lufox")
    ).resolve(strict=True)
    path = private_file(args.file, root)
    if args.outcome:
        args.outcome = private_file(args.outcome, root)
    if args.finding:
        args.finding = private_file(args.finding, root)
    if path.parent.stat().st_mode & 0o077 or path.parent.stat().st_uid != os.getuid():
        raise ValueError("use a private directory")
    if any(
        (d / ".git").is_file() or (d / ".git" / "HEAD").is_file()
        for d in path.resolve().parents
    ):
        raise ValueError("keep private candidates outside source control")
    with os.fdopen(
        os.open(str(path) + ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600),
        "r+",
    ) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = load_candidate(path, args)
        entry = transition(data, args)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            out.write(json.dumps(data).encode())
            out.flush()
            os.fsync(out.fileno())
        os.replace(out.name, path)
        print(json.dumps(entry))


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        KeyError,
        OSError,
        TypeError,
    ) as exc:
        raise SystemExit(str(exc))
