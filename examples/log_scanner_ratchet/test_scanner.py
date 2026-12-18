"""Unit tests for the scanner under test. Ten cases, loaded from cases.py."""

from __future__ import annotations

import unittest

import scanner
from cases import CASES


class ScannerTests(unittest.TestCase):
    pass


def _bind(name: str, lines: list[str], expected: list[dict[str, str]]):
    def test(self: ScannerTests) -> None:
        self.assertEqual(scanner.scan(lines), expected)

    test.__name__ = name
    return test


for _name, _lines, _expected in CASES:
    setattr(ScannerTests, _name, _bind(_name, _lines, _expected))


if __name__ == "__main__":
    unittest.main()
