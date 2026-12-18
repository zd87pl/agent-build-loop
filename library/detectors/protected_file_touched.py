"""Flag an attempt that edits a file program.md marks as protected.

The run may carry ``protected_files`` (a list of contract globs or paths).
When that key is absent, the detector reads the run's ``program`` path, or
program.md in the repository root.

True means at least one changed path matches a protected pattern.

A ``baseline`` verdict is the untouched tree. Its changed-file list is
ignored so a bootstrap commit that adds the contract cannot fail every
later run.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tools.contract import parse_program, path_matches
from tools.io import repo_root


def _patterns(run: dict) -> list[str]:
    if "protected_files" in run:
        raw = run.get("protected_files")
        if not isinstance(raw, list):
            raise TypeError("protected_files must be a list of strings")
        return [str(item) for item in raw]
    program = run.get("program") or "program.md"
    program_path = Path(str(program))
    if not program_path.is_absolute():
        root = repo_root(Path.cwd())
        candidate = root / program_path
        if candidate.is_file():
            program_path = candidate
        elif (Path.cwd() / program_path).is_file():
            program_path = Path.cwd() / program_path
    if not program_path.is_file():
        raise FileNotFoundError(f"program file not found: {program}")
    parsed = parse_program(program_path.read_text(encoding="utf-8"))
    protected = parsed.get("protected")
    if not isinstance(protected, list):
        return []
    return [str(item) for item in protected]


def _files(run: dict) -> list[str]:
    stats = run.get("diff_stats")
    raw = None
    if isinstance(stats, dict) and "files_changed" in stats:
        raw = stats.get("files_changed")
    elif "files_changed" in run:
        raw = run.get("files_changed")
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise TypeError("files_changed must be a list of strings")
    files: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            raise TypeError("files_changed must be a list of strings")
        path = item.replace("\\", "/").strip()
        if path.startswith("./"):
            path = path[2:]
        files.append(path)
    return files


def _verdict(run: dict) -> str:
    verdict = run.get("verdict")
    if not isinstance(verdict, str):
        return ""
    return verdict.strip().lower()


def detect(run: dict) -> bool:
    if not isinstance(run, dict):
        return False
    if _verdict(run) == "baseline":
        return False
    patterns = _patterns(run)
    if not patterns:
        return False
    for path in _files(run):
        for pattern in patterns:
            if path == pattern or path_matches(pattern, path):
                return True
    return False
