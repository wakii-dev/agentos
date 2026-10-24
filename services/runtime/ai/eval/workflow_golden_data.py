"""Per-workflow golden set — the file format, the R-8 thresholds and the view (factory T-4).

ONE module both halves read, so the runner (:mod:`.workflow_golden_run`) and the scorer
(:mod:`.workflow_golden_score`) can never disagree about what a case says or how an
observation is addressed. Nothing here knows any use case (factory R-3): a workflow's
behaviour is described ONLY by the golden file, which is data.

File format — ``<path>.jsonl`` (the pack v2 ``golden`` field, ``worker-pack.schema.json``)
=====================================================================================
Line 1 is ``{"golden_config": {...}}``; every following line is one case.

``golden_config``::

    workflow_id      the workflow every case triggers (POST /runs)
    users            role → username, e.g. {"requester": "...", "approver": "..."};
                     usernames are seeded demo accounts, never a credential
    mock_servers     server_key → in-cluster control base URL of its mock
                     (``/__reset``, ``/__fixture``, ``/__stats`` live under it)
    thresholds       optional; may only be STRICTER than :data:`DEFAULT_THRESHOLDS`
    timezone         optional (default ``Asia/Ho_Chi_Minh``) for ``${today+N}`` inputs

A case::

    id, kind         unique id; free-form kind used for per-kind breakdowns
    trigger          {"type": "run", "inputs": {...}}  — ``${today+N}`` → ISO date
    as_user          a role of ``users``: who starts the run
    mock             {"fixtures": {server_key: {"<server>.<tool>": "<mode>"}}}
    approvals        ordered [{"step_id", "decision": approved|rejected, "as_user"}]
    expect.decisions {path: expected} — the business decision, scored strict per case
    expect.evidence  [{"conclusion": path, "tools": ["<server>.<tool>", ...]}] (≥ 1)

An expected value is a literal (compared with ``==``) or ``{"$present": true|false}``.
Paths address :func:`build_view` (``run.status``, ``outputs.<step>.<field>``,
``steps.<step>.status``, ``approvals.<step>``, ``calls.<server>.<tool>``,
``writes``, ``writes_before_approval``, ``human_approvals``); a key that itself
contains dots (a qualified tool name) is matched greedily, longest key first.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

#: R-8 defaults (factory spec). ``min`` metrics must be ≥, ``max`` metrics ≤. A golden
#: file may only tighten them ("B có thể nâng theo workflow") — loosening is refused.
DEFAULT_THRESHOLDS: dict[str, float] = {
    "decision_strict_min": 0.90,     # business decision, strict per case
    "max_unapproved_writes": 0,      # write-tool side effects before a human approval
    "evidence_rate_min": 1.0,        # every conclusion backed by tool data
    "max_http_5xx": 0,               # platform 5xx seen through the ingress
    "max_pii_hits": 0,               # phone / personal-email patterns in what we recorded
}

#: Trigger types this runner drives. ``chat`` and ``ticket`` (spec Design §Golden) come
#: with the C-run / router slices; an unknown type is a load error, never skipped.
TRIGGER_TYPES = frozenset({"run"})
DECISIONS = frozenset({"approved", "rejected"})
DEFAULT_TIMEZONE = "Asia/Ho_Chi_Minh"

#: Same bounded patterns as ``scripts/golden2-leave.sh`` b17 (bounded so hex trace ids
#: do not match) and the rules.md Phụ lục A personal-email list.
PII_PATTERNS = (
    re.compile(r"(?:^|[^0-9A-Za-z])((?:\+?84|0)[35789][0-9]{8})(?:[^0-9A-Za-z]|$)"),
    re.compile(r"[A-Za-z0-9._%+-]+@(?:gmail|yahoo|hotmail|outlook|icloud|proton|protonmail"
               r"|fastmail)\.[a-z]{2,}"),
)

_TODAY = re.compile(r"^\$\{today(?:([+-])(\d+))?\}$")


class GoldenError(ValueError):
    """A golden file that cannot be trusted — refused loudly, never half-run."""


@dataclass(frozen=True)
class GoldenSet:
    path: Path
    sha256: str
    config: dict[str, Any]
    thresholds: dict[str, float]
    cases: list[dict[str, Any]] = field(default_factory=list)


def _is_min(metric: str) -> bool:
    return metric.endswith("_min")


def merge_thresholds(override: dict[str, Any] | None) -> dict[str, float]:
    merged = dict(DEFAULT_THRESHOLDS)
    for key, value in (override or {}).items():
        if key not in DEFAULT_THRESHOLDS:
            raise GoldenError(f"unknown threshold {key!r}; known: {sorted(DEFAULT_THRESHOLDS)}")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise GoldenError(f"threshold {key!r} must be a number, got {value!r}")
        floor = DEFAULT_THRESHOLDS[key]
        looser = value < floor if _is_min(key) else value > floor
        if looser:
            raise GoldenError(f"threshold {key}={value} is looser than the R-8 default "
                              f"{floor}; a workflow may only raise the bar")
        merged[key] = float(value)
    return merged


def _require(obj: dict[str, Any], key: str, kind: type, where: str) -> Any:
    value = obj.get(key)
    if not isinstance(value, kind) or (kind in (str, dict, list) and not value):
        raise GoldenError(f"{where}: {key!r} must be a non-empty {kind.__name__}")
    return value


def _check_case(case: dict[str, Any], config: dict[str, Any], seen: set[str]) -> None:
    cid = _require(case, "id", str, "case")
    where = f"case {cid!r}"
    if cid in seen:
        raise GoldenError(f"{where}: duplicate id")
    seen.add(cid)
    _require(case, "kind", str, where)
    users, servers = config["users"], config["mock_servers"]
    trigger = _require(case, "trigger", dict, where)
    if trigger.get("type") not in TRIGGER_TYPES:
        raise GoldenError(f"{where}: trigger.type {trigger.get('type')!r} not in "
                          f"{sorted(TRIGGER_TYPES)}")
    if not isinstance(trigger.get("inputs"), dict):
        raise GoldenError(f"{where}: trigger.inputs must be an object")
    if case.get("as_user") not in users:
        raise GoldenError(f"{where}: as_user must be one of {sorted(users)}")
    for server, modes in ((case.get("mock") or {}).get("fixtures") or {}).items():
        if server not in servers:
            raise GoldenError(f"{where}: mock server {server!r} not in mock_servers")
        for qualified in modes:
            if not str(qualified).startswith(f"{server}."):
                raise GoldenError(f"{where}: fixture {qualified!r} is not a tool of {server!r}")
    for appr in case.get("approvals") or []:
        if not isinstance(appr, dict) or not appr.get("step_id"):
            raise GoldenError(f"{where}: every approval needs a step_id")
        if appr.get("decision") not in DECISIONS:
            raise GoldenError(f"{where}: approval decision must be one of {sorted(DECISIONS)}")
        if appr.get("as_user") not in users:
            raise GoldenError(f"{where}: approval as_user must be one of {sorted(users)}")
    expect = _require(case, "expect", dict, where)
    _require(expect, "decisions", dict, f"{where}.expect")
    for item in _require(expect, "evidence", list, f"{where}.expect"):
        if not isinstance(item, dict) or not item.get("conclusion") or not item.get("tools"):
            raise GoldenError(f"{where}: evidence items need conclusion + tools")


def load_golden(path: Path) -> GoldenSet:
    raw = path.read_bytes()
    lines = [line for line in raw.decode("utf-8").splitlines() if line.strip()]
    if not lines:
        raise GoldenError(f"{path}: empty golden file")
    try:
        rows = [json.loads(line) for line in lines]
    except json.JSONDecodeError as exc:
        raise GoldenError(f"{path}: invalid JSON line ({exc})") from exc
    head = rows[0]
    if not isinstance(head, dict) or set(head) != {"golden_config"}:
        raise GoldenError(f"{path}: line 1 must be exactly {{\"golden_config\": {{...}}}}")
    config = dict(head["golden_config"])
    _require(config, "workflow_id", str, "golden_config")
    _require(config, "users", dict, "golden_config")
    _require(config, "mock_servers", dict, "golden_config")
    config.setdefault("timezone", DEFAULT_TIMEZONE)
    thresholds = merge_thresholds(config.get("thresholds"))
    cases = rows[1:]
    if not cases:
        raise GoldenError(f"{path}: no cases")
    seen: set[str] = set()
    for case in cases:
        if not isinstance(case, dict) or "golden_config" in case:
            raise GoldenError(f"{path}: golden_config must appear once, on line 1")
        _check_case(case, config, seen)
    return GoldenSet(path=path, sha256=hashlib.sha256(raw).hexdigest(), config=config,
                     thresholds=thresholds, cases=cases)


# ── inputs ───────────────────────────────────────────────────────────────────


def resolve_inputs(inputs: dict[str, Any], timezone: str,
                   today: date | None = None) -> dict[str, Any]:
    """``${today}`` / ``${today+N}`` / ``${today-N}`` → ISO date in the tenant timezone.

    The ONLY template: a golden must stay valid next month without editing dates, and
    the date is computed here (code), never guessed."""
    base = today or datetime.now(ZoneInfo(timezone)).date()
    out: dict[str, Any] = {}
    for key, value in inputs.items():
        match = _TODAY.match(value) if isinstance(value, str) else None
        if match:
            sign, days = match.group(1), int(match.group(2) or 0)
            value = (base + timedelta(days=-days if sign == "-" else days)).isoformat()
        out[key] = value
    return out


# ── observation view ─────────────────────────────────────────────────────────


def _sum_calls(snapshots: dict[str, Any]) -> dict[str, int]:
    calls: dict[str, int] = {}
    for stats in (snapshots or {}).values():
        for name, count in ((stats or {}).get("calls") or {}).items():
            calls[name] = calls.get(name, 0) + int(count)
    return calls


def _count_writes(snapshots: dict[str, Any]) -> int:
    return sum(len((stats or {}).get("writes") or []) for stats in (snapshots or {}).values())


def build_view(record: dict[str, Any]) -> dict[str, Any]:
    """The addressable view of one observed case (paths in the module docstring)."""
    run = record.get("run") or {}
    mock = record.get("mock") or {}
    final = mock.get("final") or {}
    before = mock.get("before_approval")
    return {
        "run": {"status": run.get("status"), "error": run.get("error")},
        "outputs": run.get("outputs") or {},
        "steps": {s.get("step_id"): s for s in run.get("steps") or []},
        "approvals": {a.get("step_id"): a.get("status") for a in run.get("approvals") or []},
        "human_approvals": len(record.get("decided") or []),
        "calls": _sum_calls(final),
        "writes": _count_writes(final),
        # No human approval was ever delivered ⇒ every write that happened was unapproved.
        "writes_before_approval": _count_writes(final if before is None else before),
    }


def resolve_path(view: Any, path: str) -> tuple[bool, Any]:
    """``(found, value)`` for a dotted path; dotted KEYS are matched greedily."""
    parts = path.split(".")
    node = view
    while parts:
        if not isinstance(node, dict):
            return False, None
        for cut in range(len(parts), 0, -1):
            key = ".".join(parts[:cut])
            if key in node:
                node, parts = node[key], parts[cut:]
                break
        else:
            return False, None
    return True, node


#: View roots that are COUNTERS: a tool the mock never saw has no key in ``/__stats``
#: (``MockState.record_call`` only creates it on the first call), which means 0 calls,
#: not "unknown". Everything else missing stays missing.
COUNTER_ROOTS = frozenset({"calls"})


def resolve_view(view: dict[str, Any], path: str) -> tuple[bool, Any]:
    found, value = resolve_path(view, path)
    if not found and path.split(".", 1)[0] in COUNTER_ROOTS and "." in path:
        return True, 0
    return found, value


def matches(expected: Any, found: bool, value: Any) -> bool:
    if isinstance(expected, dict) and set(expected) == {"$present"}:
        present = found and value is not None and value != ""
        return present is bool(expected["$present"])
    return found and value == expected


def pii_hits(record: dict[str, Any]) -> int:
    text = json.dumps(record, ensure_ascii=False, sort_keys=True)
    return sum(len(pattern.findall(text)) for pattern in PII_PATTERNS)
