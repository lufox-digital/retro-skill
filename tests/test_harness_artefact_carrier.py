# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""A harness-artefact proposal names where the artefact lives.

Past retro runs materialized most harness-artefact proposals as hooks in the
user's personal configuration, where they reach one user. The routing
references state that a shared carrier comes first (the owning skill's plugin,
or the CI or pre-commit configuration of the guarded repository), that a
personal hook needs one of two stated reasons, and Phase 7 of the command,
which is what `/retro` loads, asks for the carrier and its audience (ADR-020).
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
REFERENCES = REPO_ROOT / "skills" / "retro" / "references"
TAXONOMY = REFERENCES / "destination-taxonomy.md"
HEURISTIC = REFERENCES / "classification-heuristic.md"
COMMAND = REPO_ROOT / "commands" / "retro.md"

PERSONAL = re.compile(r"~/\.claude/(?:hooks|settings\.json)")


def section(text: str, heading: str) -> str:
    """The section under `heading` up to the next heading of its level or above."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(heading))
    level = len(heading) - len(heading.lstrip("#"))
    end = len(lines)
    for i in range(start + 1, len(lines)):
        match = re.match(r"^(#+) ", lines[i])
        if match and len(match[1]) <= level:
            end = i
            break
    return "\n".join(lines[start:end])


def blocks(text: str) -> list[str]:
    """Paragraphs and list items, each joined onto one line."""
    out: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        for item in re.split(r"\n(?=- )", para):
            out.append(" ".join(item.split()))
    return out


class TaxonomyNamesTheCarrier(unittest.TestCase):
    def setUp(self) -> None:
        self.text = section(
            TAXONOMY.read_text(encoding="utf-8"), "### 6. `harness-artefact`"
        )

    def test_shared_carriers_come_first(self) -> None:
        rule = [b for b in blocks(self.text) if b.startswith("**Carrier")]
        self.assertEqual(len(rule), 1, "section 6 has no '**Carrier' rule")
        start = self.text.index("**Carrier")
        # The rule paragraph and its bullet list, not the paragraphs after it.
        end = self.text.index("\n\n", self.text.index("\n\n", start) + 2)
        carrier = self.text[start:end]
        flat = " ".join(carrier.split())
        self.assertIn("Prefer a carrier the team shares", flat)
        self.assertIn("hooks/hooks.json", carrier)
        self.assertIn("pre-commit", carrier)
        self.assertIn("CI", carrier)

    def test_personal_hook_only_with_a_stated_reason(self) -> None:
        personal = [b for b in blocks(self.text) if PERSONAL.search(b)]
        self.assertTrue(
            personal, "section 6 no longer names the personal configuration"
        )
        for block in personal:
            with self.subTest(block=block[:80]):
                self.assertTrue(
                    "own preference" in block and "no shared carrier" in block,
                    "a mention of the personal configuration without the two conditions",
                )

    def test_proposal_names_carrier_and_audience(self) -> None:
        self.assertRegex(self.text, r"names its carrier and its\s+audience")


class HeuristicPointsToTheCarrier(unittest.TestCase):
    def test_axis_one_names_the_plugin_carrier(self) -> None:
        axis = section(
            HEURISTIC.read_text(encoding="utf-8"),
            "### Axis 1 — purpose before enforcement",
        )
        flat = " ".join(axis.split())
        self.assertIn("owning skill's plugin", flat)
        self.assertIn("its preferred carrier", flat)
        self.assertIn('(`destination-taxonomy.md`, "Carrier")', flat)

    def test_patch_workflow_verifies_a_plugin_hook_in_the_skill(self) -> None:
        text = (REFERENCES / "patch-workflow.md").read_text(encoding="utf-8")
        harness = section(
            text, "## Harness artefacts — target repo or the owning skill's plugin"
        )
        flat = " ".join(harness.split())
        self.assertIn("plugin-hooks.md", flat)
        self.assertIn("parity does not apply", flat)
        # Target selection: a plugin hook goes to the skill's source repository.
        self.assertIn("its target is that skill's source repository", flat)

    def test_a_plugin_hook_needs_no_second_half(self) -> None:
        text = (REFERENCES / "destination-taxonomy.md").read_text(encoding="utf-8")
        self.assertIn("plugin has no second half", " ".join(text.split()))


class PhaseSevenAsksForTheCarrier(unittest.TestCase):
    def test_harness_artefact_proposal_fields(self) -> None:
        phase = " ".join(
            section(COMMAND.read_text(encoding="utf-8"), "## Phase 7").split()
        )
        self.assertRegex(
            phase,
            r"For \*\*harness-artefact\*\* proposals, also name the \*\*Carrier\*\*",
        )
        self.assertIn("**Audience**", phase)
        # The shared carriers come first in the list Phase 7 offers.
        self.assertIn("the owning skill's plugin", phase)
        self.assertIn("any file or setting of the guarded repository", phase)
        # Both reasons for a personal carrier, as destination-taxonomy.md states.
        self.assertIn("own preference", phase)
        self.assertIn("no shared carrier", phase)


if __name__ == "__main__":
    unittest.main()
