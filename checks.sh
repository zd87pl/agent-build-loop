#!/usr/bin/env bash
# Deterministic checks for the active program.md contract.
# Stages: Python syntax, the protected-file guard, regression detectors,
# unit tests, an optional benchmark.sh, then a report.
# Every stage runs and reports. An earlier failure does not skip a later
# stage, so a wrong attempt can still show a benchmark. The script exits
# non-zero after the report when any stage failed.
# discard and revert rows are not the metric bar; see tools/scoreboard.py.
# Pass --skip-tests or CHECKS_SKIP_TESTS=1 to run every stage except the unit tests.
# Pass --repeat N or CHECKS_REPEAT=N (default 1) to require N consecutive
# passing runs. N=1 does not change this script's speed or output.
# CONTRACT_BASELINE_REF, when set, is read by tools/contract.py --guard.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT" || exit 1

SKIP_TESTS=0
if [[ "${CHECKS_SKIP_TESTS:-}" == "1" ]]; then
  SKIP_TESTS=1
fi

REPEAT="${CHECKS_REPEAT:-1}"
if [[ -z "${REPEAT//[[:space:]]/}" ]]; then
  REPEAT=1
fi
REPEAT="${REPEAT//[[:space:]]/}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-tests)
      SKIP_TESTS=1
      shift
      ;;
    --repeat)
      if [[ $# -lt 2 ]]; then
        echo "repeat count must be a positive integer" >&2
        exit 2
      fi
      REPEAT="${2//[[:space:]]/}"
      shift 2
      ;;
    --repeat=*)
      REPEAT="${1#--repeat=}"
      REPEAT="${REPEAT//[[:space:]]/}"
      shift
      ;;
    *)
      echo "unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ ! "$REPEAT" =~ ^[1-9][0-9]*$ ]]; then
  echo "repeat count must be a positive integer" >&2
  exit 2
fi

# More than one run is an outer loop. A child invocation executes the stages
# once, so the default path below stays a single pass with the same output.
if [[ "$REPEAT" -gt 1 && -z "${CHECKS_REPEAT_CHILD:-}" ]]; then
  worst_status=0
  worst_n=0
  worst_file=""
  child_args=()
  if [[ "$SKIP_TESTS" -eq 1 ]]; then
    child_args+=(--skip-tests)
  fi
  cleanup_worst() {
    if [[ -n "$worst_file" ]]; then
      rm -f "$worst_file"
    fi
  }
  trap cleanup_worst EXIT
  for ((n = 1; n <= REPEAT; n++)); do
    echo "== repeat ${n}/${REPEAT} =="
    log_file="$(mktemp)"
    CHECKS_REPEAT_CHILD=1 CHECKS_REPEAT=1 bash "$ROOT/checks.sh" "${child_args[@]}" 2>&1 | tee "$log_file"
    status=$?
    if [[ "$status" -ne 0 ]]; then
      if [[ "$worst_status" -eq 0 || "$status" -gt "$worst_status" ]]; then
        if [[ -n "$worst_file" ]]; then
          rm -f "$worst_file"
        fi
        worst_file="$log_file"
        worst_status=$status
        worst_n=$n
      else
        rm -f "$log_file"
      fi
    else
      rm -f "$log_file"
    fi
  done
  echo "== repeat summary =="
  if [[ "$worst_status" -ne 0 ]]; then
    if [[ "$worst_n" -ne "$REPEAT" && -n "$worst_file" ]]; then
      echo "== worst run ${worst_n}/${REPEAT} =="
      cat "$worst_file"
    fi
    echo "worst run: ${worst_n} of ${REPEAT} (exit ${worst_status})"
    echo "checks failed"
    exit "$worst_status"
  fi
  echo "${REPEAT} of ${REPEAT} passed"
  echo "checks passed"
  exit 0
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
