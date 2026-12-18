# Program

Task id: log-scanner

## Objective

Parse error records out of log lines. Keep a scanner change only when the unit tests pass. A faster inspection clock that fails tests is discarded and does not set the metric bar.

## Scope

### Editable

- `scanner.py`
- `test_scanner.py`
- `bench.py`
- `engine.py`
- `cases.py`

### Protected

- `program.md`
- `checks.sh`
- `NOTICE`

## Deterministic Checks

- `./checks.sh`

## Baseline

The first run records the untouched scanner before any edit.

## Simplicity

Equal or better latency in fewer lines than the previous keep is a win. A faster benchmark that fails tests is not the number to beat.

## Budget

- Attempts: 4
- Time: 10 minutes
- Complexity: one scanner change per attempt

## Keep / Revert

- **baseline** records the untouched scanner. It is not a keep.
- **keep** when `./checks.sh` exits 0.
- **discard** when the checks fail. A discard does not set the metric bar.
- **revert** when a protected file would have to change.

## Human Escalation

- Merging a pull request
- Changing `NOTICE`
