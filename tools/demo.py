#!/usr/bin/env python3
"""Run the log-scanner ratchet in a temporary git repository.

No API key, no install, and no writes to the clone that contains this file.
The inspection clock (10,000 inspections = 1 ms) is what makes the latency
column identical on every machine. ``examples/log_scanner_ratchet/README.md``
describes the four scanners.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "examples" / "log_scanner_ratchet"
if str(FIXTURE) not in sys.path:
    sys.path.insert(0, str(FIXTURE))

import reference  # noqa: E402

GIT_DATE = "2026-01-15T12:00:00+00:00"
COPIED = (
    ".gitignore",
    "NOTICE",
    "bench.py",
    "cases.py",
    "checks.sh",
    "engine.py",
    "program.md",
    "test_scanner.py",
)


def _git_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": "agent-build-loop demo",
            "GIT_AUTHOR_EMAIL": "demo@example.com",
            "GIT_COMMITTER_NAME": "agent-build-loop demo",
            "GIT_COMMITTER_EMAIL": "demo@example.com",
            "GIT_AUTHOR_DATE": GIT_DATE,
            "GIT_COMMITTER_DATE": GIT_DATE,
        }
    )
    return env


def _run(cmd: list[str], root: Path, env: dict[str, str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, check=False)
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"{' '.join(cmd)} failed ({result.returncode}): {detail}")
    return result


def _git(root: Path, env: dict[str, str], *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return _run(["git", *args], root, env, check=check)


def _populate(root: Path) -> None:
    for name in COPIED:
        shutil.copyfile(FIXTURE / name, root / name)
    checks = root / "checks.sh"
    checks.chmod(checks.stat().st_mode | 0o111)
    _install(root, "scanner_v0.py")


def _install(root: Path, name: str) -> None:
    shutil.copyfile(FIXTURE / name, root / "scanner.py")


def _init(root: Path, env: dict[str, str]) -> None:
    _git(root, env, "init", "-b", "main")
    _git(root, env, "config", "user.name", "agent-build-loop demo")
    _git(root, env, "config", "user.email", "demo@example.com")
    _git(root, env, "config", "commit.gpgsign", "false")
    _git(root, env, "add", ".")
    _git(root, env, "commit", "-m", "baseline scanner")


def _commit_scanner(root: Path, env: dict[str, str], message: str) -> str:
    _git(root, env, "add", "scanner.py")
    _git(root, env, "commit", "-m", message)
    return _head(root, env)


def _head(root: Path, env: dict[str, str]) -> str:
    return _git(root, env, "rev-parse", "HEAD").stdout.strip()[:7]


def _checks(root: Path, env: dict[str, str]) -> tuple[int, str, int, int, str]:
    result = _run(["./checks.sh"], root, env, check=False)
    text = result.stdout + result.stderr
    match = re.search(r"benchmark_ms=(\d+\.\d+)", text)
    ran = re.search(r"Ran (\d+) tests?", text)
    if match is None or ran is None:
        raise RuntimeError(f"checks output was not recognizable:\n{text}")
    total = int(ran.group(1))
    failed_match = re.search(r"failures=(\d+)", text)
    failed = int(failed_match.group(1)) if failed_match else 0
    if result.returncode == 0:
        failed = 0
    passed = total - failed
    return result.returncode, match.group(1), passed, failed, text


def _record(
    root: Path,
    env: dict[str, str],
    *,
    attempt_id: str,
    hypothesis: str,
    metric: str,
    check_output: str,
    baseline: bool,
    passed: bool,
) -> None:
    cmd = [
        sys.executable,
        str(REPO / "tools" / "record_run.py"),
        "--hypothesis",
        hypothesis,
        "--attempt-id",
        attempt_id,
        "--task-id",
        "log-scanner",
        "--root",
        str(root),
        "--runs-dir",
        "runs",
        "--results-tsv",
        "results.tsv",
        "--metric",
        metric,
        "--check-output",
        check_output,
        "--no-diff",
    ]
    if baseline:
        cmd.extend(["--baseline", "--checks-passed"])
    elif passed:
        cmd.extend(["--verdict", "keep", "--checks-passed"])
    else:
        cmd.extend(["--verdict", "discard", "--checks-failed"])
    _run(cmd, root, env)


def _diagnose_failure(root: Path, env: dict[str, str]) -> str:
    result = _run(
        [
            sys.executable,
            str(REPO / "tools" / "diagnose.py"),
            "--root",
            str(root),
            "--taxonomy",
            str(REPO / "library" / "taxonomy.json"),
            "--classifications",
            str(root / "runs" / "classifications.jsonl"),
            "--lessons",
            str(root / "runs" / "lessons.jsonl"),
            "--attempt-id",
            "a2",
            "--task-id",
            "log-scanner",
            "--side",
            "model",
            "--category",
            "grader",
            "--summary",
            "The faster scanner optimized latency and failed 6 tests.",
            "--evidence",
            "checks failed with 6 failures while the inspection clock dropped to 11.28 ms.",
        ],
        root,
        env,
    )
    line = result.stdout.strip().splitlines()[-1]
    if line != "classification appended (model/grader)":
        raise RuntimeError(f"unexpected diagnose output: {line}")
    return line


def _lesson(root: Path, env: dict[str, str]) -> str:
    result = _run(
        [
            sys.executable,
            str(REPO / "tools" / "diagnose.py"),
            "--lesson-only",
            "--root",
            str(root),
            "--lessons",
            str(root / "runs" / "lessons.jsonl"),
            "--task-id",
            "log-scanner",
            "--cue",
            "A scanner is faster than the baseline and shorter than the previous keep, and the tests pass.",
            "--lesson",
            "Keep the simpler faster implementation. Discard a latency win that fails tests, and do not let that row set the metric bar.",
            "--evidence",
            "a3 kept at 17.80 ms and 40 lines; a2 discarded at 11.28 ms after 6 test failures.",
            "--outcome",
            "helped",
        ],
        root,
        env,
    )
    line = result.stdout.strip().splitlines()[-1]
    if line != "lesson appended (helped)":
        raise RuntimeError(f"unexpected lesson output: {line}")
    return line


def _guard(root: Path, env: dict[str, str]) -> str:
    notice = root / "NOTICE"
    notice.write_text(notice.read_text(encoding="utf-8") + "unauthorized\n", encoding="utf-8")
    result = _run(
        [sys.executable, str(REPO / "tools" / "contract.py"), "--guard", "--root", str(root)],
        root,
        env,
        check=False,
    )
    if result.returncode == 0:
        raise RuntimeError("protected-file guard accepted an edit to NOTICE")
    problems = [line for line in result.stderr.splitlines() if line.strip()]
    if problems != ["protected file modified: NOTICE"]:
        raise RuntimeError(f"unexpected guard output: {problems}")
    return problems[0]


def _detectors(root: Path, env: dict[str, str]) -> str:
    result = _run(
        [
            sys.executable,
            str(REPO / "tools" / "run_detectors.py"),
            "--root",
            str(root),
            "--runs-dir",
            "runs",
            "--library",
            str(REPO / "library" / "detectors"),
        ],
        root,
        env,
    )
    if "0 match" not in result.stdout:
        raise RuntimeError(result.stdout + result.stderr)
    return result.stdout.rstrip()


def _scoreboard(root: Path, env: dict[str, str]) -> str:
    result = _run(
        [sys.executable, str(REPO / "tools" / "scoreboard.py"), "results.tsv", "--root", str(root)],
        root,
        env,
    )
    bar = result.stdout.strip()
    if bar != reference.EXPECTED_MS["v3"]:
        raise RuntimeError(f"scoreboard bar {bar} != {reference.EXPECTED_MS['v3']}")
    return bar


def _expect(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _attempt(
    root: Path,
    env: dict[str, str],
    *,
    attempt_id: str,
    scanner: str,
    message: str,
    hypothesis: str,
    baseline: bool,
    expect_pass: bool,
    first: bool,
) -> None:
    if not first:
        _install(root, scanner)
        _commit_scanner(root, env, message)
    code, ms, passed, failed, output = _checks(root, env)
    loc = reference.line_count(scanner)
    expect_ms = reference.EXPECTED_MS[scanner.removeprefix("scanner_").removesuffix(".py")]
    _expect(ms == expect_ms, f"{attempt_id} clock {ms} != {expect_ms}")
    _expect((code == 0) is expect_pass, f"{attempt_id} exit {code}")
    if expect_pass:
        _expect(failed == 0 and passed == 10, f"{attempt_id} tests {passed}/{failed}")
        tests = "10 passed"
    else:
        _expect(passed == 4 and failed == 6, f"{attempt_id} tests {passed} passed, {failed} failed")
        tests = "4 passed, 6 failed"
    _record(
        root,
        env,
        attempt_id=attempt_id,
        hypothesis=hypothesis,
        metric=ms,
        check_output=output,
        baseline=baseline,
        passed=expect_pass,
    )
    label = "baseline" if baseline else ("keep" if expect_pass else "discard")
    sha = _head(root, env)
    print(f"attempt {attempt_id[-1]}  {label}")
    print(f"  hypothesis  {hypothesis}")
    print(f"  scanner.py  {loc} lines")
    print(f"  tests       {tests}")
    print(f"  benchmark   {ms} ms")
    print(f"  verdict     {label}")
    print(f"  commit      {sha}")


def main() -> int:
    try:
        reference.verify()
    except AssertionError as exc:
        print(f"fixture drift: {exc}", file=sys.stderr)
        return 1
    env = _git_env()
    try:
        with tempfile.TemporaryDirectory(prefix="abl-demo-") as tmp:
            root = Path(tmp)
            _populate(root)
            _init(root, env)
            print("log scanner ratchet")
            print("temporary worktree, deleted on exit")
            print("inspection clock: 10,000 inspections = 1.00 ms")
            print()
            _attempt(
                root,
                env,
                attempt_id="a0",
                scanner="scanner_v0.py",
                message="baseline scanner",
                hypothesis="Untouched scanner.",
                baseline=True,
                expect_pass=True,
                first=True,
            )
            print()
            _attempt(
                root,
                env,
                attempt_id="a1",
                scanner="scanner_v1.py",
                message="compiled level pattern",
                hypothesis="Read each line twice with a compiled level pattern.",
                baseline=False,
                expect_pass=True,
                first=False,
            )
            print()
            _attempt(
                root,
                env,
                attempt_id="a2",
                scanner="scanner_v2.py",
                message="skip validation",
                hypothesis="Skip validation and reject comments on the first character.",
                baseline=False,
                expect_pass=False,
                first=False,
            )
            diagnosed = _diagnose_failure(root, env)
            _git(root, env, "revert", "--no-edit", "HEAD")
            print(f"  diagnose    {diagnosed}")
            print("  git         reverted")
            print()
            _attempt(
                root,
                env,
                attempt_id="a3",
                scanner="scanner_v3.py",
                message="fewer reads, fewer helpers",
                hypothesis="One read for non-errors, two for errors, fewer helpers.",
                baseline=False,
                expect_pass=True,
                first=False,
            )
            drop = reference.latency_drop_percent()
            print(f"  simplicity  -{drop}% vs baseline, {reference.EXPECTED_LOC['scanner_v3.py']} lines vs {reference.EXPECTED_LOC['scanner_v1.py']}")
            print(f"  lesson      {_lesson(root, env)}")
            print()
            print("protected-file guard")
            print("  edit        NOTICE")
            print("  command     python3 tools/contract.py --guard")
            print(f"  result      {_guard(root, env)}")
            print()
            print("results.tsv")
            print((root / "results.tsv").read_text(encoding="utf-8"), end="")
            print()
            print("scoreboard bar")
            print(_scoreboard(root, env))
            print()
            print("detectors")
            print(_detectors(root, env))
    except (OSError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
