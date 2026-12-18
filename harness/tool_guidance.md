# Tool guidance

Core tools use the Python 3.12 standard library. Run them from the repository root.

| Tool | When to use it |
| --- | --- |
| `./checks.sh > run.log 2>&1` | After every attempt, and once before any edit as the baseline. This is the deterministic judge. Read the summary line. On failure, read `tail -n 50 run.log`. Every stage still runs after an earlier failure, so a later benchmark stays visible. `--repeat N` or `CHECKS_REPEAT=N` requires N consecutive passing runs. The default is 1, and that output is unchanged. |
| `python3 tools/record_run.py` | On a clean worktree, immediately after the hypothesis commit and `./checks.sh`, before any lesson is written. Stores the attempt under `runs/` and appends one row to `results.tsv`. |
| `python3 tools/scoreboard.py` | To read the best numeric metric in `results.tsv`. `discard` and `revert` rows are excluded, so a faster broken attempt never becomes the bar. |
| `python3 tools/run_detectors.py` | To re-run `library/detectors/` against one record or `runs/`. `./checks.sh` already does this for `runs/`. |
| `python3 tools/diagnose.py` | When checks fail or a keep was wrong. Classify model vs harness, and append a lesson when one was learned. `--lesson-only` appends a lesson from a win or a simplification without a failure classification. |
| `python3 tools/blind_select.py` | When two or more harness candidates exist. Build the blind bundle before choosing. |
| `python3 tools/openjev_check.py` | Optional. Advisory probabilities from a local OpenJev server. Skip is the normal result when `OPENJEV_URL` is unset. |
| `python3 tools/calibrate_openjev.py` | Optional. Score that server against labeled runs before reading its probabilities as evidence. |
| `python3 tools/contract.py --guard` | The protected-file half of `./checks.sh`. It checks uncommitted edits and the latest commit (`HEAD^..HEAD`), and skips the root commit. `--baseline-ref` (or `CONTRACT_BASELINE_REF`) diffs the baseline commit through `HEAD`, so a protected edit in an earlier commit on the task branch still fails. |
| `python3 tools/route_task.py` | Optional. Name an agent backend from `harness/routing.json` before editing. `rules` is always available. `imr` and OpenJev are optional and fall back to `rules`. `--mode shadow` does not change the default. |
| `python3 tools/demo.py` | Optional. Replay the log-scanner ratchet in a temporary repository. It does not modify this worktree. |

`record_run.py` does not create the git commit and does not revert it. Commit the hypothesis first, run checks, then record the verdict that matches the checks. Invoke it on a clean worktree before writing `library/lessons/lessons.jsonl`. A lesson written first is captured in the attempt diff.

A `baseline` verdict records the untouched tree. It is not a `keep`, and the changed-file list is empty unless you pass `--changed-file`, so the bootstrap commit does not poison `protected_file_touched`. `--baseline` is that same path. A `discard` verdict records an abandoned attempt. When the checks did not pass, pair it with `--checks-failed`. That record is not an unverified keep.

Send `./checks.sh` to `run.log` so the log does not flood the prompt:

```bash
./checks.sh > run.log 2>&1
```

`results.tsv` is the scoreboard. Each successful `record_run.py` call appends one tab-separated row, creating the header when the file is missing:

```text
commit	attempt_id	status	metric	summary
```

`commit` is the first 7 characters of the recorded SHA. `status` is the verdict (`baseline`, `keep`, `revert`, `discard`, or `escalate`). `metric` defaults to `pass` or `fail` from the checks; pass `--metric` to store another value, such as a task-specific score. `summary` is the hypothesis with tabs and newlines turned into spaces. `--results-tsv` chooses the file. `run.log` and `results.tsv` stay untracked.

The bar to beat is the best numeric metric among rows whose status is not `discard` or `revert`. `python3 tools/scoreboard.py` enforces that exclusion. A smaller number wins unless you pass `--higher-is-better`. `pass` and `fail` are not numeric, so they do not set the bar.

OpenJev questions are fixed in `tools/openjev_check.py`: whether verification ran, whether the attempt is verified done, a merge-risk score, and a suggested next action. The suggestion does not change the verdict.
