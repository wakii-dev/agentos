"""Workforce pack install — generic loader, idempotency, and the published-version rule.

Also pins the two ARCHITECTURAL properties the pack exists to prove:

* the loader is generic — the shipped pack is just data, and a synthetic pack with
  a different domain installs through the same function with no code change;
* the use-case name appears ONLY in data/fixtures, never in production code
  (rules.md §3.2), asserted by grepping the modules this slice added.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.tools.mcp_schema_ddl import apply_to
from services.runtime.workforce_seed import (
    PackValidationError,
    available_packs,
    load_pack,
    seed_worker_pack,
)
from services.runtime.workforce_seed.loader import published_definition
from services.tests._legacy_leave_pack import legacy_leave_pack

TENANT = "fptshop"
PACK_ID = "hr-leave-request"
REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def store(pg_store):
    with pg_store._conn() as conn:
        apply_to(conn)
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    return pg_store


def _count(store, table: str, where: str = "", params: tuple = ()) -> int:
    with store._conn() as conn:
        row = store._fetchone(
            conn, f"SELECT COUNT(*) AS n FROM {table} {where}", params)
    return int(row["n"])


# ── the pack ships and validates ─────────────────────────────────────────────


def test_pack_ships_in_the_repo():
    assert PACK_ID in available_packs()


def test_pack_is_published_tenant_wide_at_a_pinned_version():
    workflow = legacy_leave_pack()["workflow"]
    assert workflow["status"] == "published"
    assert workflow["visibility"] == "tenant"
    assert workflow["version"] == "1.2.0"


def test_pack_declares_next_steps_as_data(load_once=None):
    """Chips come from the definition, never from a model (decision B-e)."""
    definition = legacy_leave_pack()["workflow"]["definition"]
    options = definition["next_steps"]
    assert options, "a published process must offer its own follow-up chips"
    assert {"id", "label", "kind"} <= set(options[0])


# ── §2.4: definition inputs ⇄ the typed form ─────────────────────────────────


def test_inputs_round_trip_to_the_form_contract():
    """Every form field in §2.4 is derived from ``definition.inputs`` — same names,
    same required flags, technical field kept behind ``advanced``."""
    inputs = {i["name"]: i for i in legacy_leave_pack()["workflow"]["definition"]["inputs"]}
    assert set(inputs) == {"start_date", "days", "reason", "leave_type"}
    assert inputs["start_date"]["required"] is True
    assert inputs["days"]["required"] is True and inputs["days"]["type"] == "integer"
    assert inputs["days"]["min"] == 1 and inputs["days"]["max"] == 30
    assert inputs["reason"]["required"] is False
    # friendly-first: the technical enum is advanced, the three business fields are not
    assert inputs["leave_type"]["advanced"] is True
    assert all(not inputs[n]["advanced"] for n in ("start_date", "days", "reason"))


def test_every_step_argument_resolves_to_an_input_or_a_prior_step():
    """No dangling ``${ref}``: a hallucinated reference would fail mid-process.
    Checked on the PUBLISHED (compiled) definition — the one that runs."""
    definition = published_definition(legacy_leave_pack())
    known = {i["name"] for i in definition["inputs"]}
    known |= {"run_id", "initiator"}
    for step in definition["steps"]:
        known.add(step["id"])
        for value in (step.get("inputs", {}).get("arguments") or {}).values():
            if isinstance(value, str) and value.startswith("${"):
                root = value[2:-1].split(".")[0]
                assert root in known, f"{step['id']} references unknown {root!r}"


# ── install, then install again ──────────────────────────────────────────────


def test_install_writes_worker_servers_tools_manager_and_workflow(store):
    summary = seed_worker_pack(store, legacy_leave_pack(), tenant_id=TENANT)

    assert summary["worker_id"] == "wk_hr_leave_v1"
    assert summary["workflow_id"] == "wf_leave_request"
    # inside + ssc + lc-inside-service (spec mcp-aegis-inside R-6, OQ-6a: 5 tools)
    assert (summary["mcp_servers"], summary["mcp_server_tools"]) == (3, 8)
    assert summary["manager_overrides"] == 1

    assert _count(store, "mcp_servers", "WHERE tenant_id = ?", (TENANT,)) == 3
    assert _count(store, "mcp_server_tools", "WHERE tenant_id = ?", (TENANT,)) == 8
    assert _count(store, "workflow_versions",
                  "WHERE workflow_id = ?", ("wf_leave_request",)) == 1


def test_install_is_idempotent(store):
    first = seed_worker_pack(store, legacy_leave_pack(), tenant_id=TENANT)
    second = seed_worker_pack(store, legacy_leave_pack(), tenant_id=TENANT)
    assert first == second
    assert _count(store, "mcp_servers", "WHERE tenant_id = ?", (TENANT,)) == 3
    assert _count(store, "mcp_server_tools", "WHERE tenant_id = ?", (TENANT,)) == 8
    assert _count(store, "workflow_versions",
                  "WHERE workflow_id = ?", ("wf_leave_request",)) == 1
    assert _count(store, "workflows", "WHERE id = ?", ("wf_leave_request",)) == 1


def test_tool_policy_levels_land_as_declared(store):
    """``inside`` read is L1, ``ssc`` write is L3 — golden step b0 asserts exactly
    this, and the effective-level floor is applied at resolve time, not stored."""
    seed_worker_pack(store, legacy_leave_pack(), tenant_id=TENANT)
    with store._conn() as conn:
        rows = store._fetchall(
            conn,
            "SELECT server_key, tool_name, effects, delegation_level, idempotency "
            "FROM mcp_server_tools WHERE tenant_id = ? ORDER BY server_key, tool_name",
            (TENANT,))
    by_tool = {(r["server_key"], r["tool_name"]): r for r in rows}
    assert by_tool[("inside", "leave_balance")]["delegation_level"] == "L1"
    assert by_tool[("inside", "leave_balance")]["effects"] == "read"
    assert by_tool[("ssc", "ticket_create")]["delegation_level"] == "L3"
    assert by_tool[("ssc", "ticket_create")]["effects"] == "write"
    assert by_tool[("ssc", "ticket_create")]["idempotency"] == "run_step"


def test_workflow_is_owned_by_the_seeded_digital_worker(store):
    """A chat turn needs an owning worker (AD-8), so the FK must be populated."""
    seed_worker_pack(store, legacy_leave_pack(), tenant_id=TENANT)
    with store._conn() as conn:
        row = store._fetchone(
            conn,
            "SELECT w.worker_id, w.display_name, f.status, f.visibility, "
            " f.current_version_id FROM workflows f "
            "JOIN workers w ON w.worker_id = f.worker_id WHERE f.id = ?",
            ("wf_leave_request",))
    assert row["display_name"] == "An Phép"
    assert (row["status"], row["visibility"]) == ("published", "tenant")
    assert row["current_version_id"], "the published version must be pinned"


def test_editing_a_published_version_is_refused(store):
    """Published definitions are immutable (trg_workflow_versions_immutable), so a
    changed definition under the SAME version must fail loudly rather than be
    silently dropped — or worse, rewritten under a run that references it."""
    seed_worker_pack(store, legacy_leave_pack(), tenant_id=TENANT)
    edited = copy.deepcopy(legacy_leave_pack())
    edited["workflow"]["definition"]["steps"][0]["title"] = "Changed"
    with pytest.raises(PackValidationError, match="immutable"):
        seed_worker_pack(store, edited, tenant_id=TENANT)


def test_a_bumped_version_installs_alongside_the_old_one(store):
    seed_worker_pack(store, legacy_leave_pack(), tenant_id=TENANT)
    bumped = copy.deepcopy(legacy_leave_pack())
    bumped["workflow"]["version"] = "9.0.0"  # any version above the shipped one
    bumped["workflow"]["definition"]["steps"][0]["title"] = "Changed"
    seed_worker_pack(store, bumped, tenant_id=TENANT)
    assert _count(store, "workflow_versions",
                  "WHERE workflow_id = ?", ("wf_leave_request",)) == 2


def test_two_tenants_get_independent_registries(store):
    seed_worker_pack(store, legacy_leave_pack(), tenant_id=TENANT)
    seed_worker_pack(store, legacy_leave_pack(), tenant_id="long_chau")
    assert _count(store, "mcp_servers", "WHERE tenant_id = ?", (TENANT,)) == 3
    assert _count(store, "mcp_servers", "WHERE tenant_id = ?", ("long_chau",)) == 3


# ── the loader is generic ────────────────────────────────────────────────────


def test_a_completely_different_pack_installs_with_no_code_change(store):
    """The proof that nothing in the loader knows about leave."""
    pack = {
        "pack_id": "synthetic-demo", "pack_version": "1.0.0",
        "tenant_id": TENANT,
        "worker": {"worker_id": "wk_synthetic_demo", "display_name": "An Thử",
                   "owner_role": "finance.lead", "visibility": "tenant",
                   "delegation_level": 1},
        "mcp_servers": [],
        "workflow": {
            "id": "wf_synthetic_demo", "name": "Quy trình thử",
            "domain": "demo", "version": "1.0.0", "visibility": "tenant",
            "status": "published",
            "definition": {"inputs": [], "steps": [
                {"id": "only", "type": "noop", "depends_on": []}], "next_steps": []},
        },
    }
    summary = seed_worker_pack(store, pack, tenant_id=TENANT)
    assert summary["workflow_id"] == "wf_synthetic_demo"
    assert summary["mcp_server_tools"] == 0


def test_a_stepless_pack_is_refused(store):
    pack = copy.deepcopy(legacy_leave_pack())
    pack["workflow"]["definition"]["steps"] = []
    with pytest.raises(PackValidationError, match="non-empty"):
        seed_worker_pack(store, pack, tenant_id=TENANT)


def test_a_step_naming_an_undeclared_tool_is_refused(store):
    pack = copy.deepcopy(legacy_leave_pack())
    _skill_op(pack, "check_balance")["params"]["tool"] = "ghost"
    with pytest.raises(PackValidationError, match="does not declare"):
        seed_worker_pack(store, pack, tenant_id=TENANT)


def test_a_hand_written_mcp_call_step_still_loads(store):
    """Backward compatibility: a pack that declares the activity itself (the 1.0.0
    shape) installs unchanged through the same loader and gate."""
    pack = copy.deepcopy(legacy_leave_pack())
    legacy = _legacy_steps(pack)
    assert {s["id"]: s.get("activity") for s in legacy} == {
        "check_balance": "mcp_call", "manager_approval": None, "create_ticket": "mcp_call"}
    pack["workflow"]["definition"]["steps"] = legacy
    pack["workflow"]["version"] = "1.0.1"
    summary = seed_worker_pack(store, pack, tenant_id=TENANT)
    assert summary["workflow_id"] == "wf_leave_request"


def test_a_hand_written_write_step_without_approval_is_still_refused(store):
    pack = copy.deepcopy(legacy_leave_pack())
    legacy = [s for s in _legacy_steps(pack) if s["type"] != "approval"]
    for step in legacy:
        step["depends_on"] = []
    pack["workflow"]["definition"]["steps"] = legacy
    with pytest.raises(PackValidationError, match="ERR_MCP_APPROVAL_REQUIRED"):
        seed_worker_pack(store, pack, tenant_id=TENANT)


# ── 1.1.0: the tool steps are skills (spec mcp-enablement R-1) ──────────────


def _skill_op(pack: dict, step_id: str) -> dict:
    step = next(s for s in pack["workflow"]["definition"]["steps"] if s["id"] == step_id)
    return step["config"]["skill_spec"]["operations"][0]


def _legacy_steps(pack: dict) -> list[dict]:
    """The published steps minus the compiler's provenance = a hand-written pack."""
    return [{k: v for k, v in s.items() if k != "mcp_for"}
            for s in published_definition(pack)["steps"]]


def test_the_tool_steps_are_a_fetch_skill_and_an_action_skill():
    """RED if the pack goes back to hand-written ``mcp_call`` steps."""
    steps = {s["id"]: s for s in legacy_leave_pack()["workflow"]["definition"]["steps"]}
    read = steps["check_balance"]["config"]["skill_spec"]
    write = steps["create_ticket"]["config"]["skill_spec"]
    assert (read["skill_type"], read["operations"][0]["kind"],
            read["operations"][0]["params"]["source"]) == ("fetch", "fetch", "mcp")
    assert (write["skill_type"], write["operations"][0]["kind"]) == ("action", "tool_call")
    assert all(s["type"] != "activity" for s in steps.values())


def test_published_definition_runs_exactly_like_the_hand_written_one():
    """Golden 2 parity: compiled from skills, the published steps carry the same ids,
    tools, arguments, guards, degrade declaration and outputs the 1.0.0 hand-written
    steps did (golden2-leave.sh reads ``outputs_json->'create_ticket'``). The only
    additions are the provenance key; ``run_id`` comes from the activity context."""
    steps = {s["id"]: s for s in published_definition(legacy_leave_pack())["steps"]}
    read, write = steps["check_balance"], steps["create_ticket"]
    assert (read["type"], read["activity"]) == ("activity", "mcp_call")
    assert read["inputs"] == {"step_id": "check_balance", "server": "inside",
                              "tool": "leave_balance", "idempotency": "none",
                              "compiled_effects": "read",  # review Pass 2: run-time re-check
                              "arguments": {"employee_id": "${initiator}"}}
    assert read["outputs"] == ["balance_days"]
    assert write["inputs"]["arguments"] == {
        "type": "${leave_type}", "start_date": "${start_date}", "days": "${days}",
        "requester": "${initiator}", "reason": "${reason}"}
    assert (write["inputs"]["server"], write["inputs"]["tool"],
            write["inputs"]["idempotency"]) == ("ssc", "ticket_create", "run_step")
    assert write["outputs"] == ["ticket_id", "url"]
    assert write["guard"] == "check_balance.balance_days >= days"
    assert write["depends_on"] == ["manager_approval"]
    assert write["degrade_when_skipped"]["reason"]
    assert write["mcp_for"] == {"skill_id": "create_ticket", "skill_type": "action",
                                "op_id": "open_ticket", "op_kind": "tool_call"}


def test_the_compiled_definition_is_what_gets_published(store):
    seed_worker_pack(store, legacy_leave_pack(), tenant_id=TENANT)
    with store._conn() as conn:
        row = store._fetchone(
            conn, "SELECT definition_json FROM workflow_versions WHERE workflow_id = ?",
            ("wf_leave_request",))
    definition = row["definition_json"]
    if isinstance(definition, str):
        definition = json.loads(definition)
    by_id = {s["id"]: s for s in definition["steps"]}
    assert by_id["check_balance"]["activity"] == "mcp_call"
    assert by_id["create_ticket"]["mcp_for"]["op_kind"] == "tool_call"
    assert "config" not in by_id["create_ticket"]


def test_a_skill_step_with_an_invalid_spec_is_refused(store):
    pack = copy.deepcopy(legacy_leave_pack())
    del _skill_op(pack, "create_ticket")["params"]["server"]
    with pytest.raises(PackValidationError, match="skill_spec invalid"):
        seed_worker_pack(store, pack, tenant_id=TENANT)


def test_an_l3_write_without_an_approval_ancestor_is_refused(store):
    """RED when ``assert_approval_ancestor`` is removed from the loader: a write
    tool could then be installed with no human in front of it."""
    pack = copy.deepcopy(legacy_leave_pack())
    steps = pack["workflow"]["definition"]["steps"]
    pack["workflow"]["definition"]["steps"] = [
        s for s in steps if s["type"] != "approval"]
    for step in pack["workflow"]["definition"]["steps"]:
        step["depends_on"] = []
    with pytest.raises(PackValidationError, match="approval"):
        seed_worker_pack(store, pack, tenant_id=TENANT)


def test_a_tool_without_schemas_is_refused(store):
    """An empty schema would make the hub's validation vacuous."""
    pack = copy.deepcopy(legacy_leave_pack())
    pack["mcp_servers"][0]["tools"][0]["input_schema"] = {}
    with pytest.raises(PackValidationError, match="input_schema"):
        seed_worker_pack(store, pack, tenant_id=TENANT)


def test_pack_path_refuses_directory_traversal():
    with pytest.raises(PackValidationError):
        load_pack("../../../etc/passwd")


# ── rules.md §3.2: the use-case name lives only in DATA ──────────────────────


def _code_without_docstrings(path: Path) -> list[tuple[int, str]]:
    """``(lineno, source_line)`` for every line that is NOT inside a docstring or
    a comment.

    Parsed with ``ast`` rather than matched by prefix: a docstring's SECOND and
    later lines have no quote prefix, so a line-by-line heuristic reads prose as
    code and reports a false positive. Docstrings legitimately explain the use
    case this slice was built for; only executable code must stay free of it.
    """
    import ast
    import io
    import tokenize

    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    doc_lines: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                 ast.AsyncFunctionDef)):
            continue
        body = getattr(node, "body", None) or []
        first = body[0] if body else None
        if (isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)):
            doc_lines.update(range(first.lineno, (first.end_lineno or first.lineno) + 1))
    comment_lines = {
        tok.start[0] for tok in tokenize.generate_tokens(io.StringIO(source).readline)
        if tok.type == tokenize.COMMENT
    }
    out: list[tuple[int, str]] = []
    for line_no, line in enumerate(source.splitlines(), 1):
        if line_no in doc_lines or line_no in comment_lines or not line.strip():
            continue
        out.append((line_no, line.strip()))
    return out


def test_no_per_case_naming_in_the_production_modules_this_slice_added():
    """The exit gate greps for this; keeping it as a test means a later edit that
    hardcodes the use case fails in CI, not only in a one-off shell check."""
    targets = [
        REPO_ROOT / "services/runtime/tools/mcp_schema_ddl.py",
        REPO_ROOT / "services/runtime/tools/mcp_client_hub.py",
        REPO_ROOT / "services/runtime/tools/mcp_policy.py",
        REPO_ROOT / "services/runtime/activities/mcp_call.py",
        REPO_ROOT / "services/runtime/directory/manager_lookup.py",
        REPO_ROOT / "services/runtime/workforce_seed/loader.py",
        REPO_ROOT / "services/runtime/tools/mcp_gate.py",
        REPO_ROOT / "services/runtime/ai/mcp_step.py",
    ]
    offenders: list[str] = []
    for path in targets:
        for line_no, line in _code_without_docstrings(path):
            if "leave_request" in line or "nghỉ phép" in line or "leave" in line:
                offenders.append(f"{path.name}:{line_no}: {line[:70]}")
    assert offenders == [], (
        "production code must not be named after a use case (rules.md §3.2):\n"
        + "\n".join(offenders))


def test_the_pack_is_valid_json_and_self_describing():
    path = (REPO_ROOT
            / "services/runtime/workforce_seed/packs/hr-leave-request.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["pack_id"] == PACK_ID
    assert "_comment" in data, "a data pack should say why it exists"


def test_every_shipped_pack_worker_passes_the_registry_naming_rule():
    """A pack worker the registry would SKIP on load (WARNING only) must fail at seed.
    Observed: ``wk_device_sample_v1`` "Trợ lý lấy dữ liệu trên máy" — in the DB and the
    owner picker, never in the runtime registry."""
    from services.runtime.workers.registry import _validate_display_name
    from services.runtime.workforce_seed import pack_v2

    for name in available_packs():
        pack = load_pack(name)
        if pack_v2.pack_kind(pack) == pack_v2.KIND_LIBRARY:
            continue  # a library pack (skills[] only) installs no worker
        _validate_display_name(pack["worker"]["display_name"])


def test_a_pack_whose_worker_breaks_the_naming_rule_is_refused(store):
    pack = copy.deepcopy(legacy_leave_pack())
    pack["worker"]["display_name"] = "Trợ lý lấy dữ liệu trên máy"
    with pytest.raises(PackValidationError, match="persona naming rule"):
        seed_worker_pack(store, pack, tenant_id=TENANT)


# ── pack v2 (digital-worker-factory T-1): same loader, seed twice ─────────────


def test_a_v2_pack_with_library_usages_seeds_twice_idempotently(store, monkeypatch):
    """``workflows[]`` + ``skill_ref`` usages: the second install is a no-op (same
    summary, no new version rows), exactly like a v1 pack."""
    from services.tests._dwf_lib_support import GATEWAY_URL, install_library, worker_pack_v2

    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GATEWAY_URL)  # v2 servers: registry URL

    install_library(store)
    first = seed_worker_pack(store, worker_pack_v2(), tenant_id=TENANT)
    second = seed_worker_pack(store, worker_pack_v2(), tenant_id=TENANT)
    assert first == second
    assert first["workflow_ids"] == ["wf_dwf_lib_main", "wf_dwf_lib_second"]
    assert _count(store, "workflow_versions", "WHERE workflow_id LIKE ?",
                  ("wf_dwf_lib_%",)) == 2
