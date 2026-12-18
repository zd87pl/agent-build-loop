#!/usr/bin/env python3
"""Run library/detectors against recorded attempts.

Each detector module defines ``detect(run) -> bool``. True means the regression
pattern is present. A match fails this command so checks.sh can reject the run.
Detectors are ordinary Python and are not an operating-system sandbox.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import argparse
import importlib.util
import json
import traceback
from collections.abc import Callable

from tools.io import read_json, repo_root, resolve_path

Detect = Callable[[dict], bool]


def load_detectors(directory: Path) -> list[tuple[str, Detect]]:
    if not directory.is_dir():
        raise FileNotFoundError(f"detector directory not found: {directory}")
    found: list[tuple[str, Detect]] = []
    for path in sorted(directory.glob("*.py")):
        if path.name.startswith("_") or path.name == "__init__.py":
            continue
        spec = importlib.util.spec_from_file_location(f"abl_detector_{path.stem}", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        detect = getattr(module, "detect", None)
        if not callable(detect):
            raise TypeError(f"{path.name} must define detect(run) -> bool")
        found.append((path.stem, detect))
    if not found:
        raise FileNotFoundError(f"no detectors in {directory}")
    return found


def iter_runs(paths: list[Path], runs_dir: Path | None) -> list[Path]:
    selected: list[Path] = []
    for path in paths:
        if path.is_dir():
            selected.extend(sorted(item for item in path.glob("*.json") if item.is_file()))
        elif path.is_file():
            selected.append(path)
        else:
            raise FileNotFoundError(f"run not found: {path}")
    if runs_dir is not None:
        if not runs_dir.exists():
            return selected
        selected.extend(sorted(item for item in runs_dir.glob("*.json") if item.is_file()))
    # Preserve order while dropping duplicates.
    unique: list[Path] = []
    seen: set[Path] = set()
    for path in selected:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(path)
    return unique


def evaluate(run: dict, detectors: list[tuple[str, Detect]]) -> tuple[list[str], list[str]]:
    matches: list[str] = []
    clear: list[str] = []
    for name, detect in detectors:
        result = detect(run)
        if not isinstance(result, bool):
            raise TypeError(f"{name} returned {type(result).__name__}, expected bool")
        if result:
            matches.append(name)
        else:
            clear.append(name)
    return matches, clear


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run regression detectors on attempt records.")
    parser.add_argument("--run", action="append", default=[], type=Path, help="Run JSON file or directory. Repeatable.")
    parser.add_argument("--runs-dir", default=None, help="Directory of run JSON files. Default: runs/, when --run is omitted.")
    parser.add_argument("--library", default="library/detectors")
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument("--root", type=Path, default=None)
    args = parser.parse_args(argv)

    root = (args.root or repo_root()).resolve()
    library = resolve_path(root, args.library)
    try:
        detectors = load_detectors(library)
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 2

    explicit = [resolve_path(root, path) for path in args.run]
    runs_dir: Path | None
    if args.runs_dir is not None:
        runs_dir = resolve_path(root, args.runs_dir)
    elif not explicit:
        runs_dir = root / "runs"
    else:
        runs_dir = None
    try:
        run_paths = iter_runs(explicit, runs_dir)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    results: list[dict[str, object]] = []
    broken = False
    for path in run_paths:
        try:
            run = read_json(path)
            matches, clear = evaluate(run, detectors)
        except (OSError, ValueError, TypeError) as exc:
            print(f"{path}: {exc}", file=sys.stderr)
            broken = True
            continue
        except Exception:
            print(f"{path}: detector failed\n{traceback.format_exc()}", file=sys.stderr)
            broken = True
            continue
        results.append(
            {
                "run": str(path),
                "attempt_id": run.get("attempt_id", path.stem),
                "matches": matches,
                "clear": clear,
            }
        )

    match_count = sum(len(item["matches"]) for item in results)
    payload = {
        "ok": not broken and match_count == 0,
        "run_count": len(results),
        "match_count": match_count,
        "results": results,
    }
    if args.as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        if not results and not broken:
            location = runs_dir if runs_dir is not None else "the given paths"
            print(f"no run records in {location}")
        for item in results:
            status = "MATCH" if item["matches"] else "ok"
            print(f"{item['attempt_id']}  {status}")
            for name in item["matches"]:
                print(f"  {name}  MATCH")
            for name in item["clear"]:
                print(f"  {name}  clear")
        print(f"{payload['run_count']} run(s), {match_count} match(es)")
    if broken:
        return 2
    if match_count:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
