"""checks.sh runs the deterministic stages on this repository."""

from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.support import ROOT


class ChecksScriptTests(unittest.TestCase):
    def test_script_is_executable_and_syntax_clean(self) -> None:
        path = ROOT / "checks.sh"
        self.assertTrue(path.is_file())
        mode = path.stat().st_mode
        self.assertTrue(mode & stat.S_IXUSR)
        syntax = subprocess.run(["bash", "-n", str(path)], check=False)
        self.assertEqual(syntax.returncode, 0)

    def test_skip_tests_passes_on_the_starter(self) -> None:
        env = os.environ.copy()
        env["CHECKS_SKIP_TESTS"] = "1"
        completed = subprocess.run(
            [str(ROOT / "checks.sh")],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        for stage in (
            "== syntax ==",
            "== program contract and protected files ==",
            "protected-file guard: ok",
            "== regression detectors ==",
            "== unit tests skipped ==",
            "== report ==",
            "checks passed",
        ):
            self.assertIn(stage, completed.stdout)

    def test_a_failed_stage_still_runs_the_later_ones(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wrapper = Path(tmp) / "python-wrapper"
            wrapper.write_text(
                "#!/bin/bash\n"
                'if [[ "$1" == "-m" && "$2" == "compileall" ]]; then\n'
                '  echo "syntax failed" >&2\n'
                "  exit 1\n"
                "fi\n"
                'exec python3 "$@"\n',
                encoding="utf-8",
            )
            wrapper.chmod(0o755)
            env = os.environ.copy()
            env["PYTHON"] = str(wrapper)
            env["CHECKS_SKIP_TESTS"] = "1"
            completed = subprocess.run(
                [str(ROOT / "checks.sh")],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(completed.returncode, 0)
            self.assertNotIn("checks passed", completed.stdout)
            positions: list[int] = []
            for stage in (
                "== syntax ==",
                "== program contract and protected files ==",
                "== regression detectors ==",
                "== unit tests skipped ==",
                "== report ==",
                "checks failed",
            ):
                self.assertIn(stage, completed.stdout)
                positions.append(completed.stdout.index(stage))
            self.assertEqual(positions, sorted(positions))

    def test_unit_test_failure_still_reaches_the_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wrapper = Path(tmp) / "python-wrapper"
            wrapper.write_text(
                "#!/bin/bash\n"
                'if [[ "$1" == "-m" && "$2" == "unittest" ]]; then\n'
                '  echo "unit tests failed" >&2\n'
                "  exit 1\n"
                "fi\n"
                'exec python3 "$@"\n',
                encoding="utf-8",
            )
            wrapper.chmod(0o755)
            env = os.environ.copy()
            env["PYTHON"] = str(wrapper)
            completed = subprocess.run(
                [str(ROOT / "checks.sh")],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(completed.returncode, 0)
            report = completed.stdout.index("== report ==")
            unit = completed.stdout.index("== unit tests ==")
            self.assertGreater(report, unit)
            self.assertIn("checks failed", completed.stdout)
            self.assertNotIn("checks passed", completed.stdout)


if __name__ == "__main__":
    unittest.main()
