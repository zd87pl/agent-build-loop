#!/usr/bin/env python3
"""Record a model-versus-harness failure and, when one was learned, a lesson.

Classifications use library/taxonomy.json. A lesson is appended to
library/lessons/lessons.jsonl only when cue, lesson, evidence, and outcome
are all provided. Lessons transfer. They are not a second verdict.

``--lesson-only`` appends that lesson without a failure classification, so a
win or a simplification has somewhere to go. It does not invent a side or a
category.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import argparse
import json
from datetime import datetime, timezone

from tools.io import append_jsonl, read_json, repo_root, resolve_path
from tools.schema import LESSON_OUTCOMES, validate_classification, validate_lesson


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_taxonomy(path: Path) -> dict:
    data = read_json(path)
    sides = data.get("sides")
    categories = data.get("categories")
    if not isinstance(sides, list) or not all(isinstance(item, str) for item in sides):
        raise ValueError(f"{path} sides must be a list of strings")
    if not isinstance(categories, dict) or not categories:
        raise ValueError(f"{path} categories must be an object")
    for name, body in categories.items():
        if not isinstance(body, dict):
            raise ValueError(f"{path} category {name} must be an object")
        for side in sides:
            if not isinstance(body.get(side), str) or not body.get(side, "").strip():
                raise ValueError(f"{path} category {name} is missing a {side} description")
    return data


def _lesson_from_args(args: argparse.Namespace) -> dict[str, str] | None:
    """Build a lesson dict, or None when no lesson fields were passed.

    Returns the dict when cue, lesson, and outcome are all set. The caller
    validates it. A partial set is an error and raises ValueError.
    """
    cue = args.cue.strip()
    lesson_text = args.lesson.strip()
    outcome = args.outcome.strip()
    bits = [cue, lesson_text, outcome]
    if args.lesson_only or any(bits):
        if not all(bits):
            raise ValueError("a lesson needs --cue, --lesson, and --outcome together")
    else:
        return None
    return {
        "cue": cue,
        "lesson": lesson_text,
        "evidence": args.lesson_evidence.strip() or args.evidence.strip(),
        "task_id": args.task_id.strip(),
        "outcome": outcome,
    }


def _append_lesson(path: Path, lesson: dict[str, str]) -> list[str]:
    problems = validate_lesson(lesson)
    if problems:
        return problems
    append_jsonl(path, lesson)
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Classify a failure and optionally append a lesson.")
    parser.add_argument(
        "--lesson-only",
        action="store_true",
        help="Append a cue/lesson/evidence lesson without a failure classification.",
    )
    parser.add_argument("--attempt-id", default="")
    parser.add_argument("--task-id", default="")
    parser.add_argument("--side", default="")
    parser.add_argument("--category", default="")
    parser.add_argument("--summary", default="")
    parser.add_argument("--evidence", default="")
    parser.add_argument("--cue", default="")
    parser.add_argument("--lesson", default="")
    parser.add_argument("--outcome", default="", choices=("", *LESSON_OUTCOMES))
    parser.add_argument("--lesson-evidence", default="")
    parser.add_argument("--taxonomy", default="library/taxonomy.json")
    parser.add_argument("--classifications", default="library/classifications.jsonl")
    parser.add_argument("--lessons", default="library/lessons/lessons.jsonl")
    parser.add_argument("--root", type=Path, default=None)
    args = parser.parse_args(argv)

    root = (args.root or repo_root()).resolve()
    if not args.task_id.strip():
        print("pass --task-id", file=sys.stderr)
        return 2

    try:
        lesson = _lesson_from_args(args)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if args.lesson_only:
        if lesson is None:
            print("a lesson needs --cue, --lesson, and --outcome together", file=sys.stderr)
            return 2
        problems = _append_lesson(resolve_path(root, args.lessons), lesson)
        if problems:
            for problem in problems:
                print(problem, file=sys.stderr)
            return 2
        print(f"lesson appended ({lesson['outcome']})")
        return 0

    for flag, value in (
        ("--attempt-id", args.attempt_id),
        ("--side", args.side),
        ("--category", args.category),
        ("--summary", args.summary),
    ):
        if not value.strip():
            print(f"pass {flag}", file=sys.stderr)
            return 2

    taxonomy_path = resolve_path(root, args.taxonomy)
    try:
        taxonomy = load_taxonomy(taxonomy_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    sides = set(taxonomy["sides"])
    categories = set(taxonomy["categories"])
    if args.side not in sides:
        print(f"side must be one of {', '.join(sorted(sides))}", file=sys.stderr)
        return 2
    if args.category not in categories:
        print(f"category must be one of {', '.join(sorted(categories))}", file=sys.stderr)
        return 2

    classification = {
        "attempt_id": args.attempt_id,
        "task_id": args.task_id.strip(),
        "side": args.side,
        "category": args.category,
        "summary": args.summary.strip(),
        "evidence": args.evidence.strip(),
        "timestamp": utc_now(),
    }
    problems = validate_classification(classification, sides=sides, categories=categories)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return 2

    if lesson is not None:
        lesson_problems = validate_lesson(lesson)
        if lesson_problems:
            for problem in lesson_problems:
                print(problem, file=sys.stderr)
            return 2

    append_jsonl(resolve_path(root, args.classifications), classification)
    print(f"classification appended ({args.side}/{args.category})")

    if lesson is not None:
        append_jsonl(resolve_path(root, args.lessons), lesson)
        print(f"lesson appended ({lesson['outcome']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
