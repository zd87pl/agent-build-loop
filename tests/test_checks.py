"""checks.sh runs the deterministic stages on this repository."""

from __future__ import annotations

import os
import stat
import subprocess
import unittest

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
            "checks passed",
        ):
            self.assertIn(stage, completed.stdout)


if __name__ == "__main__":
    unittest.main()
