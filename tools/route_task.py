#!/usr/bin/env python3
"""Route one task to an agent backend.

The rules scorer is Python 3.12 standard library only. It reads
``harness/routing.json``, an optional ``## Routing`` hint in ``program.md``,
and ordered rules (regex, keywords, scope size, task type, difficulty,
min/forced agent, escalation). ``imr`` and OpenJev are optional. When either
hook is missing or fails, the command uses ``rules`` and records the fallback.

This tool prints a decision. It does not start an agent, merge, push, or deploy.
``--mode shadow`` reports the route and leaves the configured default backend
as the one that would still run. ``--log`` appends scores, reasons, and the
backend to ``runs/routing.jsonl`` and redacts secret-shaped text. The prompt
itself is not written to the log.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import argparse
import copy
import importlib
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone

from tools.contract import parse_program, split_headings, strip_comments
from tools.io import append_jsonl, read_json, repo_root, resolve_path
from tools.openjev_check import post_systemone

_HEADING = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
_HINT = re.compile(
    r"(?im)^\s*(?:[-*]\s*)?"
    r"(?P<label>force agent|forced agent|min agent|minimum agent|task type|"
    r"agent|routing|backend|difficulty|escalate|repo|files)"
    r"\s*:\s*(?P<value>.+?)\s*$"
)
_FILES = re.compile(r"(?i)(?<!\w)(\d+)\s+files?\b")
_DIRS = re.compile(r"(?i)(?<!\w)(\d+)\s+(?:dirs|directories|folders)\b")
_SLUG = re.compile(
    r"(?:git@[^:]+:|https?://[^/]+/|ssh://git@[^/]+/)"
    r"(?P<slug>[^/\s:]+/[^/\s]+?)(?:\.git)?/?$"
)
_SECRET = re.compile(
    r"(?i)(sk-[A-Za-z0-9_\-]{6,}|\bBearer\s+\S+|\bAKIA[0-9A-Z]{16}\b|"
    r"\b(?:api[_-]?key|token|secret|password|authorization)\b\s*[:=]\s*\S+)"
)
_USERINFO = re.compile(r"(?i)(https?://)[^/\s:@]+:[^/\s@]+@")
_AUTO = {"auto", "default", "any", "none"}
_YES = {"yes", "true", "y", "1"}
_NO = {"no", "false", "n", "0"}
_SCORERS = ("rules", "imr", "openjev", "auto")
_LOG_KEYS = (
    "timestamp",
    "mode",
    "backend",
    "selected_backend",
    "tier",
    "selected_tier",
    "command",
    "selected_command",
    "scorer",
    "requested_scorer",
    "task_type",
    "difficulty",
    "reason",
    "escalate",
    "matched_rule",
    "fallback",
    "repo",
    "applied",
    "file_count",
    "dir_count",
    "wide_scope",
)

_LABELS = {
    "agent": "agent",
    "routing": "agent",
    "backend": "agent",
    "force agent": "agent",
    "forced agent": "agent",
    "min agent": "min_agent",
    "minimum agent": "min_agent",
    "task type": "task_type",
    "difficulty": "difficulty",
    "escalate": "escalate",
    "repo": "repo",
    "files": "files",
}


class RouteError(Exception):
    """The router cannot produce a decision."""


class ScorerError(Exception):
    """An optional scorer did not answer. Rules can take over."""


@dataclass
class Hints:
    agent: str | None = None
    forced: bool = False
    min_agent: str | None = None
    task_type: str | None = None
    difficulty: float | None = None
    escalate: bool | None = None
    repo: str | None = None
    files: int | None = None


@dataclass
class Pick:
    backend: str
    tier: str
    task_type: str
    difficulty: float
    reason: str
    matched_rule: str | None = None
    escalate: bool = False
    forced: bool = False
    floors: list[tuple[str, str | None]] = field(default_factory=list)
    scorer: str = "rules"


def redact(text: str) -> str:
    """Replace secret-shaped spans. The routing log keeps decisions, not credentials."""
    cleaned = _USERINFO.sub(r"\1[redacted]@", text)
    return _SECRET.sub("[redacted]", cleaned)


def github_slug(url: str) -> str:
    """Return ``owner/name`` from a git remote URL, or ``""`` when it does not parse."""
    match = _SLUG.search(url.strip())
    if not match:
        return ""
    slug = match.group("slug")
    if slug.endswith(".git"):
        slug = slug[: -len(".git")]
    return slug


def import_module(name: str):
    """Import hook tests can replace. Production code uses importlib."""
    return importlib.import_module(name)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_config(path: Path) -> dict:
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise RouteError(f"routing config not readable: {exc}") from exc
    return data


def _number(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RouteError(f"{label} must be a number")
    return float(value)


def _compile(pattern: object, label: str) -> re.Pattern[str]:
    if not isinstance(pattern, str) or not pattern.strip():
        raise RouteError(f"{label} must be a regex string")
    try:
        return re.compile(pattern)
    except re.error as exc:
        raise RouteError(f"{label}: invalid regex ({exc})") from exc


def keyword_hit(keyword: str, text: str) -> bool:
    cleaned = " ".join(keyword.strip().split())
    if not cleaned:
        return False
    pattern = r"(?i)(?<!\w)" + re.escape(cleaned).replace(r"\ ", r"\s+") + r"(?!\w)"
    return re.search(pattern, text) is not None


def _backend_names(config: dict) -> dict[str, dict]:
    backends = config.get("backends")
    if not isinstance(backends, dict) or not backends:
        raise RouteError("backends must be a non-empty object")
    for name, spec in backends.items():
        if not isinstance(name, str) or not isinstance(spec, dict):
            raise RouteError("each backend needs a string id and an object")
        if not isinstance(spec.get("command"), str) or not spec["command"].strip():
            raise RouteError(f"backend {name} needs a command template")
        tiers = spec.get("tiers")
        if tiers is not None:
            if not isinstance(tiers, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in tiers.items()):
                raise RouteError(f"backend {name} tiers must map tier names to command templates")
    return backends


def _validate_rule(rule: object, backends: dict[str, dict], label: str) -> None:
    if not isinstance(rule, dict):
        raise RouteError(f"{label} must be an object")
    rule_id = rule.get("id")
    if not isinstance(rule_id, str) or not rule_id.strip():
        raise RouteError(f"{label} needs an id")
    where = f"rule {rule_id}"
    backend = rule.get("backend")
    if backend is not None and backend not in backends:
        raise RouteError(f"{where}: unknown backend {backend}")
    if rule.get("force") and not backend:
        raise RouteError(f"{where}: force requires a backend")
    min_agent = rule.get("min_agent")
    if min_agent is not None and min_agent not in backends:
        raise RouteError(f"{where}: unknown min_agent {min_agent}")
    for key in ("keywords", "task_types"):
        value = rule.get(key)
        if value is not None and (
            not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value)
        ):
            raise RouteError(f"{where}: {key} must be a list of strings")
    if "regex" in rule:
        _compile(rule.get("regex"), f"{where} regex")
    for key in ("min_files", "max_files"):
        if key in rule:
            number = _number(rule[key], f"{where} {key}")
            if number < 0 or number != int(number):
                raise RouteError(f"{where} {key} must be a non-negative integer")
    for key in ("min_difficulty", "max_difficulty"):
        if key in rule:
            number = _number(rule[key], f"{where} {key}")
            if number < 0 or number > 1:
                raise RouteError(f"{where} {key} must be between 0 and 1")
    if "tier" in rule and not isinstance(rule.get("tier"), str):
        raise RouteError(f"{where}: tier must be a string")
    if "reason" in rule and not isinstance(rule.get("reason"), str):
        raise RouteError(f"{where}: reason must be a string")
    if "task_type" in rule and (not isinstance(rule.get("task_type"), str) or not rule["task_type"].strip()):
        raise RouteError(f"{where}: task_type must be a string")


def validate_config(config: dict) -> None:
    if not isinstance(config, dict):
        raise RouteError("routing config must be a JSON object")
    if config.get("version") != 1:
        raise RouteError("routing config version must be 1")
    backends = _backend_names(config)
    default_backend = config.get("default_backend")
    if default_backend not in backends:
        raise RouteError("default_backend must name a backend")
    if not isinstance(config.get("default_tier"), str) or not config["default_tier"].strip():
        raise RouteError("default_tier must be a string")
    strength = config.get("strength")
    if not isinstance(strength, list) or sorted(strength) != sorted(backends) or len(strength) != len(set(strength)):
        raise RouteError("strength must list every backend once, from weaker to stronger")
    rules = config.get("rules")
    if not isinstance(rules, list):
        raise RouteError("rules must be a list")
    for index, rule in enumerate(rules):
        _validate_rule(rule, backends, f"rules[{index}]")
    bands = config.get("scope_bands")
    if not isinstance(bands, list) or not bands:
        raise RouteError("scope_bands must be a non-empty list")
    for band in bands:
        if not isinstance(band, dict):
            raise RouteError("scope band must be an object")
        _number(band.get("max_entries"), "scope band max_entries")
        difficulty = _number(band.get("difficulty"), "scope band difficulty")
        if difficulty < 0 or difficulty > 1:
            raise RouteError("scope band difficulty must be between 0 and 1")
    bonus = config.get("wide_scope_bonus", 0)
    if _number(bonus, "wide_scope_bonus") < 0:
        raise RouteError("wide_scope_bonus must be >= 0")
    for floor in config.get("difficulty_floors") or []:
        if not isinstance(floor, dict):
            raise RouteError("difficulty floor must be an object")
        value = _number(floor.get("floor"), "difficulty floor")
        if value < 0 or value > 1:
            raise RouteError("difficulty floor must be between 0 and 1")
    escalation = config.get("escalation") or {}
    if not isinstance(escalation, dict):
        raise RouteError("escalation must be an object")
    if "regex" in escalation:
        _compile(escalation.get("regex"), "escalation regex")
    if "min_difficulty" in escalation:
        value = _number(escalation.get("min_difficulty"), "escalation min_difficulty")
        if value < 0 or value > 1:
            raise RouteError("escalation min_difficulty must be between 0 and 1")
    overrides = config.get("repo_overrides") or {}
    if not isinstance(overrides, dict):
        raise RouteError("repo_overrides must be an object")
    for slug, overlay in overrides.items():
        if not isinstance(slug, str) or not isinstance(overlay, dict):
            raise RouteError("repo override keys must be owner/name strings")
        if "default_backend" in overlay and overlay["default_backend"] not in backends:
            raise RouteError(f"repo {slug}: unknown default_backend")
        if "min_agent" in overlay and overlay["min_agent"] not in backends:
            raise RouteError(f"repo {slug}: unknown min_agent")
        for index, rule in enumerate(overlay.get("rules") or []):
            _validate_rule(rule, backends, f"repo {slug} rules[{index}]")
    scorers = config.get("scorers") or {}
    if not isinstance(scorers, dict):
        raise RouteError("scorers must be an object")
    imr = scorers.get("imr") or {}
    if not isinstance(imr, dict):
        raise RouteError("scorers.imr must be an object")
    for type_name, mapped in (imr.get("types") or {}).items():
        if not isinstance(mapped, dict) or mapped.get("backend") not in backends:
            raise RouteError(f"imr type {type_name} must map to a backend")
    for band in imr.get("bands") or []:
        if not isinstance(band, dict) or band.get("backend") not in backends:
            raise RouteError("imr band must name a backend")
        _number(band.get("max"), "imr band max")
    auto = config.get("auto") or {}
    order = auto.get("order") if isinstance(auto, dict) else None
    if order is not None:
        if not isinstance(order, list) or not all(item in {"rules", "imr", "openjev"} for item in order):
            raise RouteError("auto.order must list rules, imr, or openjev")


def _apply_override(config: dict, repo: str) -> None:
    config["active_repo"] = repo
    if not repo:
        return
    overlay = (config.get("repo_overrides") or {}).get(repo)
    if not isinstance(overlay, dict):
        return
    if "default_backend" in overlay:
        config["default_backend"] = overlay["default_backend"]
    if "default_tier" in overlay:
        config["default_tier"] = overlay["default_tier"]
    if "min_agent" in overlay:
        config["min_agent"] = overlay["min_agent"]
    extra = list(overlay.get("rules") or [])
    if overlay.get("replace_rules") is True:
        config["rules"] = extra
    elif extra:
        config["rules"] = extra + list(config.get("rules") or [])


def _compile_active(config: dict) -> None:
    for rule in config.get("rules") or []:
        if "regex" in rule:
            rule["_regex"] = _compile(rule.get("regex"), f"rule {rule.get('id')} regex")
    escalation = config.get("escalation")
    if isinstance(escalation, dict) and "regex" in escalation:
        escalation["_regex"] = _compile(escalation.get("regex"), "escalation regex")


def prepare_config(config: dict, repo: str) -> dict:
    working = copy.deepcopy(config)
    _apply_override(working, repo)
    validate_config(working)
    _compile_active(working)
    return working


def routing_section(program_text: str) -> str:
    sections = split_headings(strip_comments(program_text), _HEADING)
    return sections.get("routing", "")


def _parse_hint_blob(text: str) -> Hints:
    hints = Hints()
    agent_pin: str | None = None
    routing_pin: str | None = None
    forced = False
    for match in _HINT.finditer(text):
        label = " ".join(match.group("label").lower().split())
        value = match.group("value").strip()
        kind = _LABELS.get(label)
        if kind == "agent":
            if value.lower() in _AUTO:
                agent_pin = None
                routing_pin = None
                forced = False
                continue
            if label == "routing":
                routing_pin = value
            else:
                agent_pin = value
                forced = label in {"force agent", "forced agent"}
        elif kind == "min_agent":
            hints.min_agent = None if value.lower() in _AUTO else value
        elif kind == "task_type":
            hints.task_type = value.strip().lower()
        elif kind == "difficulty":
            try:
                hints.difficulty = float(value)
            except ValueError as exc:
                raise RouteError(f"difficulty hint is not a number: {value}") from exc
            if hints.difficulty < 0 or hints.difficulty > 1:
                raise RouteError("difficulty hint must be between 0 and 1")
        elif kind == "escalate":
            lowered = value.lower()
            if lowered in _YES:
                hints.escalate = True
            elif lowered in _NO:
                hints.escalate = False
            else:
                raise RouteError("escalate hint must be yes or no")
        elif kind == "repo":
            hints.repo = value
        elif kind == "files":
            if not value.isdigit():
                raise RouteError("files hint must be a non-negative integer")
            hints.files = int(value)
    if agent_pin:
        hints.agent = agent_pin
        hints.forced = forced
    elif routing_pin:
        hints.agent = routing_pin
        hints.forced = False
    return hints


def _prefer(base: Hints, overlay: Hints) -> Hints:
    return Hints(
        agent=overlay.agent if overlay.agent is not None else base.agent,
        forced=overlay.forced if overlay.agent is not None else base.forced,
        min_agent=overlay.min_agent if overlay.min_agent is not None else base.min_agent,
        task_type=overlay.task_type if overlay.task_type is not None else base.task_type,
        difficulty=overlay.difficulty if overlay.difficulty is not None else base.difficulty,
        escalate=overlay.escalate if overlay.escalate is not None else base.escalate,
        repo=overlay.repo if overlay.repo is not None else base.repo,
        files=overlay.files if overlay.files is not None else base.files,
    )


def parse_hints(program_text: str | None, prompt: str) -> Hints:
    """Program ``## Routing`` wins over the same label in the prompt.

    ``Agent`` wins over ``Routing`` when both name a backend. ``Agent: auto``
    clears a pin from the prompt.
    """
    from_prompt = _parse_hint_blob(prompt) if prompt.strip() else Hints()
    if not program_text:
        return from_prompt
    section = routing_section(program_text)
    blob = section if section else program_text
    if not blob.strip():
        return from_prompt
    from_program = _parse_hint_blob(blob)
    if re.search(r"(?im)^\s*(?:[-*]\s*)?(?:agent|routing|backend|force agent|forced agent)\s*:\s*auto\s*$", blob):
        from_prompt = Hints(
            agent=None,
            forced=False,
            min_agent=from_prompt.min_agent,
            task_type=from_prompt.task_type,
            difficulty=from_prompt.difficulty,
            escalate=from_prompt.escalate,
            repo=from_prompt.repo,
            files=from_prompt.files,
        )
    return _prefer(from_prompt, from_program)


def haystack(prompt: str, program_text: str | None) -> str:
    """Objective plus routing hint plus the prompt.

    The rest of ``program.md`` stays out. Human-escalation boilerplate would
    otherwise look like a request to merge or deploy.
    """
    parts = [prompt.strip()]
    if program_text:
        sections = split_headings(strip_comments(program_text), _HEADING)
        parts.append(sections.get("objective", ""))
        parts.append(sections.get("routing", ""))
    return "\n".join(part for part in parts if part.strip())


def scope_counts(program_text: str | None, prompt: str, hints: Hints) -> tuple[int, int, bool]:
    """Count editable scope entries.

    A bullet is a directory when it contains ``**`` or ends with ``/``.
    ``N files`` / ``N directories`` in the prompt or objective raise those counts.
    ``Files:`` replaces the file count.
    """
    files = 0
    dirs = 0
    wide = False
    objective = ""
    if program_text:
        parsed = parse_program(program_text)
        sections = split_headings(strip_comments(program_text), _HEADING)
        objective = sections.get("objective", "")
        for item in parsed.get("editable") or []:
            text = str(item).strip()
            if not text:
                continue
            if "**" in text or text.endswith("/"):
                dirs += 1
                wide = True
            else:
                files += 1
    blob = "\n".join(part for part in (prompt, objective) if part)
    file_mention = _FILES.search(blob)
    if file_mention:
        files = max(files, int(file_mention.group(1)))
    dir_mention = _DIRS.search(blob)
    if dir_mention:
        dirs = max(dirs, int(dir_mention.group(1)))
    if hints.files is not None:
        files = hints.files
    return files, dirs, wide


def _clamp_unit(value: float) -> float:
    return round(min(1.0, max(0.0, value)), 2)


def compute_difficulty(scope_entries: int, wide: bool, text: str, config: dict, hints: Hints) -> float:
    if hints.difficulty is not None:
        return round(float(hints.difficulty), 2)
    difficulty = float(config["scope_bands"][-1]["difficulty"])
    for band in config["scope_bands"]:
        if scope_entries <= int(band["max_entries"]):
            difficulty = float(band["difficulty"])
            break
    if wide:
        difficulty += float(config.get("wide_scope_bonus") or 0)
    for floor in config.get("difficulty_floors") or []:
        keywords = floor.get("keywords") or []
        if any(keyword_hit(keyword, text) for keyword in keywords):
            difficulty = max(difficulty, float(floor["floor"]))
    return _clamp_unit(difficulty)


def infer_task_type(text: str, config: dict, hints: Hints) -> str:
    if hints.task_type:
        return hints.task_type
    for entry in config.get("task_types") or []:
        keywords = entry.get("keywords") or []
        if any(keyword_hit(keyword, text) for keyword in keywords):
            return str(entry["id"])
    return str(config.get("default_task_type") or "implementation")


def escalation_triggered(text: str, difficulty: float, config: dict) -> bool:
    spec = config.get("escalation") or {}
    for keyword in spec.get("keywords") or []:
        if keyword_hit(str(keyword), text):
            return True
    compiled = spec.get("_regex")
    if compiled is not None and compiled.search(text):
        return True
    if "min_difficulty" in spec and difficulty >= float(spec["min_difficulty"]):
        return True
    return False


def default_tier_for(config: dict, backend: str) -> str:
    spec = config["backends"][backend]
    tiers = spec.get("tiers") if isinstance(spec.get("tiers"), dict) else {}
    configured = config.get("default_tier")
    if backend == config.get("default_backend") and isinstance(configured, str) and (not tiers or configured in tiers):
        return configured
    preferred = spec.get("tier")
    if isinstance(preferred, str) and (not tiers or preferred in tiers):
        return preferred
    if tiers:
        return next(iter(tiers))
    return str(configured or "standard")


def command_for(config: dict, backend: str, tier: str) -> str:
    spec = config["backends"][backend]
    tiers = spec.get("tiers") if isinstance(spec.get("tiers"), dict) else {}
    templ = tiers.get(tier)
    if isinstance(templ, str) and templ.strip():
        return templ
    return str(spec.get("command") or backend)


def _rule_matches(
    rule: dict,
    *,
    text: str,
    task_type: str,
    difficulty: float,
    scope_entries: int,
    wide: bool,
) -> bool:
    keywords = rule.get("keywords") or []
    if keywords and not any(keyword_hit(keyword, text) for keyword in keywords):
        return False
    compiled = rule.get("_regex")
    if compiled is not None and compiled.search(text) is None:
        return False
    types = rule.get("task_types") or []
    if types and task_type not in types and not any(keyword_hit(kind, text) for kind in types):
        return False
    if "min_files" in rule and scope_entries < int(rule["min_files"]):
        return False
    if "max_files" in rule and scope_entries > int(rule["max_files"]):
        return False
    if "min_difficulty" in rule and difficulty < float(rule["min_difficulty"]):
        return False
    if "max_difficulty" in rule and difficulty > float(rule["max_difficulty"]):
        return False
    if "wide_scope" in rule and bool(rule["wide_scope"]) != wide:
        return False
    return True


def score_rules(
    *,
    text: str,
    task_type: str,
    difficulty: float,
    scope_entries: int,
    wide: bool,
    config: dict,
) -> Pick:
    matches = [
        rule
        for rule in config.get("rules") or []
        if _rule_matches(
            rule,
            text=text,
            task_type=task_type,
            difficulty=difficulty,
            scope_entries=scope_entries,
            wide=wide,
        )
    ]
    forced = [rule for rule in matches if rule.get("force")]
    winner = forced[0] if forced else next((rule for rule in matches if rule.get("backend")), None)
    floors: list[tuple[str, str | None]] = []
    for rule in matches:
        if rule.get("min_agent"):
            floors.append((str(rule["min_agent"]), rule.get("tier") if isinstance(rule.get("tier"), str) else None))
    if winner is not None:
        backend = str(winner["backend"])
        tier = str(winner["tier"]) if isinstance(winner.get("tier"), str) else default_tier_for(config, backend)
        matched = str(winner.get("id"))
        reason = str(winner.get("reason") or f"Matched rule {matched}.")
        if f"(rule {matched})" not in reason:
            reason = f"{reason.rstrip()} (rule {matched})"
        chosen_type = str(winner["task_type"]) if isinstance(winner.get("task_type"), str) else task_type
        rule_escalate = any(bool(rule.get("escalate")) for rule in matches)
        return Pick(
            backend=backend,
            tier=tier,
            task_type=chosen_type,
            difficulty=difficulty,
            reason=reason,
            matched_rule=matched,
            escalate=rule_escalate,
            forced=bool(winner.get("force")),
            floors=floors,
            scorer="rules",
        )
    backend = str(config["default_backend"])
    return Pick(
        backend=backend,
        tier=default_tier_for(config, backend),
        task_type=task_type,
        difficulty=difficulty,
        reason="No routing rule matched; using the default backend.",
        matched_rule=None,
        escalate=any(bool(rule.get("escalate")) for rule in matches),
        forced=False,
        floors=floors,
        scorer="rules",
    )


def _post_json(url: str, payload: dict, timeout: float) -> dict:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise ScorerError(f"HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ScorerError(f"unreachable ({exc.__class__.__name__})") from exc
    except json.JSONDecodeError as exc:
        raise ScorerError("unreadable JSON") from exc
    if not isinstance(body, dict):
        raise ScorerError("response is not a JSON object")
    return body


def imr_endpoint(url: str, path: str = "/route") -> str:
    trimmed = url.strip().rstrip("/")
    suffix = path if path.startswith("/") else "/" + path
    suffix = suffix.rstrip("/") or "/route"
    if trimmed.endswith(suffix):
        return trimmed
    return trimmed + suffix


def coerce_imr(body: object) -> tuple[str, float]:
    if isinstance(body, (list, tuple)) and len(body) >= 2:
        task_type, score = body[0], body[1]
    elif isinstance(body, dict):
        inner = body.get("result") if isinstance(body.get("result"), dict) else body
        task_type = inner.get("type", inner.get("task_type", inner.get("task")))
        score = inner.get("score", inner.get("difficulty"))
    else:
        raise ScorerError("imr response is not a type and score")
    if not isinstance(task_type, str) or not task_type.strip():
        raise ScorerError("imr response missing type")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        raise ScorerError("imr response missing score")
    return task_type.strip(), float(score)


def _scorer_spec(config: dict, name: str) -> dict:
    spec = (config.get("scorers") or {}).get(name) or {}
    return spec if isinstance(spec, dict) else {}


def _url_env(config: dict, name: str, default: str) -> str:
    value = _scorer_spec(config, name).get("url_env")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return default


def _package_name(config: dict) -> str:
    value = _scorer_spec(config, "imr").get("package")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return "intelligent_model_router"


def imr_available(config: dict, env: Mapping[str, str]) -> bool:
    try:
        import_module(_package_name(config))
    except ImportError:
        return bool(env.get(_url_env(config, "imr", "IMR_URL"), "").strip())
    return True


def call_imr(text: str, config: dict, env: Mapping[str, str], timeout: float) -> tuple[str, float]:
    package = _package_name(config)
    module = None
    try:
        module = import_module(package)
    except ImportError:
        module = None
    if module is not None:
        for name in ("route", "route_task", "score"):
            fn = getattr(module, name, None)
            if callable(fn):
                try:
                    return coerce_imr(fn(text))
                except ScorerError:
                    raise
                except Exception as exc:  # noqa: BLE001 - optional package, any failure falls back
                    raise ScorerError(f"package error ({exc.__class__.__name__})") from exc
        raise ScorerError(f"{package} has no route function")
    url_name = _url_env(config, "imr", "IMR_URL")
    url = env.get(url_name, "").strip()
    if not url:
        raise ScorerError(f"{package} is not installed and {url_name} is unset")
    path = _scorer_spec(config, "imr").get("path") or "/route"
    if not isinstance(path, str) or not path.strip():
        path = "/route"
    return coerce_imr(_post_json(imr_endpoint(url, path), {"prompt": text, "task": text}, timeout))


def map_imr(task_type: str, score: float, config: dict) -> Pick:
    """Map an imr ``(type, score)`` through the config. The type table wins over bands."""
    clamped = _clamp_unit(score)
    spec = (config.get("scorers") or {}).get("imr") or {}
    key = task_type.strip().lower()
    mapped = (spec.get("types") or {}).get(key)
    if isinstance(mapped, dict) and mapped.get("backend"):
        backend = str(mapped["backend"])
        tier = str(mapped["tier"]) if isinstance(mapped.get("tier"), str) else default_tier_for(config, backend)
        return Pick(
            backend=backend,
            tier=tier,
            task_type=key,
            difficulty=clamped,
            reason=f"imr type {key} at {clamped:.2f} maps to {backend}.",
            scorer="imr",
        )
    for band in spec.get("bands") or []:
        if clamped <= float(band["max"]):
            backend = str(band["backend"])
            tier = str(band["tier"]) if isinstance(band.get("tier"), str) else default_tier_for(config, backend)
            chosen = str(band["task_type"]) if isinstance(band.get("task_type"), str) else key or "implementation"
            return Pick(
                backend=backend,
                tier=tier,
                task_type=chosen,
                difficulty=clamped,
                reason=f"imr score {clamped:.2f} maps through the {band['max']} band to {backend}.",
                scorer="imr",
            )
    backend = str(config["default_backend"])
    return Pick(
        backend=backend,
        tier=default_tier_for(config, backend),
        task_type=key or str(config.get("default_task_type") or "implementation"),
        difficulty=clamped,
        reason=f"imr type {key or 'unknown'} at {clamped:.2f} matched no mapping; using the default backend.",
        scorer="imr",
    )


def score_imr(text: str, config: dict, env: Mapping[str, str], timeout: float) -> Pick:
    task_type, score = call_imr(text, config, env, timeout)
    return map_imr(task_type, score, config)


def openjev_available(config: dict, env: Mapping[str, str]) -> bool:
    return bool(env.get(_url_env(config, "openjev", "OPENJEV_URL"), "").strip())


def call_openjev(text: str, config: dict, env: Mapping[str, str], timeout: float) -> tuple[str, bool]:
    url_name = _url_env(config, "openjev", "OPENJEV_URL")
    url = env.get(url_name, "").strip()
    if not url:
        raise ScorerError(f"{url_name} is unset")
    backends = config["backends"]
    state = redact(text)
    if len(state) > 6000:
        state = state[:6000] + "\n[truncated]"
    payload = {
        "state": state,
        "model": "wev-latest",
        "questions": {
            "backend": {
                "type": "choice",
                "instructions": (
                    "Choose the agent backend that should run this task. "
                    "The choice does not merge, deploy, or replace deterministic checks."
                ),
                "criteria": {
                    name: str(spec.get("summary") or spec.get("title") or name)
                    for name, spec in backends.items()
                },
            },
            "escalate": {
                "type": "noul",
                "instructions": "A human should take this task instead of an agent backend.",
                "criteria": {
                    "true": "Escalation is warranted.",
                    "false": "An agent backend can take the task.",
                },
            },
        },
    }
    try:
        body = post_systemone(url, payload, timeout)
    except urllib.error.HTTPError as exc:
        raise ScorerError(f"HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ScorerError(f"unreachable ({exc.__class__.__name__})") from exc
    except (ValueError, json.JSONDecodeError) as exc:
        raise ScorerError("unreadable response") from exc
    answers = body.get("answers")
    if not isinstance(answers, dict):
        raise ScorerError("OpenJev response has no answers object")
    choice = answers.get("backend")
    backend = ""
    if isinstance(choice, dict):
        backend = str(choice.get("choice") or "")
    elif isinstance(choice, str):
        backend = choice
    if backend not in backends:
        raise ScorerError("OpenJev chose an unknown backend")
    escalate = False
    threshold = float(((config.get("scorers") or {}).get("openjev") or {}).get("escalate_at", 0.5))
    escalate_answer = answers.get("escalate")
    if isinstance(escalate_answer, dict):
        noul = escalate_answer.get("noul")
        if isinstance(noul, (int, float)) and not isinstance(noul, bool):
            escalate = float(noul) >= threshold
        elif str(escalate_answer.get("choice") or "").strip().lower() in _YES or str(
            escalate_answer.get("choice") or ""
        ).strip().lower() == "escalate":
            escalate = True
    return backend, escalate


def score_openjev(
    text: str,
    config: dict,
    env: Mapping[str, str],
    timeout: float,
    *,
    task_type: str,
    difficulty: float,
) -> Pick:
    backend, escalate = call_openjev(text, config, env, timeout)
    return Pick(
        backend=backend,
        tier=default_tier_for(config, backend),
        task_type=task_type,
        difficulty=difficulty,
        reason=f"OpenJev chose {backend}.",
        escalate=escalate,
        scorer="openjev",
    )


def _raise_floor(backend: str, floors: list[tuple[str, str | None]], strength: list[str]) -> tuple[str, str | None]:
    best = backend
    tier: str | None = None
    for name, wanted in floors:
        if name not in strength or best not in strength:
            raise RouteError(f"min_agent {name} is not in strength")
        if strength.index(name) > strength.index(best):
            best = name
            tier = wanted
        elif name == best and wanted:
            tier = wanted
    return best, tier


def _with_floor(pick: Pick, floors: list[tuple[str, str | None]], config: dict) -> Pick:
    if pick.forced or not floors:
        return pick
    raised, tier = _raise_floor(pick.backend, floors, list(config["strength"]))
    if raised == pick.backend:
        return pick
    if tier is None:
        tiers = config["backends"][raised].get("tiers") or {}
        tier = "high" if isinstance(tiers, dict) and "high" in tiers else default_tier_for(config, raised)
    note = f"Min agent floor raised {pick.backend} to {raised}."
    pick.backend = raised
    pick.tier = tier
    pick.reason = f"{pick.reason} {note}"
    return pick


def _finish_reason(pick: Pick, fallback: str | None) -> str:
    text = pick.reason.strip()
    if pick.matched_rule and f"(rule {pick.matched_rule})" not in text:
        text = f"{text} (rule {pick.matched_rule})"
    if fallback:
        text = f"{text} Fallback: {fallback}."
    return redact(text)


def detect_repo(root: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=root,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return ""
    if result.returncode != 0:
        return ""
    return github_slug(result.stdout.strip())


def resolve_repo(explicit: str, hints: Hints, root: Path | None) -> str:
    if explicit.strip():
        return explicit.strip()
    if hints.repo:
        return hints.repo
    if root is not None:
        return detect_repo(root)
    return ""


def _rules_pick(text: str, config: dict, hints: Hints, scope: tuple[int, int, bool]) -> Pick:
    files, dirs, wide = scope
    difficulty = compute_difficulty(files + dirs, wide, text, config, hints)
    task_type = infer_task_type(text, config, hints)
    return score_rules(
        text=text,
        task_type=task_type,
        difficulty=difficulty,
        scope_entries=files + dirs,
        wide=wide,
        config=config,
    )


def _optional_pick(
    name: str,
    text: str,
    config: dict,
    env: Mapping[str, str],
    timeout: float,
    hints: Hints,
    scope: tuple[int, int, bool],
) -> Pick:
    if name == "imr":
        return score_imr(text, config, env, timeout)
    if name == "openjev":
        files, dirs, wide = scope
        return score_openjev(
            text,
            config,
            env,
            timeout,
            task_type=infer_task_type(text, config, hints),
            difficulty=compute_difficulty(files + dirs, wide, text, config, hints),
        )
    if name == "rules":
        return _rules_pick(text, config, hints, scope)
    raise RouteError(f"unknown scorer {name}")


def _scorer_available(name: str, config: dict, env: Mapping[str, str]) -> bool:
    if name == "rules":
        return True
    if name == "imr":
        return imr_available(config, env)
    if name == "openjev":
        return openjev_available(config, env)
    return False


def route(
    *,
    prompt: str = "",
    program_text: str | None = None,
    config: dict,
    scorer: str = "rules",
    mode: str = "route",
    override: str = "",
    repo: str = "",
    timeout: float = 10.0,
    env: Mapping[str, str] | None = None,
    root: Path | None = None,
) -> dict:
    """Return one routing decision.

    Precedence: ``--override``, then an explicit ``Agent`` / ``Routing`` hint,
    then the requested scorer. A failed optional scorer falls back to rules.
    ``min_agent`` can raise an automatic choice. It does not move a pin.
    """
    if scorer not in _SCORERS:
        raise RouteError(f"unknown scorer {scorer}")
    if mode not in {"route", "shadow"}:
        raise RouteError(f"unknown mode {mode}")
    if not prompt.strip() and not (program_text and program_text.strip()):
        raise RouteError("pass --prompt or --program")
    environ = env if env is not None else os.environ
    hints = parse_hints(program_text, prompt)
    if hints.agent and hints.agent not in (config.get("backends") or {}):
        raise RouteError(f"unknown routing hint backend: {hints.agent}")
    if hints.min_agent and hints.min_agent not in (config.get("backends") or {}):
        raise RouteError(f"unknown min_agent hint: {hints.min_agent}")
    chosen_repo = resolve_repo(repo, hints, root)
    active = prepare_config(config, chosen_repo)
    if override and override not in active["backends"]:
        raise RouteError(f"unknown backend override: {override}")
    text = haystack(prompt, program_text)
    scope = scope_counts(program_text, prompt, hints)
    files, dirs, wide = scope
    local_escalate = escalation_triggered(
        text,
        compute_difficulty(files + dirs, wide, text, active, hints),
        active,
    )
    requested = scorer
    fallback: str | None = None
    if override:
        pick = Pick(
            backend=override,
            tier=default_tier_for(active, override),
            task_type=infer_task_type(text, active, hints),
            difficulty=compute_difficulty(files + dirs, wide, text, active, hints),
            reason=f"Explicit backend override: {override}.",
            scorer="override",
            forced=True,
        )
    elif hints.agent:
        pick = Pick(
            backend=hints.agent,
            tier=default_tier_for(active, hints.agent),
            task_type=infer_task_type(text, active, hints),
            difficulty=compute_difficulty(files + dirs, wide, text, active, hints),
            reason=f"{'Forced' if hints.forced else 'Explicit'} routing hint: {hints.agent}.",
            scorer="hint",
            forced=True,
        )
    elif scorer == "rules":
        pick = _rules_pick(text, active, hints, scope)
    elif scorer == "auto":
        order = list((active.get("auto") or {}).get("order") or ["imr", "openjev"])
        notes: list[str] = []
        pick = None
        for name in order:
            if not _scorer_available(name, active, environ):
                continue
            try:
                pick = _optional_pick(name, text, active, environ, timeout, hints, scope)
                break
            except ScorerError as exc:
                notes.append(f"{name} failed: {exc}")
        if pick is None:
            pick = _rules_pick(text, active, hints, scope)
            if notes:
                fallback = "; ".join(notes) + "; used rules"
        elif notes:
            fallback = "; ".join(notes) + f"; used {pick.scorer}"
    else:
        try:
            pick = _optional_pick(scorer, text, active, environ, timeout, hints, scope)
        except ScorerError as exc:
            pick = _rules_pick(text, active, hints, scope)
            fallback = f"{scorer} failed: {exc}; used rules"
    floors = list(pick.floors)
    if isinstance(active.get("min_agent"), str):
        floors.append((str(active["min_agent"]), None))
    if hints.min_agent:
        floors.append((hints.min_agent, None))
    pick = _with_floor(pick, floors, active)
    if hints.escalate is None:
        pick.escalate = bool(pick.escalate or local_escalate)
    else:
        pick.escalate = hints.escalate
    pick.reason = _finish_reason(pick, fallback)
    selected_backend = pick.backend
    selected_tier = pick.tier
    if mode == "shadow":
        backend = str(active["default_backend"])
        tier = default_tier_for(active, backend)
        applied = False
    else:
        backend = selected_backend
        tier = selected_tier
        applied = True
    return {
        "timestamp": utc_now(),
        "mode": mode,
        "backend": backend,
        "selected_backend": selected_backend,
        "tier": tier,
        "selected_tier": selected_tier,
        "command": command_for(active, backend, tier),
        "selected_command": command_for(active, selected_backend, selected_tier),
        "scorer": pick.scorer,
        "requested_scorer": requested,
        "task_type": pick.task_type,
        "difficulty": pick.difficulty,
        "reason": pick.reason,
        "escalate": pick.escalate,
        "matched_rule": pick.matched_rule,
        "fallback": fallback,
        "repo": chosen_repo,
        "applied": applied,
        "file_count": files,
        "dir_count": dirs,
        "wide_scope": wide,
    }


def format_human(decision: dict) -> str:
    lines = []
    if decision.get("mode") == "shadow":
        lines.extend(
            [
                "mode: shadow",
                f"backend: {decision['backend']}",
                f"would route: {decision['selected_backend']}",
                f"tier: {decision['tier']}",
                f"would tier: {decision['selected_tier']}",
                f"command: {decision['command']}",
                f"would command: {decision['selected_command']}",
            ]
        )
    else:
        lines.extend(
            [
                f"backend: {decision['backend']}",
                f"tier: {decision['tier']}",
                f"command: {decision['command']}",
            ]
        )
    lines.extend(
        [
            f"scorer: {decision['scorer']}",
            f"task: {decision['task_type']}",
            f"difficulty: {float(decision['difficulty']):.2f}",
            f"escalate: {'yes' if decision['escalate'] else 'no'}",
            f"why: {decision['reason']}",
        ]
    )
    return "\n".join(lines)


def log_record(decision: dict) -> dict:
    record: dict = {}
    for key in _LOG_KEYS:
        value = decision.get(key)
        record[key] = redact(value) if isinstance(value, str) else value
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Route a task to an agent backend.")
    parser.add_argument("--program", type=Path, default=None, help="Task contract. Defaults to program.md when it exists.")
    parser.add_argument("--prompt", default="", help="Task text. Combined with the program objective and Routing section.")
    parser.add_argument("--config", type=Path, default=None, help="Routing config. Defaults to harness/routing.json.")
    parser.add_argument("--scorer", choices=_SCORERS, default="auto")
    parser.add_argument("--mode", choices=("route", "shadow"), default="route")
    parser.add_argument("--override", default="", help="Pin one backend id.")
    parser.add_argument("--json", action="store_true", help="Print the decision as JSON.")
    parser.add_argument("--log", action="store_true", help="Append a redacted decision to runs/routing.jsonl.")
    parser.add_argument("--log-path", type=Path, default=None, help="Decision log path. Implies --log.")
    parser.add_argument("--repo", default="", help="owner/name override key. Defaults to a Repo hint, then origin.")
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args(argv)

    root = (args.root or repo_root()).resolve()
    config_path = resolve_path(root, args.config) if args.config else root / "harness" / "routing.json"
    if not config_path.is_file():
        print(f"routing config not found: {config_path}", file=sys.stderr)
        return 1
    try:
        config = load_config(config_path)
    except RouteError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    program_text: str | None = None
    if args.program is None:
        candidate = root / "program.md"
        if candidate.is_file():
            program_text = candidate.read_text(encoding="utf-8")
    else:
        program_path = resolve_path(root, args.program)
        if not program_path.is_file():
            print(f"program file not found: {program_path}", file=sys.stderr)
            return 1
        program_text = program_path.read_text(encoding="utf-8")

    try:
        decision = route(
            prompt=args.prompt,
            program_text=program_text,
            config=config,
            scorer=args.scorer,
            mode=args.mode,
            override=args.override.strip(),
            repo=args.repo,
            timeout=args.timeout,
            root=root,
        )
    except RouteError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if args.log or args.log_path is not None:
        log_path = resolve_path(root, args.log_path) if args.log_path else root / "runs" / "routing.jsonl"
        append_jsonl(log_path, log_record(decision))

    if args.json:
        print(json.dumps(decision, indent=2, sort_keys=True))
    else:
        print(format_human(decision))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
