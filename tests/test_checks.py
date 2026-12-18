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
        env = self._clean_env()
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
            env = self._clean_env()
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
            env = self._clean_env()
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
            self.assertNotIn("repeat", completed.stdout)

    def test_repeat_one_matches_the_default_output(self) -> None:
        env = self._clean_env()
        env["CHECKS_SKIP_TESTS"] = "1"
        default = self._run(env)
        once = self._run(env, "--repeat", "1")
        self.assertEqual(once.returncode, 0, once.stdout + once.stderr)
        self.assertEqual(once.stdout, default.stdout)
        self.assertEqual(once.stderr, default.stderr)
        self.assertNotIn("repeat", default.stdout)

    def test_repeat_requires_every_run_and_names_the_worst(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            count = Path(tmp) / "count"
            count.write_text("0", encoding="utf-8")
            wrapper = self._compileall_counter(Path(tmp) / "python-wrapper", count, fail_when=1)
            env = self._clean_env()
            env["PYTHON"] = str(wrapper)
            env["CHECKS_SKIP_TESTS"] = "1"
            env["CHECKS_REPEAT"] = "2"
            completed = self._run(env)
            self.assertEqual(completed.returncode, 1, completed.stdout + completed.stderr)
            self.assertIn("== repeat 1/2 ==", completed.stdout)
            self.assertIn("== repeat 2/2 ==", completed.stdout)
            self.assertIn("worst run: 2 of 2 (exit 1)", completed.stdout)
            self.assertTrue(completed.stdout.rstrip().endswith("checks failed"))
            self.assertNotIn("== worst run 2/2 ==", completed.stdout)

    def test_repeat_reprints_an_earlier_worst_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            count = Path(tmp) / "count"
            count.write_text("0", encoding="utf-8")
            wrapper = self._compileall_counter(Path(tmp) / "python-wrapper", count, fail_when=0)
            env = self._clean_env()
            env["PYTHON"] = str(wrapper)
            env["CHECKS_SKIP_TESTS"] = "1"
            completed = self._run(env, "--repeat", "2")
            self.assertEqual(completed.returncode, 1, completed.stdout + completed.stderr)
            self.assertIn("== worst run 1/2 ==", completed.stdout)
            self.assertIn("worst run: 1 of 2 (exit 1)", completed.stdout)
            self.assertGreater(
                completed.stdout.index("== worst run 1/2 =="),
                completed.stdout.index("== repeat 2/2 =="),
            )
            self.assertTrue(completed.stdout.rstrip().endswith("checks failed"))

    def test_repeat_all_passing_runs_report_the_count(self) -> None:
        env = self._clean_env()
        env["CHECKS_SKIP_TESTS"] = "1"
        completed = self._run(env, "--repeat", "2")
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(completed.stdout.count("protected-file guard: ok"), 2)
        self.assertIn("== repeat 1/2 ==", completed.stdout)
        self.assertIn("== repeat 2/2 ==", completed.stdout)
        self.assertIn("2 of 2 passed", completed.stdout)
        self.assertTrue(completed.stdout.rstrip().endswith("checks passed"))
        self.assertNotIn("worst run:", completed.stdout)

    def test_repeat_rejects_a_non_positive_count(self) -> None:
        env = self._clean_env()
        env["CHECKS_REPEAT"] = "0"
        rejected = self._run(env)
        self.assertEqual(rejected.returncode, 2)
        self.assertIn("positive integer", rejected.stderr)
        self.assertNotIn("checks passed", rejected.stdout)
        env["CHECKS_SKIP_TESTS"] = "1"
        overridden = self._run(env, "--repeat", "1")
        self.assertEqual(overridden.returncode, 0, overridden.stdout + overridden.stderr)
        self.assertNotIn("repeat", overridden.stdout)

    def _clean_env(self) -> dict[str, str]:
        env = os.environ.copy()
        for name in ("CHECKS_REPEAT", "CHECKS_REPEAT_CHILD", "CONTRACT_BASELINE_REF"):
            env.pop(name, None)
        return env

    def _run(self, env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(ROOT / "checks.sh"), *args],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    @staticmethod
    def _compileall_counter(path: Path, count: Path, fail_when: int) -> Path:
        path.write_text(
            "#!/bin/bash\n"
            'if [[ "$1" == "-m" && "$2" == "compileall" ]]; then\n'
            f'  n=$(cat "{count}")\n'
            f'  echo $((n + 1)) > "{count}"\n'
            f'  if [[ "$n" -eq {fail_when} ]]; then\n'
            '    echo "syntax failed" >&2\n'
            "    exit 1\n"
            "  fi\n"
            "fi\n"
            'exec python3 "$@"\n',
            encoding="utf-8",
        )
        path.chmod(0o755)
        return path


if __name__ == "__main__":
    unittest.main()
