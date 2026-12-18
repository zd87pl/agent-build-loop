# Memory

Memory for this loop is files in git. There is no separate graph database in the starter.

| What to remember | Where it lives |
| --- | --- |
| The active task | `program.md` |
| What this harness tells the agent | `harness/` |
| One attempt: commit, hypothesis, diff, checks, verdict | `runs/<attempt-id>.json` |
| Scoreboard row for that attempt (untracked) | `results.tsv` |
| Model-versus-harness classifications | `library/classifications.jsonl` |
| Transferable lessons (`cue`, `lesson`, `evidence`) | `library/lessons/lessons.jsonl` |
| Regression detectors | `library/detectors/` |
| Failure categories | `library/taxonomy.json` |

Before an attempt, read `program.md`, the latest lessons whose cue matches the task, and any run records for the same `task_id`. After an attempt, record the run on a clean worktree before appending a lesson, so the lesson file is not part of the attempt diff. After a diagnosed failure, append a classification. Append a lesson only when a probe showed an outcome. `tools/diagnose.py --lesson-only` records a lesson from a win without a failure classification.

Commit the run record with the attempt so the lineage survives the session. Do not delete another attempt's record to make `./checks.sh` pass. Revert the code, or record a new attempt that fixes the failure.
