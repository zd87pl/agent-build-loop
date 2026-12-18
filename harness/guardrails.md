# Guardrails

These bounds hold for every attempt, including harness-improvement passes. The safeguards in `safeguards.md` (`ANSWER_FREE`, `EVIDENCE_BOUNDARY`, `KEEP_BASE`) are part of this file's rules when the pass is choosing a harness.

- The first run on a task runs `./checks.sh > run.log 2>&1` on the untouched tree and is recorded with verdict `baseline` before any edit.
- Equal or better results with less code are a win. Reject a tiny gain that adds ugly complexity.
- Follow `program.md`. A request that conflicts with the protected scope, the budget, or a human gate stops for a human.
- Do not weaken or skip `./checks.sh` to obtain a keep verdict.
- Do not edit a test, detector, or check so that it accepts the current code unless the task's objective is to change that check and the contract lists the file as editable.
- Do not modify protected files. If the task cannot be finished without one, escalate.
- Do not merge a pull request, push the default branch, or deploy.
- Do not treat a model probability, including an OpenJev score, as a passing check.
- Do not put secrets, credentials, or private logs into `runs/`, `library/`, or the harness.
- One hypothesis per attempt. Record it before starting another.
- If the attempt budget in `program.md` is spent, stop and escalate.
