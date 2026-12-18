"""Shared corpus and inspection clock for the log-scanner ratchet.

The clock counts characters a scanner declares it read. 10,000 inspections
equal 1.00 ms, so every machine prints the same latency. It is not a wall
clock. The corpus sizes below are what make the four scanners land on the
published dry-run figures when they use the pass counts in each scanner file.
"""

from __future__ import annotations

HEADER_COUNT = 371
HEADER_WIDTH = 75
COMMENT_COUNT = 975
COMMENT_WIDTH = 13
ERROR_COUNT = 652
ERROR_WIDTH = 100
INFO_COUNT = 235
INFO_WIDTH = 80

INSPECTIONS_PER_MS = 10_000


def charge(meter: list[int] | None, text: str) -> None:
    """Count ``text`` as one declared read."""
    if meter is not None:
        meter[0] += len(text)


def extract(line: str) -> dict[str, str] | None:
    """Return an ERROR record, or None when the line is not a valid error.

    A valid error has level ERROR, a three-digit status, an absolute path,
    and a non-empty id. Leading and trailing whitespace are ignored.
    """
    parts = line.split()
    if len(parts) < 2 or parts[1] != "ERROR":
        return None
    fields: dict[str, str] = {}
    for token in parts[2:]:
        if "=" not in token:
            continue
        key, value = token.split("=", 1)
        fields[key] = value
    status = fields.get("status", "")
    path = fields.get("path", "")
    ident = fields.get("id", "")
    if len(status) == 3 and status.isdigit() and path.startswith("/") and ident:
        return {"ts": parts[0], "status": status, "path": path, "id": ident}
    return None


def _header(index: int) -> str:
    prefix = f"## header {index:04d} "
    line = prefix + ("-" * (HEADER_WIDTH - len(prefix)))
    if len(line) != HEADER_WIDTH or not line.startswith("##"):
        raise RuntimeError("header line drifted")
    return line


def _comment(index: int) -> str:
    line = f"#c{index:011d}"
    if len(line) != COMMENT_WIDTH or not line.startswith("#") or line.startswith("##"):
        raise RuntimeError("comment line drifted")
    return line


def _error(index: int) -> str:
    head = (
        f"2024-01-15T12:00:00Z ERROR status=500 "
        f"path=/v1/items/{index:04d} id={index:04d} msg="
    )
    line = head + ("x" * (ERROR_WIDTH - len(head)))
    if len(line) != ERROR_WIDTH:
        raise RuntimeError(f"error line drifted: {len(line)}")
    return line


def _info(index: int) -> str:
    head = f"2024-01-15T12:00:00Z INFO status=200 path=/health id={index:04d} msg="
    line = head + ("y" * (INFO_WIDTH - len(head)))
    if len(line) != INFO_WIDTH:
        raise RuntimeError(f"info line drifted: {len(line)}")
    return line


def corpus() -> list[str]:
    """Reference workload. Lengths are part of the benchmark, not decoration."""
    lines = [_header(i) for i in range(HEADER_COUNT)]
    lines.extend(_comment(i) for i in range(COMMENT_COUNT))
    lines.extend(_error(i) for i in range(ERROR_COUNT))
    lines.extend(_info(i) for i in range(INFO_COUNT))
    return lines


def format_ms(inspections: int) -> str:
    """Format an inspection count as milliseconds with two decimal places."""
    if inspections < 0:
        raise ValueError("inspections must be non-negative")
    cents = inspections // 100
    return f"{cents // 100}.{cents % 100:02d}"
