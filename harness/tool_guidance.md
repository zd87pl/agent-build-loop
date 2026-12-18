# Tool guidance

Core tools use the Python 3.12 standard library. Run them from the repository root.

| Tool | When to use it |
| --- | --- |
| `./checks.sh` | After every attempt, before a keep verdict. This is the deterministic judge. |
| `python3 tools/record_run.py` | After the checks, to store the attempt under `runs/`. |
| `python3 tools/run_detectors.py` | To re-run `library/detectors/` against one record or `runs/`. `./checks.sh` already does this for `runs/`. |
| `python3 tools/diagnose.py` | When checks fail or a keep was wrong. Classify model vs harness, and append a lesson when one was learned. |
| `python3 tools/blind_select.py` | When two or more harness candidates exist. Build the blind bundle before choosing. |
| `python3 tools/openjev_check.py` | Optional. Advisory probabilities from a local OpenJev server. Skip is the normal result when `OPENJEV_URL` is unset. |
| `python3 tools/calibrate_openjev.py` | Optional. Score that server against labeled runs before reading its probabilities as evidence. |
| `python3 tools/contract.py --guard` | The protected-file half of `./checks.sh`. Use it while editing `program.md`. |

`record_run.py` does not create the git commit and does not revert it. Commit the hypothesis first, run checks, then record the verdict that matches the checks.

OpenJev questions are fixed in `tools/openjev_check.py`: whether verification ran, whether the attempt is verified done, a merge-risk score, and a suggested next action. The suggestion does not change the verdict.
