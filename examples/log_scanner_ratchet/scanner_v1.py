"""Faster scanner that still validates every error.

A compiled pattern reads the level. Each non-comment line is read twice,
once to match and once to confirm. Comments stop on the first character.
Helpers for the header, the comment, and the level are why this file is
longer than the baseline even though it does less work per line.
"""

import re

from engine import charge, extract

_LEVEL = re.compile(r"^\s*[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\s+([A-Z]+)\b")


def scan(lines: list[str], meter: list[int] | None = None) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for line in lines:
        if _header(line, meter):
            continue
        if _comment(line, meter):
            continue
        level = ""
        for _ in range(2):
            charge(meter, line)
            level = _level(line)
        if level != "ERROR":
            continue
        record = extract(line)
        if record is not None:
            found.append(record)
    return found


def _header(line: str, meter: list[int] | None) -> bool:
    if not line.startswith("##"):
        return False
    charge(meter, line)
    return True


def _comment(line: str, meter: list[int] | None) -> bool:
    if not line.startswith("#"):
        return False
    charge(meter, line[:1])
    return True


def _level(line: str) -> str:
    match = _LEVEL.match(line)
    if match is None:
        return ""
    return match.group(1)
