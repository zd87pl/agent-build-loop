"""Baseline log scanner.

Error lines are read three times and other lines twice. Comments are read
in full: there is no one-character reject. Results match the contract.
Later attempts may remove reads. They may not weaken these tests.
The inspection clock counts each of those reads.
"""

from engine import charge, extract


def scan(lines: list[str], meter: list[int] | None = None) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for line in lines:
        if line.startswith("##"):
            charge(meter, line)
            continue
        if line.startswith("#"):
            charge(meter, line)
            continue
        error = _is_error(line)
        for _ in range(3 if error else 2):
            charge(meter, line)
            _is_error(line)
        record = extract(line)
        if record is not None:
            found.append(record)
    return found


def _is_error(line: str) -> bool:
    parts = line.split()
    return len(parts) > 1 and parts[1] == "ERROR"
