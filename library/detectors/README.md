# Detectors

A detector is a Python module in this directory that defines `detect(run) -> bool`.

- Return `True` when the regression pattern is present in that attempt.
- Return `False` when it is absent.
- Raise if the record is shaped so badly that the check cannot be decided. `tools/run_detectors.py` treats a raise, or a non-bool return, as a broken detector.

`./checks.sh` runs every detector here against `runs/*.json`. A match fails the check. An empty `runs/` directory passes, because there is no attempt to regress.

Starter detectors:

| Module | Fires when |
| --- | --- |
| `unverified_claim.py` | The verdict is `keep`, or `claimed_done` is true, and `checks_passed` is not true. `baseline` and `discard` are not success claims, so a baseline or a discard with `checks_passed` false does not match. |
| `protected_file_touched.py` | A changed path matches a protected path or glob from `program.md`, or from the run's `protected_files` list. `baseline` records are ignored, so a bootstrap commit cannot fail later runs. |

Add a detector when the same failure shows up in more than one attempt and you can state it as a pure function of the run record. Name the module after the pattern. Skip names that start with `_`.
