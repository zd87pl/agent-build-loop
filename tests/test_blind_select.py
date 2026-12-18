"""Blind selection bundles hide harness identity."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools import blind_select
from tools.blind_select import build_bundle, label_for, redact_text
from tools.io import read_json
from tests.support import write_run


class BlindSelectTests(unittest.TestCase):
    def test_labels(self) -> None:
        self.assertEqual(label_for(0), "A")
        self.assertEqual(label_for(25), "Z")
        self.assertEqual(label_for(26), "AA")

    def test_redacts_harness_paths_and_names(self) -> None:
        text = redact_text(
            "edited harness/guardrails.md and harness.yaml plus tight-guardrails",
            ["tight-guardrails"],
        )
        self.assertNotIn("guardrails.md", text)
        self.assertNotIn("harness.yaml", text)
        self.assertNotIn("harness/", text)
        self.assertNotIn("tight-guardrails", text)
        self.assertIn("[harness-file]", text)

    def test_bundle_hides_identity_and_keeps_deliverables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = write_run(
                root,
                "one.json",
                {
                    "attempt_id": "attempt-redact-9",
                    "commit_sha": "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef",
                    "branch": "secret-branch",
                    "hypothesis": "HYPOTHESIS_SECRET tighten guardrails.md",
                    "harness_name": "tight-guardrails",
                    "checks_passed": False,
                    "check_output": "failed on harness/guardrails.md\n",
                    "diff": "diff --git a/harness/guardrails.md b/harness/guardrails.md\n+tight-guardrails\n",
                    "diff_stats": {
                        "files_changed": ["harness/system_prompt.md", "README.md"],
                        "insertions": 4,
                        "deletions": 0,
                    },
                    "verdict": "revert",
                    "task_id": "starter",
                },
            )
            second = write_run(
                root,
                "two.json",
                {
                    "attempt_id": "attempt-base-2",
                    "commit_sha": "cafebabecafebabecafebabecafebabecafebabe",
                    "branch": "base-branch",
                    "hypothesis": "Leave the base in place.",
                    "checks_passed": True,
                    "check_output": "checks passed\n",
                    "diff": "diff --git a/README.md b/README.md\n+base\n",
                    "diff_stats": {"files_changed": ["README.md"], "insertions": 1, "deletions": 0},
                    "verdict": "keep",
                    "task_id": "starter",
                },
            )
            out = root / "bundle.json"
            key = root / "key.json"
            code = blind_select.main(
                [
                    str(first),
                    str(second),
                    "--alias",
                    "tight-guardrails",
                    "--out",
                    str(out),
                    "--key-out",
                    str(key),
                    "--root",
                    str(root),
                ]
            )
            self.assertEqual(code, 0)
            bundle = read_json(out)
            self.assertEqual(bundle["safeguards"], ["ANSWER_FREE", "EVIDENCE_BOUNDARY", "KEEP_BASE"])
            self.assertIn("Keeping the base is allowed", bundle["instructions"])
            self.assertEqual([item["label"] for item in bundle["candidates"]], ["A", "B"])
            rendered = json.dumps(bundle["candidates"])
            for secret in (
                "attempt-redact-9",
                "attempt-base-2",
                "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef",
                "secret-branch",
                "HYPOTHESIS_SECRET",
                "guardrails.md",
                "tight-guardrails",
                "harness/",
            ):
                self.assertNotIn(secret, rendered)
            self.assertIn("[harness-file]", rendered)
            self.assertIn("README.md", rendered)
            self.assertIn("checks passed", rendered)
            mapping = read_json(key)["labels"]
            self.assertEqual(mapping["A"], "attempt-redact-9")
            self.assertEqual(mapping["B"], "attempt-base-2")

    def test_seed_is_deterministic_and_can_reorder(self) -> None:
        runs = [
            ("one", {"check_output": "alpha-output", "checks_passed": True, "diff": "", "diff_stats": {}}),
            ("two", {"check_output": "beta-output", "checks_passed": False, "diff": "", "diff_stats": {}}),
            ("three", {"check_output": "gamma-output", "checks_passed": True, "diff": "", "diff_stats": {}}),
        ]
        first, first_key = build_bundle(runs, seed=3, aliases=[])
        second, second_key = build_bundle(runs, seed=3, aliases=[])
        self.assertEqual(
            [item["check_output"] for item in first["candidates"]],
            [item["check_output"] for item in second["candidates"]],
        )
        self.assertEqual(first_key, second_key)
        ordered, ordered_key = build_bundle(runs, seed=None, aliases=[])
        self.assertEqual(ordered_key, {"A": "one", "B": "two", "C": "three"})
        self.assertEqual(len(first["candidates"]), 3)

    def test_one_candidate_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = write_run(Path(tmp), "only.json", {"attempt_id": "only-1"})
            code = blind_select.main([str(path)])
            self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
