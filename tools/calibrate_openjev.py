#!/usr/bin/env python3
"""Score a local OpenJev server against labeled attempt records.

This measures calibration. It does not fit a temperature, update weights, or
authorize anyone to skip checks.sh. A report with too few labels, or a high
error, is a reason to ignore the advisory probabilities.

The same research-only caveat as tools/openjev_check.py applies: tasksource-jev
and other upstream sources are not a software-engineering evaluation, and this
script is how you measure the server on your own labeled runs before anyone
reads a probability as evidence.

Labels live on each run under ``labels``:

    {
      "verification_ran": true,
      "verified_done": false,
      "merge_risk": 2,
      "next_action": "rerun_checks"
    }
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import argparse
import json
import urllib.error

from tools.io import read_json, repo_root, resolve_path, write_json
from tools.openjev_check import CAVEAT, QUESTIONS, build_request, configured_url, post_systemone

_MIN_LABELS = 20
_ECE_BINS = 10


def _pairs(items: list[tuple[float, float]]) -> dict[str, float | int]:
    if not items:
        return {"n": 0}
    brier = sum((probability - label) ** 2 for probability, label in items) / len(items)
    accuracy = sum(int((probability >= 0.5) == bool(label)) for probability, label in items) / len(items)
    return {
        "n": len(items),
        "brier": brier,
        "accuracy": accuracy,
        "ece": expected_calibration_error(items),
    }


def expected_calibration_error(items: list[tuple[float, float]], bins: int = _ECE_BINS) -> float:
    """Top-label style ECE for binary probabilities, equal-width bins on [0, 1]."""
    if not items:
        return 0.0
    totals = [0] * bins
    confidence = [0.0] * bins
    correct = [0.0] * bins
    for probability, label in items:
        index = min(bins - 1, max(0, int(probability * bins)))
        if probability >= 1:
            index = bins - 1
        totals[index] += 1
        confidence[index] += probability
        correct[index] += label
    error = 0.0
    count = len(items)
    for index, total in enumerate(totals):
        if not total:
            continue
        error += (total / count) * abs((correct[index] / total) - (confidence[index] / total))
    return error


def collect_question_rows(per_run: list[dict]) -> dict[str, dict]:
    """Aggregate per-run scoring rows into one report per question."""
    noul: dict[str, list[tuple[float, float]]] = {}
    scores: dict[str, list[float]] = {}
    choices: dict[str, list[int]] = {}
    for row in per_run:
        for name, body in row["questions"].items():
            kind = body["kind"]
            if kind == "noul":
                noul.setdefault(name, []).append((body["probability"], body["label"]))
            elif kind == "score":
                scores.setdefault(name, []).append(body["absolute_error"])
            elif kind == "choice":
                choices.setdefault(name, []).append(body["correct"])
    report: dict[str, dict] = {}
    for name, pairs in noul.items():
        summary = _pairs(pairs)
        summary["kind"] = "noul"
        report[name] = summary
    for name, errors in scores.items():
        report[name] = {"kind": "score", "n": len(errors), "mae": sum(errors) / len(errors)}
    for name, hits in choices.items():
        report[name] = {"kind": "choice", "n": len(hits), "accuracy": sum(hits) / len(hits)}
    return report


def score_run_answers(labels: dict, answers: dict) -> dict[str, dict]:
    """Return one raw measurement per labeled question."""
    measured: dict[str, dict] = {}
    for name, spec in QUESTIONS.items():
        if name not in labels:
            continue
        answer = answers.get(name)
        if not isinstance(answer, dict):
            raise ValueError(f"missing answer for {name}")
        kind = spec["type"]
        if kind == "noul":
            if not isinstance(labels[name], bool):
                raise ValueError(f"label {name} must be a boolean")
            probability = answer.get("noul")
            if not isinstance(probability, (int, float)) or isinstance(probability, bool):
                raise ValueError(f"answer {name} has no noul probability")
            measured[name] = {
                "kind": "noul",
                "probability": float(probability),
                "label": 1.0 if labels[name] else 0.0,
            }
        elif kind == "score":
            if isinstance(labels[name], bool) or not isinstance(labels[name], (int, float)):
                raise ValueError(f"label {name} must be a number")
            predicted = answer.get("score")
            if not isinstance(predicted, (int, float)) or isinstance(predicted, bool):
                raise ValueError(f"answer {name} has no score")
            measured[name] = {
                "kind": "score",
                "absolute_error": abs(float(predicted) - float(labels[name])),
            }
        elif kind == "choice":
            if not isinstance(labels[name], str) or not labels[name].strip():
                raise ValueError(f"label {name} must be a string")
            predicted = answer.get("choice")
            if not isinstance(predicted, str):
                raise ValueError(f"answer {name} has no choice")
            measured[name] = {"kind": "choice", "correct": int(predicted == labels[name])}
        else:
            raise ValueError(f"unknown question type for {name}")
    return measured


def warnings_for(report: dict[str, dict], n_runs: int) -> list[str]:
    warnings = [
        "This report does not authorize skipping deterministic checks.",
        CAVEAT,
    ]
    if n_runs < _MIN_LABELS:
        warnings.append(
            f"{n_runs} labeled run(s): fewer than {_MIN_LABELS}. Do not treat these probabilities as calibrated."
        )
    for name, body in report.items():
        if body.get("kind") == "noul" and isinstance(body.get("ece"), float) and body["ece"] > 0.1:
            warnings.append(f"{name} ECE is {body['ece']:.3f}, above 0.10.")
    return warnings


def labeled_runs(paths: list[Path]) -> list[tuple[Path, dict, dict]]:
    selected: list[tuple[Path, dict, dict]] = []
    for path in paths:
        run = read_json(path)
        labels = run.get("labels")
        if not isinstance(labels, dict) or not labels:
            continue
        selected.append((path, run, labels))
    return selected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score OpenJev advisory answers against labeled runs.")
    parser.add_argument("--run", action="append", default=[], type=Path)
    parser.add_argument("--runs-dir", default="runs")
    parser.add_argument("--url", default=None)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--root", type=Path, default=None)
    args = parser.parse_args(argv)

    print(CAVEAT, file=sys.stderr)
    url = configured_url(args.url)
    if not url:
        print(
            "OpenJev calibration needs a server (set OPENJEV_URL or pass --url). "
            "No score was produced.",
            file=sys.stderr,
        )
        return 3

    root = (args.root or repo_root()).resolve()
    paths = [resolve_path(root, path) for path in args.run]
    runs_dir = resolve_path(root, args.runs_dir)
    if not args.run and runs_dir.is_dir():
        paths.extend(sorted(runs_dir.glob("*.json")))
    elif args.run and runs_dir.is_dir() and args.runs_dir != "runs":
        paths.extend(sorted(runs_dir.glob("*.json")))
    try:
        chosen = labeled_runs(paths)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if not chosen:
        print("no labeled runs found (each needs a labels object)", file=sys.stderr)
        return 2

    per_run: list[dict] = []
    for path, run, labels in chosen:
        try:
            response = post_systemone(url, build_request(run), args.timeout)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            print(f"{path}: HTTP {exc.code} {detail}", file=sys.stderr)
            return 2
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(f"OpenJev server unreachable: {exc}", file=sys.stderr)
            return 3
        except (ValueError, json.JSONDecodeError) as exc:
            print(f"{path}: {exc}", file=sys.stderr)
            return 2
        answers = response.get("answers")
        if not isinstance(answers, dict):
            print(f"{path}: response has no answers object", file=sys.stderr)
            return 2
        try:
            measured = score_run_answers(labels, answers)
        except ValueError as exc:
            print(f"{path}: {exc}", file=sys.stderr)
            return 2
        per_run.append({"run": str(path), "questions": measured})

    questions = collect_question_rows(per_run)
    report = {
        "advisory_only": True,
        "replaces_tests": False,
        "n_runs": len(per_run),
        "questions": questions,
        "warnings": warnings_for(questions, len(per_run)),
    }
    text = json.dumps(report, indent=2, sort_keys=True)
    if args.out is not None:
        destination = args.out if args.out.is_absolute() else root / args.out
        write_json(destination, report)
        print(destination)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
