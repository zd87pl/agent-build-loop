# Tool guidance

Core tools use the Python 3.12 standard library. Run them from the repository root.

| Tool | When to use it |
| --- | --- |
| `./checks.sh > run.log 2>&1` | After every attempt, and once before any edit as the baseline. This is the deterministic judge. Read the summary line. On failure, read `tail -n 50 run.log`. |
| `python3 tools/record_run.py` | After the checks, to store the attempt under `runs/` and append one row to `results.tsv`. |
| `python3 tools/run_detectors.py` | To re-run `library/detectors/` against one record or `runs/`. `./checks.sh` already does this for `runs/`. |
| `python3 tools/diagnose.py` | When checks fail or a keep was wrong. Classify model vs harness, and append a lesson when one was learned. |
| `python3 tools/blind_select.py` | When two or more harness candidates exist. Build the blind bundle before choosing. |
| `python3 tools/openjev_check.py` | Optional. Advisory probabilities from a local OpenJev server. Skip is the normal result when `OPENJEV_URL` is unset. |
| `python3 tools/calibrate_openjev.py` | Optional. Score that server against labeled runs before reading its probabilities as evidence. |
| `python3 tools/contract.py --guard` | The protected-file half of `./checks.sh`. Use it while editing `program.md`. |

`record_run.py` does not create the git commit and does not revert it. Commit the hypothesis first, run checks, then record the verdict that matches the checks.

Send `./checks.sh` to `run.log` so the log does not flood the prompt:

```bash
./checks.sh > run.log 2>&1
```

`results.tsv` is the scoreboard. Each successful `record_run.py` call appends one tab-separated row, creating the header when the file is missing:

```text
commit	attempt_id	status	metric	summary
```

`commit` is the first 7 characters of the recorded SHA. `status` is the verdict (`keep`, `revert`, or `escalate`). `metric` defaults to `pass` or `fail` from the checks; pass `--metric` to store another value, such as a task-specific score. `summary` is the hypothesis with tabs and newlines turned into spaces. `--results-tsv` chooses the file. `run.log` and `results.tsv` stay untracked.

OpenJev questions are fixed in `tools/openjev_check.py`: whether verification ran, whether the attempt is verified done, a merge-risk score, and a suggested next action. The suggestion does not change the verdict.
