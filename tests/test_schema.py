"""Schema validation for runs, lessons, and the harness manifest."""

from __future__ import annotations

import unittest

from tools.io import read_json
from tools.schema import validate_lesson, validate_run
from tests.support import ROOT, run_record


class SchemaTests(unittest.TestCase):
    def test_sample_run(self) -> None:
        sample = read_json(ROOT / "examples" / "sample_run.json")
        self.assertEqual(validate_run(sample), [])

    def test_rejects_loose_types(self) -> None:
        problems = validate_run(run_record(checks_passed=1, verdict="ship", timestamp="yesterday"))
        self.assertTrue(any("checks_passed" in problem for problem in problems))
        self.assertTrue(any("verdict" in problem for problem in problems))
        self.assertTrue(any("timestamp" in problem for problem in problems))

    def test_lesson_outcomes(self) -> None:
        lesson = {
            "cue": "A cue.",
            "lesson": "A lesson.",
            "evidence": "A run id.",
            "task_id": "starter",
            "outcome": "no_observed_effect",
        }
        self.assertEqual(validate_lesson(lesson), [])
        lesson["outcome"] = "maybe"
        self.assertTrue(validate_lesson(lesson))

    def test_harness_manifest_lists_eight_components_and_safeguards(self) -> None:
        text = (ROOT / "harness" / "harness.yaml").read_text(encoding="utf-8")
        for name in (
            "system_prompt:",
            "guardrails:",
            "memory:",
            "tool_guidance:",
            "subagents:",
            "skills:",
            "scripts:",
            "plugins:",
            "ANSWER_FREE",
            "EVIDENCE_BOUNDARY",
            "KEEP_BASE",
        ):
            self.assertIn(name, text)
        safeguards = (ROOT / "harness" / "safeguards.md").read_text(encoding="utf-8")
        for name in ("ANSWER_FREE", "EVIDENCE_BOUNDARY", "KEEP_BASE"):
            self.assertIn(name, safeguards)
        for relative in (
            "harness/system_prompt.md",
            "harness/guardrails.md",
            "harness/memory.md",
            "harness/tool_guidance.md",
            "harness/subagents.md",
            "harness/skills/ratchet/SKILL.md",
            "harness/scripts/README.md",
            "harness/plugins/README.md",
        ):
            self.assertTrue((ROOT / relative).is_file(), relative)


if __name__ == "__main__":
    unittest.main()
