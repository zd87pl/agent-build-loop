#!/usr/bin/env python3
"""Parse program.md and guard files the contract marks as protected.

The guard looks at uncommitted changes and at the latest commit
(``HEAD^..HEAD``). The root commit is skipped, because that is where the
contract and its protected files are introduced. A shallow checkout that
does not contain the parent object is reported directly. ``git show`` on
that checkout lists every file, which would mark protected files as edits
when they were not touched.

That default window is one commit. A protected edit in an earlier commit
on the same branch is invisible once a later commit leaves the file alone.
``--baseline-ref`` (or ``CONTRACT_BASELINE_REF``) diffs that commit through
``HEAD`` instead. Pass the baseline commit, the tree before task edits.
The default stays ``HEAD^..HEAD``.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import argparse
import os
import re
import subprocess

from tools.io import repo_root

REQUIRED_SECTIONS = ("objective", "scope", "checks", "budget", "keep", "escalation")
_NONE = {"none", "none.", "(none)", "n/a", "n/a."}
_HEADING = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
_SUBHEADING = re.compile(r"^###\s+(.+?)\s*$", re.MULTILINE)
_TASK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")

_SECTION_ALIASES = {
    "objective": "objective",
    "scope": "scope",
    "deterministic checks": "checks",
    "budget": "budget",
    "keep / revert": "keep",
    "keep/revert": "keep",
    "keep / revert rules": "keep",
    "keep/revert rules": "keep",
    "human escalation": "escalation",
    "human escalation triggers": "escalation",
}


def strip_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)


def normalize_title(title: str) -> str:
    key = " ".join(title.strip().lower().replace("–", "-").split())
    return _SECTION_ALIASES.get(key, key)


def split_headings(text: str, pattern: re.Pattern[str]) -> dict[str, str]:
    matches = list(pattern.finditer(text))
    sections: dict[str, str] = {}
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections[normalize_title(match.group(1))] = text[start:end].strip()
    return sections


def bullets(text: str) -> list[str]:
    items: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^\s*[-*]\s+(.+?)\s*$", line)
        if not match:
            continue
        raw = match.group(1).strip()
        raw = re.sub(r"\s+[—-]\s+.*$", "", raw).strip()
        if raw.startswith("`") and "`" in raw[1:]:
            raw = raw[1 : raw.find("`", 1)]
        raw = raw.strip("`").strip()
        if not raw or raw.lower() in _NONE:
            continue
        items.append(raw)
    return items


def _labeled(text: str, label: str) -> str | None:
    match = re.search(rf"(?im)^[-*]\s*{re.escape(label)}\s*:\s*(.+?)\s*$", text)
    if not match:
        return None
    return match.group(1).strip()


def parse_budget(text: str) -> dict[str, object]:
    attempts_raw = _labeled(text, "Attempts")
    attempts: object
    if attempts_raw is not None and attempts_raw.isdigit():
        attempts = int(attempts_raw)
    else:
        attempts = attempts_raw
    return {
        "attempts": attempts,
        "time": _labeled(text, "Time"),
        "complexity": _labeled(text, "Complexity"),
        "raw": text.strip(),
    }


def parse_program(text: str) -> dict[str, object]:
    """Parse a bounded task contract. Extra sections are ignored."""
    cleaned = strip_comments(text)
    task_match = re.search(r"(?im)^task id:\s*(\S+)\s*$", cleaned)
    sections = split_headings(cleaned, _HEADING)
    scope = sections.get("scope", "")
    subsections = split_headings(scope, _SUBHEADING)
    return {
        "task_id": task_match.group(1) if task_match else "",
        "objective": sections.get("objective", "").strip(),
        "editable": bullets(subsections.get("editable", "")),
        "protected": bullets(subsections.get("protected", "")),
        "checks": bullets(sections.get("checks", "")),
        "budget": parse_budget(sections.get("budget", "")),
        "keep_revert": sections.get("keep", "").strip(),
        "human_escalation": bullets(sections.get("escalation", "")),
        "sections": sorted(sections),
        "scope_sections": sorted(subsections),
    }


def validate_program(parsed: dict[str, object], *, strict: bool = True) -> list[str]:
    problems: list[str] = []
    present = set(parsed.get("sections") or [])
    for name in REQUIRED_SECTIONS:
        if name not in present:
            problems.append(f"missing section: {name}")
    scope_sections = set(parsed.get("scope_sections") or [])
    for name in ("editable", "protected"):
        if name not in scope_sections:
            problems.append(f"scope is missing {name}")
    task_id = str(parsed.get("task_id") or "")
    if strict and not _TASK_ID.fullmatch(task_id):
        problems.append("task id must match ^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
    if strict and not str(parsed.get("objective") or "").strip():
        problems.append("objective is empty")
    if strict and not parsed.get("checks"):
        problems.append("deterministic checks need at least one command")
    budget = parsed.get("budget")
    if strict:
        if not isinstance(budget, dict):
            problems.append("budget is missing")
        else:
            attempts = budget.get("attempts")
            if not isinstance(attempts, int) or isinstance(attempts, bool) or attempts < 1:
                problems.append("budget Attempts must be a positive integer")
            if not isinstance(budget.get("time"), str) or not str(budget.get("time")).strip():
                problems.append("budget Time is missing")
            complexity = budget.get("complexity")
            if not isinstance(complexity, str) or not complexity.strip():
                problems.append("budget Complexity is missing")
        if not str(parsed.get("keep_revert") or "").strip():
            problems.append("keep / revert rules are empty")
        if not parsed.get("human_escalation"):
            problems.append("human escalation needs at least one trigger")
    editable = set(parsed.get("editable") or [])
    protected = set(parsed.get("protected") or [])
    overlap = sorted(editable & protected)
    if overlap:
        problems.append("listed as both editable and protected: " + ", ".join(overlap))
    return problems


def path_matches(pattern: str, path: str) -> bool:
    """Match a repo-relative path against a contract glob.

    ``*`` stays inside one path segment. ``**`` may cross segments.
    """
    pattern = pattern.replace("\\", "/").strip()
    path = path.replace("\\", "/").strip()
    if path.startswith("./"):
        path = path[2:]
    if pattern.startswith("./"):
        pattern = pattern[2:]
    if pattern.endswith("/"):
        pattern += "**"
    return _glob_regex(pattern).fullmatch(path) is not None


def _glob_regex(pattern: str) -> re.Pattern[str]:
    pieces: list[str] = []
    index = 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            pieces.append("(?:.*/)?")
            index += 3
        elif pattern.startswith("**", index):
            pieces.append(".*")
            index += 2
        elif pattern[index] == "*":
            pieces.append("[^/]*")
            index += 1
        elif pattern[index] == "?":
            pieces.append("[^/]")
            index += 1
        else:
            pieces.append(re.escape(pattern[index]))
            index += 1
    return re.compile("^" + "".join(pieces) + "$")


def expand_patterns(root: Path, patterns: list[str]) -> tuple[list[str], list[str]]:
    """Return (matched relative paths, patterns that matched nothing)."""
    matched: list[str] = []
    missing: list[str] = []
    for pattern in patterns:
        hits = _expand_one(root, pattern)
        if not hits:
            missing.append(pattern)
        matched.extend(hits)
    return sorted(set(matched)), missing


def _expand_one(root: Path, pattern: str) -> list[str]:
    pattern = pattern.replace("\\", "/").strip()
    if any(token in pattern for token in "*?["):
        found: list[str] = []
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if rel.startswith(".git/") or "/.git/" in rel:
                continue
            if path_matches(pattern, rel):
                found.append(rel)
        return found
    candidate = (root / pattern).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return []
    if candidate.is_file():
        return [candidate.relative_to(root.resolve()).as_posix()]
    return []


def _git(root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )


def is_git_repo(root: Path) -> bool:
    result = _git(root, ["rev-parse", "--is-inside-work-tree"])
    return result.returncode == 0 and result.stdout.strip() == "true"


def _parse_name_status(text: str) -> list[str]:
    """Paths from ``git diff --name-status``, including rename sources."""
    names: list[str] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        for path in parts[1:]:
            cleaned = path.replace("\\", "/").strip()
            if cleaned.startswith("./"):
                cleaned = cleaned[2:]
            if cleaned:
                names.append(cleaned)
    return names


def _head_commit_parents(root: Path) -> list[str] | None:
    """Parent SHAs stored on the HEAD commit object.

    ``None`` means HEAD does not exist. An empty list is a root commit.
    A shallow checkout still stores parent lines on the commit object when
    the parent objects themselves were not fetched. ``git log --format=%P``
    hides those parents, so this reads the object.
    """
    head = _git(root, ["rev-parse", "--verify", "--quiet", "HEAD^{commit}"])
    if head.returncode != 0:
        return None
    payload = _git(root, ["cat-file", "-p", "HEAD"])
    if payload.returncode != 0:
        return None
    parents: list[str] = []
    for line in payload.stdout.splitlines():
        if line == "":
            break
        if line.startswith("parent "):
            parent = line.split(None, 1)[1].strip()
            if parent:
                parents.append(parent)
    return parents


def _commit_exists(root: Path, rev: str) -> bool:
    result = _git(root, ["cat-file", "-e", f"{rev}^{{commit}}"])
    return result.returncode == 0


def _diff_name_status(root: Path, *args: str) -> list[str] | None:
    result = _git(root, ["diff", "--name-status", "--find-renames", *args])
    if result.returncode != 0:
        return None
    return _parse_name_status(result.stdout)


def _matches_protected(path: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if path == pattern or path_matches(pattern, path):
            return True
    return False


def _is_ancestor(root: Path, ancestor: str, descendant: str = "HEAD") -> bool:
    result = _git(root, ["merge-base", "--is-ancestor", ancestor, descendant])
    return result.returncode == 0


def _baseline_range_problems(root: Path, patterns: list[str], baseline_ref: str) -> list[str]:
    """Protected paths that differ between ``baseline_ref`` and ``HEAD``.

    The baseline commit itself is the start of the range, so files that
    commit introduced are not edits. A later commit that leaves a protected
    file alone still fails when the file differs from the baseline tree.
    """
    if baseline_ref.startswith("-"):
        return [f"protected-file guard baseline ref must be a commit, not an option: {baseline_ref}"]
    if not _commit_exists(root, baseline_ref):
        return [
            "protected-file guard cannot diff "
            f"{baseline_ref}..HEAD: the baseline ref is not in this checkout. "
            "A shallow checkout has to include that commit."
        ]
    if not _is_ancestor(root, baseline_ref):
        return [f"protected-file guard baseline ref is not an ancestor of HEAD: {baseline_ref}"]
    committed = _diff_name_status(root, baseline_ref, "HEAD")
    if committed is None:
        return [
            "protected-file guard cannot diff "
            f"{baseline_ref}..HEAD: the baseline ref is not in this checkout. "
            "A shallow checkout has to include that commit."
        ]
    problems: list[str] = []
    for path in dict.fromkeys(committed):
        if _matches_protected(path, patterns):
            problems.append(f"protected file modified: {path}")
    return problems


def _protected_diff_problems(
    root: Path,
    patterns: list[str],
    baseline_ref: str | None = None,
) -> list[str]:
    """Uncommitted edits plus either ``baseline_ref..HEAD`` or ``HEAD^..HEAD``.

    The root commit is skipped on the default path. A depth-1 checkout has
    no parent object; ``git show`` would list every file there, so the guard
    reports the missing parent instead of inventing a protected-file edit.
    ``baseline_ref`` replaces that one-commit window. It does not replace
    the uncommitted check.
    """
    problems: list[str] = []
    uncommitted = _diff_name_status(root, "HEAD")
    if uncommitted is None:
        problems.append("protected files cannot be checked against HEAD")
    else:
        for path in dict.fromkeys(uncommitted):
            if _matches_protected(path, patterns):
                problems.append(f"protected file modified: {path}")

    if baseline_ref:
        problems.extend(_baseline_range_problems(root, patterns, baseline_ref))
        return _unique(problems)

    parents = _head_commit_parents(root)
    if not parents:
        return _unique(problems)
    parent = parents[0]
    if not _commit_exists(root, parent):
        problems.append(
            "protected-file guard cannot diff HEAD^..HEAD: the parent commit is not in this checkout. "
            "A depth-1 CI checkout needs fetch-depth of 2 or more."
        )
        return _unique(problems)
    committed = _diff_name_status(root, parent, "HEAD")
    if committed is None:
        problems.append(
            "protected-file guard cannot diff HEAD^..HEAD: the parent commit is not in this checkout. "
            "A depth-1 CI checkout needs fetch-depth of 2 or more."
        )
        return _unique(problems)
    for path in dict.fromkeys(committed):
        if _matches_protected(path, patterns):
            problems.append(f"protected file modified: {path}")
    return _unique(problems)


def _unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def guard(root: Path, program: Path | None = None, baseline_ref: str | None = None) -> list[str]:
    """Return problems that should fail the protected-file check.

    ``baseline_ref`` diffs that commit through ``HEAD``. ``None`` keeps the
    default ``HEAD^..HEAD`` window. The environment variable is read in
    ``main`` so a direct ``guard`` call stays hermetic.
    """
    program_path = program or (root / "program.md")
    if not program_path.is_file():
        return [f"program file not found: {program_path}"]
    parsed = parse_program(program_path.read_text(encoding="utf-8"))
    problems = validate_program(parsed, strict=True)
    patterns = list(parsed.get("protected") or [])
    # Missing paths are reported here. The diff check also sees a protected
    # path that was deleted, which no longer expands to a file on disk.
    missing = expand_patterns(root, patterns)[1]
    for pattern in missing:
        problems.append(f"protected path not found: {pattern}")
    if patterns:
        if not is_git_repo(root):
            problems.append("not a git repository; protected files cannot be checked")
        else:
            ref = baseline_ref.strip() if isinstance(baseline_ref, str) else ""
            problems.extend(_protected_diff_problems(root, patterns, ref or None))
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check program.md and protected files.")
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--program", type=Path, default=None)
    parser.add_argument("--show", action="store_true", help="Print the parsed contract as JSON.")
    parser.add_argument("--guard", action="store_true", help="Exit 1 when the contract or protected files fail.")
    parser.add_argument(
        "--baseline-ref",
        default=None,
        help=(
            "Diff this commit through HEAD instead of only HEAD^..HEAD. "
            "Use the baseline commit from the untouched run. "
            "Defaults to CONTRACT_BASELINE_REF when that variable is set."
        ),
    )
    args = parser.parse_args(argv)
    root = (args.root or repo_root()).resolve()
    program = args.program or (root / "program.md")
    if not program.is_file():
        print(f"program file not found: {program}", file=sys.stderr)
        return 1
    parsed = parse_program(program.read_text(encoding="utf-8"))
    if args.show:
        import json

        public = {
            key: value
            for key, value in parsed.items()
            if key not in {"sections", "scope_sections"}
        }
        print(json.dumps(public, indent=2, sort_keys=True))
    baseline_ref = (args.baseline_ref or "").strip()
    if not baseline_ref:
        baseline_ref = os.environ.get("CONTRACT_BASELINE_REF", "").strip()
    problems: list[str] = []
    if args.guard or not args.show:
        problems = guard(root, program, baseline_ref or None)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1
    if args.guard or not args.show:
        print("protected-file guard: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
