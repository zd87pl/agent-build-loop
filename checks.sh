#!/usr/bin/env bash
# Deterministic checks for the active program.md contract.
# Stages: Python syntax, the protected-file guard, regression detectors,
# unit tests, an optional benchmark.sh, then a report.
# Every stage runs and reports. An earlier failure does not skip a later
# stage, so a wrong attempt can still show a benchmark. The script exits
# non-zero after the report when any stage failed.
# discard and revert rows are not the metric bar; see tools/scoreboard.py.
# Pass --skip-tests or CHECKS_SKIP_TESTS=1 to run every stage except the unit tests.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT" || exit 1

SKIP_TESTS=0
if [[ "${1:-}" == "--skip-tests" || "${CHECKS_SKIP_TESTS:-}" == "1" ]]; then
  SKIP_TESTS=1
fi

PYTHON="${PYTHON:-python3}"
failed=0

run_stage() {
  local name="$1"
  shift
  local code=0
  echo "== ${name} =="
  "$@" && code=0 || code=$?
  if [[ "$code" -gt "$failed" ]]; then
    failed="$code"
  fi
}

run_stage "syntax" "$PYTHON" -m compileall -q -f tools library tests

run_stage "program contract and protected files" "$PYTHON" tools/contract.py --guard

run_stage "regression detectors" "$PYTHON" tools/run_detectors.py --runs-dir runs

if [[ "$SKIP_TESTS" -eq 0 ]]; then
  run_stage "unit tests" "$PYTHON" -m unittest discover -s tests -t . -b
else
  echo "== unit tests skipped =="
fi

# A task may drop a benchmark here. It still runs when unit tests fail,
# so a wrong-but-fast attempt reports its number. That number becomes the
# bar only after a keep or a baseline records it; discard and revert do not.
if [[ -f "$ROOT/benchmark.sh" ]]; then
  run_stage "benchmark" bash "$ROOT/benchmark.sh"
fi

echo "== report =="
if [[ "$failed" -ne 0 ]]; then
  echo "checks failed"
  exit "$failed"
fi
echo "checks passed"
