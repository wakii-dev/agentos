"""Group-key silent-drop fix — D1 auto-reconcile + D2 fail-loud guard (generic tier).

Reproduces the run_05598326 SHAPE with small synthetic data (no real customer data): an
aggregate meant to group "…theo từng shop" whose built op lost its ``group_by`` (empty),
while the intake transform it descends from still carries the column-resolved key. Proves:

  D1  intake by=['k'] + skill_spec aggregate group_by=[] → after reconcile/activate the
      group_by is restored to ['k'] (the intake is the column-resolved SoT).
  D2  grouping-intent (mission '…theo từng X') + group_by=[] + NO intake key → build/activate
      REFUSES with the humanized VI line "Bước nhóm cần chọn cột …" (fail loud, no silent sum).
  no-false-block  a genuine GLOBAL aggregate (group_by=[], no grouping wording) still passes.
  no-override     a non-empty group_by is NEVER overridden by D1.

Plus the user-reported column-check false-positive: with NO known sample columns, the
column-fidelity gate must SKIP (never flag-all). Architecture invariant honoured (no
per-case hardcode) — the fix is in generic group_key_reconcile + the contract gate;
"Mã shop"/"theo từng shop" here are TEST fixtures only.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai.contract_validator import (
    CODE_MISSING_OP_PARAM,
    contract_validate,
    humanize_issue,
)
from services.runtime.ai.group_key_reconcile import (
    has_grouping_intent,
    reconcile_group_by_from_intake,
    spec_grouping_intent,
)

# The friendly VI line D2 reuses (contract_validator SoT for the group_by param).
_GROUP_BY_FRIENDLY = humanize_issue(CODE_MISSING_OP_PARAM, "group_by")


# ── fixtures (small, synthetic) ──────────────────────────────────────────────────


def _agg_spec(
    *,
    skill_id="grp",
    group_by,
    mission,
    intake_idx=0,
    entry_mode="intake",
    input_name="src",
    omit_group_by=False,
):
    """A single-aggregate skill_spec. ``group_by`` empty=[] is the drop signature;
    ``omit_group_by`` drops the key entirely (the 'always missing' case)."""
    params: dict = {"aggregations": [{"field": "amount", "func": "sum", "as": "total"}]}
    if not omit_group_by:
        params["group_by"] = list(group_by) if group_by is not None else []
    op = {"id": "op_group_0", "kind": "aggregate", "input_ref": input_name, "params": params}
    if intake_idx is not None:
        op["provenance"] = {"intake_idx": intake_idx, "entry_mode": entry_mode}
    return {
        "skill_id": skill_id,
        "name": skill_id,
        "skill_type": "transform",
        "mission": mission,
        "inputs": [{"name": input_name, "type": "table"}],
        "outputs": [{"name": f"{skill_id}_out", "type": "table"}],
        "operations": [op],
        "version": 1,
    }


def _single_def(spec, *, input_name="src"):
    """A single-step WorkflowDefinition wrapping ``spec`` (source-and-sink; the declared
    input is a run input so refs resolve — no orphan/session noise)."""
    step = {
        "id": spec["skill_id"],
        "type": "ai_generated",
        "title": spec["skill_id"],
        "inputs": {input_name: f"${{{input_name}}}"},
        "config": {"skill_spec": spec},
    }
    return {"steps": [step], "inputs": [{"name": input_name, "type": "table"}]}


def _intake(by, *, verb="group"):
    """A structured IntakeSchema with ONE grouping transform carrying ``by`` (the SoT key)."""
    return {"transforms": [{"op": verb, "params": {"by": list(by)}, "description": "Nhom."}]}


# ── D1: auto-reconcile group_by from the intake SoT (pure helper) ─────────────────


class TestReconcileGroupByFromIntake:
    def test_restores_empty_group_by_from_intake_key(self):
        # run_05598326 shape: intake group by=['Mã shop'], built agg group_by=[] (dropped).
        spec = _agg_spec(group_by=[], mission="Tổng hợp doanh thu theo từng shop.")
        specs, restored = reconcile_group_by_from_intake([spec], _intake(["Mã shop"]))
        assert restored == ["grp"]
        assert specs[0]["operations"][0]["params"]["group_by"] == ["Mã shop"]

    def test_restores_when_group_by_key_absent_entirely(self):
        spec = _agg_spec(group_by=None, mission="Theo từng cửa hàng.", omit_group_by=True)
        specs, restored = reconcile_group_by_from_intake([spec], _intake(["branch_code"]))
        assert restored == ["grp"]
        assert specs[0]["operations"][0]["params"]["group_by"] == ["branch_code"]

    def test_never_overrides_a_non_empty_group_by(self):
        # (d) a non-empty group_by is the user's choice — D1 must NEVER override it.
        spec = _agg_spec(group_by=["existing_key"], mission="Theo từng shop.")
        specs, restored = reconcile_group_by_from_intake([spec], _intake(["Mã shop"]))
        assert restored == []
        assert specs[0]["operations"][0]["params"]["group_by"] == ["existing_key"]
        assert specs[0] is spec  # unchanged → returned by identity (copy-on-write)

    def test_analysis_lane_op_is_not_restored_from_intake(self):
        # entry_mode='analysis' indexes the analysis chain, not intake.transforms[] — D1
        # must not cross index spaces (would be a guess). Left empty for D2 to judge.
        spec = _agg_spec(group_by=[], mission="Theo từng shop.", entry_mode="analysis")
        specs, restored = reconcile_group_by_from_intake([spec], _intake(["Mã shop"]))
        assert restored == []
        assert specs[0]["operations"][0]["params"]["group_by"] == []

    def test_intake_transform_not_a_group_is_not_restored(self):
        # provenance points at a NON-group intake transform → nothing to restore.
        spec = _agg_spec(group_by=[], mission="Theo từng shop.", intake_idx=0)
        specs, restored = reconcile_group_by_from_intake([spec], _intake(["x"], verb="filter"))
        assert restored == []
        assert specs[0]["operations"][0]["params"]["group_by"] == []

    def test_empty_intake_key_is_not_restored(self):
        spec = _agg_spec(group_by=[], mission="Theo từng shop.")
        specs, restored = reconcile_group_by_from_intake([spec], _intake([]))
        assert restored == []

    def test_input_specs_are_not_mutated(self):
        spec = _agg_spec(group_by=[], mission="Theo từng shop.")
        reconcile_group_by_from_intake([spec], _intake(["Mã shop"]))
        # the ORIGINAL spec object is untouched (pure / copy-on-write).
        assert spec["operations"][0]["params"]["group_by"] == []

    def test_missing_intake_is_a_noop(self):
        spec = _agg_spec(group_by=[], mission="Theo từng shop.")
        specs, restored = reconcile_group_by_from_intake([spec], None)
        assert restored == [] and specs[0]["operations"][0]["params"]["group_by"] == []


# ── grouping-intent predicate (the D2 signal) ────────────────────────────────────


class TestGroupingIntent:
    @pytest.mark.parametrize("text", [
        "Tổng hợp doanh thu theo từng shop.",
        "Doanh thu nhóm theo cửa hàng.",
        "Revenue grouped by store.",
        "Tính doanh thu cho từng chi nhánh.",
        "Sum amount per shop.",
        "Total for each branch.",
    ])
    def test_detects_grouping_intent(self, text):
        assert has_grouping_intent(text) is True

    @pytest.mark.parametrize("text", [
        "Chấm điểm chất lượng dữ liệu = tỷ lệ dòng sạch trên tổng số dòng.",  # builtin uc2
        "Tổng kết phê duyệt: số SKU kiểm, tổng điểm nghiêm trọng.",            # builtin uc4
        "Tính tổng toàn bộ giao dịch.",
        "Compute the overall total.",
        # 'per' must match ONLY as a whole word — these contain it as a fragment and must
        # NOT be read as grouping intent (else a legit global aggregate gets false-blocked).
        "Tổng hợp doanh số tại các siêu thị (supermarket) toàn quốc.",
        "Compute the proper grand total across the paper trail.",
        "Hyper-aggregate the upper-bound total.",
        "",
    ])
    def test_global_total_is_not_grouping(self, text):
        # CRITICAL: the VI total word 'tổng' must NOT collide with the grouping word 'từng',
        # and the EN 'per' marker must NOT collide with super/hyper/paper/proper/upper.
        assert has_grouping_intent(text) is False

    @pytest.mark.parametrize("text", [
        "Sum amount per shop.",
        "Doanh thu per cửa hàng.",
        "Total per branch code.",
    ])
    def test_per_as_whole_word_is_grouping(self, text):
        # 'per' as a standalone word IS a grouping marker (one row per key).
        assert has_grouping_intent(text) is True

    def test_spec_grouping_intent_reads_mission(self):
        assert spec_grouping_intent({"mission": "Theo từng shop."}) is True
        assert spec_grouping_intent({"mission": "Tổng toàn bộ."}) is False
        assert spec_grouping_intent(
            {"mission": "x", "operations": [{"description": "group by shop"}]}
        ) is True


# ── D2: contract gate fails loud on empty group_by + grouping intent ──────────────


class TestContractGateGroupingGuard:
    def test_empty_group_by_with_grouping_intent_is_blocked(self):
        # (b) meant to group + empty group_by → MISSING_OP_PARAM(group_by), humanized.
        spec = _agg_spec(group_by=[], mission="Tổng hợp doanh thu theo từng shop.")
        issues = contract_validate(_single_def(spec))
        match = next(
            (i for i in issues
             if i["code"] == CODE_MISSING_OP_PARAM and i.get("param") == "group_by"),
            None,
        )
        assert match is not None, issues
        assert match["message"] == _GROUP_BY_FRIENDLY
        assert "nhóm" in match["message"]
        assert "group_by" not in match["message"]  # no raw op-param leaks to the user

    def test_global_aggregate_empty_group_by_is_not_blocked(self):
        # (c) no grouping wording → explicitly-empty group_by stays a legal global agg.
        spec = _agg_spec(group_by=[], mission="Tính tổng toàn bộ giao dịch.")
        issues = contract_validate(_single_def(spec))
        assert not any(i["code"] == CODE_MISSING_OP_PARAM for i in issues), issues

    def test_non_empty_group_by_with_intent_passes(self):
        spec = _agg_spec(group_by=["Mã shop"], mission="Theo từng shop.")
        issues = contract_validate(_single_def(spec))
        assert not any(i["code"] == CODE_MISSING_OP_PARAM for i in issues), issues

    def test_missing_group_by_key_still_reported_regardless_of_intent(self):
        # An ABSENT group_by key is still the historic MISSING (independent of intent).
        spec = _agg_spec(group_by=None, mission="Tính tổng toàn bộ.", omit_group_by=True)
        issues = contract_validate(_single_def(spec))
        assert any(
            i["code"] == CODE_MISSING_OP_PARAM and i.get("param") == "group_by"
            for i in issues
        )


# ── D1 + D2 end-to-end through activate_workflow ──────────────────────────────────


class _FakeConn:
    def __init__(self, store=None):
        self._store = store

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self):
        """``workflow_versions.set_published`` (registry R-2) writes via a cursor."""
        return _FakeCursor(self._store)


class _FakeCursor:
    rowcount = 1

    def __init__(self, store):
        self._store = store

    def fetchone(self):
        """The credential gate (mcp-enabler T-6) reads the definition through the door's
        cursor; no row ⇒ nothing to check (the door itself answers for a missing row)."""
        return None

    def execute(self, sql, params=()):
        if self._store is not None:
            self._store.calls.append((sql, params))


class _RecordingStore:
    """Minimal store double matching the _conn/_exec/_json/_now contract activate uses."""

    def __init__(self):
        self.calls: list[tuple[str, tuple]] = []

    def _conn(self):
        return _FakeConn(self)

    def _exec(self, conn, sql, params=()):
        self.calls.append((sql, params))
        return None

    def _json(self, val):
        return json.dumps(val if val is not None else {})

    def _now(self):
        return "2026-01-01T00:00:00+00:00"


def _team(group_by, *, mission, entry_mode="intake", intake_idx=0):
    """A buildable 2-node team: a source skill producing 'raw' + a grouping aggregate
    consuming it. Returns (graph, skill_specs)."""
    src = {
        "skill_id": "src_node", "name": "An Nguồn", "skill_type": "transform",
        "mission": "Nạp dữ liệu nguồn.",
        "inputs": [{"name": "upload", "type": "file", "source": "user"}],
        "outputs": [{"name": "raw", "type": "table"}],
        "operations": [{"id": "op_load", "kind": "transform", "input_ref": "upload",
                        "params": {"rules": [{"type": "dedupe"}]}}],
        "version": 1,
    }
    grp = {
        "skill_id": "grp", "name": "An Nhóm", "skill_type": "transform",
        "mission": mission,
        "inputs": [{"name": "raw", "type": "table", "source": "skill"}],
        "outputs": [{"name": "grp_out", "type": "table"}],
        "operations": [{
            "id": "op_group_0", "kind": "aggregate", "input_ref": "raw",
            "params": {"group_by": list(group_by),
                       "aggregations": [{"field": "amount", "func": "sum", "as": "total"}]},
            "provenance": {"intake_idx": intake_idx, "entry_mode": entry_mode},
        }],
        "version": 1,
    }
    graph = {
        "nodes": [{"id": "src_node", "data": {"label": "An Nguồn"}},
                  {"id": "grp", "data": {"label": "An Nhóm"}}],
        "edges": [{"source": "src_node", "target": "grp"}],
    }
    return graph, [src, grp]


def _persisted_group_by(store):
    wf_inserts = [c for c in store.calls if "INTO workflows" in c[0]]
    assert wf_inserts, "workflows INSERT must run"
    definition = json.loads(wf_inserts[0][1][6])  # definition_json positional index 6
    for step in definition["steps"]:
        spec = (step.get("config") or {}).get("skill_spec") or {}
        for op in spec.get("operations") or []:
            if op.get("kind") == "aggregate":
                return op["params"].get("group_by")
    raise AssertionError("no aggregate op in persisted definition")


def _activate(monkeypatch, session, graph):
    from services.runtime.ai import activate_flow

    class _SessStore:
        def get(self, sid):
            return session

    monkeypatch.setattr(
        "services.api.teams_session_store.get_teams_session_store",
        lambda: _SessStore(),
    )
    monkeypatch.setattr(activate_flow, "_create_temporal_schedule", lambda *a, **k: None)
    store = _RecordingStore()
    result = activate_flow.activate_workflow(
        "s1", graph, "daily at 9:00", [], [], "user1", tenant_id="t1", store=store,
    )
    return result, store


class TestActivateGroupKeyReconcile:
    def test_activate_restores_group_by_from_intake(self, monkeypatch):
        # (a) run_05598326: mission '…theo từng shop' + empty group_by + intake has the key.
        # D1 restores BEFORE the contract gate, so activation SUCCEEDS with group_by=['Mã shop']
        # (it never silently global-sums, and D2 never even fires).
        graph, specs = _team([], mission="Tổng hợp doanh thu theo từng shop.")
        session = {
            "analysis": {}, "skill_specs": specs,
            "intake_spec": {"intake": _intake(["Mã shop"])},
        }
        result, store = _activate(monkeypatch, session, graph)
        assert result["ok"] is True, result
        assert _persisted_group_by(store) == ["Mã shop"]

    def test_activate_fails_loud_when_no_intake_key(self, monkeypatch):
        # (b) meant to group + empty group_by + NO intake key to restore → REFUSE (fail loud).
        graph, specs = _team([], mission="Tổng hợp doanh thu theo từng shop.")
        session = {"analysis": {}, "skill_specs": specs}  # no intake_spec → D1 can't restore
        result, _store = _activate(monkeypatch, session, graph)
        assert result["ok"] is False
        assert "GRAPH_INVALID" in result["error"]
        assert "Bước nhóm cần chọn cột" in result["error"]

    def test_activate_global_aggregate_not_blocked(self, monkeypatch):
        # (c) genuine global aggregate (no grouping wording) → activates fine, group_by stays [].
        graph, specs = _team([], mission="Tính tổng toàn bộ giao dịch trong kỳ.")
        session = {"analysis": {}, "skill_specs": specs}
        result, store = _activate(monkeypatch, session, graph)
        assert result["ok"] is True, result
        assert _persisted_group_by(store) == []

    def test_activate_does_not_override_non_empty_group_by(self, monkeypatch):
        # (d) a non-empty group_by is preserved even if the intake names a different key.
        graph, specs = _team(["chosen_key"], mission="Theo từng shop.")
        session = {
            "analysis": {}, "skill_specs": specs,
            "intake_spec": {"intake": _intake(["Mã shop"])},
        }
        result, store = _activate(monkeypatch, session, graph)
        assert result["ok"] is True, result
        assert _persisted_group_by(store) == ["chosen_key"]


# ── Bonus: column-fidelity gate skips when there is NO known sample header ─────────


class TestColumnCheckSkipsWithoutSample:
    def test_unresolved_columns_empty_known_returns_empty(self):
        from services.runtime.ai.intake_column_check import unresolved_columns
        transforms = [{"op": "group", "params": {"by": ["Mã shop"]}}]
        assert unresolved_columns(transforms, []) == []
        assert unresolved_columns(transforms, None) == []  # type: ignore[arg-type]

    def test_column_fidelity_contract_issues_skip_without_header(self):
        from services.runtime.ai.intake_column_check import column_fidelity_contract_issues

        def _make(code, where, detail):
            return {"code": code, "where": where, "detail": detail}

        spec = _agg_spec(group_by=["Mã shop"], mission="Theo từng shop.")
        steps = [{"id": "grp", "config": {"skill_spec": spec}}]
        assert column_fidelity_contract_issues(steps, [], make_issue=_make, code="X") == []
        assert column_fidelity_contract_issues(steps, None, make_issue=_make, code="X") == []

    def test_contract_validate_without_known_columns_no_column_issue(self):
        spec = _agg_spec(group_by=["Mã shop"], mission="Theo từng shop.")
        issues = contract_validate(_single_def(spec))  # known_columns omitted
        assert not any(i["code"] == "COLUMN_NOT_IN_SAMPLE" for i in issues)
