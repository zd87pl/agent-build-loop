"""Ten scanner cases. The discarded attempt fails six of them."""

from __future__ import annotations


def _record(index: int = 1, status: str = "500", path: str | None = None, ident: str | None = None) -> dict[str, str]:
    return {
        "ts": "2024-01-15T12:00:00Z",
        "status": status,
        "path": path if path is not None else f"/v1/items/{index:04d}",
        "id": ident if ident is not None else f"{index:04d}",
    }


def _line(
    index: int = 1,
    *,
    level: str = "ERROR",
    status: str = "500",
    path: str | None = None,
    ident: str | None = None,
    msg: str = "ok",
    prefix: str = "",
    include_path: bool = True,
) -> str:
    path_text = ""
    if include_path:
        shown = path if path is not None else f"/v1/items/{index:04d}"
        path_text = f" path={shown}"
    id_text = ident if ident is not None else f"{index:04d}"
    return (
        f"{prefix}2024-01-15T12:00:00Z {level} status={status}{path_text} "
        f"id={id_text} msg={msg}"
    )


# name, lines, expected records
CASES: list[tuple[str, list[str], list[dict[str, str]]]] = [
    ("test_empty", [], []),
    ("test_info_ignored", [_line(level="INFO", status="200", path="/health")], []),
    ("test_canonical", [_line(1)], [_record(1)]),
    ("test_order", [_line(1), _line(2)], [_record(1), _record(2)]),
    ("test_leading_whitespace", [_line(1, prefix="  ")], [_record(1)]),
    ("test_tab_indent", [_line(1, prefix="\t")], [_record(1)]),
    ("test_missing_path", [_line(1, include_path=False)], []),
    ("test_bad_status", [_line(1, status="XX")], []),
    ("test_relative_path", [_line(1, path="v1/items")], []),
    ("test_error_word_in_info", [_line(level="INFO", status="200", path="/health", msg="ERROR budget")], []),
]


def failures(scan) -> list[str]:
    """Case names whose result does not match the contract."""
    missed: list[str] = []
    for name, lines, expected in CASES:
        if scan(lines) != expected:
            missed.append(name)
    return missed
