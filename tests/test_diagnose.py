"""Failure classification and lesson append."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools import diagnose
from tools.diagnose import load_taxonomy
from tools.io import read_jsonl
from tools.schema import validate_classification, validate_lesson
from tests.support import ROOT


class DiagnoseTests(unittest.TestCase):
    def test_taxonomy_covers_the_starter_categories(self) -> None:
        taxonomy = load_taxonomy(ROOT / "library" / "taxonomy.json")
        self.assertEqual(set(taxonomy["sides"]), {"model", "harness"})
        self.assertEqual(
            set(taxonomy["categories"]),
            {"context", "memory", "tool_guidance", "subagent", "grader", "environment"},
        )

    def test_appends_classification_and_lesson(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            classifications = Path(tmp) / "classifications.jsonl"
            lessons = Path(tmp) / "lessons.jsonl"
            code = diagnose.main(
                [
                    "--attempt-id",
                    "attempt-1",
                    "--task-id",
                    "starter",
                    "--side",
                    "harness",
                    "--category",
                    "tool_guidance",
                    "--summary",
                    "The tool note never mentioned record_run.",
                    "--evidence",
                    "The agent stopped without a run record.",
                    "--cue",
                    "An attempt ends without a file under runs/.",
                    "--lesson",
                    "Record the attempt with record_run.py before starting another hypothesis.",
                    "--outcome",
                    "helped",
                    "--classifications",
                    str(classifications),
                    "--lessons",
                    str(lessons),
                    "--root",
                    str(ROOT),
                ]
            )
            self.assertEqual(code, 0)
            stored = read_jsonl(classifications)
            learned = read_jsonl(lessons)
            self.assertEqual(len(stored), 1)
            self.assertEqual(len(learned), 1)
            self.assertEqual(
                validate_classification(
                    stored[0],
                    sides={"model", "harness"},
                    categories={"tool_guidance"},
                ),
                [],
            )
            self.assertEqual(validate_lesson(learned[0]), [])
            self.assertEqual(learned[0]["cue"].split()[0], "An")
            self.assertEqual(learned[0]["outcome"], "helped")

    def test_unknown_category_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            classifications = Path(tmp) / "classifications.jsonl"
            code = diagnose.main(
                [
                    "--attempt-id",
                    "attempt-1",
                    "--task-id",
                    "starter",
                    "--side",
                    "model",
                    "--category",
                    "peer",
                    "--summary",
                    "Not in this taxonomy.",
                    "--classifications",
                    str(classifications),
                    "--root",
                    str(ROOT),
                ]
            )
            self.assertEqual(code, 2)
            self.assertFalse(classifications.exists())

    def test_partial_lesson_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            classifications = Path(tmp) / "classifications.jsonl"
            lessons = Path(tmp) / "lessons.jsonl"
            code = diagnose.main(
                [
                    "--attempt-id",
                    "attempt-1",
                    "--task-id",
                    "starter",
                    "--side",
                    "model",
                    "--category",
                    "context",
                    "--summary",
                    "The contract was in the prompt and was ignored.",
                    "--cue",
                    "Only a cue was provided.",
                    "--classifications",
                    str(classifications),
                    "--lessons",
                    str(lessons),
                    "--root",
                    str(ROOT),
                ]
            )
            self.assertEqual(code, 2)
            self.assertFalse(classifications.exists())
            self.assertFalse(lessons.exists())

    def test_lesson_only_appends_a_win_without_a_classification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            classifications = Path(tmp) / "classifications.jsonl"
            lessons = Path(tmp) / "lessons.jsonl"
            code = diagnose.main(
                [
                    "--lesson-only",
                    "--task-id",
                    "starter",
                    "--cue",
                    "A passing attempt got faster by deleting a branch.",
                    "--lesson",
                    "Record the simplification as a lesson without inventing a failure.",
                    "--outcome",
                    "helped",
                    "--evidence",
                    "attempt-win checks passed and the diff was smaller.",
                    "--classifications",
                    str(classifications),
                    "--lessons",
                    str(lessons),
                    "--taxonomy",
                    str(Path(tmp) / "missing-taxonomy.json"),
                    "--root",
                    str(ROOT),
                ]
            )
            self.assertEqual(code, 0)
            self.assertFalse(classifications.exists())
            learned = read_jsonl(lessons)
            self.assertEqual(len(learned), 1)
            self.assertEqual(validate_lesson(learned[0]), [])
            self.assertEqual(learned[0]["outcome"], "helped")
            self.assertEqual(learned[0]["task_id"], "starter")

    def test_lesson_only_rejects_a_partial_lesson(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            classifications = Path(tmp) / "classifications.jsonl"
            lessons = Path(tmp) / "lessons.jsonl"
            code = diagnose.main(
                [
                    "--lesson-only",
                    "--task-id",
                    "starter",
                    "--cue",
                    "Only a cue.",
                    "--classifications",
                    str(classifications),
                    "--lessons",
                    str(lessons),
                    "--root",
                    str(ROOT),
                ]
            )
            self.assertEqual(code, 2)
            self.assertFalse(classifications.exists())
            self.assertFalse(lessons.exists())

    def test_starter_lesson_matches_the_schema(self) -> None:
        rows = read_jsonl(ROOT / "library" / "lessons" / "lessons.jsonl")
        self.assertEqual(len(rows), 1)
        self.assertEqual(validate_lesson(rows[0]), [])
        self.assertEqual(set(rows[0]), {"cue", "lesson", "evidence", "task_id", "outcome"})


if __name__ == "__main__":
    unittest.main()
