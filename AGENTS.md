# Agent instructions

This repository is a software-building ratchet. Read these files before editing, in this order:

1. `program.md` — the active task. Objective, editable files, protected files, checks, budget, keep/revert rules, and human escalation triggers.
2. `harness/` — system prompt, guardrails, memory, tool guidance, subagents, skills, scripts, and plugins. `harness/safeguards.md` defines `ANSWER_FREE`, `EVIDENCE_BOUNDARY`, and `KEEP_BASE` for harness-improvement passes.
3. `checks.sh` — the deterministic judge. Run it after every attempt.
4. `runs/` — one JSON file per attempt. Schema in `runs/README.md`.
5. `library/` — failure taxonomy, regression detectors, and lessons (`cue`, `lesson`, `evidence`).

Cloud agents, Codex, Claude Code, and Cursor follow the same rules. A local shell and a cloud VM are both valid places to run `./checks.sh`. The location of the editor does not grant merge or deploy permission.

## Baseline

The first action on a task is an untouched run. Do not edit yet.

```bash
./checks.sh > run.log 2>&1
```

Record that baseline with `python3 tools/record_run.py --baseline` before the first hypothesis. A baseline is not a keep. It stores an empty changed-file list, so the bootstrap commit does not trip `protected_file_touched`. Later attempts are compared with that row. `discard` and `revert` rows are not the metric bar (`python3 tools/scoreboard.py`).

## Context hygiene

Redirect check and test output to `run.log`. Read the summary line (`checks passed`, or the failing stage name). On failure, read `tail -n 50 run.log`. Leave the full log out of the prompt.

`python3 tools/record_run.py` appends one tab-separated row to `results.tsv`:

```text
commit	attempt_id	status	metric	summary
```

`run.log` and `results.tsv` stay untracked.

## Ratchet rules

- One hypothesis per attempt. Stay inside the editable scope in `program.md`.
- Do not modify protected files. If the task needs one, stop and escalate.
- Run `./checks.sh > run.log 2>&1`. Record the attempt with `python3 tools/record_run.py` on a clean worktree immediately after committing the hypothesis and running the checks, and before writing a lesson to `library/lessons/lessons.jsonl`. A lesson written first is part of the attempt diff.
- Equal or better results with less code are a win. Reject a tiny gain that adds ugly complexity.
- A `keep` verdict requires `checks_passed: true`. If the checks failed, the verdict is `revert`, `discard`, or `escalate`. `baseline` is the untouched first row and is not a keep. `discard` with `checks_passed` false is not an unverified claim.
- Classify a failure with `python3 tools/diagnose.py` before editing `harness/`. Use the categories in `library/taxonomy.json` (`context`, `memory`, `tool_guidance`, `subagent`, `grader`, `environment`) and a side of `model` or `harness`. Use `--lesson-only` to record a lesson from a win or a simplification without a failure classification.
- A harness edit is Propose–Probe–Compose: probe the base and the candidate on the same task, then `python3 tools/blind_select.py`. Keeping the base harness is a valid result. See `harness/README.md`.
- OpenJev (`python3 tools/openjev_check.py`) is advisory and optional. It never replaces `./checks.sh`. If `OPENJEV_URL` is unset, the client skips.
- Do not merge a pull request, push to the default branch, or deploy. Those are human gates listed in `program.md`.

## When you finish an attempt

Leave the branch with a commit, a run record under `runs/`, and a check result that matches the verdict. Open a pull request if the contract asked for one. Stop there.
