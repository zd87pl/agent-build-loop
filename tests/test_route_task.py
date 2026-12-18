"""Task router: hints, ordered rules, shadow log, and optional scorers."""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from pathlib import Path

from tools.contract import parse_program, validate_program
from tools.io import read_jsonl
from tools.route_task import (
    RouteError,
    format_human,
    github_slug,
    main,
    redact,
    route,
)
from tests.support import MINIMAL_PROGRAM, ROOT

CONFIG = json.loads((ROOT / "harness" / "routing.json").read_text(encoding="utf-8"))


def shipped() -> dict:
    return copy.deepcopy(CONFIG)


def decide(**kwargs: object) -> dict:
    kwargs.setdefault("config", shipped())
    kwargs.setdefault("scorer", "rules")
    kwargs.setdefault("env", {})
    return route(**kwargs)  # type: ignore[arg-type]


def with_routing(body: str, extra: str) -> str:
    return MINIMAL_PROGRAM.rstrip() + "\n\n## Routing\n\n" + extra.strip() + "\n"


class FakeJSONServer:
    """Local stand-in for imr POST /route or OpenJev POST /v1/systemone."""

    def __init__(self, payload: dict | None = None, status: int = 200):
        self.payload = payload if payload is not None else {}
        self.status = status
        self.bodies: list = []
        self.paths: list[str] = []
        self.server: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.url = ""

    def __enter__(self) -> FakeJSONServer:
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - stdlib handler name
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                owner.paths.append(self.path)
                owner.bodies.append(json.loads(raw.decode("utf-8")))
                if owner.status != 200:
                    data = b'{"detail":"no"}'
                else:
                    data = json.dumps(owner.payload).encode("utf-8")
                self.send_response(owner.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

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


class HintAndContractTests(unittest.TestCase):
    def test_starter_contract_keeps_the_routing_section(self) -> None:
        text = (ROOT / "program.md").read_text(encoding="utf-8")
        parsed = parse_program(text)
        self.assertEqual(validate_program(parsed, strict=True), [])
        self.assertIn("routing", parsed["sections"])
        self.assertNotIn("Agent: auto", parsed["editable"])
        template = (ROOT / "templates" / "program.template.md").read_text(encoding="utf-8")
        template_parsed = parse_program(template)
        self.assertIn("routing", template_parsed["sections"])
        problems = validate_program(template_parsed, strict=True)
        self.assertTrue(any("task id" in problem for problem in problems))

    def test_starter_program_stays_on_the_default_backend(self) -> None:
        decision = decide(program_text=(ROOT / "program.md").read_text(encoding="utf-8"), prompt="")
        self.assertEqual(decision["backend"], "grok-cloud")
        self.assertEqual(decision["selected_backend"], "grok-cloud")
        self.assertEqual(decision["tier"], "standard")
        self.assertEqual(decision["command"], "grok-cloud")
        self.assertEqual(decision["scorer"], "rules")
        self.assertEqual(decision["task_type"], "implementation")
        self.assertAlmostEqual(decision["difficulty"], 0.75)
        self.assertFalse(decision["escalate"])
        self.assertIsNone(decision["matched_rule"])
        self.assertEqual(decision["file_count"], 8)
        self.assertEqual(decision["dir_count"], 10)
        self.assertTrue(decision["wide_scope"])
        self.assertIn("default backend", decision["reason"])

    def test_agent_hint_beats_a_matching_rule(self) -> None:
        program = with_routing(MINIMAL_PROGRAM, "- Agent: openrouter-api\n- Task type: probe\n")
        decision = decide(program_text=program, prompt="security review of the auth migration")
        self.assertEqual(decision["backend"], "openrouter-api")
        self.assertEqual(decision["scorer"], "hint")
        self.assertEqual(decision["tier"], "cheap")
        self.assertEqual(decision["task_type"], "probe")
        self.assertIn("Explicit routing hint: openrouter-api.", decision["reason"])

    def test_routing_alias_and_agent_wins_when_both_are_set(self) -> None:
        routing_only = with_routing(MINIMAL_PROGRAM, "- Routing: gemini-cli\n")
        decision = decide(program_text=routing_only, prompt="add a comment")
        self.assertEqual(decision["backend"], "gemini-cli")
        self.assertEqual(decision["tier"], "high")
        both = with_routing(MINIMAL_PROGRAM, "- Routing: gemini-cli\n- Agent: claude-code\n")
        pinned = decide(program_text=both, prompt="repository sweep")
        self.assertEqual(pinned["backend"], "claude-code")
        self.assertIn("Explicit routing hint: claude-code.", pinned["reason"])

    def test_auto_clears_a_prompt_pin(self) -> None:
        program = with_routing(MINIMAL_PROGRAM, "- Agent: auto\n")
        decision = decide(program_text=program, prompt="Agent: claude-code\nadd a comment")
        self.assertEqual(decision["backend"], "grok-cloud")
        self.assertEqual(decision["scorer"], "rules")

    def test_force_hint_and_min_agent_floor(self) -> None:
        forced = with_routing(MINIMAL_PROGRAM, "- Force agent: gemini-cli\n")
        decision = decide(program_text=forced, prompt="add a comment")
        self.assertEqual(decision["backend"], "gemini-cli")
        self.assertIn("Forced routing hint: gemini-cli.", decision["reason"])
        config = shipped()
        config["rules"] = [
            {
                "id": "notes",
                "keywords": ["notes"],
                "backend": "openrouter-api",
                "tier": "cheap",
                "task_type": "probe",
                "reason": "Notes are a cheap probe.",
            }
        ]
        raised = decide(config=config, prompt="Min agent: claude-code\nnotes for the parser")
        self.assertEqual(raised["backend"], "claude-code")
        self.assertEqual(raised["tier"], "high")
        self.assertIn("Min agent floor raised openrouter-api to claude-code.", raised["reason"])
        self.assertIn("(rule notes)", raised["reason"])

    def test_unknown_hint_is_an_error(self) -> None:
        program = with_routing(MINIMAL_PROGRAM, "- Agent: not-a-backend\n")
        with self.assertRaises(RouteError):
            decide(program_text=program, prompt="add a comment")


class RuleTests(unittest.TestCase):
    def test_ordered_rules_and_default_fallback(self) -> None:
        security = decide(prompt="security review of the auth migration")
        self.assertEqual(security["backend"], "claude-code")
        self.assertEqual(security["matched_rule"], "deep-local")
        self.assertEqual(security["tier"], "high")
        self.assertEqual(security["command"], "imr claude")
        self.assertEqual(security["task_type"], "security")
        self.assertGreaterEqual(security["difficulty"], 0.7)
        self.assertIn("Deep local work belongs on Claude Code", security["reason"])

        both = decide(prompt="security review and a repository sweep")
        self.assertEqual(both["matched_rule"], "deep-local")
        self.assertEqual(both["backend"], "claude-code")

        sweep = decide(prompt="repository sweep across the google ecosystem")
        self.assertEqual(sweep["backend"], "gemini-cli")
        self.assertEqual(sweep["matched_rule"], "large-context-sweep")
        self.assertEqual(sweep["task_type"], "sweep")

        probe = decide(prompt="batch triage of traces for blind-selection")
        self.assertEqual(probe["backend"], "openrouter-api")
        self.assertEqual(probe["matched_rule"], "cheap-probe")
        self.assertEqual(probe["tier"], "cheap")
        self.assertEqual(probe["task_type"], "probe")

        plain = decide(prompt="add a comment to the readme")
        self.assertEqual(plain["backend"], "grok-cloud")
        self.assertIsNone(plain["matched_rule"])
        self.assertIn("No routing rule matched; using the default backend.", plain["reason"])

    def test_file_count_heuristic_picks_gemini(self) -> None:
        small = decide(program_text=MINIMAL_PROGRAM, prompt="edit 3 files")
        self.assertEqual(small["backend"], "grok-cloud")
        self.assertGreaterEqual(small["file_count"], 3)
        wide = decide(program_text=MINIMAL_PROGRAM, prompt="touch 24 files")
        self.assertEqual(wide["backend"], "gemini-cli")
        self.assertEqual(wide["matched_rule"], "many-files")
        self.assertGreaterEqual(wide["file_count"], 24)
        self.assertIn("large-context pass", wide["reason"])

    def test_escalation_phrases_do_not_match_the_starter_objective(self) -> None:
        starter = decide(program_text=(ROOT / "program.md").read_text(encoding="utf-8"))
        self.assertFalse(starter["escalate"])
        mentioned = decide(prompt="pushing to the default branch stays a human decision")
        self.assertFalse(mentioned["escalate"])
        triggered = decide(prompt="deploy to production when the patch is ready")
        self.assertTrue(triggered["escalate"])
        self.assertEqual(triggered["backend"], "grok-cloud")
        hinted = with_routing(MINIMAL_PROGRAM, "- Escalate: yes\n")
        self.assertTrue(decide(program_text=hinted, prompt="add a comment")["escalate"])
        denied = with_routing(MINIMAL_PROGRAM, "- Escalate: no\n")
        self.assertFalse(decide(program_text=denied, prompt="deploy to production")["escalate"])

    def test_min_agent_floor_and_force(self) -> None:
        config = shipped()
        config["rules"] = [
            {
                "id": "cheap",
                "keywords": ["notes"],
                "backend": "openrouter-api",
                "tier": "cheap",
                "reason": "Forced cheap probe.",
                "force": True,
            },
            {
                "id": "floor",
                "keywords": ["notes"],
                "min_agent": "claude-code",
                "reason": "This floor should not move a forced backend.",
            },
        ]
        forced = decide(config=config, prompt="notes")
        self.assertEqual(forced["backend"], "openrouter-api")
        self.assertEqual(forced["matched_rule"], "cheap")
        self.assertNotIn("Min agent floor", forced["reason"])

    def test_repo_override_prepends_rules_and_changes_the_default(self) -> None:
        plain = decide(prompt="add a comment", repo="example/legacy-monorepo")
        self.assertEqual(plain["repo"], "example/legacy-monorepo")
        self.assertEqual(plain["backend"], "claude-code")
        self.assertEqual(plain["tier"], "standard")
        self.assertIsNone(plain["matched_rule"])
        legacy = decide(prompt="migrate the legacy schema", repo="example/legacy-monorepo")
        self.assertEqual(legacy["matched_rule"], "legacy-keyword")
        self.assertEqual(legacy["tier"], "high")
        self.assertEqual(legacy["task_type"], "migration")
        self.assertIn("Repository override pins legacy work", legacy["reason"])
        other = decide(prompt="add a comment", repo="zd87pl/agent-build-loop")
        self.assertEqual(other["backend"], "grok-cloud")

    def test_origin_remote_selects_the_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True, text=True)
            subprocess.run(
                ["git", "remote", "add", "origin", "git@github.com:example/legacy-monorepo.git"],
                cwd=root,
                check=True,
                capture_output=True,
                text=True,
            )
            decision = decide(prompt="add a comment", root=root)
        self.assertEqual(decision["repo"], "example/legacy-monorepo")
        self.assertEqual(decision["backend"], "claude-code")

    def test_repo_hint_beats_the_remote_and_cli_repo_beats_the_hint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True, text=True)
            subprocess.run(
                ["git", "remote", "add", "origin", "https://github.com/example/legacy-monorepo.git"],
                cwd=root,
                check=True,
                capture_output=True,
                text=True,
            )
            hinted = decide(prompt="Repo: zd87pl/other\nadd a comment", root=root)
            pinned = decide(prompt="Repo: zd87pl/other\nadd a comment", root=root, repo="example/legacy-monorepo")
        self.assertEqual(hinted["repo"], "zd87pl/other")
        self.assertEqual(hinted["backend"], "grok-cloud")
        self.assertEqual(pinned["repo"], "example/legacy-monorepo")
        self.assertEqual(pinned["backend"], "claude-code")

    def test_slug_parser(self) -> None:
        self.assertEqual(github_slug("git@github.com:zd87pl/agent-build-loop.git"), "zd87pl/agent-build-loop")
        self.assertEqual(github_slug("https://github.com/zd87pl/agent-build-loop"), "zd87pl/agent-build-loop")
        self.assertEqual(
            github_slug("ssh://git@github.com/zd87pl/agent-build-loop.git"),
            "zd87pl/agent-build-loop",
        )
        self.assertEqual(github_slug("not a remote"), "")

    def test_invalid_rule_regex_is_rejected(self) -> None:
        config = shipped()
        config["rules"] = [{"id": "bad", "regex": "(", "backend": "grok-cloud", "reason": "nope"}]
        with self.assertRaises(RouteError) as caught:
            decide(config=config, prompt="add a comment")
        self.assertIn("invalid regex", str(caught.exception))


class ShadowLogTests(unittest.TestCase):
    def test_shadow_keeps_the_default_backend(self) -> None:
        decision = decide(prompt="security review", mode="shadow")
        self.assertEqual(decision["mode"], "shadow")
        self.assertFalse(decision["applied"])
        self.assertEqual(decision["backend"], "grok-cloud")
        self.assertEqual(decision["command"], "grok-cloud")
        self.assertEqual(decision["tier"], "standard")
        self.assertEqual(decision["selected_backend"], "claude-code")
        self.assertEqual(decision["selected_command"], "imr claude")
        self.assertEqual(decision["selected_tier"], "high")
        text = format_human(decision)
        self.assertIn("mode: shadow", text)
        self.assertIn("would route: claude-code", text)
        self.assertIn("why: ", text)

    def test_log_appends_redacted_decisions_without_the_prompt(self) -> None:
        secret = "sk-supersecretvalue"
        prompt = f"security review token={secret} TOKENPROMPT99"
        config = shipped()
        config["rules"][0]["reason"] = f"Deep work token={secret}."
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "routing.jsonl"
            first = decide(config=config, prompt=prompt)
            from tools.route_task import log_record
            from tools.io import append_jsonl

            append_jsonl(path, log_record(first))
            second = decide(prompt="add a comment")
            append_jsonl(path, log_record(second))
            rows = read_jsonl(path)
            blob = path.read_text(encoding="utf-8")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["selected_backend"], "claude-code")
        self.assertEqual(rows[0]["scorer"], "rules")
        self.assertIn("difficulty", rows[0])
        self.assertNotIn(secret, blob)
        self.assertNotIn("TOKENPROMPT99", blob)
        self.assertIn("[redacted]", rows[0]["reason"])
        self.assertNotIn(secret, redact(f"Bearer {secret}"))
        self.assertEqual(redact("https://user:pass@example.com/x"), "https://[redacted]@example.com/x")


class ImrTests(unittest.TestCase):
    def tearDown(self) -> None:
        sys.modules.pop("intelligent_model_router", None)
        route_task_import = sys.modules["tools.route_task"].import_module
        if route_task_import is not __import__("importlib").import_module:
            sys.modules["tools.route_task"].import_module = __import__("importlib").import_module

    def test_http_success_maps_type_ahead_of_score(self) -> None:
        with FakeJSONServer({"type": "refactor", "score": 0.1}) as server:
            decision = decide(
                prompt="add a comment",
                scorer="imr",
                env={"IMR_URL": server.url},
                timeout=5,
            )
        self.assertEqual(server.paths, ["/route"])
        self.assertEqual(server.bodies[0]["task"], "add a comment")
        self.assertEqual(decision["backend"], "claude-code")
        self.assertEqual(decision["scorer"], "imr")
        self.assertEqual(decision["task_type"], "refactor")
        self.assertAlmostEqual(decision["difficulty"], 0.1)
        self.assertIn("imr type refactor at 0.10 maps to claude-code.", decision["reason"])
        self.assertIsNone(decision["fallback"])

    def test_unknown_type_uses_score_bands(self) -> None:
        with FakeJSONServer({"task_type": "mystery", "difficulty": 0.35}) as low:
            cheap = decide(prompt="add a comment", scorer="imr", env={"IMR_URL": low.url}, timeout=5)
        with FakeJSONServer({"type": "mystery", "score": 0.36}) as mid:
            default = decide(prompt="add a comment", scorer="imr", env={"IMR_URL": mid.url}, timeout=5)
        self.assertEqual(cheap["backend"], "openrouter-api")
        self.assertEqual(cheap["tier"], "cheap")
        self.assertEqual(default["backend"], "grok-cloud")
        self.assertIn("0.6 band", default["reason"])

    def test_package_success_and_package_beats_a_dead_url(self) -> None:
        module = type(sys)("intelligent_model_router")
        module.route = lambda text: ("sweep", 0.66)  # type: ignore[attr-defined]
        sys.modules["intelligent_model_router"] = module
        decision = decide(
            prompt="add a comment",
            scorer="imr",
            env={"IMR_URL": "http://127.0.0.1:9"},
            timeout=1,
        )
        self.assertEqual(decision["backend"], "gemini-cli")
        self.assertEqual(decision["scorer"], "imr")
        self.assertAlmostEqual(decision["difficulty"], 0.66)

    def test_missing_package_and_http_failure_fall_back_to_rules(self) -> None:
        missing = decide(prompt="security review", scorer="imr", env={})
        self.assertEqual(missing["backend"], "claude-code")
        self.assertEqual(missing["scorer"], "rules")
        self.assertEqual(missing["requested_scorer"], "imr")
        self.assertIn("IMR_URL is unset", missing["fallback"])
        self.assertIn("used rules", missing["reason"])
        with FakeJSONServer(status=500) as server:
            failed = decide(
                prompt="add a comment",
                scorer="imr",
                env={"IMR_URL": server.url},
                timeout=5,
            )
        self.assertEqual(failed["backend"], "grok-cloud")
        self.assertEqual(failed["scorer"], "rules")
        self.assertIn("HTTP 500", failed["fallback"])
        self.assertIn("Fallback:", failed["reason"])
        unreachable = decide(
            prompt="add a comment",
            scorer="imr",
            env={"IMR_URL": "http://127.0.0.1:9"},
            timeout=1,
        )
        self.assertEqual(unreachable["scorer"], "rules")
        self.assertIn("unreachable", unreachable["fallback"])

    def test_auto_uses_imr_when_configured_and_rules_when_not(self) -> None:
        quiet = decide(prompt="add a comment", scorer="auto", env={})
        self.assertEqual(quiet["scorer"], "rules")
        self.assertIsNone(quiet["fallback"])
        with FakeJSONServer({"type": "judge", "score": 0.2}) as server:
            chosen = decide(prompt="add a comment", scorer="auto", env={"IMR_URL": server.url}, timeout=5)
        self.assertEqual(chosen["backend"], "openrouter-api")
        self.assertEqual(chosen["tier"], "judge")
        self.assertEqual(chosen["scorer"], "imr")

    def test_auto_skips_a_failed_imr_and_uses_openjev(self) -> None:
        answers = {
            "backend": {"type": "choice", "choice": "gemini-cli"},
            "escalate": {"type": "noul", "noul": 0.2},
        }
        with FakeJSONServer({"answers": answers}) as server:
            decision = decide(
                prompt="add a comment",
                scorer="auto",
                env={"IMR_URL": "http://127.0.0.1:9", "OPENJEV_URL": server.url},
                timeout=1,
            )
        self.assertEqual(decision["scorer"], "openjev")
        self.assertEqual(decision["backend"], "gemini-cli")
        self.assertIn("imr failed", decision["fallback"])
        self.assertIn("used openjev", decision["fallback"])


class OpenJevTests(unittest.TestCase):
    def test_choice_and_escalation(self) -> None:
        answers = {
            "backend": {"type": "choice", "choice": "gemini-cli"},
            "escalate": {"type": "noul", "noul": 0.2},
        }
        with FakeJSONServer({"answers": answers}) as server:
            calm = decide(
                prompt="add a comment sk-supersecretvalue",
                scorer="openjev",
                env={"OPENJEV_URL": server.url},
                timeout=5,
            )
        self.assertTrue(server.paths[0].endswith("/v1/systemone"))
        self.assertEqual(server.bodies[0]["questions"]["backend"]["type"], "choice")
        self.assertEqual(server.bodies[0]["questions"]["escalate"]["type"], "noul")
        self.assertNotIn("sk-supersecretvalue", json.dumps(server.bodies[0]))
        self.assertIn("[redacted]", server.bodies[0]["state"])
        self.assertEqual(calm["backend"], "gemini-cli")
        self.assertEqual(calm["scorer"], "openjev")
        self.assertFalse(calm["escalate"])
        self.assertIn("OpenJev chose gemini-cli.", calm["reason"])
        hot_answers = {
            "backend": {"choice": "claude-code"},
            "escalate": {"noul": 0.9},
        }
        with FakeJSONServer({"answers": hot_answers}) as server:
            hot = decide(prompt="add a comment", scorer="openjev", env={"OPENJEV_URL": server.url}, timeout=5)
        self.assertEqual(hot["backend"], "claude-code")
        self.assertTrue(hot["escalate"])

    def test_unreachable_unknown_and_unset_fall_back(self) -> None:
        unset = decide(prompt="add a comment", scorer="openjev", env={})
        self.assertEqual(unset["scorer"], "rules")
        self.assertIn("OPENJEV_URL is unset", unset["fallback"])
        unreachable = decide(
            prompt="security review",
            scorer="openjev",
            env={"OPENJEV_URL": "http://127.0.0.1:9"},
            timeout=1,
        )
        self.assertEqual(unreachable["backend"], "claude-code")
        self.assertEqual(unreachable["scorer"], "rules")
        self.assertIn("unreachable", unreachable["fallback"])
        with FakeJSONServer({"answers": {"backend": {"choice": "not-a-backend"}, "escalate": {"noul": 0.0}}}) as server:
            unknown = decide(prompt="add a comment", scorer="openjev", env={"OPENJEV_URL": server.url}, timeout=5)
        self.assertEqual(unknown["backend"], "grok-cloud")
        self.assertIn("unknown backend", unknown["fallback"])
        self.assertIn("used rules", unknown["reason"])


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = {key: os.environ.get(key) for key in ("OPENJEV_URL", "IMR_URL")}
        os.environ.pop("OPENJEV_URL", None)
        os.environ.pop("IMR_URL", None)

    def tearDown(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _argv(self, tmp: str, *extra: str) -> list[str]:
        return ["--root", tmp, "--config", str(ROOT / "harness" / "routing.json"), *extra]

    def test_json_shadow_and_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = main(self._argv(tmp, "--prompt", "security review", "--scorer", "rules", "--json"))
            self.assertEqual(code, 0, stderr.getvalue())
            payload = json.loads(stdout.getvalue())
            for key in (
                "backend",
                "tier",
                "command",
                "scorer",
                "task_type",
                "difficulty",
                "reason",
                "escalate",
                "mode",
                "selected_backend",
            ):
                self.assertIn(key, payload)
            self.assertEqual(payload["backend"], "claude-code")
            self.assertEqual(payload["scorer"], "rules")
            self.assertEqual(payload["mode"], "route")

            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                shadow = main(
                    self._argv(tmp, "--prompt", "security review", "--scorer", "rules", "--mode", "shadow")
                )
            self.assertEqual(shadow, 0, stderr.getvalue())
            text = stdout.getvalue()
            self.assertIn("backend: grok-cloud", text)
            self.assertIn("would route: claude-code", text)
            self.assertIn("why: ", text)

            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                escalated = main(self._argv(tmp, "--prompt", "deploy to production", "--scorer", "rules", "--json"))
            self.assertEqual(escalated, 0)
            self.assertTrue(json.loads(stdout.getvalue())["escalate"])

            stderr = StringIO()
            with redirect_stdout(StringIO()), redirect_stderr(stderr):
                unknown = main(self._argv(tmp, "--prompt", "add a comment", "--override", "nope"))
            self.assertEqual(unknown, 1)
            self.assertIn("unknown backend override", stderr.getvalue())

            stderr = StringIO()
            with redirect_stdout(StringIO()), redirect_stderr(stderr):
                empty = main(self._argv(tmp, "--scorer", "rules"))
            self.assertEqual(empty, 1)
            self.assertIn("pass --prompt or --program", stderr.getvalue())

            missing = Path(tmp) / "missing.md"
            stderr = StringIO()
            with redirect_stdout(StringIO()), redirect_stderr(stderr):
                gone = main(self._argv(tmp, "--program", str(missing), "--scorer", "rules"))
            self.assertEqual(gone, 1)
            self.assertIn("program file not found", stderr.getvalue())

            stderr = StringIO()
            with redirect_stdout(StringIO()), redirect_stderr(stderr):
                bad_config = main(["--root", tmp, "--config", str(Path(tmp) / "no.json"), "--prompt", "hi"])
            self.assertEqual(bad_config, 1)
            self.assertIn("routing config not found", stderr.getvalue())

        with self.assertRaises(SystemExit) as caught:
            main(["--scorer", "nope"])
        self.assertEqual(caught.exception.code, 2)

    def test_log_flag_writes_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "nested" / "routing.jsonl"
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = main(
                    self._argv(
                        tmp,
                        "--prompt", "batch triage TOKENPROMPT99",
                        "--scorer",
                        "rules",
                        "--log-path",
                        str(log_path),
                        "--json",
                    )
                )
            self.assertEqual(code, 0, stderr.getvalue())
            rows = read_jsonl(log_path)
            self.assertEqual(rows[0]["backend"], "openrouter-api")
            self.assertNotIn("TOKENPROMPT99", log_path.read_text(encoding="utf-8"))
            self.assertIn("runs/routing.jsonl", (ROOT / ".gitignore").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
