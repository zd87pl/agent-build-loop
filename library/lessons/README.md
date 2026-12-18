# Lessons

`lessons.jsonl` holds one JSON object per line.

| Field | Meaning |
| --- | --- |
| `cue` | The situation in which the lesson applies. |
| `lesson` | What to do. General enough for the next task in this domain. |
| `evidence` | The run, check, or observation that supports the lesson. |
| `task_id` | The `program.md` task id that produced the lesson. |
| `outcome` | `helped`, `hurt`, `no_observed_effect`, or `confounded`. |

Append with `tools/diagnose.py` so the line is validated. The file already contains one starter lesson that matches `unverified_claim`. Later lessons come from probes, not from speculation.

Read cues that match the current task before editing. A lesson does not override `program.md` or `./checks.sh`.
