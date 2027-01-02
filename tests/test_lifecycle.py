#!/usr/bin/env -S uv run --script
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Regression tests for local lifecycle contracts."""

import json
import runpy
import tempfile
import unittest
from pathlib import Path


def load(name):
    return runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "skills/retro/scripts" / name)
    )


class LifecycleTests(unittest.TestCase):
    def test_revision_and_duplicate(self):
        import argparse

        transition = load("improvement.py")["transition"]
        data = {"history": [{"state": "inconclusive"}], "id": "IMP"}
        with self.assertRaisesRegex(ValueError, "evidence"):
            transition(data, argparse.Namespace(state="duplicate", evidence=" "))
        self.assertNotIn("observations", data)
        transition(data, argparse.Namespace(state="proposed", evidence="patch-2"))
        self.assertEqual(data["status"], "proposed")

    def test_old_validator(self):
        import argparse
        from unittest.mock import patch

        verify = load("improvement.py")["verify_suite"]
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict("os.environ", LUFOX_SKILL_REPO=tmp),
        ):
            script = Path(tmp) / "skills/skill-repo/scripts/validate-agent-evidence.py"
            script.parent.mkdir(parents=True)
            script.write_text("# Old validator")
            args = argparse.Namespace(suite=script, repo=Path(tmp))
            with self.assertRaisesRegex(TypeError, "update skill-repo"):
                verify({"finding": {}}, args, [], {})

    def test_outcome(self):
        import argparse

        transition = load("improvement.py")["transition"]
        data = {
            "history": [
                {"state": "integrated", "at": 0, "validation": {"head": "rev"}},
                {"state": "observing"},
            ],
            "id": "IMP",
        }
        with tempfile.TemporaryDirectory() as path:
            outcome = Path(path) / "outcome"
            event = {
                "eligible": True,
                "available": True,
                "applied": True,
                "recurred": False,
                "regression": False,
                "environment": "wsl",
                "model": "model",
                "cost_delta": -1,
                "benefit": True,
            }
            outcome.write_text(
                json.dumps(
                    {
                        "head": "rev",
                        "candidate": "IMP",
                        "result": "effective",
                        "at": 1,
                        "measurement": "one fewer retry",
                        "opportunities": [
                            event,
                            dict(event, available=False, applied=False),
                            dict(event, applied=False),
                        ],
                    }
                )
            )
            result = transition(
                data,
                argparse.Namespace(
                    state="effective", outcome=outcome, evidence="report"
                ),
            )
            self.assertEqual(result["comparison"]["ignored"], 1)
            self.assertEqual(result["comparison"]["unavailable"], 1)
            self.assertEqual(result["comparison"]["causality"], "unproven")

    def test_synthetic_retry(self):
        events = [
            {
                "at": t,
                "mode": m,
                "stage": "test",
                "head": "a",
                "harness": "h",
                "recovered": False,
                "signal": "check",
                "key": "test",
                "result": r,
            }
            for t, m, r in [
                (0, "active", None),
                (2, "wait-ci", "failed"),
                (5, "active", None),
                (9, "done", "successful"),
            ]
        ]
        result = load("execution_metrics.py")["summarize"](
            {"events": events, "snapshot": {"harness": "h"}}
        )
        self.assertEqual(result["wall"], 9)
        self.assertEqual(result["seconds"], {"active": 6, "wait-ci": 3})
        self.assertEqual(result["investigate"], {})


if __name__ == "__main__":
    unittest.main()
