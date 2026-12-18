# Program

Task id: starter

This is the active contract for the agent-build-loop starter. Replace it with `templates/program.template.md` when this repository is adopted for a different task. The contract is the control spec: it bounds the objective, the files an agent may edit, the checks that decide keep or revert, and the decisions that stay with a human.

## Objective

Keep this repository a working, dependency-light software-building loop. A change belongs here when `./checks.sh` passes, every attempt is recorded under `runs/`, and merging, pushing to the default branch, and deploying stay human decisions.

## Scope

### Editable

- `AGENTS.md`
- `README.md`
- `program.md`
- `checks.sh`
- `pyproject.toml`
- `.gitignore`
- `.gitattributes`
- `.github/**`
- `templates/**`
- `harness/**`
- `tools/**`
- `library/**`
- `tests/**`
- `examples/**`
- `runs/**`
- `assets/**`
- `docs/**`
- `CONTRIBUTING.md`

### Protected

- `LICENSE`

This starter lists `program.md` and `checks.sh` under Editable so the loop itself can change. `templates/program.template.md` protects both. A copied task has to move them back to Editable before an agent may change the contract or the grader.

## Deterministic Checks

- `./checks.sh`

## Baseline

The first run on this task runs `./checks.sh` on the untouched tree and records that result before any edit. Later attempts are compared with that baseline row.

## Simplicity

Equal or better results with less code are a win. A tiny gain that adds ugly complexity is a revert. When a deletion keeps `./checks.sh` passing, keep the simpler tree.

## Budget

- Attempts: 5
- Time: 45 minutes per attempt
- Complexity: one hypothesis per attempt; Python 3.12 standard library for core tools; no new required service

## Keep / Revert

- **baseline** records the untouched tree before any hypothesis. It is not a keep, and its changed-file list is empty.
- **keep** when `./checks.sh` exits 0 and no regression detector matches.
- **revert** when a deterministic check fails, a detector matches, or the attempt edits a protected file.
- **discard** records an abandoned attempt. When the checks did not pass, pair it with `checks_passed` false. A discard is not a keep.
- **escalate** when the attempt budget is spent, a protected file has to change, or a revert does not explain the failure.

`discard` and `revert` rows do not set the metric bar. A faster broken attempt is not the number to beat.

Record every attempt with `python3 tools/record_run.py` before the next hypothesis. A keep verdict requires `checks_passed` true. The verdict is a record of what already happened. It does not merge the branch.

## Human Escalation

- Merging a pull request
- Pushing to the default branch
- Deploying or publishing
- Changing a protected file, including `LICENSE`
- Spending the attempt budget without a keep
- A harness-improvement pass that cannot choose a candidate from the blind bundle

## Routing

Optional hint for `python3 tools/route_task.py`. This section is not a deterministic check. A value of auto leaves the backend to `harness/routing.json`. Set Agent or Routing to a backend id to pin one. Min agent is a floor under an automatic choice. Escalate yes flags a human. Task type and Difficulty override the heuristic when you set them.

<!--
- Agent: claude-code
- Task type: architecture
- Difficulty: 0.8
- Min agent: claude-code
- Escalate: no
-->

- Agent: auto
