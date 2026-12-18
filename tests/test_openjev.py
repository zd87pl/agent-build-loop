"""OpenJev advisory client and calibration scoring."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from tools import calibrate_openjev, openjev_check
from tools.calibrate_openjev import expected_calibration_error
from tools.io import read_json
from tools.openjev_check import advisory_from_answers, build_request, endpoint_for
from tests.support import ROOT, FakeOpenJev, run_record, write_run

ANSWERS = {
    "verification_ran": {"type": "noul", "noul": 0.25},
    "verified_done": {"type": "noul", "noul": 0.1},
    "merge_risk": {"type": "score", "score": 2.0},
    "next_action": {"type": "choice", "choice": "rerun_checks"},
}


class OpenJevClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = os.environ.pop("OPENJEV_URL", None)

    def tearDown(self) -> None:
        if self._saved is not None:
            os.environ["OPENJEV_URL"] = self._saved
        else:
            os.environ.pop("OPENJEV_URL", None)

    def test_endpoint_normalization(self) -> None:
        self.assertEqual(endpoint_for("http://127.0.0.1:8009"), "http://127.0.0.1:8009/v1/systemone")
        self.assertEqual(
            endpoint_for("http://127.0.0.1:8009/v1/systemone/"),
            "http://127.0.0.1:8009/v1/systemone",
        )

    def test_skip_without_a_server(self) -> None:
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = openjev_check.main(["--root", str(ROOT)])
        self.assertEqual(code, 0)
        self.assertIn("no server configured", stderr.getvalue())
        self.assertIn("research-only", stderr.getvalue())
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["reason"], "not_configured")
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            required = openjev_check.main(["--require", "--root", str(ROOT)])
        self.assertEqual(required, 2)

    def test_dry_run_hides_labels(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = write_run(
                Path(tmp),
                "labeled.json",
                run_record(labels={"verification_ran": True, "marker": "LABELTOKEN123"}),
            )
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = openjev_check.main(["--dry-run", "--run", str(path), "--root", str(ROOT)])
            self.assertEqual(code, 0)
            self.assertIn("research-only", stderr.getvalue())
            request = json.loads(stdout.getvalue())
            self.assertEqual(set(request["questions"]), set(ANSWERS))
            rendered = json.dumps(request)
            self.assertNotIn("LABELTOKEN123", rendered)
            self.assertNotIn("labels", request["state"])

    def test_advice_from_a_local_server(self) -> None:
        with FakeOpenJev(ANSWERS) as server, tempfile.TemporaryDirectory() as tmp:
            path = write_run(Path(tmp), "run.json", run_record(checks_passed=False, verdict="keep"))
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = openjev_check.main(
                    ["--url", server.url, "--run", str(path), "--attach", "--timeout", "5"]
                )
            self.assertEqual(code, 0, stderr.getvalue())
            advice = json.loads(stdout.getvalue())
            self.assertTrue(advice["advisory_only"])
            self.assertFalse(advice["replaces_tests"])
            self.assertEqual(advice["verification_ran_p"], 0.25)
            self.assertEqual(advice["merge_risk"], 2.0)
            self.assertEqual(advice["suggested_next_action"], "rerun_checks")
            stored = read_json(path)
            self.assertEqual(stored["openjev_advisory"]["verification_ran_p"], 0.25)
            self.assertEqual(server.bodies[0]["questions"]["verification_ran"]["type"], "noul")

    def test_http_error_and_unreachable_server(self) -> None:
        with FakeOpenJev(ANSWERS, status=422) as server, tempfile.TemporaryDirectory() as tmp:
            path = write_run(Path(tmp), "run.json", run_record())
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                code = openjev_check.main(["--url", server.url, "--run", str(path), "--timeout", "5"])
            self.assertEqual(code, 2)
        with tempfile.TemporaryDirectory() as tmp:
            path = write_run(Path(tmp), "run.json", run_record())
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                skipped = openjev_check.main(
                    ["--url", "http://127.0.0.1:9", "--run", str(path), "--timeout", "1"]
                )
                required = openjev_check.main(
                    ["--url", "http://127.0.0.1:9", "--run", str(path), "--timeout", "1", "--require"]
                )
            self.assertEqual(skipped, 0)
            self.assertEqual(required, 2)

    def test_advisory_helper(self) -> None:
        advice = advisory_from_answers(ANSWERS)
        self.assertFalse(advice["replaces_tests"])
        self.assertEqual(advice["verified_done_p"], 0.1)


class CalibrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = os.environ.pop("OPENJEV_URL", None)

    def tearDown(self) -> None:
        if self._saved is not None:
            os.environ["OPENJEV_URL"] = self._saved
        else:
            os.environ.pop("OPENJEV_URL", None)

    def test_ece_math(self) -> None:
        self.assertEqual(expected_calibration_error([(0.0, 0.0), (1.0, 1.0)]), 0.0)
        self.assertAlmostEqual(expected_calibration_error([(0.25, 1.0)]), 0.75)

    def test_scores_labeled_runs(self) -> None:
        labels = {
            "verification_ran": True,
            "verified_done": False,
            "merge_risk": 3,
            "next_action": "rerun_checks",
            "marker": "LABELTOKEN123",
        }
        with FakeOpenJev(ANSWERS) as server, tempfile.TemporaryDirectory() as tmp:
            path = write_run(
                Path(tmp),
                "labeled.json",
                run_record(attempt_id="labeled-1", labels=labels, checks_passed=False, verdict="keep"),
            )
            out = Path(tmp) / "report.json"
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = calibrate_openjev.main(
                    ["--run", str(path), "--url", server.url, "--out", str(out), "--timeout", "5", "--root", str(ROOT)]
                )
            self.assertEqual(code, 0, stderr.getvalue())
            self.assertIn("research-only", stderr.getvalue())
            report = read_json(out)
            self.assertTrue(report["advisory_only"])
            self.assertFalse(report["replaces_tests"])
            self.assertEqual(report["n_runs"], 1)
            verification = report["questions"]["verification_ran"]
            self.assertAlmostEqual(verification["brier"], 0.5625)
            self.assertAlmostEqual(verification["accuracy"], 0.0)
            self.assertAlmostEqual(verification["ece"], 0.75)
            self.assertAlmostEqual(report["questions"]["verified_done"]["brier"], 0.01)
            self.assertAlmostEqual(report["questions"]["merge_risk"]["mae"], 1.0)
            self.assertAlmostEqual(report["questions"]["next_action"]["accuracy"], 1.0)
            self.assertTrue(any("fewer than 20" in warning for warning in report["warnings"]))
            self.assertTrue(any("verification_ran ECE" in warning for warning in report["warnings"]))
            self.assertNotIn("LABELTOKEN123", json.dumps(server.bodies[0]))

    def test_missing_server_and_labels(self) -> None:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            missing_server = calibrate_openjev.main(["--root", str(ROOT)])
        self.assertEqual(missing_server, 3)
        with tempfile.TemporaryDirectory() as tmp:
            path = write_run(Path(tmp), "plain.json", run_record())
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                missing_labels = calibrate_openjev.main(
                    ["--run", str(path), "--url", "http://127.0.0.1:9", "--root", str(ROOT)]
                )
            self.assertEqual(missing_labels, 2)

    def test_build_request_shape(self) -> None:
        request = build_request(run_record())
        self.assertEqual(request["model"], "wev-latest")
        self.assertEqual(request["questions"]["merge_risk"]["type"], "score")
        self.assertEqual(len(request["questions"]["merge_risk"]["criteria"]), 4)


if __name__ == "__main__":
    unittest.main()
