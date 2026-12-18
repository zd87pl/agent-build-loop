#!/usr/bin/env python3
"""Best-metric bar for results.tsv.

``discard`` and ``revert`` rows are excluded. A faster broken attempt must
not become the number the next attempt has to beat. ``baseline``, ``keep``,
and ``escalate`` stay eligible. Non-numeric metrics, including ``pass`` and
``fail``, are ignored.

Compare scoreboard rows only through ``best_metric_bar``.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import argparse
import math

from tools.io import repo_root, resolve_path
from tools.record_run import RESULTS_HEADER

# A discarded or reverted attempt can be faster and still be wrong.
BAR_EXCLUDED_STATUSES = frozenset({"discard", "revert"})


def parse_numeric_metric(value: str) -> float | None:
    """Finite float from a scoreboard cell, or None when it is not a number."""
    text = value.strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    return number


def parse_results_tsv(text: str) -> list[dict[str, str]]:
    """Parse a scoreboard file. An empty file has no rows."""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    header = lines[0].split("\t")
    expected = RESULTS_HEADER.split("\t")
    if header != expected:
        raise ValueError("results.tsv has an unexpected header")
    rows: list[dict[str, str]] = []
    for line_no, line in enumerate(lines[1:], start=2):
        fields = line.split("\t")
        if len(fields) != len(expected):
            raise ValueError(f"results.tsv line {line_no} does not have 5 fields")
        rows.append(dict(zip(expected, fields, strict=True)))
    return rows


def read_results_tsv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"results file not found: {path}")
    return parse_results_tsv(path.read_text(encoding="utf-8"))


def eligible_bar_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Rows allowed to set the bar. ``discard`` and ``revert`` are out."""
    eligible: list[dict[str, str]] = []
    for row in rows:
        status = str(row.get("status", "")).strip().lower()
        if status in BAR_EXCLUDED_STATUSES:
            continue
        eligible.append(row)
    return eligible


def best_metric_bar(rows: list[dict[str, str]], *, lower_is_better: bool = True) -> str | None:
    """Winning metric cell, or None when no eligible row has a numeric metric.

    The return value is the scoreboard text, not a reformatted float. Ties
    keep the earliest row.
    """
    best_text: str | None = None
    best_value: float | None = None
    for row in eligible_bar_rows(rows):
        value = parse_numeric_metric(str(row.get("metric", "")))
        if value is None:
            continue
        if best_value is None:
            better = True
        elif lower_is_better:
            better = value < best_value
        else:
            better = value > best_value
        if better:
            best_value = value
            best_text = str(row.get("metric", ""))
    return best_text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print the best numeric metric bar from results.tsv.")
    parser.add_argument("results", nargs="?", default="results.tsv")
    parser.add_argument(
        "--higher-is-better",
        action="store_true",
        help="Pick the largest numeric metric. The default bar is the smallest.",
    )
    parser.add_argument("--root", type=Path, default=None)
    args = parser.parse_args(argv)
    root = (args.root or repo_root()).resolve()
    path = resolve_path(root, args.results)
    try:
        rows = read_results_tsv(path)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    winner = best_metric_bar(rows, lower_is_better=not args.higher_is_better)
    if winner is None:
        print("no numeric metric bar")
        return 0
    print(winner)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
