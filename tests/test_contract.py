"""Contract parsing and the protected-file guard."""

from __future__ import annotations

import subprocess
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
        self.assertIn("tools/**", parsed["editable"])
        self.assertEqual(parsed["checks"], ["./checks.sh"])
        self.assertEqual(parsed["budget"]["attempts"], 5)
        self.assertEqual(guard(ROOT), [])

    def test_template_has_sections_and_is_not_a_finished_contract(self) -> None:
        parsed = parse_program((ROOT / "templates" / "program.template.md").read_text(encoding="utf-8"))
        self.assertEqual(validate_program(parsed, strict=False), [])
        problems = validate_program(parsed, strict=True)
        self.assertTrue(any("task id" in problem for problem in problems))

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

    @staticmethod
    def _git(root: Path, *args: str) -> None:
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True)


if __name__ == "__main__":
    unittest.main()
