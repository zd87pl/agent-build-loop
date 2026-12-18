---
name: ratchet
description: Run one bounded software attempt, check it, and record keep, revert, or escalate.
---

# Ratchet

Use this skill for one hypothesis on the task in `program.md`.

## Steps

1. Read `program.md`. Confirm the objective, the editable paths, the protected paths, the checks, the budget, and the simplicity criterion.
2. If this task has no baseline yet, run `./checks.sh > run.log 2>&1` on the untouched tree and record that result before any edit.
3. State the hypothesis in one sentence. Prefer a simpler change that matches or beats the baseline.
4. Edit only editable files. Stop if the hypothesis needs a protected file.
5. Run `./checks.sh > run.log 2>&1`. Read the summary line. On failure, read `tail -n 50 run.log`.
6. Record the attempt:

```bash
python3 tools/record_run.py \
  --hypothesis "The one sentence." \
  --verdict keep \
  --checks-passed \
  --check-output-file run.log
```

Use `--checks-failed` and `--verdict revert` when the checks fail. Use `--verdict escalate` for a human gate.

7. If the checks failed, classify the failure before changing `harness/`:

```bash
python3 tools/diagnose.py \
  --attempt-id <id> \
  --task-id <task-id> \
  --side harness \
  --category grader \
  --summary "What failed" \
  --evidence "The check output or the run id"
```

Add `--cue`, `--lesson`, and `--outcome` only after a probe shows the lesson's effect.

## Done

The attempt is recorded. A keep verdict exists only together with passing checks. The branch is not merged.
