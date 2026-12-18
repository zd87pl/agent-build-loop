"""Published figures for the log-scanner dry run.

The demo, the chart, and the README all read these checks. A scanner edit
that moves a number fails here before it can be described as the same run.
"""

from __future__ import annotations

from pathlib import Path

import scanner_v0
import scanner_v1
import scanner_v2
import scanner_v3
from cases import failures
from engine import corpus, format_ms

ROOT = Path(__file__).resolve().parent

EXPECTED_INSPECTIONS = {
    "v0": 273_700,
    "v1": 196_800,
    "v2": 112_800,
    "v3": 178_000,
}
EXPECTED_MS = {name: format_ms(count) for name, count in EXPECTED_INSPECTIONS.items()}
EXPECTED_LOC = {
    "scanner_v0.py": 33,
    "scanner_v1.py": 53,
    "scanner_v2.py": 42,
    "scanner_v3.py": 40,
}
EXPECTED_V2_FAILURES = [
    "test_leading_whitespace",
    "test_tab_indent",
    "test_missing_path",
    "test_bad_status",
    "test_relative_path",
    "test_error_word_in_info",
]
LATENCY_DROP_PERCENT = 35

SCANNERS = {
    "v0": scanner_v0,
    "v1": scanner_v1,
    "v2": scanner_v2,
    "v3": scanner_v3,
}


def line_count(name: str) -> int:
    return len((ROOT / name).read_text(encoding="utf-8").splitlines())


def latency_drop_percent() -> int:
    baseline = float(EXPECTED_MS["v0"])
    final = float(EXPECTED_MS["v3"])
    return round((baseline - final) / baseline * 100)


def verify() -> None:
    """Raise AssertionError when the fixture drifts from the published run."""
    lines = corpus()
    records = {name: module.scan(lines) for name, module in SCANNERS.items()}
    if not records["v0"]:
        raise AssertionError("baseline produced no records")
    for name, module in SCANNERS.items():
        meter = [0]
        module.scan(lines, meter)
        if meter[0] != EXPECTED_INSPECTIONS[name]:
            raise AssertionError(f"{name} inspections {meter[0]} != {EXPECTED_INSPECTIONS[name]}")
        if format_ms(meter[0]) != EXPECTED_MS[name]:
            raise AssertionError(f"{name} formatted clock drifted")
        if records[name] != records["v0"]:
            raise AssertionError(f"{name} disagreed with the baseline on the reference corpus")
    for name, expected in EXPECTED_LOC.items():
        actual = line_count(name)
        if actual != expected:
            raise AssertionError(f"{name} is {actual} lines, expected {expected}")
    for name, module in SCANNERS.items():
        missed = failures(module.scan)
        if name == "v2":
            if missed != EXPECTED_V2_FAILURES:
                raise AssertionError(f"v2 failures {missed}")
        elif missed:
            raise AssertionError(f"{name} failed {missed}")
    if latency_drop_percent() != LATENCY_DROP_PERCENT:
        raise AssertionError(f"latency drop is {latency_drop_percent()}, expected {LATENCY_DROP_PERCENT}")
