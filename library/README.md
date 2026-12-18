# Library

Durable pieces that outlive a single attempt.

| Path | Role |
| --- | --- |
| `taxonomy.json` | Model-versus-harness categories used by `tools/diagnose.py`. |
| `detectors/` | Python modules with `detect(run) -> bool`. `./checks.sh` runs them on `runs/*.json`. |
| `lessons/lessons.jsonl` | Transferable lessons: `cue`, `lesson`, `evidence`, `task_id`, `outcome`. |
| `classifications.jsonl` | Created by `tools/diagnose.py`. One JSON object per failure classification. |

`classifications.jsonl` is absent until the first diagnosis. Each line has `attempt_id`, `task_id`, `side`, `category`, `summary`, `evidence`, and `timestamp`. `side` is `model` or `harness`. `category` is one of `context`, `memory`, `tool_guidance`, `subagent`, `grader`, `environment`.

Detectors are ordinary Python. They are not an operating-system sandbox. Keep them deterministic, free of network calls, and limited to the run dict plus repository files they need to read.
