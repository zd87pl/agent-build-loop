<div align="center">

# agent-build-loop

Turn any coding agent into a deterministic, self-improving build loop — zero dependencies, works with Claude Code, Codex, Gemini CLI, Antigravity, and Cursor/Grok cloud agents.

[![checks](https://github.com/zd87pl/agent-build-loop/actions/workflows/checks.yml/badge.svg)](https://github.com/zd87pl/agent-build-loop/actions/workflows/checks.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)](https://www.python.org/downloads/)
[![Zero dependencies](https://img.shields.io/badge/dependencies-zero-2ea44f)](pyproject.toml)
[![Apache 2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![AGENTS.md standard](https://img.shields.io/badge/AGENTS.md-standard-111111)](https://agents.md)

</div>

<p align="center">
  <img src="assets/architecture.svg" alt="The ratchet: program.md, route_task.py, an isolated branch, checks.sh, results.tsv, diagnose.py, harness lessons, and a human-gated pull request." width="100%">
</p>

An agent proposes one change. `./checks.sh` decides. The attempt is kept, discarded, or reverted, and the record stays in git. Merging and deploying stay with a person.

The tools are the Python standard library. No API key, no install, no service.

## Why this exists

Coding agents do not fail from lack of intelligence. They fail because the loop around them is soft.

- They edit a file the task marked protected, or they skip the check and declare success anyway.
- They repeat a harness mistake that a previous attempt already paid for, because nothing wrote it down.
- They leave no inspectable lineage: no baseline, no verdict, no metric a later session can compare.

`agent-build-loop` keeps all four in plain files, git, and the standard library. The contract is `program.md`. The judge is `./checks.sh`. The lineage is `runs/` plus `results.tsv`. A lesson is one JSON line.

## Try it in 30 seconds

```bash
git clone https://github.com/zd87pl/agent-build-loop.git
cd agent-build-loop
python3 tools/demo.py && ./checks.sh
```

`python3 tools/demo.py` replays a four-attempt log-scanner ratchet in a temporary git repository and deletes it. This clone is not modified. The latency column is an inspection clock — 10,000 declared character reads equal 1.00 ms — so the transcript below is what the command prints, not a stopwatch on one laptop.

```text
log scanner ratchet
temporary worktree, deleted on exit
inspection clock: 10,000 inspections = 1.00 ms

attempt 0  baseline
  hypothesis  Untouched scanner.
  scanner.py  33 lines
  tests       10 passed
  benchmark   27.37 ms
  verdict     baseline
  commit      a146601

attempt 1  keep
  hypothesis  Read each line twice with a compiled level pattern.
  scanner.py  53 lines
  tests       10 passed
  benchmark   19.68 ms
  verdict     keep
  commit      970ef7f

attempt 2  discard
  hypothesis  Skip validation and reject comments on the first character.
  scanner.py  42 lines
  tests       4 passed, 6 failed
  benchmark   11.28 ms
  verdict     discard
  commit      7148af1
  diagnose    classification appended (model/grader)
  git         reverted

attempt 3  keep
  hypothesis  One read for non-errors, two for errors, fewer helpers.
  scanner.py  40 lines
  tests       10 passed
  benchmark   17.80 ms
  verdict     keep
  commit      4ba8ea1
  simplicity  -35% vs baseline, 40 lines vs 53
  lesson      lesson appended (helped)

protected-file guard
  edit        NOTICE
  command     python3 tools/contract.py --guard
  result      protected file modified: NOTICE

results.tsv
commit	attempt_id	status	metric	summary
a146601	a0	baseline	27.37	Untouched scanner.
970ef7f	a1	keep	19.68	Read each line twice with a compiled level pattern.
7148af1	a2	discard	11.28	Skip validation and reject comments on the first character.
4ba8ea1	a3	keep	17.80	One read for non-errors, two for errors, fewer helpers.

scoreboard bar
17.80

detectors
a0  ok
  protected_file_touched  clear
  unverified_claim  clear
a1  ok
  protected_file_touched  clear
  unverified_claim  clear
a2  ok
  protected_file_touched  clear
  unverified_claim  clear
a3  ok
  protected_file_touched  clear
  unverified_claim  clear
4 run(s), 0 match(es)
```

`./checks.sh` is the same judge in a local shell, a cloud VM, and GitHub Actions. It ends with `checks passed`.

## Real dry-run results

<p align="center">
  <img src="assets/ratchet-benchmark.svg" alt="Bar chart: 27.37 ms baseline, 19.68 ms keep, 11.28 ms discard after 6 test failures, 17.80 ms keep at 40 lines." width="100%">
</p>

| Attempt | Verdict | ms | Lines | What happened |
| --- | --- | ---: | ---: | --- |
| 0 | baseline | 27.37 | 33 | Untouched scanner. Not a keep. |
| 1 | keep | 19.68 | 53 | Faster. Tests passed. More code. |
| 2 | discard | 11.28 | 42 | Faster still. 6 tests failed. Reverted. Diagnosed `model/grader`. |
| 3 | keep | 17.80 | 40 | −35% vs baseline, and shorter than attempt 1. Lesson recorded. |

The scoreboard bar is **17.80**. Attempt 2 is in `results.tsv` and out of the bar. `tools/scoreboard.py` drops `discard` and `revert` rows, so a faster broken attempt is not the number to beat.

The fixture and the clock are documented in [`examples/log_scanner_ratchet/README.md`](examples/log_scanner_ratchet/README.md).

## How the four pillars fit

The code in this repository is original. The loop is a combination of four published patterns.

| Pillar | Source | What this repo keeps |
| --- | --- | --- |
| Baseline first, one change, simplicity, `results.tsv`, `run.log` kept out of the prompt | [Karpathy autoresearch](https://github.com/karpathy/autoresearch) | `program.md`, `tools/record_run.py`, `tools/scoreboard.py` |
| Model-vs-harness failures, and Python detectors `detect(run) -> bool` | [NVIDIA AutoFA](https://github.com/NVIDIA/AutoFA) ([arXiv:2607.28802](https://arxiv.org/abs/2607.28802)) | `library/taxonomy.json`, `library/detectors/`, `tools/diagnose.py` |
| An editable harness tree, Propose–Probe–Compose, blind selection, lessons with `cue` / `lesson` / `evidence` | [google-research/harness2](https://github.com/google-research/harness2) ([arXiv:2610.14224](https://arxiv.org/abs/2610.14224)) | `harness/`, `tools/blind_select.py`, `library/lessons/` |
| One instruction file that Claude Code, Codex, Gemini CLI, Antigravity, and Cursor all read | [AGENTS.md](https://agents.md) | `AGENTS.md` |

Taxonomy text, prompts, and runners here are written for this template. They are not copies of those repositories. AutoFA's code is Apache-2.0; its docs and skills are also CC-BY-4.0. harness2 is Apache-2.0 and is not an official Google product.

`tools/route_task.py` is this repository's own stage, not one of those four sources. It names a backend before the edit. It does not start the agent and it does not replace `./checks.sh`.

| Backend | Use |
| --- | --- |
| `grok-cloud` | Grok Ultra / Grok Build. Default for an isolated pull request, a ratchet loop, and CI-verified implementation. |
| `claude-code` | Claude Code Ultra, optionally `imr claude`. Deep refactoring, debugging, security, migration, and architecture. |
| `gemini-cli` | Gemini CLI / Google Antigravity. Large-context sweeps, cross-repo exploration, and Google ecosystem work. |
| `openrouter-api` | OpenRouter, optionally behind Weave or `imr`. Cheap probes, batch trace triage, and blind-selection judging. |

Rules live in `harness/routing.json` and are first-match. `imr` and OpenJev are optional hooks; a missing hook falls back to `rules`. `## Routing` in `program.md` can pin a backend. `Agent: auto` does not.

```bash
python3 tools/route_task.py --prompt "Security review of the auth migration"
python3 tools/route_task.py --mode shadow --log
```

## Use it as a template

```bash
cp templates/program.template.md program.md
```

Edit the objective, the editable paths, the protected paths, and the budget. The template protects `program.md` and `checks.sh`. Move either path back to Editable only when the task is supposed to change the contract or the grader. This repository's own `program.md` opts in, because the work here is the loop itself. The first action on a task is an untouched `./checks.sh`, recorded with `python3 tools/record_run.py --baseline`, before any edit. One hypothesis, one commit, one run record. Open a pull request and stop.

`./checks.sh --repeat N` (or `CHECKS_REPEAT=N`) runs the suite N times and passes only when every run passes. The default is 1, and that run's output is unchanged. The summary names the worst failing run. `CONTRACT_BASELINE_REF=<baseline-sha> ./checks.sh` diffs protected files from that commit through `HEAD`, so an earlier edit on the task branch cannot hide behind a later commit. The default window stays uncommitted changes plus `HEAD^..HEAD`.

The planes — control, execution, evaluation, diagnosis — and the adoption steps are in [`docs/CONCEPTS.md`](docs/CONCEPTS.md).

```text
agent-build-loop/
├── program.md                 # active contract: scope, checks, budget, gates
├── AGENTS.md                  # entry point for any coding agent
├── checks.sh                  # syntax, protected-file guard, detectors, tests
├── CONTRIBUTING.md            # how to run checks, add a detector, open a PR
├── assets/                    # architecture and benchmark figures
├── docs/CONCEPTS.md           # control, execution, evaluation, diagnosis
├── examples/
│   └── log_scanner_ratchet/   # the zero-dependency demo fixture
├── harness/                   # prompts, guardrails, skills, routing.json
├── library/
│   ├── taxonomy.json          # model vs harness, six categories
│   ├── detectors/             # detect(run) -> bool
│   └── lessons/               # cue, lesson, evidence
├── runs/                      # one JSON file per attempt
├── templates/program.template.md
├── tests/                     # unittest, standard library only
└── tools/
    ├── demo.py                # temporary-repo replay of the dry run
    ├── route_task.py          # name one backend; does not start it
    ├── record_run.py          # runs/*.json and results.tsv
    ├── scoreboard.py          # best metric, discard and revert excluded
    ├── contract.py            # parse program.md, guard protected paths
    ├── diagnose.py            # classify a failure, or --lesson-only
    ├── run_detectors.py
    └── blind_select.py        # anonymized harness comparison
```

OpenJev (`tools/openjev_check.py`) is an optional local advisory client. With `OPENJEV_URL` unset it prints a skip line and exits 0. It never replaces `./checks.sh`.

## Roadmap

| Stage | Work | State |
| --- | --- | --- |
| 1 | Loop and guardrails. `program.md`, `./checks.sh`, keep/revert, `results.tsv`. | done |
| 2 | AutoFA diagnosis and Harness² lessons. Taxonomy, detectors, blind selection, `cue` / `lesson` / `evidence`. | done |
| 3 | Multi-agent task routing (`tools/route_task.py`). `grok-cloud`, `claude-code`, `gemini-cli`, `openrouter-api`, optional `imr` and OpenJev. | done |
| 4 | Commit DAG and provenance graph. Lineage is JSON plus git today, not a separate graph. | planned |

## License

Apache-2.0. See [LICENSE](LICENSE).
