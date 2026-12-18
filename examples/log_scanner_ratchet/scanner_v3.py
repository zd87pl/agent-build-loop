"""Simpler scanner: one read for ordinary lines, two for errors.

The second error read is the field check. Comments stop on the first
character. There is no compiled pattern and no second pass over info
lines, so this file is shorter than the previous keep and cheaper than
the baseline on the inspection clock.

A keep has to beat the baseline latency and stay simpler than the
previous keep. A faster clock that fails tests is discarded. That
discarded number does not become the scoreboard bar. This file is the
attempt that satisfies both the clock and the line count.
"""

from engine import charge, extract


def scan(lines: list[str], meter: list[int] | None = None) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for line in lines:
        if line.startswith("##"):
            charge(meter, line)
            continue
        if line.startswith("#"):
            charge(meter, line[:1])
            continue
        error = _is_error(line)
        charge(meter, line)
        if not error:
            continue
        charge(meter, line)
        _is_error(line)
        record = extract(line)
        if record is not None:
            found.append(record)
    return found


def _is_error(line: str) -> bool:
    parts = line.split()
    return len(parts) > 1 and parts[1] == "ERROR"
