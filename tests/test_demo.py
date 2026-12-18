"""The zero-dependency demo exits 0 and does not dirty this worktree."""

from __future__ import annotations

import subprocess
import sys
import time
import unittest
from pathlib import Path

from tests.support import ROOT

FIXTURE = ROOT / "examples" / "log_scanner_ratchet"
if str(FIXTURE) not in sys.path:
    sys.path.insert(0, str(FIXTURE))

import reference  # noqa: E402


class DemoTests(unittest.TestCase):
    def test_published_figures_match_the_scanners(self) -> None:
        reference.verify()

    def test_demo_exits_zero_and_leaves_the_worktree(self) -> None:
        before = _porcelain()
        started = time.monotonic()
        completed = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "demo.py")],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        elapsed = time.monotonic() - started
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(_porcelain(), before)
        self.assertLess(elapsed, 5.0, f"demo took {elapsed:.2f}s")
        for needle in (
            "attempt 0  baseline",
            "attempt 1  keep",
            "attempt 2  discard",
            "attempt 3  keep",
            "27.37 ms",
            "19.68 ms",
            "11.28 ms",
            "17.80 ms",
            "33 lines",
            "53 lines",
            "40 lines",
            "4 passed, 6 failed",
            "classification appended (model/grader)",
            "reverted",
            "-35% vs baseline",
            "lesson appended (helped)",
            "protected file modified: NOTICE",
            "scoreboard bar",
            "17.80",
            "0 match",
        ):
            self.assertIn(needle, completed.stdout, needle)
        self.assertNotIn(str(ROOT), completed.stdout)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(completed.stdout.strip(), readme)
        chart = (ROOT / "assets" / "ratchet-benchmark.svg").read_text(encoding="utf-8")
        architecture = (ROOT / "assets" / "architecture.svg").read_text(encoding="utf-8")
        for needle in ("27.37", "19.68", "11.28", "17.80", "33 LOC", "53 LOC", "40 LOC", "6 tests failed"):
            self.assertIn(needle, chart)
        for needle in (
            "route_task.py",
            "grok-cloud",
            "claude-code",
            "gemini-cli",
            "openrouter-api",
            "checks.sh",
            "diagnose.py",
            "results.tsv",
        ):
            self.assertIn(needle, architecture)
        self.assertIn(
            "| 3 | Multi-agent task routing (`tools/route_task.py`). `grok-cloud`, `claude-code`, `gemini-cli`, `openrouter-api`, optional `imr` and OpenJev. | done |",
            readme,
        )
        self.assertIn("a146601", readme)
        self.assertTrue((ROOT / "docs" / "CONCEPTS.md").is_file())
        self.assertTrue((ROOT / "CONTRIBUTING.md").is_file())
        self.assertTrue((ROOT / "LICENSE").is_file())


def _porcelain() -> str:
    return subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True)


if __name__ == "__main__":
    unittest.main()
