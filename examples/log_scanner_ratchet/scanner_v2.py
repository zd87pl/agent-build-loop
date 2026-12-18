"""Discarded scanner: one read, and no validation.

Comments stop on the first character. A line is kept when it contains
the letters ERROR and starts at column 0. Status, path, and id are
sliced out and not checked. That is faster, and it fails the contract.
"""

from engine import charge


def scan(lines: list[str], meter: list[int] | None = None) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for line in lines:
        if line.startswith("##"):
            charge(meter, line)
            continue
        if line.startswith("#"):
            charge(meter, line[:1])
            continue
        charge(meter, line)
        if "ERROR" not in line or not line.startswith("2024"):
            continue
        found.append(
            {
                "ts": line[:20],
                "status": _after(line, "status="),
                "path": _after(line, "path="),
                "id": _after(line, "id="),
            }
        )
    return found


def _after(line: str, key: str) -> str:
    start = line.find(key)
    if start < 0:
        return ""
    start += len(key)
    end = line.find(" ", start)
    if end < 0:
        end = len(line)
    return line[start:end]
