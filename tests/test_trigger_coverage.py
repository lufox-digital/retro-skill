# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""Phase 2b (B15) reads the whole skill catalogue, not only installed skills.

Phase 2b listed installed skills only, through find-installed-skills.sh. A
skill that should have triggered but was not installed was invisible to it:
in one catalogue 356 of 520 skills across 9 marketplaces were not installed.
The phase now also reads find-org-skills.py and names such a skill as its own
outcome, an install recommendation, beside the description miss of an
installed skill (ADR-018). It may search the catalogue by the session's topics
instead of reading every description, and says so in the report (ADR-023).
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL = REPO_ROOT / "skills" / "retro"
COMMAND = REPO_ROOT / "commands" / "retro.md"
CATALOG = SKILL / "references" / "friction-catalog.md"
ROUTING = SKILL / "references" / "classification-heuristic.md"

# The fields of a find-org-skills.py entry that the Phase 2b section reads.
FIELDS = (
    "installed",
    "owned",
    "plugin",
    "marketplace",
    "description_source",
    "repo_url",
)
# The fields the topic search reads; the section names them in one list.
SEARCHED = ("name", "skill", "description", "catalogue_description", "category")
REPORT_LINE = (
    "Phase 2b (trigger coverage): nothing — <r> of <n> descriptions read "
    "(<i> installed, <c> catalogue-only); topics searched: <topics>"
)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def phase_2b(command: str) -> str:
    """The text of `## Phase 2b` up to the next level-2 heading."""
    match = re.search(r"(?ms)^## Phase 2b\b.*?(?=^## )", command)
    assert match, "commands/retro.md has no '## Phase 2b' section"
    return match.group(0)


def b15_row(path: Path) -> str:
    match = re.search(r"(?m)^\| \**B15\b.*$", read(path))
    assert match, f"{path.name} has no B15 row"
    return match.group(0)


def load_find_org_skills():
    path = SKILL / "scripts" / "find-org-skills.py"
    spec = importlib.util.spec_from_file_location("find_org_skills", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TriggerCoverageReadsTheCatalogue(unittest.TestCase):
    def setUp(self):
        self.section = phase_2b(read(COMMAND))

    def test_both_inventories_are_listed(self):
        self.assertIn("scripts/find-org-skills.py", self.section)
        # Skills outside any marketplace (~/.claude/skills, a project's
        # .claude/skills) are in the installed-only scan alone.
        self.assertIn("scripts/find-installed-skills.sh", self.section)
        # Without --project the scan reads no project .claude/skills.
        self.assertIn("find-installed-skills.sh --project", self.section)

    def test_a_skill_not_offered_to_the_model_is_its_own_outcome(self):
        # `installed` says the plugin is on disk; the session's skill list says
        # whether the model could use it. A plugin that no settings file names
        # is disabled too, so the settings files do not decide.
        self.assertIn("names without its description", self.section)
        flat = " ".join(self.section.split())
        self.assertIn("was not missed for its description: no `skill-update`", flat)
        self.assertIn("user-only by design: no line", flat)
        self.assertIn("retro does not materialize it", flat)
        self.assertIn("claude plugin install <plugin>@<marketplace>", flat)
        self.assertIn("Retro does not name the cause", self.section)
        self.assertIn("disable-model-invocation", self.section)
        self.assertIn("each audited session's own listing", self.section)

    def test_the_report_counts_are_defined(self):
        flat = " ".join(self.section.split())
        self.assertIn("counts each installed skill once", flat)
        self.assertIn("`<c>` counts the entries with `installed: false`", flat)
        self.assertIn("`<n>` is their sum", flat)

    def test_not_installed_is_its_own_outcome(self):
        self.assertIn("should have triggered, not installed", self.section.lower())
        self.assertRegex(self.section, r"[Rr]ecommend installing it")
        # The description miss of an installed skill stays a skill-update.
        self.assertRegex(self.section, r"`skill-update` to that description")

    def test_catalogue_text_is_flagged(self):
        self.assertIn('`description_source: "catalogue"`', self.section)

    def test_report_line_splits_the_count(self):
        self.assertIn(REPORT_LINE, self.section)

    def test_the_fields_named_exist_in_the_script_output(self):
        for field in FIELDS:
            self.assertRegex(self.section, rf"`{field}[`:]")
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        plugins = home / "plugins"
        manifest = plugins / "marketplaces" / "mp" / ".claude-plugin"
        manifest.mkdir(parents=True)
        (manifest / "marketplace.json").write_text(
            json.dumps(
                {
                    "name": "mp",
                    "plugins": [
                        {
                            "name": "absent",
                            "description": "Absent skill",
                            "source": {"source": "github", "repo": "org/absent"},
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        (plugins / "known_marketplaces.json").write_text(
            json.dumps({"mp": {"installLocation": str(manifest.parent)}}),
            encoding="utf-8",
        )
        (entry,) = load_find_org_skills().collect(home)
        self.assertFalse(entry["installed"])
        self.assertEqual(entry["description_source"], "catalogue")
        self.assertEqual((entry["plugin"], entry["marketplace"]), ("absent", "mp"))
        for field in (*FIELDS, *SEARCHED):
            self.assertIn(field, entry)

    def test_a_topic_search_may_replace_reading_every_description(self):
        flat = " ".join(self.section.split())
        self.assertIn("allowed and not required", flat)
        # A search cannot find a description that lacks the words, so the
        # skills the runner can patch are read in full. An unknown owner
        # (`null`, without gh or glab) counts as one the runner may be.
        self.assertIn("`installed: true` whose `owned` is not `false`", flat)
        self.assertIn("a search for those words cannot find it", flat)
        for field in SEARCHED:
            self.assertIn(f"`{field}`", self.section)

    def test_the_report_says_what_was_not_read(self):
        flat = " ".join(self.section.split())
        self.assertIn("`<r>` counts the descriptions you read", flat)
        self.assertIn("marked `(no hit)`", flat)
        self.assertIn("With a miss, the report states the same counts", flat)

    def test_the_catalog_and_routing_rows_agree(self):
        catalog = b15_row(CATALOG)
        self.assertIn("find-org-skills.py", catalog)
        self.assertIn("not installed", catalog)
        self.assertIn("recommend installing it", b15_row(ROUTING))
        for row in (catalog, b15_row(ROUTING)):
            self.assertIn("no description change", row)
            self.assertIn("without its description", row)
            self.assertIn("disable-model-invocation", row)

    def test_phase_4_reuses_the_phase_2b_catalogue(self):
        match = re.search(r"(?ms)^## Phase 4:.*?(?=^## )", read(COMMAND))
        if match is None:
            self.fail("commands/retro.md has no Phase 4 section")
        phase4 = " ".join(match.group(0).split())
        self.assertIn("When Phase 2b of this run already called", phase4)
        self.assertIn("Modes that skip Phase 2b", phase4)
        flat_workflow = " ".join(read(SKILL / "references" / "workflow.md").split())
        self.assertIn("call of Phase 2b in the same run is that call", flat_workflow)
        self.assertIn(
            "the Phase 2b call of the same run counts", read(SKILL / "SKILL.md")
        )

    def test_no_closing_word_installs_a_skill(self):
        flat_workflow = " ".join(read(SKILL / "references" / "workflow.md").split())
        self.assertIn(
            "proposal whose destination reads `install (user)`", flat_workflow
        )
        self.assertIn(
            "is a **no action** line whose text is what the listing", flat_workflow
        )
        self.assertIn(
            "unless its own frontmatter sets `disable-model-invocation: true`",
            flat_workflow,
        )
        flat_command = " ".join(read(COMMAND).split())
        self.assertIn("That listing, not the current `installed` field", flat_command)
        self.assertIn("so no word carries it out", flat_workflow)


if __name__ == "__main__":
    unittest.main()
