"""record_run.py writes a valid attempt lineage file."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from tools import record_run
from tools.io import read_json
from tools.record_run import parse_numstat
from tools.schema import validate_run
from tests.support import ROOT


class RecordRunTests(unittest.TestCase):
    def test_overrides_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code = record_run.main(
                [
                    "--hypothesis",
                    "Add a record",
                    "--verdict",
                    "keep",
                    "--checks-passed",
                    "--attempt-id",
                    "attempt-1",
                    "--commit",
                    "a" * 40,
                    "--branch",
                    "feature",
                    "--changed-file",
                    "README.md",
                    "--insertions",
                    "3",
                    "--deletions",
                    "1",
                    "--check-output",
                    "ok\n",
                    "--runs-dir",
                    tmp,
                    "--no-diff",
                    "--root",
                    str(ROOT),
                ]
            )
            self.assertEqual(code, 0)
            record = read_json(Path(tmp) / "attempt-1.json")
            self.assertEqual(validate_run(record), [])
            self.assertEqual(record["verdict"], "keep")
            self.assertTrue(record["checks_passed"])
            self.assertEqual(record["task_id"], "starter")
            self.assertEqual(record["diff_stats"]["files_changed"], ["README.md"])
            self.assertEqual(record["diff_stats"]["insertions"], 3)
            again = record_run.main(
                [
                    "--hypothesis",
                    "Add a record",
                    "--verdict",
                    "keep",
                    "--checks-passed",
                    "--attempt-id",
                    "attempt-1",
                    "--commit",
                    "a" * 40,
                    "--branch",
                    "feature",
                    "--changed-file",
                    "README.md",
                    "--insertions",
                    "3",
                    "--deletions",
                    "1",
                    "--runs-dir",
                    tmp,
                    "--no-diff",
                    "--root",
                    str(ROOT),
                ]
            )
            self.assertEqual(again, 2)

    def test_blank_hypothesis_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code = record_run.main(
                [
                    "--hypothesis",
                    "   ",
                    "--verdict",
                    "revert",
                    "--checks-failed",
                    "--task-id",
                    "starter",
                    "--attempt-id",
                    "attempt-blank",
                    "--commit",
                    "abc",
                    "--branch",
                    "feature",
                    "--changed-file",
                    "README.md",
                    "--insertions",
                    "0",
                    "--deletions",
                    "0",
                    "--runs-dir",
                    tmp,
                    "--no-diff",
                    "--root",
                    str(ROOT),
                ]
            )
            self.assertEqual(code, 2)
            self.assertFalse((Path(tmp) / "attempt-blank.json").exists())

    def test_git_identity_is_recorded(self) -> None:
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True).strip()
        with tempfile.TemporaryDirectory() as tmp:
            code = record_run.main(
                [
                    "--hypothesis",
                    "Read the current commit.",
                    "--verdict",
                    "revert",
                    "--checks-failed",
                    "--task-id",
                    "starter",
                    "--attempt-id",
                    "git-1",
                    "--changed-file",
                    "README.md",
                    "--insertions",
                    "1",
                    "--deletions",
                    "0",
                    "--no-diff",
                    "--runs-dir",
                    tmp,
                    "--root",
                    str(ROOT),
                ]
            )
            self.assertEqual(code, 0, "record_run should read git identity")
            record = read_json(Path(tmp) / "git-1.json")
            self.assertEqual(record["commit_sha"], sha)
            self.assertEqual(record["branch"], branch)

    def test_numstat_parser(self) -> None:
        files, insertions, deletions = parse_numstat("3\t1\tREADME.md\n-\t-\tbin.dat\n")
        self.assertEqual(files, ["README.md", "bin.dat"])
        self.assertEqual(insertions, 3)
        self.assertEqual(deletions, 1)

    def test_help_exits_zero(self) -> None:
        with self.assertRaises(SystemExit) as ctx:
            record_run.main(["--help"])
        self.assertEqual(ctx.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
