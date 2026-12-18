"""The metric bar ignores discard and revert rows."""

from __future__ import annotations

import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from tests.support import ROOT
from tools import record_run
from tools.scoreboard import best_metric_bar, main, parse_results_tsv, read_results_tsv


class ScoreboardTests(unittest.TestCase):
    def test_broken_attempts_do_not_set_the_bar(self) -> None:
        rows = [
            {"status": "baseline", "metric": "1.0"},
            {"status": "discard", "metric": "0.1"},
            {"status": "discard", "metric": "9"},
            {"status": "revert", "metric": "0.2"},
            {"status": "Revert", "metric": "0.05"},
            {"status": "keep", "metric": "0.7"},
            {"status": "keep", "metric": "pass"},
            {"status": "escalate", "metric": "0.9"},
        ]
        self.assertEqual(best_metric_bar(rows), "0.7")
        self.assertEqual(best_metric_bar(rows, lower_is_better=False), "1.0")

    def test_non_finite_and_blank_metrics_are_ignored(self) -> None:
        rows = [
            {"status": "keep", "metric": "nan"},
            {"status": "keep", "metric": "inf"},
            {"status": "baseline", "metric": ""},
            {"status": "keep", "metric": "2"},
        ]
        self.assertEqual(best_metric_bar(rows), "2")
        self.assertIsNone(best_metric_bar([{"status": "discard", "metric": "1"}]))

    def test_recorded_scoreboard_keeps_discard_out_of_the_bar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            scoreboard = Path(tmp) / "results.tsv"
            specs = (
                ("baseline-1", "baseline", True, "1.5"),
                ("discard-1", "discard", False, "0.01"),
                ("revert-1", "revert", False, "0.02"),
                ("keep-1", "keep", True, "0.80"),
            )
            for attempt_id, verdict, passed, metric in specs:
                code = record_run.main(
                    [
                        "--hypothesis",
                        attempt_id,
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
                        "--metric",
                        metric,
                        "--no-diff",
                        "--root",
                        str(ROOT),
                    ]
                )
                self.assertEqual(code, 0, attempt_id)
            rows = read_results_tsv(scoreboard)
            self.assertEqual(best_metric_bar(rows), "0.80")
            stdout = StringIO()
            with redirect_stdout(stdout):
                cli = main([str(scoreboard), "--root", str(ROOT)])
            self.assertEqual(cli, 0)
            self.assertEqual(stdout.getvalue().strip(), "0.80")

    def test_cli_prints_the_winning_cell(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.tsv"
            path.write_text(
                "commit\tattempt_id\tstatus\tmetric\tsummary\n"
                "aaaaaaa\tdiscard-1\tdiscard\t0.1\tfast and wrong\n"
                "bbbbbbb\tkeep-1\tkeep\t0.4\tslower and right\n",
                encoding="utf-8",
            )
            self.assertEqual(parse_results_tsv(path.read_text(encoding="utf-8"))[0]["status"], "discard")
            stdout = StringIO()
            with redirect_stdout(stdout):
                code = main([str(path), "--root", str(tmp)])
            self.assertEqual(code, 0)
            self.assertEqual(stdout.getvalue().strip(), "0.4")

    def test_foreign_header_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            parse_results_tsv("commit\tval_bpb\tstatus\n")


if __name__ == "__main__":
    unittest.main()
