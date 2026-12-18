"""Validators for run records, lessons, and failure classifications."""

from __future__ import annotations

import re

# baseline is the untouched tree, not a keep.
# discard is an abandoned attempt. Pair it with checks_passed false when
# the checks did not pass. Neither verdict is a success claim.
VERDICTS = ("keep", "revert", "escalate", "baseline", "discard")
LESSON_OUTCOMES = ("helped", "hurt", "no_observed_effect", "confounded")
RUN_REQUIRED = (
    "attempt_id",
    "timestamp",
    "commit_sha",
    "branch",
    "hypothesis",
    "diff_stats",
    "check_output",
    "checks_passed",
    "verdict",
    "task_id",
)
LESSON_REQUIRED = ("cue", "lesson", "evidence", "task_id", "outcome")
CLASSIFICATION_REQUIRED = (
    "attempt_id",
    "task_id",
    "side",
    "category",
    "summary",
    "evidence",
    "timestamp",
)

_ATTEMPT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _nonempty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_run(run: object) -> list[str]:
    """Return human-readable problems. An empty list means the record is valid."""
    if not isinstance(run, dict):
        return ["run is not a JSON object"]
    problems: list[str] = []
    for key in RUN_REQUIRED:
        if key not in run:
            problems.append(f"missing {key}")
    attempt_id = run.get("attempt_id")
    if "attempt_id" in run and not (isinstance(attempt_id, str) and _ATTEMPT_ID.fullmatch(attempt_id)):
        problems.append("attempt_id must match ^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
    timestamp = run.get("timestamp")
    if "timestamp" in run and not (isinstance(timestamp, str) and _TIMESTAMP.fullmatch(timestamp)):
        problems.append("timestamp must be UTC YYYY-MM-DDTHH:MM:SSZ")
    for key in ("commit_sha", "branch", "hypothesis", "task_id"):
        if key in run and not _nonempty_str(run.get(key)):
            problems.append(f"{key} must be a non-empty string")
    if "check_output" in run and not isinstance(run.get("check_output"), str):
        problems.append("check_output must be a string")
    if "checks_passed" in run and not isinstance(run.get("checks_passed"), bool):
        problems.append("checks_passed must be a boolean")
    verdict = run.get("verdict")
    if "verdict" in run and verdict not in VERDICTS:
        problems.append(f"verdict must be one of {', '.join(VERDICTS)}")
    stats = run.get("diff_stats")
    if "diff_stats" in run:
        if not isinstance(stats, dict):
            problems.append("diff_stats must be an object")
        else:
            files = stats.get("files_changed")
            if not isinstance(files, list) or not all(isinstance(item, str) for item in files):
                problems.append("diff_stats.files_changed must be a list of strings")
            for key in ("insertions", "deletions"):
                if not _is_int(stats.get(key)) or stats.get(key) < 0:
                    problems.append(f"diff_stats.{key} must be a non-negative integer")
    if "diff" in run and not isinstance(run.get("diff"), str):
        problems.append("diff must be a string")
    if "claimed_done" in run and not isinstance(run.get("claimed_done"), bool):
        problems.append("claimed_done must be a boolean")
    if "worktree_dirty" in run and not isinstance(run.get("worktree_dirty"), bool):
        problems.append("worktree_dirty must be a boolean")
    if "protected_files" in run:
        files = run.get("protected_files")
        if not isinstance(files, list) or not all(isinstance(item, str) for item in files):
            problems.append("protected_files must be a list of strings")
    if "labels" in run and not isinstance(run.get("labels"), dict):
        problems.append("labels must be an object")
    return problems


def validate_lesson(lesson: object) -> list[str]:
    if not isinstance(lesson, dict):
        return ["lesson is not a JSON object"]
    problems: list[str] = []
    for key in LESSON_REQUIRED:
        if key not in lesson:
            problems.append(f"missing {key}")
    for key in ("cue", "lesson", "evidence", "task_id"):
        if key in lesson and not _nonempty_str(lesson.get(key)):
            problems.append(f"{key} must be a non-empty string")
    outcome = lesson.get("outcome")
    if "outcome" in lesson and outcome not in LESSON_OUTCOMES:
        problems.append(f"outcome must be one of {', '.join(LESSON_OUTCOMES)}")
    return problems


def validate_classification(
    record: object,
    *,
    sides: set[str],
    categories: set[str],
) -> list[str]:
    if not isinstance(record, dict):
        return ["classification is not a JSON object"]
    problems: list[str] = []
    for key in CLASSIFICATION_REQUIRED:
        if key not in record:
            problems.append(f"missing {key}")
    for key in ("attempt_id", "task_id", "summary"):
        if key in record and not _nonempty_str(record.get(key)):
            problems.append(f"{key} must be a non-empty string")
    if "evidence" in record and not isinstance(record.get("evidence"), str):
        problems.append("evidence must be a string")
    timestamp = record.get("timestamp")
    if "timestamp" in record and not (isinstance(timestamp, str) and _TIMESTAMP.fullmatch(timestamp)):
        problems.append("timestamp must be UTC YYYY-MM-DDTHH:MM:SSZ")
    side = record.get("side")
    if "side" in record and side not in sides:
        problems.append(f"side must be one of {', '.join(sorted(sides))}")
    category = record.get("category")
    if "category" in record and category not in categories:
        problems.append(f"category must be one of {', '.join(sorted(categories))}")
    return problems
