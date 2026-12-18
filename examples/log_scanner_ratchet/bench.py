"""Print the inspection-clock latency of the installed scanner.py."""

from __future__ import annotations

import scanner
from engine import corpus, format_ms


def main() -> None:
    meter = [0]
    scanner.scan(corpus(), meter)
    print(f"benchmark_ms={format_ms(meter[0])}")


if __name__ == "__main__":
    main()
