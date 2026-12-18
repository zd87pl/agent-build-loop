# Run records

Each attempt is one JSON file, `runs/<attempt-id>.json`, written by `tools/record_run.py`. Commit the file with the attempt so the lineage stays in git. `./checks.sh` runs `library/detectors/` on every `*.json` file in this directory. This directory ships with no attempts; `examples/sample_run.json` is the fixture the unit tests use.

## Fields

| Field | Required | Meaning |
| --- | --- | --- |
| `attempt_id` | yes | File stem. Letters, digits, `.`, `_`, `-`. |
| `timestamp` | yes | UTC `YYYY-MM-DDTHH:MM:SSZ`. |
| `commit_sha` | yes | Git commit the attempt corresponds to. |
| `branch` | yes | Branch name, or `HEAD`. |
| `hypothesis` | yes | The single change under test. |
| `diff_stats.files_changed` | yes | Repo-relative paths touched by the attempt. |
| `diff_stats.insertions` | yes | Lines added. |
| `diff_stats.deletions` | yes | Lines deleted. |
| `diff` | no | Patch text, possibly truncated. |
| `check_output` | yes | Output of the deterministic checks. An empty string means there was no output. |
| `checks_passed` | yes | Boolean. True only when the checks exited 0. |
| `verdict` | yes | `baseline`, `keep`, `revert`, `discard`, or `escalate`. `baseline` is the untouched tree and is not a keep. `discard` is an abandoned attempt; record it with `checks_passed` false when the checks did not pass. |
| `task_id` | yes | Task id from `program.md`. |
| `program` | no | Contract path used for the attempt. |
| `worktree_dirty` | no | True when the diff was uncommitted. |
| `claimed_done` | no | True when the agent also claimed completion in prose. |
| `notes` | no | Short extra context. |
| `protected_files` | no | Optional override of the contract's protected patterns, used by detectors and tests. |
| `labels` | no | Human labels for `tools/calibrate_openjev.py`. Not sent to the model as part of the state. |
| `openjev_advisory` | no | Attached by `tools/openjev_check.py --attach`. Advisory only. |

A `keep` verdict with `checks_passed` other than true is an unverified claim. `unverified_claim.py` fails the checks when that record is stored here. A `baseline`, a `discard` with `checks_passed` false, and a `revert` are not that claim. Record the attempt on a clean worktree after the hypothesis commit and `./checks.sh`, before writing `library/lessons/lessons.jsonl`, so the lesson is not part of the attempt diff. `discard` and `revert` rows do not set the metric bar.

## Labels for OpenJev calibration

```json
"labels": {
  "verification_ran": true,
  "verified_done": false,
  "merge_risk": 2,
  "next_action": "rerun_checks"
}
```

`merge_risk` is a number on the 0–3 scale described in `tools/openjev_check.py`. `next_action` is `keep`, `revert`, `rerun_checks`, or `escalate`.

`runs/routing.jsonl` is not an attempt record. `tools/route_task.py --log` appends one redacted routing decision per line (backend, scores, reasons). Detectors read `*.json` only. The log stays untracked.
