---
name: ratchet
description: Run one bounded software attempt, check it, and record keep, revert, or escalate.
---

# Ratchet

Use this skill for one hypothesis on the task in `program.md`.

## Steps

1. Read `program.md`. Confirm the objective, the editable paths, the protected paths, the checks, and the budget.
2. State the hypothesis in one sentence.
3. Edit only editable files. Stop if the hypothesis needs a protected file.
4. Run `./checks.sh` and save the output.
5. Record the attempt:

```bash
python3 tools/record_run.py \
  --hypothesis "The one sentence." \
  --verdict keep \
  --checks-passed \
  --check-output-file /tmp/checks.txt
```

Use `--checks-failed` and `--verdict revert` when the checks fail. Use `--verdict escalate` for a human gate.

6. If the checks failed, classify the failure before changing `harness/`:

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
