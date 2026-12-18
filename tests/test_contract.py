"""Contract parsing and the protected-file guard."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.contract import (
    guard,
    parse_program,
    path_matches,
    validate_program,
)
from tests.support import MINIMAL_PROGRAM, ROOT


class PathMatchTests(unittest.TestCase):
    def test_star_stays_in_one_segment(self) -> None:
        self.assertTrue(path_matches("tools/*.py", "tools/record_run.py"))
        self.assertFalse(path_matches("tools/*.py", "tools/nested/record_run.py"))

    def test_double_star_crosses_segments(self) -> None:
        self.assertTrue(path_matches("tools/**", "tools/nested/record_run.py"))
        self.assertTrue(path_matches("*.md", "README.md"))
        self.assertFalse(path_matches("*.md", "harness/README.md"))

    def test_exact_file(self) -> None:
        self.assertTrue(path_matches("LICENSE", "LICENSE"))
        self.assertTrue(path_matches("LICENSE", "./LICENSE"))
        self.assertFalse(path_matches("LICENSE", "docs/LICENSE"))


class ParseTests(unittest.TestCase):
    def test_starter_program_is_strict(self) -> None:
        parsed = parse_program((ROOT / "program.md").read_text(encoding="utf-8"))
        self.assertEqual(parsed["task_id"], "starter")
        self.assertEqual(parsed["protected"], ["LICENSE"])
        self.assertIn("program.md", parsed["editable"])
        self.assertIn("checks.sh", parsed["editable"])
        self.assertIn("tools/**", parsed["editable"])
        self.assertEqual(parsed["checks"], ["./checks.sh"])
        self.assertEqual(parsed["budget"]["attempts"], 5)
        self.assertEqual(guard(ROOT), [])

    def test_template_has_sections_and_is_not_a_finished_contract(self) -> None:
        parsed = parse_program((ROOT / "templates" / "program.template.md").read_text(encoding="utf-8"))
        self.assertEqual(validate_program(parsed, strict=False), [])
        problems = validate_program(parsed, strict=True)
        self.assertTrue(any("task id" in problem for problem in problems))

    def test_template_and_fixture_protect_the_contract_and_grader(self) -> None:
        template = parse_program((ROOT / "templates" / "program.template.md").read_text(encoding="utf-8"))
        self.assertIn("program.md", template["protected"])
        self.assertIn("checks.sh", template["protected"])
        self.assertNotIn("program.md", template["editable"])
        self.assertNotIn("checks.sh", template["editable"])
        fixture = parse_program(
            (ROOT / "examples" / "log_scanner_ratchet" / "program.md").read_text(encoding="utf-8")
        )
        for name in ("program.md", "checks.sh", "NOTICE"):
            self.assertIn(name, fixture["protected"])
            self.assertNotIn(name, fixture["editable"])

    def test_missing_section_is_reported(self) -> None:
        parsed = parse_program("# Program\n\nTask id: fixture\n\n## Objective\n\nDo the thing.\n")
        problems = validate_program(parsed, strict=True)
        self.assertTrue(any("missing section: budget" in problem for problem in problems))

    def test_overlap_is_reported(self) -> None:
        text = MINIMAL_PROGRAM.replace("- `README.md`", "- `LICENSE`")
        problems = validate_program(parse_program(text), strict=True)
        self.assertTrue(any("both editable and protected" in problem for problem in problems))


class GuardTests(unittest.TestCase):
    def test_dirty_protected_file_fails_and_untracked_does_not(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._git(root, "init", "-b", "main")
            self._git(root, "config", "user.email", "guard@example.com")
            self._git(root, "config", "user.name", "Guard Test")
            (root / "program.md").write_text(MINIMAL_PROGRAM, encoding="utf-8")
            (root / "README.md").write_text("hello\n", encoding="utf-8")
            self._git(root, "add", "program.md", "README.md")
            self._git(root, "commit", "-m", "init")

            (root / "LICENSE").write_text("license\n", encoding="utf-8")
            self.assertEqual(guard(root, root / "program.md"), [])

            self._git(root, "add", "LICENSE")
            self._git(root, "commit", "-m", "add license")
            (root / "LICENSE").write_text("changed\n", encoding="utf-8")
            problems = guard(root, root / "program.md")
            self.assertTrue(any("protected file modified: LICENSE" in problem for problem in problems))

    def test_root_commit_that_adds_a_protected_file_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._commit_files(
                root,
                {
                    "program.md": MINIMAL_PROGRAM,
                    "README.md": "hello\n",
                    "LICENSE": "license\n",
                },
                "bootstrap",
            )
            self.assertEqual(guard(root, root / "program.md"), [])

    def test_clean_commit_of_a_protected_file_fails_when_detached(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._commit_files(
                root,
                {
                    "program.md": MINIMAL_PROGRAM,
                    "README.md": "hello\n",
                    "LICENSE": "license\n",
                },
                "bootstrap",
            )
            (root / "LICENSE").write_text("changed\n", encoding="utf-8")
            self._git(root, "add", "LICENSE")
            self._git(root, "commit", "-m", "edit license")
            problems = guard(root, root / "program.md")
            self.assertTrue(any(problem == "protected file modified: LICENSE" for problem in problems))
            self._git(root, "checkout", "--detach")
            self.assertEqual(
                subprocess.run(
                    ["git", "branch", "--show-current"],
                    cwd=root,
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout.strip(),
                "",
            )
            detached = guard(root, root / "program.md")
            self.assertTrue(any(problem == "protected file modified: LICENSE" for problem in detached))

    def test_later_commit_does_not_keep_an_earlier_protected_edit(self) -> None:
        """The default window is HEAD^..HEAD, so an earlier protected edit can pass."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._commit_files(
                root,
                {
                    "program.md": MINIMAL_PROGRAM,
                    "README.md": "hello\n",
                    "LICENSE": "license\n",
                },
                "bootstrap",
            )
            (root / "LICENSE").write_text("changed\n", encoding="utf-8")
            self._git(root, "add", "LICENSE")
            self._git(root, "commit", "-m", "edit license")
            (root / "README.md").write_text("later\n", encoding="utf-8")
            self._git(root, "add", "README.md")
            self._git(root, "commit", "-m", "edit readme")
            self.assertEqual(guard(root, root / "program.md"), [])

    def test_baseline_ref_catches_a_protected_edit_before_the_latest_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._commit_files(
                root,
                {
                    "program.md": MINIMAL_PROGRAM,
                    "README.md": "hello\n",
                    "LICENSE": "license\n",
                },
                "bootstrap",
            )
            baseline = self._rev(root)
            (root / "LICENSE").write_text("changed\n", encoding="utf-8")
            self._git(root, "add", "LICENSE")
            self._git(root, "commit", "-m", "edit license")
            (root / "README.md").write_text("later\n", encoding="utf-8")
            self._git(root, "add", "README.md")
            self._git(root, "commit", "-m", "edit readme")
            self.assertEqual(guard(root, root / "program.md"), [])
            problems = guard(root, root / "program.md", baseline)
            self.assertTrue(any(problem == "protected file modified: LICENSE" for problem in problems))
            flagged = self._cli(root, "--baseline-ref", baseline)
            self.assertNotEqual(flagged.returncode, 0)
            self.assertIn("protected file modified: LICENSE", flagged.stderr)
            env = os.environ.copy()
            env["CONTRACT_BASELINE_REF"] = baseline
            from_env = self._cli(root, env=env)
            self.assertIn("protected file modified: LICENSE", from_env.stderr)
            overridden = self._cli(root, "--baseline-ref", "HEAD", env=env)
            self.assertEqual(overridden.returncode, 0, overridden.stderr)
            self.assertIn("protected-file guard: ok", overridden.stdout)

    def test_baseline_ref_does_not_flag_files_added_in_the_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._commit_files(
                root,
                {
                    "program.md": MINIMAL_PROGRAM,
                    "README.md": "hello\n",
                    "LICENSE": "license\n",
                },
                "bootstrap",
            )
            baseline = self._rev(root)
            (root / "README.md").write_text("later\n", encoding="utf-8")
            self._git(root, "add", "README.md")
            self._git(root, "commit", "-m", "edit readme")
            self.assertEqual(guard(root, root / "program.md", baseline), [])

    def test_baseline_ref_still_sees_uncommitted_edits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._commit_files(
                root,
                {
                    "program.md": MINIMAL_PROGRAM,
                    "README.md": "hello\n",
                    "LICENSE": "license\n",
                },
                "bootstrap",
            )
            (root / "LICENSE").write_text("changed\n", encoding="utf-8")
            problems = guard(root, root / "program.md", self._rev(root))
            self.assertTrue(any(problem == "protected file modified: LICENSE" for problem in problems))

    def test_missing_or_unrelated_baseline_ref_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._commit_files(
                root,
                {
                    "program.md": MINIMAL_PROGRAM,
                    "README.md": "hello\n",
                    "LICENSE": "license\n",
                },
                "bootstrap",
            )
            missing = guard(root, root / "program.md", "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef")
            self.assertTrue(any("not in this checkout" in problem for problem in missing))
            self.assertFalse(any("protected file modified" in problem for problem in missing))
            option = guard(root, root / "program.md", "--all")
            self.assertTrue(any("not an option" in problem for problem in option))
            self._git(root, "checkout", "--orphan", "other")
            self._git(root, "commit", "--allow-empty", "-m", "other")
            other = self._rev(root)
            self._git(root, "checkout", "main")
            unrelated = guard(root, root / "program.md", other)
            self.assertTrue(any("not an ancestor" in problem for problem in unrelated))
            self.assertFalse(any("protected file modified" in problem for problem in unrelated))

    def test_depth_1_checkout_does_not_flag_every_protected_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            source.mkdir()
            self._commit_files(
                source,
                {
                    "program.md": MINIMAL_PROGRAM,
                    "README.md": "hello\n",
                    "LICENSE": "license\n",
                },
                "bootstrap",
            )
            (source / "README.md").write_text("edited\n", encoding="utf-8")
            self._git(source, "add", "README.md")
            self._git(source, "commit", "-m", "edit readme")
            checkout = Path(tmp) / "depth-1"
            self._clone(source, checkout, 1)
            problems = guard(checkout, checkout / "program.md")
            self.assertFalse(any("protected file modified: LICENSE" in problem for problem in problems))
            self.assertTrue(any("fetch-depth" in problem for problem in problems))

    def test_depth_2_detached_checkout_matches_ci(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            touched = Path(tmp) / "touched"
            touched.mkdir()
            self._commit_files(
                touched,
                {
                    "program.md": MINIMAL_PROGRAM,
                    "README.md": "hello\n",
                    "LICENSE": "license\n",
                },
                "bootstrap",
            )
            (touched / "LICENSE").write_text("changed\n", encoding="utf-8")
            self._git(touched, "add", "LICENSE")
            self._git(touched, "commit", "-m", "edit license")
            touched_ci = Path(tmp) / "touched-ci"
            self._clone(touched, touched_ci, 2)
            self._git(touched_ci, "checkout", "--detach")
            touched_problems = guard(touched_ci, touched_ci / "program.md")
            self.assertTrue(
                any(problem == "protected file modified: LICENSE" for problem in touched_problems)
            )

            clean = Path(tmp) / "clean"
            clean.mkdir()
            self._commit_files(
                clean,
                {
                    "program.md": MINIMAL_PROGRAM,
                    "README.md": "hello\n",
                    "LICENSE": "license\n",
                },
                "bootstrap",
            )
            (clean / "README.md").write_text("edited\n", encoding="utf-8")
            self._git(clean, "add", "README.md")
            self._git(clean, "commit", "-m", "edit readme")
            clean_ci = Path(tmp) / "clean-ci"
            self._clone(clean, clean_ci, 2)
            self._git(clean_ci, "checkout", "--detach")
            self.assertEqual(guard(clean_ci, clean_ci / "program.md"), [])

    def test_missing_protected_path_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._git(root, "init", "-b", "main")
            self._git(root, "config", "user.email", "guard@example.com")
            self._git(root, "config", "user.name", "Guard Test")
            (root / "program.md").write_text(MINIMAL_PROGRAM, encoding="utf-8")
            (root / "README.md").write_text("hello\n", encoding="utf-8")
            self._git(root, "add", ".")
            self._git(root, "commit", "-m", "init")
            problems = guard(root, root / "program.md")
            self.assertTrue(any("protected path not found: LICENSE" in problem for problem in problems))

    def _commit_files(self, root: Path, files: dict[str, str], message: str) -> None:
        if not (root / ".git").exists():
            self._git(root, "init", "-b", "main")
            self._git(root, "config", "user.email", "guard@example.com")
            self._git(root, "config", "user.name", "Guard Test")
        for name, text in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self._git(root, "add", ".")
        self._git(root, "commit", "-m", message)

    def _cli(
        self,
        root: Path,
        *args: str,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if env is None:
            env = os.environ.copy()
            env.pop("CONTRACT_BASELINE_REF", None)
        return subprocess.run(
            [sys.executable, str(ROOT / "tools" / "contract.py"), "--guard", "--root", str(root), *args],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    @staticmethod
    def _rev(root: Path, rev: str = "HEAD") -> str:
        return subprocess.run(
            ["git", "rev-parse", rev],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    @staticmethod
    def _clone(source: Path, dest: Path, depth: int) -> None:
        subprocess.run(
            ["git", "clone", "--depth", str(depth), source.resolve().as_uri(), str(dest)],
            check=True,
            capture_output=True,
            text=True,
        )

    @staticmethod
    def _git(root: Path, *args: str) -> None:
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True)


if __name__ == "__main__":
    unittest.main()
