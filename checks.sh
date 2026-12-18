#!/usr/bin/env bash
# Deterministic checks for the active program.md contract.
# Stages: Python syntax, the protected-file guard, regression detectors, unit tests.
# Pass --skip-tests or CHECKS_SKIP_TESTS=1 to run every stage except the unit tests.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

SKIP_TESTS=0
if [[ "${1:-}" == "--skip-tests" || "${CHECKS_SKIP_TESTS:-}" == "1" ]]; then
  SKIP_TESTS=1
fi

PYTHON="${PYTHON:-python3}"

echo "== syntax =="
"$PYTHON" -m compileall -q -f tools library tests

echo "== program contract and protected files =="
"$PYTHON" tools/contract.py --guard

echo "== regression detectors =="
"$PYTHON" tools/run_detectors.py --runs-dir runs

if [[ "$SKIP_TESTS" -eq 0 ]]; then
  echo "== unit tests =="
  "$PYTHON" -m unittest discover -s tests -t . -b
else
  echo "== unit tests skipped =="
fi

echo "checks passed"
