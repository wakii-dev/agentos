from __future__ import annotations

from contextlib import contextmanager

import pytest

from services.api.teams_draft_mutations import (
    build_graph_operations_patch,
    DraftInvariantError,
    DraftNoChangeError,
    DraftStaleError,
    assert_membership_coherent,
    mutate_draft,
    project_specs_to_proposal,
    reconcile_membership_projection,
)
from services.runtime.ai.skill_identity import (
    canonical_skill_id,
    is_non_op_skill_type,
    is_non_op_node,
)
from services.runtime.ai.rule_coverage import evaluate_rule_coverage


def _spec(skill_id: str = "worker_01", *, source_br: list[str] | None = None) -> dict:
    return {
        "skill_id": skill_id,
        "name": "An Lọc",
        "skill_type": "transform",
        "mission": "Lọc dữ liệu",
        "inputs": [],
        "outputs": [{"name": f"{skill_id}_out", "type": "table"}],
        "operations": [{
            "id": "op_1", "kind": "transform",
            "params": {"rules": [{"type": "dedupe"}]},
            "source_br": source_br or [],
        }],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "version": 1,
    }


def test_identity_normalises_raw_slug_and_classifies_governance():
    assert canonical_skill_id("worker-01") == canonical_skill_id("worker_01")
    assert is_non_op_skill_type("approval")
    assert is_non_op_node({"id": "gate", "data": {"stepType": "governance_gate"}})
    assert not is_non_op_node({"id": "worker-01", "type": "transform"})


def test_membership_accepts_raw_graph_id_and_ignores_governance():
    graph = {"nodes": [
        {"id": "worker-01", "type": "transform"},
        {"id": "approve", "type": "approval"},
    ]}
    proposal = {"skills": [
        {"id": "worker-01", "skill_type": "transform"},
        {"id": "approve", "skill_type": "approval"},
    ]}
    assert_membership_coherent(graph, [_spec()], proposal)


def test_membership_fails_loud_on_ghost_node():
    with pytest.raises(DraftInvariantError):
        assert_membership_coherent(
            {"nodes": [{"id": "worker-01", "type": "transform"},
                       {"id": "ghost", "type": "transform"}]},
            [_spec()], {"skills": [{"id": "worker-01", "skill_type": "transform"}]},
        )


def test_projection_updates_embedded_spec_without_touching_graph():
    old = _spec()
    new = {**old, "mission": "Lọc dữ liệu mới", "version": 2}
    proposal = {"skills": [{
        "id": "worker-01", "name": "cũ", "mission": "cũ",
        "skill_type": "transform", "skill_spec": old,
    }]}
    projected = project_specs_to_proposal(proposal, [new])
    assert projected["skills"][0]["mission"] == "Lọc dữ liệu mới"
    assert projected["skills"][0]["skill_spec"]["version"] == 2


def test_reconcile_adds_missing_card_and_preserves_governance():
    proposal = {"skills": [{"id": "approve", "skill_type": "approval", "name": "Duyệt"}]}
    graph = {"nodes": [
        {"id": "worker-01", "type": "transform", "data": {"config": {}}},
        {"id": "approve", "type": "approval"},
    ]}
    projected = reconcile_membership_projection(proposal, [_spec()], graph)
    assert [a["id"] for a in projected["skills"]] == ["worker-01", "approve"]


def test_reconcile_preserves_explicit_needs_spec_as_non_executable():
    graph = {"nodes": [
        {"id": "worker-01", "type": "transform", "data": {}},
        {"id": "draft-worker", "type": "transform",
         "data": {"label": "An Mới", "needs_spec": True}},
    ]}
    projected = reconcile_membership_projection({"skills": []}, [_spec()], graph)
    draft = next(a for a in projected["skills"] if a["id"] == "draft-worker")
    assert draft["needs_spec"] is True and "skill_spec" not in draft


def test_topology_only_op_ignores_pre_existing_membership_drift():
    """A topology-only op (drag / add_edge / remove_edge) on a LEGACY session that
    already carries drift (orphan spec, missing card) must NOT be blocked — the
    coherence assert is a post-condition of a MEMBERSHIP change, not a heal-all
    gate. Blocking would strand every drifted legacy session on the first click."""
    # Pre-existing drift: an orphan spec that has no node/proposal counterpart.
    before = {
        "current_graph": {
            "nodes": [{"id": "worker_01", "type": "transform", "data": {}}],
            "edges": [],
        },
        "skill_specs": [_spec("worker_01"), _spec("orphan_spec")],
        "team_proposal": {"skills": [
            {"id": "worker_01", "skill_type": "transform", "name": "An A"},
        ]},
    }
    # A pure drag should succeed despite the orphan spec.
    patch, fields, changes = build_graph_operations_patch(before, [{
        "type": "set_position", "skill_id": "worker_01", "x": 100, "y": 200,
    }])
    assert set(fields) == {"current_graph", "skill_specs", "team_proposal"}
    assert changes  # op did produce a change

    # BUT a MEMBERSHIP-mutating op on the same drifted seed must still fail-loud:
    # the invariant is meant to prevent NEW drift.
    with pytest.raises(DraftInvariantError, match="membership differs"):
        build_graph_operations_patch(before, [{
            "type": "add_skill", "insert_after": "worker_01",
            "skill": {
                "id": "new_worker", "name": "An Mới", "skill_type": "transform",
                "operation": {"id": "op_new", "kind": "transform",
                              "params": {"rules": [{"type": "dedupe"}]}},
            },
        }])


def test_graph_invalid_raises_structured_error_preserving_validation_list():
    """The chat tool_result + graph-ops HTTP contract depends on a list of validation
    errors (the model's system-prompt-driven repair loop reads it as an array); a
    joined string in the base exception would erase that. Guard the shape."""
    from services.api.teams_draft_mutations import DraftGraphInvalidError
    from services.runtime.ai import directive_engine

    before = {
        "current_graph": {"nodes": [{"id": "a", "type": "transform", "data": {}}], "edges": []},
        "skill_specs": [_spec()], "team_proposal": {"skills": []},
    }
    original = directive_engine.validate_graph
    directive_engine.validate_graph = lambda graph: ["Graph contains a cycle", "orphan node b"]
    try:
        with pytest.raises(DraftGraphInvalidError) as excinfo:
            build_graph_operations_patch(before, [{"type": "set_position", "skill_id": "a", "x": 1, "y": 2}])
    finally:
        directive_engine.validate_graph = original
    assert excinfo.value.code == "GRAPH_INVALID"
    assert excinfo.value.validation_errors == ["Graph contains a cycle", "orphan node b"]


def test_add_skill_requires_executable_operation_or_explicit_provisional_flag():
    before = {
        "current_graph": {"nodes": [{"id": "worker-01", "type": "transform", "data": {}}], "edges": []},
        "skill_specs": [_spec()],
        "team_proposal": {"skills": []},
    }
    with pytest.raises(DraftInvariantError, match="skill.operation"):
        build_graph_operations_patch(before, [{
            "type": "add_skill", "skill": {"id": "new-worker", "name": "An Mới"},
        }])

    patch, fields, _ = build_graph_operations_patch(before, [{
        "type": "add_skill",
        "skill": {"id": "draft-worker", "name": "An Nháp", "needs_spec": True},
    }])
    assert fields == ["current_graph", "skill_specs", "team_proposal"]
    assert len(patch["skill_specs"]) == 1
    assert patch["team_proposal"]["skills"][-1]["needs_spec"] is True


def _chain_before() -> dict:
    """file → transform → report, each with a real op-chain spec (mirrors the E2E
    session ts_a15bc04d2491 shape)."""
    def sp(aid, arch, kind, params, ins, outs, *, input_ref=None):
        op = {"id": f"op_{aid}", "kind": kind, "params": params}
        if input_ref is not None:
            op["input_ref"] = input_ref
        return {
            "skill_id": aid, "name": aid, "skill_type": arch, "mission": "",
            "inputs": ins, "outputs": outs,
            "operations": [op],
            "acceptance_criteria": [], "code_gen": {"escape_hatch": False, "custom_python": None},
            "version": 1,
        }
    return {
        "current_graph": {
            "nodes": [
                {"id": "file", "type": "form_upload", "data": {}},
                {"id": "transform", "type": "transform", "data": {}},
                {"id": "report", "type": "report", "data": {}},
            ],
            "edges": [
                {"source": "file", "target": "transform"},
                {"source": "transform", "target": "report"},
            ],
        },
        "skill_specs": [
            sp("file", "form_upload", "fetch", {"source": "upload"},
               [], [{"name": "file_out", "type": "table"}]),
            sp("transform", "transform", "transform", {"rules": [{"type": "dedupe"}]},
               [{"name": "file_out", "type": "table", "source": "skill"}],
               [{"name": "transform_out", "type": "table"}],
               input_ref="file_out"),
            sp("report", "report", "report", {"format": "xlsx", "filename": "x.xlsx"},
               [{"name": "transform_out", "type": "table", "source": "skill"}],
               [{"name": "report_out", "type": "table"}],
               input_ref="transform_out"),
        ],
        "team_proposal": {"skills": [
            {"id": "file", "skill_type": "form_upload"},
            {"id": "transform", "skill_type": "transform"},
            {"id": "report", "skill_type": "report"},
        ]},
    }


def test_add_skill_splices_downstream_ref_and_orders_cards_by_topo():
    """R-13 + R-14: inserting a worker between transform and report must (a) rewire
    report's input to the NEW worker's output (data-flow splice, not just edges), and
    (b) place the new card in topo position (not at the bottom).

    REVERT-FIX DETECTOR: without _splice_downstream_refs, report keeps reading
    transform_out → the assert on report's input goes red (and at runtime the inserted
    worker starves = the E2E NoneType bug). Without _order_skills_by_graph, the new card
    lands last → the topo-order assert goes red."""
    patch, _fields, _changes = build_graph_operations_patch(_chain_before(), [{
        "type": "add_skill", "insert_after": "transform",
        "skill": {
            "id": "an_date", "name": "An Ngày", "skill_type": "transform",
            "mission": "Lọc theo ngày",
            "operation": {"id": "op_date", "kind": "transform",
                          "params": {"rules": [{"type": "dedupe"}]}},
        },
    }])
    specs_by = {s["skill_id"]: s for s in patch["skill_specs"]}
    new_out = specs_by["an_date"]["outputs"][0]["name"]
    # R-14 splice: the new worker reads the upstream output; report now reads the NEW output.
    assert specs_by["an_date"]["inputs"][0]["name"] == "transform_out"
    assert specs_by["report"]["inputs"][0]["name"] == new_out
    # R-14 splice must ALSO rewire operations[].input_ref (the exact E2E bug: without
    # this the contract validator flags UNRESOLVED_REF build-hard and blocks trial).
    assert specs_by["report"]["operations"][0].get("input_ref") == new_out
    # R-13 order: card sits in its wired position, before report and after transform.
    ids = [a["id"] for a in patch["team_proposal"]["skills"]]
    assert ids.index("transform") < ids.index("an_date") < ids.index("report")


def test_reconcile_orders_cards_by_graph_topo():
    """R-13: reconcile_membership_projection returns cards in graph flow order even when
    skill_specs are supplied out of order."""
    graph = {
        "nodes": [{"id": "a", "type": "transform", "data": {}},
                  {"id": "b", "type": "transform", "data": {}},
                  {"id": "c", "type": "transform", "data": {}}],
        "edges": [{"source": "a", "target": "b"}, {"source": "b", "target": "c"}],
    }
    # specs deliberately in c, a, b order
    specs = [_spec("c"), _spec("a"), _spec("b")]
    projected = reconcile_membership_projection({"skills": []}, specs, graph)
    assert [x["id"] for x in projected["skills"]] == ["a", "b", "c"]


def test_add_skill_synthesizes_valid_spec_before_projection():
    before = {
        "current_graph": {"nodes": [{"id": "worker-01", "type": "transform", "data": {}}], "edges": []},
        "skill_specs": [_spec()],
        "team_proposal": {"skills": []},
    }
    patch, _, _ = build_graph_operations_patch(before, [{
        "type": "add_skill", "insert_after": "worker-01",
        "skill": {
            "id": "new-worker", "name": "An Mới", "skill_type": "transform",
            "mission": "Chuẩn hoá dữ liệu",
            "operation": {
                "id": "op_normalize", "kind": "transform",
                "params": {"rules": [{"type": "dedupe"}]},
            },
        },
    }])
    created = next(spec for spec in patch["skill_specs"] if spec["skill_id"] == "new_worker")
    assert created["operations"][0]["id"] == "op_normalize"
    assert any(worker["skill_spec"] == created for worker in patch["team_proposal"]["skills"])


# ── Coverage = DRIFT check over analyzer-attributed rules (Design B) ─────────
# required = business rules the analyzer tied to an executable op
# (detailed_operations[].source_br); NOT every business_rule. Governance/decision
# rules (never op-attributed) must not false-block. Only a DROPPED attributed rule
# blocks — the real Model A "edit silently removed implemented logic" guard.

def _analysis(*, attributed: list[str], all_rules: list[str]) -> dict:
    return {
        "business_rules": [{"id": r, "condition": "x", "action": "y", "priority": 1} for r in all_rules],
        "detailed_operations": [
            {"kind": "detect", "description": "check", "source_br": attributed},
        ],
    }


def test_coverage_only_requires_analyzer_attributed_rules_not_all():
    """Governance rules (BR-02) the analyzer never tied to an op must NOT block; only
    the op-attributed rule (BR-01) is required. A team implementing BR-01 is covered."""
    analysis = _analysis(attributed=["BR-01"], all_rules=["BR-01", "BR-02"])
    result = evaluate_rule_coverage(analysis, [_spec(source_br=["BR-01"])])
    assert result == {"status": "covered", "covered": ["BR-01"],
                      "uncovered": [], "ambiguous": []}


def test_coverage_blocks_when_an_attributed_rule_is_dropped():
    """The drift case: analyzer attributed BR-01 to an op, but the built team no longer
    implements it (edit removed the worker) → uncovered → block."""
    analysis = _analysis(attributed=["BR-01"], all_rules=["BR-01", "BR-02"])
    result = evaluate_rule_coverage(analysis, [_spec(source_br=[])])
    assert result["status"] == "uncovered"
    assert result["uncovered"] == ["BR-01"]


def test_coverage_counts_every_authoritative_provenance_carrier():
    """An attributed rule traced on the acceptance criterion OR at the spec level is
    covered too — not only op-level source_br (different composer lanes differ)."""
    analysis = _analysis(attributed=["BR-01", "BR-02", "BR-03"],
                         all_rules=["BR-01", "BR-02", "BR-03"])
    spec = _spec()
    spec["acceptance_criteria"] = [{"id": "AC-1", "kind": "custom", "source_br": ["BR-01"]}]
    spec["provenance"] = {"source_br": ["BR-02"]}
    spec["operations"][0]["source_br"] = ["BR-03"]
    result = evaluate_rule_coverage(analysis, [spec])
    assert result["status"] == "covered"
    assert result["covered"] == ["BR-01", "BR-02", "BR-03"]


def test_coverage_na_when_no_team_composed_yet():
    """Before a team exists (no skill_specs) coverage is N/A — activate's NO_GRAPH /
    NEEDS_SPEC gates own that state, so the checklist stays green."""
    analysis = _analysis(attributed=["BR-01"], all_rules=["BR-01"])
    assert evaluate_rule_coverage(analysis, [])["status"] == "covered"


def test_coverage_ignores_malformed_rule_that_is_not_op_attributed():
    """A malformed rule (no id) the analyzer never attributed to an op is governance
    noise — it must not block. Only an untraceable OP-rule would be ambiguous."""
    analysis = {"business_rules": [{"condition": "no id"}],
                "detailed_operations": [{"kind": "transform", "description": "x", "source_br": []}]}
    assert evaluate_rule_coverage(analysis, [_spec(source_br=[])])["status"] == "covered"


def test_contract_validate_and_activate_share_rule_coverage_gate():
    from services.api._teams_contract import (
        _contract_issues_for_session, _summarize_contract_issues,
    )

    # Analyzer attributed BR-01 to an op, but the team implements nothing → the shared
    # /validate ↔ /activate gate must block on the DROPPED attributed rule.
    sess = {
        "analysis": {
            "business_rules": [{"id": "BR-01", "condition": "x", "action": "y", "priority": 1}],
            "detailed_operations": [{"kind": "detect", "description": "check", "source_br": ["BR-01"]}],
        },
        "skill_specs": [_spec(source_br=[])],
    }
    issues, definition = _contract_issues_for_session(sess, "tenant-1")
    summary = _summarize_contract_issues(issues, definition)
    assert summary["ok"] is False
    assert any(b["code"] == "BUSINESS_RULE_UNCOVERED" for b in summary["blocking"])


class _Locked:
    def __init__(self, data: dict):
        self.data = data

    def merge(self, patch: dict) -> int:
        self.data.update(patch)
        return 1


class _Store:
    def __init__(self, data: dict):
        self.data = data

    @contextmanager
    def locked_session(self, session_id: str, tenant_id: str):
        assert session_id == self.data["session_id"]
        assert tenant_id == self.data["tenant_id"]
        yield _Locked(self.data)


def test_mutation_receipt_versions_once_and_clears_trial():
    store = _Store({"session_id": "ts_1", "tenant_id": "t1", "draft_version": 4})
    receipt = mutate_draft(
        store, "ts_1", "t1", action="edit", target="team",
        build_patch=lambda before: ({"current_graph": {"nodes": []}}, ["current_graph"]),
    )
    assert receipt.before_version == 4 and receipt.after_version == 5
    assert receipt.changed_fields == ("current_graph", "trial_status")
    assert store.data["draft_version"] == 5
    assert store.data["trial_status"] == {}


def test_mutation_noop_has_no_version_or_receipt():
    store = _Store({"session_id": "ts_1", "tenant_id": "t1", "draft_version": 2,
                    "analysis": {"summary": "same"}})
    with pytest.raises(DraftNoChangeError):
        mutate_draft(
            store, "ts_1", "t1", action="edit", target="analysis",
            build_patch=lambda before: ({"analysis": before["analysis"]}, ["analysis"]),
            invalidate_trial=False,
        )
    assert store.data["draft_version"] == 2


# ── Optimistic CAS on expected version (R-7/R-8 — build_team stale-write guard) ──
# A writer that composes its patch OUTSIDE the lock (build_team runs the LLM before
# it can lock) passes the version it observed. mutate_draft re-reads the version
# INSIDE the lock and rejects a stale write fail-loud instead of clobbering the
# concurrent commit that bumped it.

def test_mutate_draft_stale_expected_version_fails_loud_without_write():
    """Row moved to v6 while the caller composed against v5 → DraftStaleError, no write.
    REVERT-FIX DETECTOR: drop the expect_version check and this stale patch would
    commit (clobbering the intervening edit) — the raise + no-write assert go red."""
    store = _Store({"session_id": "ts_1", "tenant_id": "t1", "draft_version": 6,
                    "current_graph": {"nodes": [{"id": "kept"}]}})
    with pytest.raises(DraftStaleError):
        mutate_draft(
            store, "ts_1", "t1", action="build_team", target="team",
            build_patch=lambda before: ({"current_graph": {"nodes": []}}, ["current_graph"]),
            expect_version=5,
        )
    assert store.data["draft_version"] == 6  # no bump
    assert store.data["current_graph"] == {"nodes": [{"id": "kept"}]}  # no clobber


def test_mutate_draft_matching_expected_version_commits():
    store = _Store({"session_id": "ts_1", "tenant_id": "t1", "draft_version": 5})
    receipt = mutate_draft(
        store, "ts_1", "t1", action="build_team", target="team",
        build_patch=lambda before: ({"current_graph": {"nodes": []}}, ["current_graph"]),
        expect_version=5, invalidate_trial=False,
    )
    assert receipt.before_version == 5 and receipt.after_version == 6
    assert store.data["draft_version"] == 6


def _with_gate_and_mcp_card(before: dict) -> dict:
    """``_chain_before`` + an approval gate between transform and report, and the
    ``file`` card carrying card-level facts the graph node does not (an MCP tool)."""
    before["current_graph"]["nodes"].insert(2, {"id": "gate", "type": "approval", "data": {}})
    before["current_graph"]["edges"] = [
        {"source": "file", "target": "transform"},
        {"source": "transform", "target": "gate"},
        {"source": "gate", "target": "report"},
    ]
    cards = before["team_proposal"]["skills"]
    cards[0]["config_draft"] = {"tool": "mcp:inside.new_hires", "tool_effects": "read"}
    cards.insert(2, {"id": "gate", "skill_type": "approval"})
    return before


def test_remove_approval_drops_its_card_and_keeps_card_level_config():
    """mcp-enablement S3 (lane mcp_onboarding UI): removing the approval left its card
    in the proposal (governance cards were re-appended from the old proposal), and the
    membership rebuild replaced every ``config_draft`` with the node config, wiping the
    MCP ``tool``/``tool_effects`` labels. Red when either half is reverted."""
    before = _with_gate_and_mcp_card(_chain_before())
    patch, _, _ = build_graph_operations_patch(
        before, [{"type": "remove_skill", "skill_id": "gate", "reconnect": True}])

    ids = [c["id"] for c in patch["team_proposal"]["skills"]]
    assert "gate" not in ids
    file_card = next(c for c in patch["team_proposal"]["skills"] if c["id"] == "file")
    assert file_card["config_draft"]["tool"] == "mcp:inside.new_hires"
    assert file_card["config_draft"]["tool_effects"] == "read"
