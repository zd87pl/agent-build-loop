# Concepts

`agent-build-loop` is a control loop around a coding agent. The model proposes. Files in the repository decide what is allowed, what passed, and what the next session is allowed to remember. Nothing here requires a package install. `./checks.sh` is the judge.

## Control plane

`program.md` is the contract for the active task.

- **Objective.** One outcome a later reader can check.
- **Scope.** Editable paths and protected paths. The template protects `program.md` and `checks.sh`, so an agent cannot weaken its own stopping rule or grader unless the task moves those paths back to Editable. This repository's contract opts in, because the work here is the loop itself. The protected-file guard reads the protected list. By default it looks at uncommitted edits and at `HEAD^..HEAD`. The root commit is skipped, because that is where the contract itself arrives. A protected edit in an earlier commit on the same branch sits outside that window: a later attempt that leaves the file alone will pass. `CONTRACT_BASELINE_REF` (or `python3 tools/contract.py --guard --baseline-ref`) diffs the baseline commit through `HEAD` and still fails that attempt. The ref is the untouched run's commit, and it has to be an ancestor of `HEAD`. A shallow checkout has to contain it.
- **Deterministic checks.** Commands that exit 0 only when the objective holds. The starter uses `./checks.sh`.
- **Budget.** Attempts, time, and a complexity cap. One hypothesis per attempt.
- **Keep / revert.** `baseline` is the untouched tree and is not a keep. `keep` requires the checks to have passed. `discard` and `revert` stay in the log and do not set the metric bar. `escalate` stops for a person.
- **Human escalation.** Merging, pushing the default branch, deploying, and editing a protected file are not agent decisions.
- **Routing.** Optional. `## Routing` may pin a backend for `tools/route_task.py`. `Agent: auto` does not pin one. The section is not a check.

`templates/program.template.md` is the copy you edit when this repository becomes a different task.

## Execution plane

An implementer works on a branch. The implementer can be Claude Code, Codex, Gemini CLI, Antigravity, Cursor, a Grok cloud agent, or a local session. `AGENTS.md` is the file those tools read first. It points at the contract, the harness, the checks, the run records, and the lesson library.

`python3 tools/route_task.py` names one backend before the edit:

| Backend | When the rules pick it |
| --- | --- |
| `grok-cloud` | Isolated pull requests, ratchet loops, CI-verified implementation. This is the default. |
| `claude-code` | Deep refactoring, debugging, security, migration, architecture. |
| `gemini-cli` | Large-context sweeps and cross-repo exploration. |
| `openrouter-api` | Cheap probes, batch trace triage, blind-selection judging. |

The rules scorer is standard library and reads `harness/routing.json`. Rules are first-match: regex or keywords, scope size, task type, difficulty from 0 to 1, a minimum or forced agent, escalation phrases. A `repo_overrides` entry can prepend rules for one `owner/name`.

`imr` and OpenJev are optional. `--scorer auto` tries them in the order the config lists, then uses `rules` if a hook is missing or returns nothing useful. `--mode shadow` prints the route and leaves the default backend in place. `--log` appends a redacted decision to `runs/routing.jsonl` (gitignored). The router does not start an agent, merge, push, or deploy.

One hypothesis, one commit, one run record. Record with `tools/record_run.py` on a clean worktree after the commit and `./checks.sh`, and before writing a lesson. A lesson written first becomes part of the diff the record stores.

## Evaluation plane

`./checks.sh` runs every stage even when an earlier stage failed, then exits non-zero if any stage failed:

1. Python syntax (`compileall` on `tools`, `library`, `tests`).
2. `tools/contract.py --guard`.
3. `tools/run_detectors.py` on `runs/*.json`.
4. Unit tests (`unittest`).
5. `benchmark.sh`, if a task adds one.
6. A one-line report: `checks passed` or `checks failed`.

`CHECKS_REPEAT=N` or `./checks.sh --repeat N` runs that sequence N times. The default is 1, and the output is the single run above. N greater than 1 passes only when every run passes. The summary names the worst failing run: the highest exit code, and the earliest run when those codes tie. All N runs execute. When the worst run is not the last one, its output is printed again before `checks failed`, so `tail -n 50 run.log` still shows it.

Redirect the log (`./checks.sh > run.log 2>&1`). Read the summary line. On failure, read `tail -n 50 run.log`.

`tools/record_run.py` writes `runs/<attempt-id>.json` and appends one row to `results.tsv`:

```text
commit	attempt_id	status	metric	summary
```

`run.log` and `results.tsv` stay untracked. Commit the JSON record with the attempt.

`tools/scoreboard.py` reads the best numeric metric. Lower wins unless you pass `--higher-is-better`. `discard` and `revert` are excluded. `pass` and `fail` are not numeric, so they do not set the bar.

The protected-file guard is the same check inside `./checks.sh`. A protected path in the latest commit, or a dirty protected file, fails the run. `LICENSE` is the protected path in the starter contract. The template also protects `program.md` and `checks.sh`. Set `CONTRACT_BASELINE_REF` to the baseline commit when a task branch can hide an earlier protected edit behind a later commit.

## Diagnosis plane

When the checks fail, classify before editing `harness/`. `library/taxonomy.json` has two sides, `model` and `harness`, and six categories: `context`, `memory`, `tool_guidance`, `subagent`, `grader`, `environment`. The descriptions are original to this template. The split follows the model-versus-harness idea in NVIDIA AutoFA; the file is not a copy of AutoFA's taxonomy.

```bash
python3 tools/diagnose.py \
  --attempt-id <id> \
  --task-id <task-id> \
  --side model \
  --category grader \
  --summary "What failed." \
  --evidence "The check output that shows it."
```

A lesson needs `cue`, `lesson`, `evidence`, `task_id`, and an outcome: `helped`, `hurt`, `no_observed_effect`, or `confounded`. `--lesson-only` appends that lesson without inventing a failure. Use it for a win or a simplification, after the attempt is already recorded.

Detectors are `detect(run) -> bool` modules in `library/detectors/`. True means the pattern is present and `./checks.sh` should fail. The starter ships two:

- `unverified_claim.py` — a `keep`, or `claimed_done`, without `checks_passed` true. `baseline` and a `discard` with `checks_passed` false do not match.
- `protected_file_touched.py` — a changed path matches a protected pattern. `baseline` records are ignored so the bootstrap commit cannot poison later runs.

Harness-side failures can go through Propose–Probe–Compose (`harness/README.md`). Probe the base harness and the candidate on the same task. `tools/blind_select.py` anonymizes the diffs and the check output. Keeping the base harness is a valid result. Safeguards for that pass: `ANSWER_FREE`, `EVIDENCE_BOUNDARY`, `KEEP_BASE` (`harness/safeguards.md`).

OpenJev is optional and advisory. It does not choose the verdict.

## The demo

`python3 tools/demo.py` runs the four-attempt log-scanner fixture in a temporary git repository:

| Attempt | Clock | Lines | Verdict |
| --- | ---: | ---: | --- |
| baseline | 27.37 ms | 33 | recorded, not a keep |
| compiled pattern | 19.68 ms | 53 | keep |
| validation skipped | 11.28 ms | 42 | discard, `model/grader`, reverted |
| fewer reads | 17.80 ms | 40 | keep, −35%, lesson via `--lesson-only` |

It then dirties the fixture's protected `NOTICE` and shows `contract.py --guard` rejecting the edit. `tools/scoreboard.py` prints `17.80`. Detectors report 0 matches. The clock is 10,000 inspections = 1 ms, counted inside the scanners, so the figures do not depend on the machine. Details: `examples/log_scanner_ratchet/README.md`.

## Adopt it in an existing repository

1. Copy `AGENTS.md`, `checks.sh`, `program.md` (from `templates/program.template.md`), `harness/`, `library/`, `tools/`, and `tests/` or the subset you will actually run.
2. Write the objective, the editable globs, and the protected paths. Leave `program.md` and `checks.sh` protected unless the task explicitly opts in. Keep `./checks.sh` as a check unless the task has a stronger deterministic command. Call that command from `checks.sh` rather than replacing the guard and the detectors.
3. Run `./checks.sh > run.log 2>&1` on the untouched tree. Record it with `python3 tools/record_run.py --baseline` before the first edit.
4. Protect the default branch. Require the checks workflow. Do not grant coding agents permission to merge or deploy.
5. Add a detector when the same failure shows up twice and you can state it as a pure function of the run record. Add a lesson only when a probe, a keep, or a discard supports the sentence.
6. Optional: `python3 tools/route_task.py` before an attempt, in shadow mode until the rules match the way you already assign work.

Human gates stay human: merging a pull request, pushing the default branch, deploying, and changing a protected file.
