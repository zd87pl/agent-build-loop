# Log scanner ratchet

A zero-dependency fixture for `python3 tools/demo.py`. It is a four-attempt dry run of a log-line scanner: unit tests plus an inspection-clock benchmark. The demo copies this directory into a temporary git repository, so running it does not change the clone you are in.

## Clock

`engine.py` counts characters each scanner declares it read. 10,000 inspections are reported as 1.00 ms. The corpus sizes are fixed, so the four figures are the same on every machine:

| Scanner | Lines | Clock | Tests | Verdict |
| --- | --- | --- | --- | --- |
| `scanner_v0.py` | 33 | 27.37 ms | pass | baseline |
| `scanner_v1.py` | 53 | 19.68 ms | pass | keep |
| `scanner_v2.py` | 42 | 11.28 ms | 6 failed | discard, then revert |
| `scanner_v3.py` | 40 | 17.80 ms | pass | keep (−35% vs baseline) |

`scanner_v2.py` is the fastest and the wrong one. On the reference corpus its records match the others, because that corpus is the happy path. The unit tests cover the lines it mishandles. `tools/scoreboard.py` leaves that 11.28 ms row out of the bar.

This clock is not a wall-clock timer. Wall time moves between machines; the pass counts do not.

## Contract

`program.md` is the task the temporary repository runs. `program.md`, `checks.sh`, and `NOTICE` are protected. `./checks.sh` runs the unit tests and still prints the benchmark when tests fail.
