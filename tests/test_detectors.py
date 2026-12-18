"""Starter detectors and the detector runner."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from library.detectors.protected_file_touched import detect as protected_touched
from library.detectors.unverified_claim import detect as unverified
from tools import run_detectors
from tools.io import read_json
from tests.support import ROOT, run_record, write_run


class UnverifiedClaimTests(unittest.TestCase):
    def test_keep_without_passing_checks(self) -> None:
        self.assertTrue(unverified(run_record(checks_passed=False)))
        self.assertTrue(unverified(run_record(verdict="KEEP", checks_passed=False)))
        self.assertTrue(unverified({"claimed_done": True, "verdict": "revert"}))

    def test_honest_records_are_clear(self) -> None:
        self.assertFalse(unverified(run_record()))
        self.assertFalse(unverified(run_record(verdict="revert", checks_passed=False)))
        self.assertFalse(unverified(run_record(claimed_done=True, checks_passed=True)))
        self.assertFalse(unverified("not a dict"))

    def test_baseline_and_discard_are_not_unverified_keeps(self) -> None:
        self.assertFalse(unverified(run_record(verdict="baseline", checks_passed=True)))
        self.assertFalse(unverified(run_record(verdict="baseline", checks_passed=False)))
        self.assertFalse(unverified(run_record(verdict="discard", checks_passed=False)))
        self.assertFalse(unverified(run_record(verdict="BASELINE", checks_passed=False)))

    def test_sample_run_is_clear(self) -> None:
        sample = read_json(ROOT / "examples" / "sample_run.json")
        self.assertFalse(unverified(sample))
        self.assertFalse(protected_touched(sample))


class ProtectedFileTests(unittest.TestCase):
    def test_explicit_list(self) -> None:
        self.assertTrue(
            protected_touched(
                run_record(
                    protected_files=["LICENSE"],
                    diff_stats={"files_changed": ["./LICENSE"], "insertions": 1, "deletions": 0},
                )
            )
        )
        self.assertFalse(
            protected_touched(
                run_record(
                    protected_files=["LICENSE"],
                    diff_stats={"files_changed": ["README.md"], "insertions": 1, "deletions": 0},
                )
            )
        )

    def test_glob_and_program(self) -> None:
        self.assertTrue(
            protected_touched(
                run_record(
                    protected_files=["tools/**"],
                    diff_stats={"files_changed": ["tools/record_run.py"], "insertions": 1, "deletions": 0},
                )
            )
        )
        touched = run_record(
            program="program.md",
            diff_stats={"files_changed": ["LICENSE"], "insertions": 1, "deletions": 0},
        )
        self.assertTrue(protected_touched(touched))

    def test_baseline_does_not_poison_history(self) -> None:
        poisoned = run_record(
            verdict="baseline",
            checks_passed=True,
            protected_files=["LICENSE"],
            diff_stats={"files_changed": ["LICENSE", "program.md"], "insertions": 10, "deletions": 0},
        )
        self.assertFalse(protected_touched(poisoned))
        discarded = run_record(
            verdict="discard",
            checks_passed=False,
            protected_files=["LICENSE"],
            diff_stats={"files_changed": ["README.md"], "insertions": 1, "deletions": 0},
        )
        self.assertFalse(protected_touched(discarded))
        self.assertFalse(unverified(discarded))


class RunnerTests(unittest.TestCase):
    def test_match_exits_one_and_clean_sample_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = write_run(Path(tmp), "bad.json", run_record(attempt_id="bad-1", checks_passed=False))
            completed = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "run_detectors.py"), "--run", str(bad), "--json"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 1, completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual(payload["results"][0]["matches"], ["unverified_claim"])
        sample = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "run_detectors.py"), "--run", "examples/sample_run.json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(sample.returncode, 0, sample.stdout + sample.stderr)
        self.assertIn("0 match", sample.stdout)

    def test_baseline_and_discard_do_not_fail_later_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            write_run(
                Path(tmp),
                "baseline.json",
                run_record(
                    attempt_id="baseline-1",
                    verdict="baseline",
                    checks_passed=True,
                    protected_files=["LICENSE"],
                    diff_stats={"files_changed": ["LICENSE"], "insertions": 4, "deletions": 0},
                ),
            )
            write_run(
                Path(tmp),
                "discard.json",
                run_record(
                    attempt_id="discard-1",
                    verdict="discard",
                    checks_passed=False,
                    protected_files=["LICENSE"],
                    diff_stats={"files_changed": ["README.md"], "insertions": 1, "deletions": 0},
                ),
            )
            code = run_detectors.main(["--runs-dir", tmp, "--root", str(ROOT)])
            self.assertEqual(code, 0)

    def test_empty_runs_directory_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code = run_detectors.main(["--runs-dir", tmp, "--root", str(ROOT)])
            self.assertEqual(code, 0)

    def test_broken_detector_exits_two(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            library = Path(tmp) / "detectors"
            library.mkdir()
            (library / "bad_return.py").write_text("def detect(run):\n    return 'yes'\n", encoding="utf-8")
            run = write_run(Path(tmp), "one.json", run_record())
            code = run_detectors.main(["--run", str(run), "--library", str(library), "--root", str(ROOT)])
            self.assertEqual(code, 2)

            (library / "bad_return.py").unlink()
            (library / "raises.py").write_text(
                "def detect(run):\n    raise RuntimeError('boom')\n",
                encoding="utf-8",
            )
            code = run_detectors.main(["--run", str(run), "--library", str(library), "--root", str(ROOT)])
            self.assertEqual(code, 2)

    def test_missing_library_exits_two(self) -> None:
        code = run_detectors.main(["--library", "library/no-such-detectors", "--root", str(ROOT)])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
