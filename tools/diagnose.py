#!/usr/bin/env python3
"""Record a model-versus-harness failure and, when one was learned, a lesson.

Classifications use library/taxonomy.json. A lesson is appended to
library/lessons/lessons.jsonl only when cue, lesson, evidence, and outcome
are all provided. Lessons transfer. They are not a second verdict.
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Classify a failure and optionally append a lesson.")
    parser.add_argument("--attempt-id", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--side", required=True)
    parser.add_argument("--category", required=True)
    parser.add_argument("--summary", required=True)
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
        "task_id": args.task_id,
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

    lesson_bits = [args.cue.strip(), args.lesson.strip(), args.outcome.strip()]
    if any(lesson_bits) and not all(lesson_bits):
        print("a lesson needs --cue, --lesson, and --outcome together", file=sys.stderr)
        return 2

    append_jsonl(resolve_path(root, args.classifications), classification)
    print(f"classification appended ({args.side}/{args.category})")

    if all(lesson_bits):
        evidence = args.lesson_evidence.strip() or args.evidence.strip()
        lesson = {
            "cue": args.cue.strip(),
            "lesson": args.lesson.strip(),
            "evidence": evidence,
            "task_id": args.task_id,
            "outcome": args.outcome,
        }
        lesson_problems = validate_lesson(lesson)
        if lesson_problems:
            for problem in lesson_problems:
                print(problem, file=sys.stderr)
            return 2
        append_jsonl(resolve_path(root, args.lessons), lesson)
        print(f"lesson appended ({args.outcome})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
