"""ams-log-trace-multi-chain T-2 (R-6, AD-4/AD-5) — every reader of "which (server, tool)
does this MCP step call" understands a step that chooses them at run time (``${…}`` +
``allowed_targets``, rule in ``tools/mcp_targets``): a bound op stands for EACH listed pair.

Red when reverted (one test per reader):
  * ``skill_library._check_declarations`` refused a bound definition (it compared the
    literal ``${tool}`` with the entry's ``tools``) and ``spec_targets`` is the pair list;
  * ``pack_sync.contract_servers`` fingerprints the contract of every listed server;
  * ``contract_trial.trial`` trials a bound definition on EVERY pair on the MCP mock;
  * ``loader._validate_workflow`` refuses a listed pair the pack does not install;
  * ``pack_checks.check_result_refs`` judges a read on the result of every pair, and
    ``mcp_result_keys`` adds the provenance label when any listed server is external;
  * ``mcp_provenance.untrusted_sources`` counts a step when any listed server is external;
  * ``capabilities.registry.mcp_tool_refs`` lists every pair;
  * ``fetch_sources.canonical_fetch_params`` keeps ``allowed_targets`` on an mcp re-source;
  * ``pack_lint`` (``_pack_lint_workflow.mcp_targets`` / ``check_tools``, ``_pack_lint_zone``,
    ``_pack_lint_readiness``) sees each pair.
Synthetic declarations; the trial uses the shipped mock contracts (ict-log-read, lc-log-read).
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

ICT, LC, TOOL = "ict-log-read", "lc-log-read", "searchRsaOrderLogs"
PAIRS = [{"server": ICT, "tool": TOOL}, {"server": LC, "tool": TOOL}]
BOUND = {"server": "${item.server}", "tool": "${item.tool}", "allowed_targets": PAIRS}


def _entry(**over) -> dict:
    """A library definition reading ``searchRsaOrderLogs`` on whichever chain a usage names."""
    names = ("server", "tool", "phrase", "from", "to")
    spec = {
        "skill_id": "mcp_log_search", "name": "Tra log theo chuỗi", "skill_type": "fetch",
        "mission": "Tra log theo mốc tra trên chuỗi được chọn lúc chạy.",
        "inputs": [{"name": n, "type": "string", "required": True} for n in names],
        "outputs": [{"name": "hits", "type": "array"}, {"name": "total", "type": "integer"}],
        "operations": [{"id": "call_search", "kind": "fetch", "params": {
            "source": "mcp", "server": "${server}", "tool": "${tool}", "idempotency": "none",
            "allowed_targets": copy.deepcopy(PAIRS),
            "arguments": {"phrase": "${phrase}", "from": "${from}", "to": "${to}"}}}],
        "acceptance_criteria": [], "version": 1}
    entry = {"skill_id": "mcp_log_search", "version": "1.0.0", "status": "published",
             "tools": [TOOL], "credential": "required", "delegation_level": "L0",
             "parameters": [{"name": n, "required": True} for n in names], "spec": spec}
    return {**entry, **over}


def _step(step_id: str = "s1", **inputs) -> dict:
    """A compiled read step (``ai.mcp_step``): bound by default."""
    from services.runtime.tools.mcp_gate import MCP_ORIGIN_KEY

    return {"id": step_id, "activity": "mcp_call", MCP_ORIGIN_KEY: {"op_kind": "fetch"},
            "inputs": {"step_id": step_id, "compiled_effects": "read", **(inputs or BOUND)}}


# ── workforce_seed: library declarations, sync fingerprint, trial ────────────────────


def test_a_bound_definition_declares_the_tools_of_its_list():
    from services.runtime.workforce_seed.skill_library import (
        LibraryError, _check_declarations, spec_targets,
    )

    entry = _entry()
    assert spec_targets(entry["spec"]) == [(ICT, TOOL), (LC, TOOL)]
    _check_declarations(entry, entry["spec"], "w")  # no raise: tools == the listed tools
    with pytest.raises(LibraryError, match="mcp_server 'ict-log-read'"):  # two servers
        _check_declarations(_entry(mcp_server=ICT), entry["spec"], "w")
    with pytest.raises(LibraryError, match="tools"):
        _check_declarations(_entry(tools=["searchOmsLogs"]), entry["spec"], "w")


def test_the_sync_fingerprint_reads_every_listed_contract():
    from services.runtime.workforce_seed.pack_sync import contract_servers

    assert contract_servers({"skills": [_entry()]}) == [ICT, LC]


def test_the_contract_trial_runs_on_every_listed_pair(monkeypatch):
    import tools.mcp_mock as mock
    from services.runtime.skills import contract_trial

    seen: list[tuple[str, str]] = []
    real = mock.run_call
    monkeypatch.setattr(mock, "run_call", lambda state, server, tool, *a, **k: (
        seen.append((server, tool)), real(state, server, tool, *a, **k))[1])
    assert contract_trial.trial(mock, _entry())
    assert seen == [(ICT, TOOL), (LC, TOOL)]


def test_the_contract_trial_refuses_a_listed_pair_the_mock_does_not_serve():
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import ContractTrialError, trial

    entry = _entry(tools=[TOOL, "searchEinvoiceLogs"])
    entry["spec"]["operations"][0]["params"]["allowed_targets"][1]["tool"] = \
        "searchEinvoiceLogs"  # Long Châu has no e-invoice log source
    with pytest.raises(ContractTrialError, match=r"lc-log-read\.searchEinvoiceLogs"):
        trial(mock, entry)


# ── loader + pack_checks ──────────────────────────────────────────────────────────────


def test_the_loader_refuses_a_listed_pair_the_pack_does_not_install():
    from services.runtime.workforce_seed import loader

    decl = {"effects": "read", "delegation_level": "L0", "output_schema": {}}
    pack = {"pack_id": "p", "mcp_servers": []}
    workflow = {"id": "wf", "definition": {"steps": [_step()]}}
    loader._validate_workflow(pack, workflow, tools={(ICT, TOOL): decl, (LC, TOOL): decl})
    with pytest.raises(loader.PackValidationError, match="lc-log-read.searchRsaOrderLogs"):
        loader._validate_workflow(pack, workflow, tools={(ICT, TOOL): decl})


def _schema(*keys: str) -> dict:
    return {"effects": "read", "output_schema": {
        "type": "object", "properties": {k: {} for k in keys}}}


def test_a_read_must_be_in_the_result_of_every_listed_pair():
    from services.runtime.workforce_seed.pack_checks import check_result_refs

    tools = {(ICT, TOOL): _schema("hits", "total"), (LC, TOOL): _schema("hits")}
    common = {"id": "s2", "guard": "s1.hits"}
    check_result_refs({"steps": [_step(), common]}, tools)  # no raise
    with pytest.raises(ValueError, match=r"lc-log-read\.searchRsaOrderLogs.*'total'"):
        check_result_refs({"steps": [_step(), {"id": "s2", "guard": "s1.total"}]}, tools)


def test_the_provenance_label_follows_any_external_listed_server(monkeypatch):
    from services.runtime.tools.mcp_provenance import PROVENANCE_KEY
    from services.runtime.workforce_seed import pack_tools
    from services.runtime.workforce_seed.pack_checks import mcp_result_keys

    monkeypatch.setattr(pack_tools, "contract_zone",
                        lambda server: "external" if server == LC else "internal")
    assert PROVENANCE_KEY in mcp_result_keys(_step(), _schema("hits"))
    literal = _step(server=ICT, tool=TOOL)
    assert PROVENANCE_KEY not in mcp_result_keys(literal, _schema("hits"))


def test_untrusted_sources_count_a_step_with_an_external_listed_server():
    from services.runtime.tools.mcp_provenance import untrusted_sources

    definition = {"steps": [_step()]}
    assert untrusted_sources(definition, lambda s: "external" if s == LC else "internal") \
        == {"s1"}
    assert untrusted_sources(definition, lambda s: "internal") == set()


def test_the_capability_registry_lists_every_pair():
    from services.runtime.capabilities.registry import mcp_tool_refs

    assert mcp_tool_refs(_entry()["spec"]) == [(ICT, TOOL), (LC, TOOL)]


def test_a_re_source_to_mcp_keeps_the_allowed_list():
    from services.runtime.specs.fetch_sources import canonical_fetch_params

    prior = {"source": "mcp", "server": "${server}", "tool": "${tool}",
             "allowed_targets": PAIRS, "arguments": {"phrase": "${phrase}"}}
    out = canonical_fetch_params("mcp", skill_id="sk", prior=prior)
    assert out["allowed_targets"] == PAIRS and out["server"] == "${server}"


# ── pack_lint (scripts/) ──────────────────────────────────────────────────────────────


def test_pack_lint_sees_each_listed_pair():
    from _pack_lint_workflow import check_tools, mcp_targets
    from _pack_lint_zone import _calls

    definition = {"steps": [_step()]}
    assert [(s["id"], a, b) for s, a, b in mcp_targets(definition)] == [
        ("s1", ICT, TOOL), ("s1", LC, TOOL)]
    assert _calls(definition) == [("s1", ICT, TOOL), ("s1", LC, TOOL)]

    class Ctx:
        human_only_servers: set = set()

    found = check_tools({}, {}, definition, {(ICT, TOOL): {"effects": "read"}}, Ctx(), "$")
    assert [f.message for f in found] == [
        "lc-log-read.searchRsaOrderLogs is not a tool this pack may call "
        "(server_key + allow_tools → contract)"]


def test_pack_lint_readiness_names_a_planned_listed_server():
    from _pack_lint_readiness import check_readiness

    class Catalog:
        PLANNED = {LC: "chờ MCP"}

    class Ctx:
        catalog = Catalog()

    found = check_readiness({"status": "published"}, {"steps": [_step()]}, Ctx(), "$")
    assert [f.check for f in found] == ["planned_tool"] and LC in found[0].message
