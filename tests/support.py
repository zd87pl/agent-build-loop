"""Shared fixtures for the unit tests."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

MINIMAL_PROGRAM = """# Program

Task id: fixture

## Objective

Exercise the contract parser.

## Scope

### Editable

- `README.md`

### Protected

- `LICENSE`

## Deterministic Checks

- `./checks.sh`

## Budget

- Attempts: 2
- Time: 10 minutes
- Complexity: one file

## Keep / Revert

Keep when the checks pass. Revert when they fail.

## Human Escalation

- Merging a pull request
"""


def run_record(**overrides: object) -> dict:
    record: dict = {
        "attempt_id": "attempt-1",
        "timestamp": "2026-01-15T12:00:00Z",
        "commit_sha": "0123456789abcdef0123456789abcdef01234567",
        "branch": "example",
        "hypothesis": "One bounded change.",
        "diff_stats": {
            "files_changed": ["README.md"],
            "insertions": 1,
            "deletions": 0,
        },
        "check_output": "./checks.sh\nchecks passed\n",
        "checks_passed": True,
        "verdict": "keep",
        "task_id": "starter",
    }
    record.update(overrides)
    return record


def write_run(directory: Path, name: str, record: dict) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return path


class FakeOpenJev:
    """Local stand-in for POST /v1/systemone."""

    def __init__(self, answers: dict, status: int = 200):
        self.answers = answers
        self.status = status
        self.bodies: list = []
        self.server: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.url = ""

    def __enter__(self) -> FakeOpenJev:
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - stdlib handler name
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                owner.bodies.append(json.loads(raw.decode("utf-8")))
                if owner.status != 200:
                    payload = b'{"detail":"no"}'
                else:
                    payload = json.dumps({"answers": owner.answers}).encode("utf-8")
                self.send_response(owner.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, fmt: str, *args: object) -> None:
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.url = f"http://{host}:{port}"
        return self

    def __exit__(self, *exc: object) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
