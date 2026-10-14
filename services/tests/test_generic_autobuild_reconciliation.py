"""Stage 1 — investigate the GENERIC team auto-build for the multi-source
reconciliation use-case CLASS (rules.md §3).

This test runs the SAME generic pipeline the product runs — with NO per-case
branch — through the deterministic mock path (teams-wizard-coherence P2b: the classic
lane is UNIFIED onto the ONE op→agent composer):

    analysis  →  team_compose.compose_team_from_analysis
                 (ingest → buildable canonical op-chain → op-derived, role-named agents
                  via resolve_persona + graph + flat specs, GATED by build_workflow_definition)
              →  spec_workflow.build_workflow_definition  (rebuilt here for assertions)

It proves the generic tier auto-builds a multi-agent PERSONA team (each agent = one
archetype = one job, wired into a DAG) for a multi-source reconciliation description,
and that the SAME flow works for a SECOND, unrelated reconciliation UC (e-wallet) —
i.e. there is no CQT hardcode. CQT FAF001 (10108/1) is used ONLY as a fixture here.

It also DOCUMENTS the gaps the generic scaffold leaves for the user to fill via the
per-agent Đặc tả form (by design — the auto-proposal is a starting point, not the
final answer; the golden-gate is the correctness chokepoint):
  - GAP-2 (reconcile op): the synthesized reconcile is a STARTING-POINT scaffold.
    Stage 2 derives a plausible join key + compare column from the mission/BR text
    via a class-generic vocab (CQT → ["số hóa đơn"]/["số tiền"]; e-wallet →
    ["mã giao dịch"]/["số tiền"]; a hint-less reconcile keeps the ["id"]/["amount"]
    defaults — see test_reconcile_key_compare_is_class_generic_not_per_case). It is
    still NOT the final answer: a real reconciliation (CQT: invoice-no key, amount
    compare, MAP classification) is reached by EDITING this op in the Đặc tả form,
    then dry-run → golden-gate. Stage 3 ensures every synthesized op-kind is editable there.

These assertions are the Stage 1 EXIT GATE: generic flow → ≥4-persona team, valid
archetypes ∈ the 13-type taxonomy, a connected graph, and a runnable definition.
"""
from __future__ import annotations

import pytest

from services.runtime.agent_types import list_archetypes
from services.runtime.ai.team_compose import compose_team_from_analysis
from services.runtime.ai.spec_workflow import build_workflow_definition


# ── Two DISTINCT multi-source reconciliation analyses (fixtures — use-case names
#    live ONLY on tests, never on production composition; conformance §3.3) ──────

# CQT FAF001: internal BI/Bravo invoices ↔ tax-authority e-invoices (CQT), 6 CQT files.
CQT_ANALYSIS = {
    "domain_detected": "finance",
    "confidence": 0.9,
    "data_sources": [
        {"name": "Báo cáo BI nội bộ", "type": "file", "access_method": "portal",
         "description": "Hóa đơn bán hàng nội bộ tải từ cổng BI"},
        {"name": "Hóa đơn điện tử CQT", "type": "file", "access_method": "upload",
         "description": "Hóa đơn điện tử cơ quan thuế", "expected_parts": 6},
    ],
    "business_rules": [
        {"id": "BR-1", "condition": "đối soát hóa đơn BI với CQT theo số hóa đơn", "action": "reconcile", "priority": 1},
        {"id": "BR-2", "condition": "so sánh số tiền tolerance 0", "action": "compare", "priority": 2},
        {"id": "BR-3", "condition": "phân loại lệch theo MAP", "action": "classify", "priority": 3},
    ],
    "human_gates": [
        {"role": "Kế toán trưởng", "trigger": "reconciliation_complete", "required_action": "phê duyệt"},
    ],
    "summary": "Đối soát hóa đơn BI nội bộ với hóa đơn điện tử CQT, xuất danh sách lệch.",
}

# A DIFFERENT reconciliation UC (tier-2 generality): e-wallet settlement vs ledger.
EWALLET_ANALYSIS = {
    "domain_detected": "finance",
    "confidence": 0.88,
    "data_sources": [
        {"name": "Sao kê ví điện tử", "type": "api", "access_method": "rest_api",
         "description": "Giao dịch ví điện tử (MoMo/ZaloPay)"},
        {"name": "Sổ cái kế toán", "type": "database", "access_method": "ledger",
         "description": "Bút toán sổ cái"},
    ],
    "business_rules": [
        {"id": "BR-1", "condition": "đối soát giao dịch ví với sổ cái theo mã giao dịch", "action": "reconcile", "priority": 1},
        {"id": "BR-2", "condition": "chênh lệch số tiền > 0 thì flag", "action": "flag", "priority": 2},
    ],
    "human_gates": [
        {"role": "Kế toán viên", "trigger": "reconciliation_complete", "required_action": "kiểm tra"},
    ],
    "summary": "Đối soát sao kê ví điện tử với sổ cái kế toán.",
}

_VALID_ARCHETYPES = {t["type_id"] for t in list_archetypes()}


def _build_full(analysis: dict) -> tuple[dict, dict, list[dict], dict]:
    """Run the UNIFIED op→agent composer end-to-end (mock) and return
    (team_proposal, graph, agent_specs, definition).

    teams-wizard-coherence P2b: the generic auto-build is now ONE call —
    ``compose_team_from_analysis`` ingests the analysis → a buildable canonical op-chain →
    op-derived, role-named agents (resolve_persona) + graph + flat specs, GATED internally
    by ``build_workflow_definition``. We rebuild the definition here for the assertions
    (the gate nodes — approval/notify — are spec-less noop steps; the data agents are
    spec-backed). This is the SAME composer ``POST /propose`` runs (no per-case branch)."""
    res = compose_team_from_analysis(analysis, tenant_id="t_test", name="Generic reconcile (test)")
    assert res["ok"] is True, res.get("issues")
    data = res["data"]
    team = {
        "agents": data["agents"],
        "new_types_needed": data["new_types_needed"],
        "orchestration": {"edges": data["current_graph"]["edges"], "parallel_groups": []},
    }
    graph = data["current_graph"]
    specs = data["agent_specs"]
    definition = build_workflow_definition(
        graph, specs, workflow_id="wf_generic_recon_test", name="Generic reconcile (test)",
        domain=analysis.get("domain_detected", ""),
    )
    return team, graph, specs, definition


@pytest.mark.parametrize("analysis,label", [(CQT_ANALYSIS, "cqt"), (EWALLET_ANALYSIS, "ewallet")])
def test_generic_flow_builds_multi_agent_reconciliation_team(analysis, label):
    """The generic pipeline (no per-case branch) builds a ≥4-persona team with valid
    archetypes and a connected DAG — for BOTH reconciliation UCs (no CQT hardcode)."""
    team, graph, specs, definition = _build_full(analysis)
    agents = team["agents"]

    # ≥4 personas, each = one archetype = one job, each named "An …".
    assert len(agents) >= 4, f"[{label}] expected ≥4 personas, got {len(agents)}"
    for a in agents:
        assert a["name"].startswith("An "), f"[{label}] persona name not 'An …': {a['name']}"
        assert a["archetype"] in _VALID_ARCHETYPES, \
            f"[{label}] archetype {a['archetype']!r} not in the 13-type taxonomy"

    # The reconciliation shape: at least one fetch (a source reader), exactly the
    # reconcile persona, and a report persona — matching the builtin_usecase*_team shape.
    kinds = [a["archetype"] for a in agents]
    assert kinds.count("reconcile") >= 1, f"[{label}] no reconcile persona: {kinds}"
    assert "fetch" in kinds, f"[{label}] no fetch persona: {kinds}"
    assert "report" in kinds, f"[{label}] no report persona: {kinds}"

    # The reconcile persona compares TWO distinct sources (the two it was bound to).
    recon = next(a for a in agents if a["archetype"] == "reconcile")
    assert len(recon.get("sources") or []) >= 2, \
        f"[{label}] reconcile persona must bind two sources, got {recon.get('sources')}"

    # Graph is a connected DAG: every edge endpoint is a real node; no orphan nodes.
    node_ids = {n["id"] for n in graph["nodes"]}
    assert len(node_ids) == len(agents)
    for e in graph["edges"]:
        assert e["source"] in node_ids and e["target"] in node_ids, f"[{label}] dangling edge {e}"
    touched = {e["source"] for e in graph["edges"]} | {e["target"] for e in graph["edges"]}
    assert touched == node_ids, f"[{label}] orphan node(s): {node_ids - touched}"

    # teams-wizard-coherence P6a: the reconcile's display NAME is a deterministic PERSONAL
    # name (NOT the role title "An Đối Soát", NOT a random LLM name); its ROLE survives on
    # archetype == 'reconcile' (the Tổ bridge). Its op still carries lineage provenance
    # entry_mode='analysis' (the classic ingestion lane).
    assert recon["name"].startswith("An ") and recon["name"] != "An Đối Soát", \
        f"[{label}] reconcile not personal-named: {recon['name']}"
    assert recon["archetype"] == "reconcile", f"[{label}] reconcile Tổ changed: {recon['archetype']}"
    recon_spec = next(s for s in specs if s["archetype"] == "reconcile")
    recon_op = recon_spec["operations"][0]
    assert recon_op.get("provenance", {}).get("entry_mode") == "analysis", \
        f"[{label}] reconcile op missing analysis provenance: {recon_op.get('provenance')}"


@pytest.mark.parametrize("analysis,label", [(CQT_ANALYSIS, "cqt"), (EWALLET_ANALYSIS, "ewallet")])
def test_generic_flow_compiles_runnable_definition(analysis, label):
    """The proposal → graph → specs → build_workflow_definition compiles a runnable
    WorkflowDefinition whose steps cover the data-processing personas."""
    team, graph, specs, definition = _build_full(analysis)

    assert isinstance(definition, dict), f"[{label}] no definition"
    assert definition.get("id") == "wf_generic_recon_test"
    steps = definition.get("steps") or definition.get("nodes") or []
    assert steps, f"[{label}] definition has no steps"

    # Data-processing agents (NOT approval/notify gates) each get an agent_spec with ops.
    from services.runtime.ai.spec_generator import _NON_OP_ARCHETYPES
    data_agents = [a for a in team["agents"] if a["archetype"] not in _NON_OP_ARCHETYPES]
    assert specs, f"[{label}] no agent_specs produced for {len(data_agents)} data agents"
    assert len(specs) <= len(data_agents), \
        f"[{label}] more specs ({len(specs)}) than data agents ({len(data_agents)})"
    # The fetch + transform + reconcile + report core personas must each be specced.
    spec_archetypes = {s["archetype"] for s in specs}
    for core in ("fetch", "reconcile", "report"):
        assert core in spec_archetypes, f"[{label}] core persona {core!r} not specced: {spec_archetypes}"
    for s in specs:
        assert s.get("operations"), f"[{label}] spec {s.get('agent_id')} has no operations"


def test_reconcile_op_is_editable_placeholder_scaffold():
    """GAP-2 (documented): the synthesized reconcile op is a GENERIC placeholder the
    user refines via the Đặc tả form — left/right bound to the two real sources, but
    key/compare_fields are generic defaults (not a hardcoded CQT MAP). This asserts the
    scaffold is present + valid + two-sided, NOT that it already equals the golden."""
    team, graph, specs, definition = _build_full(CQT_ANALYSIS)
    recon_spec = next(s for s in specs if s["archetype"] == "reconcile")
    recon_ops = [o for o in recon_spec["operations"] if o["kind"] == "reconcile"]
    assert recon_ops, "reconcile spec must carry a reconcile op"
    p = recon_ops[0]["params"]
    # Two distinct sides (the old self-vs-self bug must stay fixed).
    assert p["left_ref"] != p["right_ref"], f"reconcile must be two-sided: {p}"
    # Generic placeholder keys — the user edits these via Đặc tả to reach the golden.
    assert "key" in p and "compare_fields" in p


def test_reconcile_key_compare_is_class_generic_not_per_case():
    """Stage 2: the reconcile scaffold derives its join key + compare column from the
    mission/business-rule text via a CLASS-generic vocab — so a different reconciliation
    UC yields different (plausible) columns, and a hint-less reconcile falls back to the
    generic defaults. This proves the improvement is generic, not a CQT special-case."""
    from services.runtime.ai._synth_params import _reconcile_key_compare
    # CQT names an invoice-number key; e-wallet a transaction key — both compare amount.
    cqt_key, cqt_cmp = _reconcile_key_compare(CQT_ANALYSIS["business_rules"], CQT_ANALYSIS["summary"])
    ew_key, ew_cmp = _reconcile_key_compare(EWALLET_ANALYSIS["business_rules"], EWALLET_ANALYSIS["summary"])
    assert cqt_key == ["số hóa đơn"], cqt_key
    assert ew_key == ["mã giao dịch"], ew_key
    assert cqt_key != ew_key, "different UCs must derive different join keys (generic, not hardcoded)"
    assert cqt_cmp == ["số tiền"] and ew_cmp == ["số tiền"]
    # No hint → the generic defaults are preserved (hint-less reconcile unchanged).
    assert _reconcile_key_compare([], "") == (["id"], ["amount"])
