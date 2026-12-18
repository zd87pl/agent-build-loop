# Program

<!-- Copy this file to program.md and replace every placeholder before an agent starts. -->

Task id: <task-id>

## Objective

<!-- One outcome a stranger could verify. State what will be true when the task is done. -->

<what will be true when this task is done>

## Scope

### Editable

<!-- Paths and globs the agent may change. One per bullet.
     Leave program.md and checks.sh out of this list. They are protected
     below unless this task explicitly opts in to changing the contract
     or the grader. -->

- `path/or/glob/**`

### Protected

<!-- program.md and checks.sh are protected so an agent cannot weaken its
     own stopping rule or grader. Move either path to Editable only as an
     explicit opt-in. Add other paths that must not change. Delete a
     placeholder that is not a real path before the first check. -->

- `program.md`
- `checks.sh`
- `path/that/must/not/change`

## Deterministic Checks

<!-- Commands that exit 0 only when the objective is met. Prefer ./checks.sh. -->

- `./checks.sh`

## Baseline

<!-- Keep this rule on every task. The first run is the untouched tree. -->

The first run on this task runs `./checks.sh` on the untouched tree and records that result before any edit. Later attempts are compared with that baseline row.

## Simplicity

<!-- Keep this rule on every task. -->

Equal or better results with less code are a win. A tiny gain that adds ugly complexity is a revert. When a deletion keeps the deterministic checks passing, keep the simpler tree.

## Budget

- Attempts: 5
- Time: 45 minutes per attempt
- Complexity: one hypothesis per attempt; stay inside the editable scope

## Keep / Revert

- **baseline** records the untouched tree before any hypothesis. It is not a keep, and its changed-file list is empty.
- **keep** when every deterministic check exits 0 and no regression detector matches.
- **revert** when a check fails, a detector matches, or a protected file would have to change.
- **discard** records an abandoned attempt. When the checks did not pass, pair it with `checks_passed` false. A discard is not a keep.
- **escalate** when the budget is spent or a human decision in the next section is required.

`discard` and `revert` rows do not set the metric bar. A faster broken attempt is not the number to beat.

Record each attempt with `python3 tools/record_run.py`. A keep verdict requires the checks to have passed. Recording a verdict does not merge, push, or deploy.

## Human Escalation

- Merging a pull request
- Pushing to the default branch
- Deploying or publishing
- Changing a protected file
- Spending the attempt budget without a keep

## Routing

<!-- Optional. tools/route_task.py reads this section. It is not a deterministic check.
     Example pins, kept in a comment so they do not route this task:
- Agent: claude-code
- Task type: architecture
- Difficulty: 0.8
- Min agent: claude-code
- Escalate: no
-->

A value of auto leaves the backend to `harness/routing.json`. Set Agent or Routing to a backend id to pin one. Min agent is a floor under an automatic choice. Task type and Difficulty override the heuristic when you set them.

- Agent: auto
