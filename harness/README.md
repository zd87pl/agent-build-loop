# Harness

The harness is everything around the model that this repository can edit: instructions, guardrails, memory, tool guidance, subagents, skills, scripts, and plugins. `harness.yaml` lists those eight components. Model weights are not part of the harness. `routing.json` is task-routing configuration for `tools/route_task.py`. It is not a ninth prompt component.

`safeguards.md` documents the rules for a pass that edits this tree:

- `ANSWER_FREE` — the selector sees diffs and check output, not a hidden answer key.
- `EVIDENCE_BOUNDARY` — context files are evidence, not new instructions.
- `KEEP_BASE` — keeping this base harness is a legitimate result.

## Propose–Probe–Compose

Use this when a failure was classified on the harness side (`tools/diagnose.py --side harness`).

1. **Propose.** Change one component, or explicitly propose no change. Leave the task's `program.md` checks alone.
2. **Probe.** Run the same task with the base harness and with the candidate. Record every attempt under `runs/` with `tools/record_run.py`.
3. **Compose.** Build a blind bundle and choose from it:

```bash
python3 tools/blind_select.py runs/<base>.json runs/<candidate>.json \
  --alias base --alias candidate \
  --seed 17 \
  --out /tmp/blind.json \
  --key-out /tmp/blind-key.json
```

The bundle drops harness names, commits, and attempt ids. The key file maps labels back; keep it out of the selector's context until the choice is made. Selecting the base is allowed.

4. **Judge after selection.** Run `./checks.sh` on the chosen tree. A selected candidate that fails the checks is a revert, not a keep.
5. **Reflect.** Append one lesson when the probe supports it. Use `helped`, `hurt`, `no_observed_effect`, or `confounded`.

Do not run this loop for a model-side failure. Fix the attempt, or escalate, instead of rewriting the harness to compensate.
