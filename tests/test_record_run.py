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
        # A detached checkout, including GitHub's pull-request merge ref, has no branch name.
        expected_branch = branch or "HEAD"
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
            self.assertEqual(record["branch"], expected_branch)

    def test_detached_head_is_recorded_as_head(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._git(root, "init", "-b", "main")
            self._git(root, "config", "user.email", "record@example.com")
            self._git(root, "config", "user.name", "Record Test")
            (root / "README.md").write_text("hello\n", encoding="utf-8")
            self._git(root, "add", "README.md")
            self._git(root, "commit", "-m", "init")
            self._git(root, "checkout", "--detach")
            runs = root / "out"
            code = record_run.main(
                [
                    "--hypothesis",
                    "Record a detached checkout.",
                    "--verdict",
                    "revert",
                    "--checks-failed",
                    "--task-id",
                    "fixture",
                    "--attempt-id",
                    "detached-1",
                    "--changed-file",
                    "README.md",
                    "--insertions",
                    "1",
                    "--deletions",
                    "0",
                    "--no-diff",
                    "--runs-dir",
                    str(runs),
                    "--root",
                    str(root),
                ]
            )
            self.assertEqual(code, 0)
            record = read_json(runs / "detached-1.json")
            self.assertEqual(record["branch"], "HEAD")
            self.assertEqual(validate_run(record), [])

    @staticmethod
    def _git(root: Path, *args: str) -> None:
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True)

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
