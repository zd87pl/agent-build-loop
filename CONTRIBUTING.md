# Contributing

Issues and pull requests are welcome. The loop is small on purpose: a contract, a check, a record, a diagnosis. A change that keeps `./checks.sh` passing and makes the repository easier to run is the right size.

## Run the checks

Python 3.11 or newer. No install.

```bash
./checks.sh > run.log 2>&1
tail -n 20 run.log
```

The script exits 0 only when every stage passed. The last line is `checks passed` or `checks failed`.

The demo is part of the unit tests:

```bash
python3 tools/demo.py
```

It must exit 0 and leave `git status` unchanged.

## Add a detector

A detector is a module in `library/detectors/` with `detect(run) -> bool`. True means the regression is present. `./checks.sh` fails the run when any detector returns true.

- Name the module after the pattern. Skip names that start with `_`.
- Read the run record. Do not shell out, and do not reach for the network.
- `baseline` is the untouched tree. Do not treat it as a keep.
- A `discard` recorded with `checks_passed` false is a valid lineage row. It is not an unverified claim.
- Add a unit test under `tests/` that feeds a small record and checks both the match and the clear case.

`library/detectors/README.md` describes the two detectors that ship here.

## Add a lesson

Lessons are appended by `tools/diagnose.py`, not by hand, so the line is validated. Write the lesson after `record_run.py`, on a tree that has already been recorded. `--lesson-only` is for a win or a simplification. A failure classification uses `--side` and `--category` from `library/taxonomy.json`.

## Pull requests

Use a branch. Fill in the pull request template. Run `./checks.sh` and say that it passed.

Please do not:

- Add a required third-party dependency. Optional extras in `pyproject.toml` stay optional.
- Edit `LICENSE` inside an agent attempt. It is a protected file in `program.md`. The task template also protects `program.md` and `checks.sh` unless a task opts in.
- Merge the pull request yourself if you are acting as the coding agent. Merging is a human gate.
- Commit generated logs (`run.log`, `results.tsv`, `runs/routing.jsonl`). Commit a run record under `runs/` when the change is itself a ratchet attempt.

## Reporting a bug

Include the command you ran, the last lines of `run.log`, and the Python version. A failing `runs/*.json` that trips a detector is more useful than a paraphrase, with secrets removed.
