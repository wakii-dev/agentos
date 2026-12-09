"""``scripts/pack_lint.py`` — factory T-3: one broken pack per check turns red; the
shipped packs and the clean fixtures are green. Offline (no DB, no network).

Fixtures (synthetic): ``services/tests/fixtures/pack_lint/`` — a clean v2 worker pack,
a clean library pack, a golden file and a completed RAI checklist. Each test copies
the clean pack and breaks ONE thing.
"""
from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
FIX = ROOT / "services" / "tests" / "fixtures" / "pack_lint"
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
sys.path.insert(0, str(SCRIPTS))

import pack_lint  # noqa: E402
from _pack_lint_context import build_context  # noqa: E402
from services.tests._legacy_leave_pack import LEGACY_LEAVE_PACK_PATH


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def ctx():
    return build_context(library_paths=[FIX / "library-good.json"],
                         rai_checklist=_load(FIX / "rai-checklist.json"))


@pytest.fixture()
def worker() -> dict:
    return _load(FIX / "worker-good.json")


@pytest.fixture()
def library() -> dict:
    return _load(FIX / "library-good.json")


def _codes(pack: dict, ctx) -> set[str]:
    return {f.check for f in pack_lint.lint_pack(pack, ctx)}


def _steps(pack: dict) -> list[dict]:
    return pack["workflows"][0]["definition"]["steps"]


def _with_library(ctx, library: dict):
    """A context whose library is ``library`` (in-memory)."""
    tmp = copy.copy(ctx)
    tmp.library = {(e["skill_id"], e["version"]): e for e in library["skills"]}
    return tmp


# ── green ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", ["worker-good.json", "library-good.json"])
def test_clean_fixtures_are_green(ctx, name):
    assert pack_lint.lint_pack(_load(FIX / name), ctx) == []


@pytest.mark.parametrize("name", ["hr-leave-request.json", "device-sample.json"])
def test_shipped_v1_packs_are_green(name):
    # no RAI checklist, no extra library: v2-only checks must not fire on a v1 pack
    assert pack_lint.lint_pack(_load(PACKS / name), build_context()) == []


# ── one red per check ─────────────────────────────────────────────────────────


def test_schema_red(ctx, worker):
    worker["workflows"][0]["intent"]["examples"] = worker["workflows"][0]["intent"]["examples"][:2]
    worker["pack_id"] = "Not Kebab"
    found = pack_lint.lint_pack(worker, ctx)
    assert any(f.check == "schema" and f.where == "$.pack_id" for f in found)


def test_loader_red(ctx, worker):
    worker["intent_labels"] = ["workflow:wf_not_in_this_pack"]
    assert "loader" in _codes(worker, ctx)


def _with_input(pack: dict, decl: dict) -> dict:
    pack["workflows"][0]["definition"]["inputs"].append(decl)
    return pack


def test_a_single_file_input_with_a_sample_is_green(ctx, worker):
    """spec run-input-sample-file R-1: ``sample: true`` on a per-run single-file input."""
    decl = {"name": "danh_sach", "type": "file", "label": "Danh sách", "sample": True}
    assert pack_lint.lint_pack(_with_input(worker, decl), ctx) == []


@pytest.mark.parametrize("decl, message", [
    ({"type": "file", "stored": True, "sample": True}, "sample and stored"),
    ({"type": "file[]", "sample": True}, "single-file"),
    ({"type": "text", "sample": True}, "single-file"),
    ({"type": "file", "sample": "true"}, "true or false"),
], ids=["stored-and-sample", "multi-file", "not-a-file", "not-a-bool"])
def test_sample_misdeclared_is_a_loader_finding_naming_the_input(ctx, worker, decl, message):
    found = pack_lint.lint_pack(_with_input(worker, {"name": "danh_sach", **decl}), ctx)
    loader = [f.message for f in found if f.check == "loader"]  # pack- and workflow-level
    assert loader and all("'danh_sach'" in m and message in m for m in loader)


def test_tenants_red(ctx, worker):
    worker["deployment"]["tenants"] = ["fptshop", "nowhere_tenant"]
    assert "tenants" in _codes(worker, ctx)


@pytest.mark.parametrize("breakage", ["key", "value", "base_url"])
def test_secrets_red(ctx, worker, breakage):
    server = worker["mcp_servers"][0]
    if breakage == "key":
        server["token"] = "abc"
    elif breakage == "value":
        worker["workflows"][0]["description"] = "postgresql://svc:hunter2pass@db.internal/x"
    else:
        server["base_url"] = "http://mcp-mock-jira.agentos.svc.cluster.local:8000"
    assert "secrets" in _codes(worker, ctx)


def test_a_v2_aegis_server_may_name_its_mock_url_but_never_without_transport(ctx, worker):
    """spec mcp-aegis-jira-confluence R-1: an aegis server is dialled at its OWN URL (the
    deployment's AGENTOS_MCP_AEGIS_BASE_URL overrides the kind mock) — schema
    ``dependentRequired`` + lint agree: ``base_url`` only together with ``transport``."""
    server = worker["mcp_servers"][0]
    server.update(transport="aegis", base_url="http://mcp-mock-jira.agentos.svc.cluster.local"
                                              ":8000/mcp/jira")
    assert "secrets" not in _codes(worker, ctx)
    server.pop("transport")
    assert "secrets" in _codes(worker, ctx)


def test_todo_red(ctx, worker):
    _steps(worker)[1]["payload"]["summary"] = "TODO_AUTHOR viết lời nhắn duyệt"
    assert "todo" in _codes(worker, ctx)


def test_library_id_naming_a_use_case_red(ctx, library):
    library["skills"][0]["skill_id"] = library["skills"][0]["spec"]["skill_id"] = \
        "sk_inc_01_1_read"
    assert "library_ids" in _codes(library, ctx)


def test_skill_ref_unknown_definition_red(ctx, worker):
    _steps(worker)[0]["skill_ref"]["version"] = "9.9.9"
    assert "skill_ref" in _codes(worker, ctx)


def test_skill_ref_unpublished_definition_red(ctx, worker, library):
    library["skills"][0]["status"] = "draft"
    assert "skill_ref" in _codes(worker, _with_library(ctx, library))


def test_skill_ref_param_outside_declared_inputs_red(ctx, worker):
    _steps(worker)[0]["params"]["operations"] = "rewrite"
    assert "skill_ref" in _codes(worker, ctx)


def test_raw_mcp_call_in_v2_red(ctx, worker):
    _steps(worker)[0] = {"id": "read_ticket", "type": "activity", "activity": "mcp_call",
                         "depends_on": [], "inputs": {"server": "jira-confluence",
                                                      "tool": "jira_get_issue"}}
    assert "raw_mcp_call" in _codes(worker, ctx)


def test_embedded_skill_in_v2_red(ctx, worker, library):
    step = _steps(worker)[0]
    del step["skill_ref"], step["params"]
    step["config"] = {"skill_spec": library["skills"][0]["spec"]}
    assert {"embedded_skill", "duplicate_definition"} <= _codes(worker, ctx)


def test_v1_step_duplicating_a_published_definition_red(ctx, library):
    pack = _load(LEGACY_LEAVE_PACK_PATH)
    spec = pack["workflow"]["definition"]["steps"][0]["config"]["skill_spec"]
    library["skills"][0]["spec"]["operations"] = copy.deepcopy(spec["operations"])
    assert "duplicate_definition" in _codes(pack, _with_library(ctx, library))


def test_human_only_server_red(ctx, worker):
    worker["mcp_servers"].append({"server_key": "tool-87333", "token_strategy": "user",
                                  "allow_tools": ["cancel_family_account"]})
    assert "human_only" in _codes(worker, ctx)


@pytest.mark.parametrize("breakage", ["unknown_tool", "inline_tools", "bad_argument",
                                      "ticket_polls_a_write"])
def test_mcp_tools_red(ctx, worker, library, breakage):
    if breakage == "unknown_tool":
        worker["mcp_servers"][0]["allow_tools"].append("jira_delete_everything")
    elif breakage == "inline_tools":  # v2: schemas come from the contract, never the pack
        worker["mcp_servers"][0]["tools"] = [{"name": "jira_get_issue", "effects": "read"}]
    elif breakage == "bad_argument":
        args = library["skills"][0]["spec"]["operations"][0]["params"]["arguments"]
        args["issue_key"] = "not-a-jira-key"
    else:
        worker["workflows"][0]["triggers"][1]["tool"] = "jira_update_issue"
    assert "mcp_tools" in _codes(worker, _with_library(ctx, library))


def _hr_ticket_tool(pack: dict) -> dict:
    return next(t for s in pack["mcp_servers"] for t in s["tools"] if t["name"] == "ticket_create")


@pytest.mark.parametrize("breakage", ["weaker_level", "effect_mismatch"])
def test_v1_inline_declaration_red(ctx, breakage):
    pack = _load(LEGACY_LEAVE_PACK_PATH)
    tool = _hr_ticket_tool(pack)
    if breakage == "weaker_level":
        tool["delegation_level"] = "L1"
    else:
        tool["effects"] = "read"
    assert "mcp_tools" in _codes(pack, ctx)


def test_write_without_approval_red(ctx, worker):
    steps = _steps(worker)
    del steps[1]
    steps[1]["depends_on"] = ["read_ticket"]
    found = pack_lint.lint_pack(worker, ctx)
    assert any(f.check == "approval" and "write_summary" in f.where for f in found)


def test_catalog_write_disguised_as_a_read_red(ctx):
    # A v1 pack (author-controlled inline declarations) relabels a catalog L3 WRITE as an
    # L0 read and calls it through a fetch with no approval upstream: the seed's own gate
    # trusts the pack and passes; the catalog (dwf_catalog.gated_writes) does not.
    pack = _load(LEGACY_LEAVE_PACK_PATH)
    _hr_ticket_tool(pack).update(effects="read", delegation_level="L0", idempotency="none")
    step = pack["workflow"]["definition"]["steps"][2]
    step["depends_on"] = ["check_balance"]
    spec = step["config"]["skill_spec"]
    spec["skill_type"] = "fetch"
    op = spec["operations"][0]
    op["kind"] = "fetch"
    op["params"].update(source="mcp", idempotency="none")
    found = pack_lint.lint_pack(pack, ctx)
    assert any(f.check == "approval" and "create_ticket" in f.where for f in found)
    assert not any(f.check == "loader" for f in found)  # the pack-level gate missed it


def test_guard_red(ctx, worker):
    _steps(worker)[2]["guard"] = "read_ticket.issue >"
    assert "guard" in _codes(worker, ctx)


@pytest.mark.parametrize("key, keep", [("examples", 7), ("negative_examples", 2)])
def test_intent_threshold_red(ctx, worker, key, keep):
    intent = worker["workflows"][0]["intent"]
    intent[key] = intent[key][:keep]
    # the schema has the same floor; asserting the lint finding pins lint's own threshold
    found = pack_lint.lint_pack(worker, ctx)
    assert any(f.check == "intent" for f in found)


@pytest.mark.parametrize("golden", [None, "services/tests/fixtures/pack_lint/golden/nope.jsonl",
                                    "../outside.jsonl"])
def test_golden_red(ctx, worker, golden):
    if golden is None:
        del worker["workflows"][0]["golden"]
    else:
        worker["workflows"][0]["golden"] = golden
    assert "golden" in _codes(worker, ctx)


def test_rai_missing_red(ctx, worker):
    bare = copy.copy(ctx)
    bare.rai_checklist = None
    assert "rai" in _codes(worker, bare)


def test_rai_incomplete_red(ctx, worker):
    partial = copy.copy(ctx)
    partial.rai_checklist = {**ctx.rai_checklist, "rollback_plan_ready": False}
    assert "rai" in _codes(worker, partial)


def test_rai_not_needed_below_l3(ctx, worker, library):
    # drop the write: effective level = worker level 2 ⇒ no checklist needed
    del _steps(worker)[1:]
    bare = copy.copy(ctx)
    bare.rai_checklist = None
    assert "rai" not in _codes(worker, bare)


def test_rai_waiver_must_be_an_existing_adr(ctx, worker):
    waived = copy.copy(ctx)
    waived.rai_checklist = {"waiver_adr": "docs/adr/does-not-exist.html"}
    assert "rai" in _codes(worker, waived)


# ── CLI + R-3 ────────────────────────────────────────────────────────────────


def test_cli_json_exit_codes(tmp_path, worker):
    good = [str(FIX / "worker-good.json"), "--library", str(FIX / "library-good.json"),
            "--rai-checklist", str(FIX / "rai-checklist.json"), "--json"]
    run = subprocess.run([sys.executable, str(SCRIPTS / "pack_lint.py"), *good],
                         capture_output=True, text=True, cwd=ROOT)
    assert run.returncode == 0, run.stdout + run.stderr
    assert json.loads(run.stdout)["ok"] is True
    worker["workflows"][0]["golden"] = "services/tests/fixtures/pack_lint/golden/nope.jsonl"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(worker, ensure_ascii=False), encoding="utf-8")
    run = subprocess.run([sys.executable, str(SCRIPTS / "pack_lint.py"), str(bad), *good[1:]],
                         capture_output=True, text=True, cwd=ROOT)
    report = json.loads(run.stdout)
    assert run.returncode == 1 and report["ok"] is False
    finding = report["packs"][0]["findings"][0]
    assert set(finding) == {"check", "where", "message"} and finding["check"] == "golden"


def test_lint_code_names_no_use_case():
    """R-3: the grep the spec runs, over every lint module."""
    pattern = re.compile(r"\bams\b|\bhr_|lệch quỹ|\bINC-[0-9]|\bSR-[0-9]", re.IGNORECASE)
    files = [SCRIPTS / "pack_lint.py", *sorted(SCRIPTS.glob("_pack_lint_*.py"))]
    assert files
    hits = [f"{f.name}:{n}" for f in files
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
            if pattern.search(line)]
    assert hits == []


@pytest.mark.parametrize("length", [200, 201])
def test_regex_length_in_tables_and_expressions(length):
    from _pack_lint_validation import check_regex

    pattern = "a" * length
    pack = {"tables": [{"rows": [{"pattern": pattern, "all_of": [pattern],
                                 "none_of": [pattern]}]}],
            "workflow": {"expression": f"regex_match(text, {pattern!r}) or "
                                       f"regex_extract(text, {pattern!r})"}}
    assert len(check_regex(pack, "$")) == (5 if length == 201 else 0)


@pytest.mark.parametrize(("arguments", "rejected"), [
    ({}, True), ({"user": "alice"}, False), ({"group": "test"}, False),
    ({"user": "alice", "group": "test"}, True), ({"user": "${input.user}"}, False),
])
def test_tool_argument_schema_checks_the_entire_call(arguments, rejected):
    from _pack_lint_validation import tool_argument_problems

    schema = {"type": "object", "properties": {"user": {"type": "string"},
                                               "group": {"type": "string"}},
              "oneOf": [{"required": ["user"]}, {"required": ["group"]}]}
    assert bool(tool_argument_problems(schema, arguments, "server.tool")) is rejected


def test_filled_embedded_skill_is_a_duplicate(ctx, worker, library):
    from _pack_lint_checks import check_step_shapes
    from services.runtime.workforce_seed.skill_library import apply_params

    entry = library["skills"][0]
    spec = entry["spec"]
    spec["inputs"] = [{"name": "value", "type": "string"}]
    spec["operations"] = [{"id": "read", "op": "example",
                           "params": {"prefix": "id-${value}", "value": "${value}"}}]
    copied = apply_params(spec, {"value": "ref"}, "test")
    step = _steps(worker)[0]
    step["config"] = {"skill_spec": copied}
    context = _with_library(ctx, library)
    wf = worker["workflows"][0]
    assert "duplicate_definition" in {f.check for f in check_step_shapes(worker, wf, context, "$")}
    copied["operations"][0]["params"]["value"] = "different"
    assert "duplicate_definition" not in {
        f.check for f in check_step_shapes(worker, wf, context, "$")}


@pytest.mark.parametrize(("owner_index", "rejected"), [(0, False), (2, True), (None, True)])
def test_reference_to_cross_pack_table_checks_manifest_order(ctx, worker, owner_index, rejected):
    from _pack_lint_validation import check_table_install_order
    from services.runtime.workforce_seed.pack_v2 import deployment_tenants

    context = copy.copy(ctx)
    context.sync_order = {worker["pack_id"]: 1}
    if owner_index is not None:
        context.sync_order["table-pack"] = owner_index
    context.table_owners = {"common": {"table-pack": frozenset(deployment_tenants(worker, None))}}
    steps = [{"id": "lookup", "inputs": {"rows": "${table.common}"}}]
    assert bool(check_table_install_order(worker, steps, context, "$")) is rejected


@pytest.mark.parametrize("width", [40, 41])
def test_first_declared_result_table_fits_chat(width):
    from _pack_lint_validation import check_first_result_width

    definition = {"result_steps": [{"step": "first", "columns": [f"col_{i}" for i in range(width)]},
                                   {"step": "second", "columns": [f"col_{i}" for i in range(45)]}]}
    assert bool(check_first_result_width(definition, "$")) is (width == 41)
