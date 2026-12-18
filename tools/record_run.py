#!/usr/bin/env python3
"""Record one ratchet attempt under runs/<attempt-id>.json.

Every attempt keeps its commit, hypothesis, diff, check output, and verdict
so later tasks can follow the lineage. This script does not keep or revert
the commit itself. The caller does that, then records the verdict here.

Call it on a clean worktree after the hypothesis commit and ``./checks.sh``,
and before writing ``library/lessons/lessons.jsonl``. A lesson written first
is part of the diff this script records.

``--verdict baseline`` (or ``--baseline``) stores an empty changed-file list
unless ``--changed-file`` is passed. The bootstrap commit adds the contract,
including protected files; recording those paths would fail
``protected_file_touched`` on every later run. ``baseline`` is not ``keep``.
``discard`` is an abandoned attempt and is a safe ``checks_passed: false``
record. The metric bar that reads ``results.tsv`` lives in
``tools/scoreboard.py`` and excludes ``discard`` and ``revert``.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import argparse
import secrets
import subprocess
from datetime import datetime, timezone

from tools.contract import parse_program
from tools.io import repo_root, resolve_path, write_json
from tools.schema import VERDICTS, validate_run

_MAX_DIFF = 200_000
RESULTS_HEADER = "commit\tattempt_id\tstatus\tmetric\tsummary"


def sanitize_tsv_field(value: str) -> str:
    """Keep one TSV row on one line."""
    cleaned = value.replace("\t", " ").replace("\r", " ").replace("\n", " ")
    return " ".join(cleaned.split())


def short_commit(commit: str) -> str:
    cleaned = sanitize_tsv_field(commit)
    if len(cleaned) >= 7:
        return cleaned[:7]
    return cleaned


def append_results_row(path: Path, fields: list[str]) -> None:
    """Append one scoreboard row, creating the header when the file is missing."""
    if len(fields) != 5:
        raise ValueError("results row needs 5 fields")
    sanitized = [sanitize_tsv_field(field) for field in fields]
    line = "\t".join(sanitized) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size == 0:
        path.write_text(RESULTS_HEADER + "\n" + line, encoding="utf-8")
        return
    existing = path.read_text(encoding="utf-8")
    first = existing.splitlines()[0].strip() if existing.splitlines() else ""
    if first != RESULTS_HEADER:
        raise ValueError(f"{path} has an unexpected header")
    with path.open("a", encoding="utf-8") as handle:
        if not existing.endswith("\n"):
            handle.write("\n")
        handle.write(line)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_attempt_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{secrets.token_hex(3)}"


def _git(root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )


def git_output(root: Path, args: list[str]) -> str:
    result = _git(root, args)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(detail or f"git {' '.join(args)} failed")
    return result.stdout.strip()


def parse_numstat(text: str) -> tuple[list[str], int, int]:
    files: list[str] = []
    insertions = 0
    deletions = 0
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        added, removed, path = parts[0], parts[1], parts[-1]
        if added != "-":
            insertions += int(added)
        if removed != "-":
            deletions += int(removed)
        files.append(path.replace("\\", "/"))
    return files, insertions, deletions


def git_identity(root: Path) -> dict[str, object]:
    """Read commit, branch, and whether the worktree has uncommitted changes."""
    commit = git_output(root, ["rev-parse", "HEAD"])
    branch_result = _git(root, ["branch", "--show-current"])
    branch = branch_result.stdout.strip() if branch_result.returncode == 0 else ""
    status = _git(root, ["status", "--porcelain"])
    return {
        "commit_sha": commit,
        "branch": branch or "HEAD",
        "worktree_dirty": bool(status.stdout.strip()),
    }


def git_diff(root: Path, *, dirty: bool) -> dict[str, object]:
    """Diff the uncommitted worktree, or the current commit when it is clean."""
    if dirty:
        numstat = _git(root, ["diff", "HEAD", "--numstat"]).stdout
        diff = _git(root, ["diff", "HEAD"]).stdout
    else:
        numstat = _git(root, ["show", "--numstat", "--format=", "HEAD"]).stdout
        diff = _git(root, ["show", "--format=", "--patch", "HEAD"]).stdout
    files, insertions, deletions = parse_numstat(numstat)
    if len(diff) > _MAX_DIFF:
        diff = diff[:_MAX_DIFF] + "\n...[diff truncated]\n"
    return {
        "files_changed": files,
        "insertions": insertions,
        "deletions": deletions,
        "diff": diff,
    }


def build_record(args: argparse.Namespace, root: Path) -> dict[str, object]:
    captured: dict[str, object] = {}
    # A baseline is the untouched tree. Auto-captured git show output on a
    # bootstrap commit lists every file that commit added, including protected
    # ones. Store an empty change unless the caller passed --changed-file.
    baseline_blank = args.verdict == "baseline" and args.changed_file is None
    need_identity = args.commit is None or args.branch is None
    need_diff_stats = not baseline_blank and (
        args.changed_file is None or args.insertions is None or args.deletions is None
    )
    need_diff_text = not baseline_blank and args.diff_file is None and not args.no_diff
    if need_identity or need_diff_stats or need_diff_text:
        captured.update(git_identity(root))
    if need_diff_stats or need_diff_text:
        captured.update(git_diff(root, dirty=bool(captured.get("worktree_dirty"))))
    if baseline_blank:
        files: list[str] = []
        insertions = 0 if args.insertions is None else args.insertions
        deletions = 0 if args.deletions is None else args.deletions
        if args.diff_file is not None:
            diff = args.diff_file.read_text(encoding="utf-8")
        else:
            diff = ""
    else:
        files = list(args.changed_file) if args.changed_file is not None else list(captured.get("files_changed") or [])
        insertions = args.insertions if args.insertions is not None else int(captured.get("insertions") or 0)
        deletions = args.deletions if args.deletions is not None else int(captured.get("deletions") or 0)
        if args.diff_file is not None:
            diff = args.diff_file.read_text(encoding="utf-8")
        elif args.no_diff:
            diff = ""
        else:
            diff = str(captured.get("diff") or "")
    commit = args.commit or str(captured.get("commit_sha") or "")
    branch = args.branch or str(captured.get("branch") or "")
    task_id = args.task_id
    if not task_id:
        program_path = resolve_path(root, args.program)
        if not program_path.is_file():
            raise RuntimeError("pass --task-id or a readable --program")
        task_id = str(parse_program(program_path.read_text(encoding="utf-8")).get("task_id") or "")
        if not task_id:
            raise RuntimeError("program.md has no task id; pass --task-id")
    check_output = args.check_output
    if args.check_output_file is not None:
        check_output = args.check_output_file.read_text(encoding="utf-8")
    record: dict[str, object] = {
        "attempt_id": args.attempt_id or new_attempt_id(),
        "timestamp": utc_now(),
        "commit_sha": commit,
        "branch": branch,
        "hypothesis": args.hypothesis.strip(),
        "diff_stats": {
            "files_changed": files,
            "insertions": insertions,
            "deletions": deletions,
        },
        "diff": diff if isinstance(diff, str) else "",
        "check_output": check_output or "",
        "checks_passed": bool(args.checks_passed),
        "verdict": args.verdict,
        "task_id": task_id,
        "program": str(args.program),
    }
    if "worktree_dirty" in captured and args.changed_file is None:
        record["worktree_dirty"] = bool(captured["worktree_dirty"])
    if args.notes:
        record["notes"] = args.notes.strip()
    if args.claimed_done:
        record["claimed_done"] = True
    if args.metric is None:
        record["metric"] = "pass" if record["checks_passed"] else "fail"
    else:
        record["metric"] = args.metric
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record one attempt in runs/.")
    parser.add_argument("--hypothesis", required=True)
    parser.add_argument(
        "--verdict",
        choices=VERDICTS,
        help="keep, revert, escalate, baseline, or discard. baseline is the untouched tree, not a keep.",
    )
    parser.add_argument(
        "--baseline",
        action="store_true",
        help="Record an untouched baseline: verdict baseline and an empty changed-file list.",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--checks-passed", action="store_true")
    group.add_argument("--checks-failed", action="store_true")
    parser.add_argument("--task-id", default="")
    parser.add_argument("--attempt-id", default="")
    parser.add_argument("--program", default="program.md")
    parser.add_argument("--runs-dir", default="runs")
    parser.add_argument("--check-output", default="")
    parser.add_argument("--check-output-file", type=Path)
    parser.add_argument("--commit", default=None)
    parser.add_argument("--branch", default=None)
    parser.add_argument("--changed-file", action="append", default=None)
    parser.add_argument("--insertions", type=int, default=None)
    parser.add_argument("--deletions", type=int, default=None)
    parser.add_argument("--diff-file", type=Path)
    parser.add_argument("--no-diff", action="store_true")
    parser.add_argument("--notes", default="")
    parser.add_argument("--claimed-done", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--results-tsv", default="results.tsv", help="Scoreboard file. Created with a header when missing.")
    parser.add_argument("--metric", default=None, help="Scoreboard metric. Defaults to pass or fail from the checks.")
    args = parser.parse_args(argv)
    if args.baseline:
        if args.verdict not in (None, "baseline"):
            print("--baseline records verdict baseline; do not pass a different --verdict", file=sys.stderr)
            return 2
        args.verdict = "baseline"
    elif not args.verdict:
        print("pass --verdict or --baseline", file=sys.stderr)
        return 2

    root = (args.root or repo_root()).resolve()
    try:
        record = build_record(args, root)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    problems = validate_run(record)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return 2
    runs_dir = resolve_path(root, args.runs_dir)
    destination = runs_dir / f"{record['attempt_id']}.json"
    if destination.exists() and not args.force:
        print(f"attempt already recorded: {destination}", file=sys.stderr)
        return 2
    write_json(destination, record)
    scoreboard = resolve_path(root, args.results_tsv)
    try:
        append_results_row(
            scoreboard,
            [
                short_commit(str(record["commit_sha"])),
                str(record["attempt_id"]),
                str(record["verdict"]),
                str(record["metric"]),
                str(record["hypothesis"]),
            ],
        )
    except (OSError, ValueError) as exc:
        destination.unlink(missing_ok=True)
        print(str(exc), file=sys.stderr)
        return 2
    print(destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
