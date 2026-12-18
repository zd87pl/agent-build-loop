# agent-build-loop

A starter repository for a software-building loop. An agent proposes one change, the repository's checks decide, the attempt is kept or reverted, and the record stays in git. Harness files (prompts, guardrails, skills, scripts) can be improved the same way, with a blind comparison and a lesson library. Merging a pull request and deploying stay with a human.

The core tools are Python 3.12 and the standard library. No API key is required to run the loop. OpenJev is an optional local advisory check.

## Quickstart

```bash
git clone https://github.com/zd87pl/agent-build-loop.git my-project
cd my-project
cp templates/program.template.md program.md
# Edit program.md: objective, editable files, protected files, budget.
# First run: untouched baseline. Keep the log out of the prompt.
./checks.sh > run.log 2>&1
```

`./checks.sh` is the deterministic judge. It syntax-checks the Python tools, validates `program.md`, rejects protected-file edits in the worktree or the latest commit (the root commit is skipped), runs regression detectors in `library/detectors/` against `runs/*.json`, and runs the unit tests. Every stage reports before the script exits, including when an earlier stage failed. The starter's own `program.md` is a maintenance contract for this template, and `./checks.sh` passes on it.

Record the untouched run before editing. `--baseline` stores an empty changed-file list and a `baseline` verdict, which is not a keep:

```bash
python3 tools/record_run.py \
  --hypothesis "Untouched tree." \
  --baseline \
  --checks-passed \
  --check-output-file run.log
```

Use `--checks-failed` when that untouched run exits non-zero.

One attempt:

```bash
# Commit the hypothesis first, then:
./checks.sh > run.log 2>&1
status=$?
# On failure: tail -n 50 run.log
if [[ $status -eq 0 ]]; then
  python3 tools/record_run.py \
    --hypothesis "The single change under test." \
    --verdict keep \
    --checks-passed \
    --check-output-file run.log
else
  python3 tools/record_run.py \
    --hypothesis "The single change under test." \
    --verdict revert \
    --checks-failed \
    --check-output-file run.log
fi
```

`record_run.py` writes `runs/<attempt-id>.json` (commit, branch, hypothesis, diff stats, check output, verdict, timestamp) and appends one row to `results.tsv` (`commit`, `attempt_id`, `status`, `metric`, `summary`). Run it on a clean worktree, after the hypothesis commit and `./checks.sh`, and before writing a lesson. Commit the run record with the attempt. `run.log` and `results.tsv` stay untracked. The script does not merge and does not revert the git commit for you. A revert is a later commit or `git revert`, followed by its own run record. Verdicts are `baseline`, `keep`, `revert`, `discard`, and `escalate`. `python3 tools/scoreboard.py` reads the best numeric metric and leaves `discard` and `revert` rows out of that bar.

The first recorded row is the untouched baseline. Equal or better checks with less code are a keep. A tiny gain that adds ugly complexity is a revert.

Copy `templates/program.template.md` to `program.md` for each new task. The template has the sections the parser requires: Objective, Scope (editable and protected), Deterministic Checks, Budget (attempts, time, complexity), Keep / Revert, and Human Escalation. It also keeps Baseline and Simplicity on every task.

## How the loop runs

1. A person states the goal. The active contract is `program.md`: what done means, which files may change, which files are protected, which commands decide, how many attempts are allowed, and which decisions escalate.
2. An implementer (a cloud coding agent, Codex, Claude Code, Cursor, or a local session) works on a branch. One hypothesis, one commit, one run record. Alternatives stay in git history instead of being overwritten in place.
3. `./checks.sh` runs. Passing checks are the only basis for a `keep` verdict.
4. If the checks fail, or a keep was recorded without passing checks, classify the failure. `library/taxonomy.json` splits causes into **model** and **harness**, under `context`, `memory`, `tool_guidance`, `subagent`, `grader`, and `environment`. `tools/diagnose.py` appends the classification and, when a probe supports it, a lesson. `tools/diagnose.py --lesson-only` records a lesson from a win or a simplification without a failure classification.
5. Harness-side failures can go through Propose–Probe–Compose (`harness/README.md`). Probe the base harness and the candidate on the same task. `tools/blind_select.py` anonymizes the diffs and check outputs so the choice is about the deliverable. Keeping the base harness is allowed. Safeguards for that pass: `ANSWER_FREE`, `EVIDENCE_BOUNDARY`, `KEEP_BASE` (`harness/safeguards.md`).
6. A lesson (`cue`, `lesson`, `evidence`, `task_id`, `outcome`) lands in `library/lessons/lessons.jsonl`. A detector that should fire on later attempts lands in `library/detectors/` as `detect(run) -> bool`.
7. Optionally, a local OpenJev server answers typed questions (was verification run, merge-risk score). Its output is advice. Calibrate it on labeled runs before treating a probability as informative. The tests and a human still decide.
8. The agent opens a pull request and stops. A human merges. A human deploys.

## Cloud agents and local runs

`AGENTS.md` is the entry point for any coding agent. It points at `program.md`, `harness/`, `checks.sh`, `runs/`, and `library/`.

- The agent can edit in a cloud VM or on a laptop. `./checks.sh` is the same command in both places and in GitHub Actions (`.github/workflows/checks.yml`).
- Run records and lessons are ordinary files. Commit them so the next session, on any machine, can read the lineage.
- OpenJev stays on a machine that has the weights. When `OPENJEV_URL` is unset, `tools/openjev_check.py` prints a skip message and exits 0. Cloud agents do not need the model.

## Human gates

The files in this repository tell agents not to merge, push the default branch, or deploy. Git hosting is what enforces that:

- Protect the default branch. Require a pull request and the `checks` workflow. Do not allow direct pushes.
- Do not grant coding agents permission to merge pull requests or to deploy.
- Keep production credentials and deploy keys off the agent.
- Protected paths in `program.md` are checked locally by `./checks.sh`. The starter protects `LICENSE`. Change that list in `program.md` when the task changes, and do it as a human edit of the contract.

`program.md` also lists escalation triggers: protected-file edits, a spent attempt budget, and a harness comparison that cannot pick a candidate. An `escalate` verdict is a stop, not a failure of the tool.

## Layout

| Path | Purpose |
| --- | --- |
| `program.md` | Active bounded task contract. |
| `templates/program.template.md` | Contract to copy for the next task. |
| `AGENTS.md` | Rules for coding agents. |
| `harness/` | Eight editable components plus safeguard notes. |
| `checks.sh` | Syntax, protected-file guard, detectors, unit tests, report. Every stage runs. |
| `tools/` | `record_run`, `scoreboard`, `run_detectors`, `diagnose`, `blind_select`, `openjev_check`, `calibrate_openjev`. |
| `library/` | Taxonomy, detectors, lessons, classifications. |
| `runs/` | Attempt records. Empty in the starter. |
| `examples/sample_run.json` | Fixture used by the unit tests. |
| `tests/` | Unit tests for the tools, detectors, schemas, and `checks.sh`. |

## Optional OpenJev check

[OpenJev](https://github.com/alanhuangyoo/OpenJev) (`wev-ai`, imported as `wev`) serves typed decisions at `POST /v1/systemone`. This template can ask a local server whether verification appears to have run, whether the attempt looks verified-done, a 0–3 merge-risk score, and a suggested next action.

```bash
pip install "openjev-ai[serve]"   # optional extra; not required for ./checks.sh
wev serve --model alanhuangya/OpenJev-1.7B --port 8009
export OPENJEV_URL=http://127.0.0.1:8009
python3 tools/openjev_check.py --run runs/<attempt-id>.json
```

The client talks to the server you name. It does not download weights. Some OpenJev training data is research-only, including tasksource-jev, and the model was not trained for software-engineering decisions. Check the upstream terms before commercial use. Run `tools/calibrate_openjev.py` against runs that carry a `labels` object, and read that report, before treating a probability as evidence. A calibration report does not waive `./checks.sh`.

Without `OPENJEV_URL`, the advisory client skips:

```bash
python3 tools/openjev_check.py
# OpenJev advisory check skipped: no server configured
```

## Tests

`./checks.sh` runs the suite with `unittest`. With pytest installed (`pip install pytest`, or the `dev` extra in `pyproject.toml`):

```bash
python3 -m pytest
```

## Sources

The tools and text in this repository are original. The loop combines published patterns from four places:

- **Bounded task contracts and the keep/revert ratchet.** The control spec (`program.md`), attempt lineage, and human escalation follow the "Graph Engineering" synthesis of the Karpathy autoresearch loop: one change, a fixed check, keep or revert, and a written budget. This template stores that lineage as JSON plus git, not as a separate graph service.
- **[NVIDIA/AutoFA](https://github.com/NVIDIA/AutoFA)** (Apache-2.0 code; docs and skills also under CC-BY-4.0). Failure analysis that separates model-side and harness-side causes, preflight-style cheating checks, and Python detectors `detect(...) -> bool` kept as a library. Taxonomy descriptions here are written for this template and are not a copy of AutoFA's `taxonomy_v1.json`. Paper: [arXiv:2607.28802](https://arxiv.org/abs/2607.28802).
- **[google-research/harness2](https://github.com/google-research/harness2)** (Apache-2.0, not an official Google product). An editable harness file tree, Propose–Probe–Compose, blind selection, and lessons with `cue`, `lesson`, and `evidence`. Paper: [arXiv:2610.14224](https://arxiv.org/abs/2610.14224). Prompt text and runner code were not copied.
- **[alanhuangyoo/OpenJev](https://github.com/alanhuangyoo/OpenJev)** (Apache-2.0). Optional local `POST /v1/systemone` client. The package on PyPI is `wev-ai`. Training-data limits are stated in `tools/openjev_check.py` and above.

## License

Apache-2.0. See [LICENSE](LICENSE).
