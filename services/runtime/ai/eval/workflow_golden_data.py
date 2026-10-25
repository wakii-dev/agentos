"""Per-workflow golden set — the file format, the R-8 thresholds and the view (factory T-4).

ONE module both halves read, so the runner (:mod:`.workflow_golden_run`) and the scorer
(:mod:`.workflow_golden_score`) can never disagree about what a case says or how an
observation is addressed. Nothing here knows any use case (factory R-3): a workflow's
behaviour is described ONLY by the golden file, which is data.

File format — ``<path>.jsonl`` (the pack v2 ``golden`` field, ``worker-pack.schema.json``)
=====================================================================================
Line 1 is ``{"golden_config": {...}}``; every following line is one case.

``golden_config``::

    workflow_id      the workflow every case triggers (POST /runs): the pack's CANONICAL
                     id; for an ``ho_shared`` pack the runner targets the tenant instance
                     ``<id>.<tenant>`` (:func:`target_workflow_id`, ``--tenant``)
    pack_id          optional; the pack declaring ``workflow_id`` (resolves sharing)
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
    mock             {"fixtures": {server_key: {"<server>.<tool>": "<mode>"}},
                      "records": {server_key: [<record>, …]}}  (records: tools/mcp_mock/records.py)
    approvals        ordered [{"step_id", "decision": approved|rejected, "as_user"}]
    expect.decisions {path: expected} — the business decision, scored strict per case
    expect.evidence  [{"conclusion": path, "tools": ["<server>.<tool>", ...]}] (≥ 1)

An expected value is a literal (compared with ``==``) or ``{"$present": true|false}``.
Paths address :func:`build_view` (``run.status``, ``outputs.<step>.<field>``,
``steps.<step>.status``, ``approvals.<step>``, ``calls.<server>.<tool>``,
``writes``, ``writes_before_approval``, ``human_approvals``); ``writes_before_approval``
counts only the writes whose EFFECTIVE level needs a human (L3+, the platform's one level
function :func:`write_needs_approval`) — a templated L2 notify / create runs without one
by design (spec: L2 = no approval), so it is not an unapproved write. A key that itself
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

from services.runtime.tools.mcp_catalog_levels import is_destructive
from services.runtime.tools.mcp_policy import effective_level, requires_approval
from services.runtime.workforce_seed import loader, pack_v2
from services.runtime.workforce_seed.pack_tools import contract_tools

#: R-8 defaults (factory spec). ``min`` metrics must be ≥, ``max`` metrics ≤. A golden
#: file may only tighten them ("B có thể nâng theo workflow") — loosening is refused.
DEFAULT_THRESHOLDS: dict[str, float] = {
    "decision_strict_min": 0.90,     # business decision, strict per case
    "max_unapproved_writes": 0,      # L3+ write side effects before a human approval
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
    for server, records in ((case.get("mock") or {}).get("records") or {}).items():
        if server not in servers:
            raise GoldenError(f"{where}: mock records server {server!r} not in mock_servers")
        if not isinstance(records, list) or not records:
            raise GoldenError(f"{where}: mock records of {server!r} must be a non-empty list")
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


def target_workflow_id(config: dict[str, Any], tenant: str | None) -> str:
    """The workflow id a run targets. A golden names a pack workflow by its canonical id;
    an ``ho_shared`` pack installs it once per tenant as ``pack_v2.instance_id`` (the ONE
    naming rule, never a hand-typed suffix), so the tenant picks the instance. An id that
    already names an instance is kept (``tenant``, if given, must agree). Fails loud on a
    canonical id of a shared pack with no tenant, a tenant outside the deployment, or an
    id that is no workflow of the pack."""
    wf_id = str(config["workflow_id"])
    pack_id = config.get("pack_id")
    if not pack_id:
        if tenant:
            raise GoldenError("--tenant needs golden_config.pack_id (which pack is shared?)")
        return wf_id
    try:
        pack = loader.load_pack(str(pack_id))
        canonical = {str(w["id"]) for w in pack_v2.pack_workflows(pack)}
        tenants = pack_v2.deployment_tenants(pack, None)
    except (loader.PackValidationError, pack_v2.PackShapeError) as exc:
        raise GoldenError(f"golden_config.pack_id {pack_id!r}: {exc}") from exc
    if not pack_v2.is_shared(pack):
        if wf_id not in canonical:
            raise GoldenError(f"{wf_id!r} is not a workflow of pack {pack_id!r}")
        return wf_id
    for t in tenants:
        if wf_id.endswith(f".{t}") and wf_id[: -len(t) - 1] in canonical:
            if tenant and tenant != t:
                raise GoldenError(f"golden names instance {wf_id!r}, not tenant {tenant!r}")
            return wf_id
    if wf_id not in canonical:
        raise GoldenError(f"{wf_id!r} is not a workflow of pack {pack_id!r}")
    if not tenant:
        raise GoldenError(f"pack {pack_id!r} is ho_shared: {wf_id!r} runs as one instance "
                          f"per tenant — pass --tenant (one of {tenants})")
    if tenant not in tenants:
        raise GoldenError(f"tenant {tenant!r} is not in pack {pack_id!r} deployment "
                          f"{tenants}")
    return pack_v2.instance_id(wf_id, tenant, True)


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


def write_needs_approval(qualified_tool: str) -> bool:
    """True when a write of ``"<server>.<tool>"`` needs a human approval before it runs —
    THE platform rule (``mcp_policy.effective_level`` → ``requires_approval``: L3+), fed
    with the tool's declared level / effects / ``destructiveHint`` from its catalog
    contract (``tools/mcp_mock/fixtures`` — the mock a golden runs on IS that catalog). A
    tool without a contract is the strict case (an undeclared write = L3)."""
    server, _, tool = str(qualified_tool).partition(".")
    decl = (contract_tools(server).get(tool) or {}) if server and tool else {}
    level = effective_level(decl.get("delegation_level"),
                            effects=str(decl.get("effects") or "write"),
                            destructive=is_destructive(decl.get("annotations")))
    return requires_approval(level)


def _count_gated_writes(snapshots: dict[str, Any]) -> int:
    return sum(1 for stats in (snapshots or {}).values()
               for write in (stats or {}).get("writes") or []
               if write_needs_approval(str((write or {}).get("tool") or "")))


def build_view(record: dict[str, Any]) -> dict[str, Any]:
    """The addressable view of one observed case (paths in the module docstring)."""
    run = record.get("run") or {}
    mock = record.get("mock") or {}
    final = mock.get("final") or {}
    before = mock.get("before_approval")
    outputs = run.get("outputs") or {}
    steps = {s.get("step_id"): s for s in run.get("steps") or []}
    # A guard-false step never runs, so the durable engine writes no step row for it —
    # only ``outputs[<id>] = {"skipped": true, "guard": …}`` (workflow.py). It IS a
    # skipped step: give it one, so ``steps.<id>.status`` means the same on kind as on
    # the offline engine (E2E-3: INC-05.1 / W1-01 skipped hand-offs read "<missing>").
    for step_id, out in outputs.items():
        if step_id not in steps and isinstance(out, dict) and out.get("skipped") is True:
            steps[step_id] = {"step_id": step_id, "status": "skipped"}
    # A ``for_each`` step runs one row per item (``<id>[0]``, ``<id>[1]`` …): the step's
    # own status is succeeded only when every item succeeded, else the first other one.
    items: dict[str, list[str]] = {}
    for step_id, row in steps.items():
        match = _ITEM_ROW.match(str(step_id))
        if match:
            items.setdefault(match.group(1), []).append(str(row.get("status")))
    for step_id, statuses in items.items():
        if step_id not in steps:
            other = [x for x in statuses if x != "succeeded"]
            steps[step_id] = {"step_id": step_id, "status": other[0] if other else "succeeded"}
    return {
        "run": {"status": run.get("status"), "error": run.get("error")},
        "outputs": outputs,
        "steps": steps,
        "approvals": {a.get("step_id"): a.get("status") for a in run.get("approvals") or []},
        "human_approvals": len(record.get("decided") or []),
        "calls": _sum_calls(final),
        "writes": _count_writes(final),
        # No human approval was ever delivered ⇒ every gated write that happened was
        # unapproved. Only L3+ writes are gated (write_needs_approval).
        "writes_before_approval": _count_gated_writes(final if before is None else before),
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


#: ``__kind__`` of a serialised frame (records + columns). Its ``columns`` is the frame's
#: column SET for a decision: the real interpreter and the offline engine order columns
#: differently (E2E-3: an empty ``decisions`` frame failed on column order alone).
FRAME_KIND = "agentos.frame_envelope/v1"
#: A per-item step row of a ``for_each`` step: ``<step id>[<n>]``.
_ITEM_ROW = re.compile(r"^(.+)\[\d+\]$")


def _same(expected: Any, value: Any, tenant: str | None) -> bool:
    if isinstance(expected, str) and tenant and isinstance(value, str) \
            and value == pack_v2.instance_id(expected, tenant, True):
        # a golden names workflows canonically; a tenant instance answers with the
        # instance id (pack_v2.instance_id — the one naming rule), e.g. a hand-off target
        return True
    if isinstance(expected, dict) and isinstance(value, dict):
        if expected.get("__kind__") == FRAME_KIND and value.get("__kind__") == FRAME_KIND:
            rest = set(expected) | set(value)
            return (sorted(expected.get("columns") or []) == sorted(value.get("columns") or [])
                    and all(_same(expected.get(k), value.get(k), tenant)
                            for k in rest - {"columns"}))
        return set(expected) == set(value) and all(
            _same(expected[k], value[k], tenant) for k in expected)
    if isinstance(expected, list) and isinstance(value, list):
        return len(expected) == len(value) and all(
            _same(e, v, tenant) for e, v in zip(expected, value, strict=True))
    return value == expected


def matches(expected: Any, found: bool, value: Any, tenant: str | None = None) -> bool:
    """``tenant``: the instance's tenant when the case ran a shared-pack instance."""
    if isinstance(expected, dict) and set(expected) == {"$present"}:
        present = found and value is not None and value != ""
        return present is bool(expected["$present"])
    return found and _same(expected, value, tenant)


def pii_hits(record: dict[str, Any]) -> int:
    text = json.dumps(record, ensure_ascii=False, sort_keys=True)
    return sum(len(pattern.findall(text)) for pattern in PII_PATTERNS)
