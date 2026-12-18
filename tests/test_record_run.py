"""record_run.py writes a valid attempt lineage file."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from tools import record_run
from tools.io import read_json
from tools.record_run import RESULTS_HEADER, parse_numstat, sanitize_tsv_field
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
                    "--results-tsv",
                    str(Path(tmp) / "results.tsv"),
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
                    "--results-tsv",
                    str(Path(tmp) / "results.tsv"),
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
                    "--results-tsv",
                    str(Path(tmp) / "results.tsv"),
                    "--no-diff",
                    "--root",
                    str(ROOT),
                ]
            )
            self.assertEqual(code, 2)
            self.assertFalse((Path(tmp) / "results.tsv").exists())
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
                    "--results-tsv",
                    str(Path(tmp) / "results.tsv"),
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
                    "--results-tsv",
                    str(root / "results.tsv"),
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

    def test_results_tsv_is_created_and_appended(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            scoreboard = Path(tmp) / "nested" / "results.tsv"
            first = self._record(tmp, scoreboard, "attempt-1", "keep", True, "baseline")
            self.assertEqual(first, 0)
            text = scoreboard.read_text(encoding="utf-8")
            self.assertTrue(text.startswith(RESULTS_HEADER + "\n"))
            rows = text.splitlines()
            self.assertEqual(len(rows), 2)
            commit, attempt_id, status, metric, summary = rows[1].split("\t")
            self.assertEqual(commit, "a" * 7)
            self.assertEqual(attempt_id, "attempt-1")
            self.assertEqual(status, "keep")
            self.assertEqual(metric, "pass")
            self.assertEqual(summary, "baseline")

            second = self._record(
                tmp,
                scoreboard,
                "attempt-2",
                "revert",
                False,
                "line one\nline\ttwo",
                metric="0.001 worse",
            )
            self.assertEqual(second, 0)
            rows = scoreboard.read_text(encoding="utf-8").splitlines()
            self.assertEqual(rows[0], RESULTS_HEADER)
            self.assertEqual(len(rows), 3)
            fields = rows[2].split("\t")
            self.assertEqual(fields[1], "attempt-2")
            self.assertEqual(fields[2], "revert")
            self.assertEqual(fields[3], "0.001 worse")
            self.assertEqual(fields[4], "line one line two")
            self.assertNotIn("\t", fields[4])
            self.assertFalse((ROOT / "results.tsv").exists())

    def test_results_tsv_rejects_a_foreign_header(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            scoreboard = Path(tmp) / "results.tsv"
            scoreboard.write_text("commit\tval_bpb\tstatus\n", encoding="utf-8")
            code = self._record(tmp, scoreboard, "attempt-1", "keep", True, "baseline")
            self.assertEqual(code, 2)
            self.assertEqual(scoreboard.read_text(encoding="utf-8"), "commit\tval_bpb\tstatus\n")
            self.assertFalse((Path(tmp) / "attempt-1.json").exists())

    def test_sanitize_tsv_field(self) -> None:
        self.assertEqual(sanitize_tsv_field("a\tb\nc\r\nd"), "a b c d")

    def _record(
        self,
        tmp: str,
        scoreboard: Path,
        attempt_id: str,
        verdict: str,
        passed: bool,
        hypothesis: str,
        metric: str | None = None,
    ) -> int:
        args = [
            "--hypothesis",
            hypothesis,
            "--verdict",
            verdict,
            "--checks-passed" if passed else "--checks-failed",
            "--task-id",
            "starter",
            "--attempt-id",
            attempt_id,
            "--commit",
            "a" * 40,
            "--branch",
            "feature",
            "--changed-file",
            "README.md",
            "--insertions",
            "1",
            "--deletions",
            "0",
            "--runs-dir",
            tmp,
            "--results-tsv",
            str(scoreboard),
            "--no-diff",
            "--root",
            str(ROOT),
        ]
        if metric is not None:
            args.extend(["--metric", metric])
        return record_run.main(args)

    def test_numstat_parser(self) -> None:
        files, insertions, deletions = parse_numstat("3\t1\tREADME.md\n-\t-\tbin.dat\n")
        self.assertEqual(files, ["README.md", "bin.dat"])
        self.assertEqual(insertions, 3)
        self.assertEqual(deletions, 1)

    def test_baseline_on_detached_bootstrap_records_no_changed_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            outside = Path(tmp) / "out"
            root.mkdir()
            self._git(root, "init", "-b", "main")
            self._git(root, "config", "user.email", "record@example.com")
            self._git(root, "config", "user.name", "Record Test")
            (root / "README.md").write_text("hello\n", encoding="utf-8")
            self._git(root, "add", "README.md")
            self._git(root, "commit", "-m", "root")
            (root / "LICENSE").write_text("license\n", encoding="utf-8")
            (root / "program.md").write_text("task\n", encoding="utf-8")
            self._git(root, "add", "LICENSE", "program.md")
            self._git(root, "commit", "-m", "bootstrap")
            self._git(root, "checkout", "--detach")
            shown = subprocess.check_output(
                ["git", "show", "--name-only", "--format=", "HEAD"],
                cwd=root,
                text=True,
            )
            self.assertIn("LICENSE", shown.split())
            runs = outside / "runs"
            code = record_run.main(
                [
                    "--hypothesis",
                    "Untouched baseline on the bootstrap commit.",
                    "--baseline",
                    "--checks-passed",
                    "--task-id",
                    "fixture",
                    "--attempt-id",
                    "baseline-1",
                    "--runs-dir",
                    str(runs),
                    "--results-tsv",
                    str(outside / "results.tsv"),
                    "--root",
                    str(root),
                ]
            )
            self.assertEqual(code, 0)
            record = read_json(runs / "baseline-1.json")
            self.assertEqual(record["verdict"], "baseline")
            self.assertEqual(record["branch"], "HEAD")
            self.assertEqual(record["diff_stats"]["files_changed"], [])
            self.assertEqual(record["diff_stats"]["insertions"], 0)
            self.assertEqual(record["diff_stats"]["deletions"], 0)
            self.assertEqual(record["diff"], "")
            self.assertEqual(validate_run(record), [])
            kept = record_run.main(
                [
                    "--hypothesis",
                    "A real edit would still list the bootstrap files.",
                    "--verdict",
                    "keep",
                    "--checks-passed",
                    "--task-id",
                    "fixture",
                    "--attempt-id",
                    "keep-1",
                    "--no-diff",
                    "--runs-dir",
                    str(runs),
                    "--results-tsv",
                    str(outside / "results.tsv"),
                    "--root",
                    str(root),
                ]
            )
            self.assertEqual(kept, 0)
            keep_record = read_json(runs / "keep-1.json")
            self.assertIn("LICENSE", keep_record["diff_stats"]["files_changed"])

    def test_baseline_flag_rejects_a_different_verdict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code = record_run.main(
                [
                    "--hypothesis",
                    "Untouched.",
                    "--baseline",
                    "--verdict",
                    "keep",
                    "--checks-passed",
                    "--task-id",
                    "starter",
                    "--attempt-id",
                    "baseline-conflict",
                    "--commit",
                    "a" * 40,
                    "--branch",
                    "feature",
                    "--runs-dir",
                    tmp,
                    "--results-tsv",
                    str(Path(tmp) / "results.tsv"),
                    "--no-diff",
                    "--root",
                    str(ROOT),
                ]
            )
            self.assertEqual(code, 2)
            self.assertFalse((Path(tmp) / "baseline-conflict.json").exists())

    def test_discard_is_a_verdict_with_failed_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            scoreboard = Path(tmp) / "results.tsv"
            code = self._record(tmp, scoreboard, "attempt-discard", "discard", False, "throw it out")
            self.assertEqual(code, 0)
            record = read_json(Path(tmp) / "attempt-discard.json")
            self.assertEqual(validate_run(record), [])
            self.assertEqual(record["verdict"], "discard")
            self.assertFalse(record["checks_passed"])
            status = scoreboard.read_text(encoding="utf-8").splitlines()[1].split("\t")[2]
            self.assertEqual(status, "discard")

    def test_help_exits_zero(self) -> None:
        with self.assertRaises(SystemExit) as ctx:
            record_run.main(["--help"])
        self.assertEqual(ctx.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
