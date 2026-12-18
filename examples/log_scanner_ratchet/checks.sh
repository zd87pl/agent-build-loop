#!/usr/bin/env bash
# Tests decide the exit code. The benchmark still prints when tests fail.
set -u
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$root" || exit 1
python3 -m unittest discover -s . -p 'test_*.py' -b
test_status=$?
python3 bench.py
bench_status=$?
if [[ "$test_status" -ne 0 ]]; then
  exit "$test_status"
fi
exit "$bench_status"
