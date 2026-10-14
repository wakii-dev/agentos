"""Unit tests for teams-unified-flow Lane B-BE (analyzer mode) + Lane C (no-silent gate).

Lane B-BE (R-04 / R-14):
  * the analyzer-mode selector — 'auto' | 'llm' | 'rule' — resolved from config and
    honoured by ``analyze_requirement`` (explicit ``mode`` forces a path);
  * the ``analyzer_mode`` config resolver (tenant → env → Settings; malformed → default);
  * the ``parallel_frontier_enabled`` kill-switch accessor.

Lane C (R-05 / OQ-5 HARD no-silent gate):
  * a SYNTHESIZED no-op placeholder op (``expr: True`` / ``expr: False`` / the
    needs_detail marker) becomes a BLOCKING ``NEEDS_REFINEMENT`` contract issue at the
    REAL gate (not just an FE warning), with an explicit logged override path;
  * per-op provenance the FE reads (``op_provenance``);
  * the activate ``/validate`` gate classifies NEEDS_REFINEMENT as blocking;
  * the map_intake readiness mirror blocks too (map==gate parity).
"""
from __future__ import annotations

import pytest

from services.runtime.ai._synth_params import synthesize_op_params
from services.runtime.ai.contract_validator import (
    CODE_NEEDS_REFINEMENT,
    contract_validate,
    is_unrefined_noop_op,
    op_provenance,
)


# ── Builders (mirror test_contract_validator shapes) ─────────────────────────────
def _spec(agent_id, *, inputs=None, output="out", operations=None):
    return {
        "agent_id": agent_id, "name": agent_id, "archetype": "transform",
        "mission": agent_id, "inputs": inputs or [],
        "outputs": [{"name": output, "type": "table"}],
        "operations": operations or [], "version": 1,
    }


def _step(sid, spec, *, depends_on=None, inputs=None):
    step = {"id": sid, "type": "ai_generated", "title": sid,
            "inputs": inputs or {}, "config": {"agent_spec": spec}}
    if depends_on:
        step["depends_on"] = depends_on
    return step


def _def_with_noop_detect():
    """A -> B where B carries the SYNTHESIZED no-op detect default (expr: True)."""
    a = _spec("a", inputs=[], output="raw",
              operations=[{"id": "mk", "kind": "transform", "input_ref": None,
                           "params": {"rules": [{"type": "dedupe"}]}}])
    b = _spec("b", inputs=[{"name": "raw", "type": "table"}], output="final",
              operations=[{"id": "chk", "kind": "detect", "input_ref": "raw",
                           "params": synthesize_op_params("detect")}])
    return {
        "id": "wf", "name": "t", "version": "1.0.0", "domain": "finance",
        "steps": [_step("a", a), _step("b", b, depends_on=["a"], inputs={"raw": "${a}"})],
        "edges": [{"from": "a", "to": "b"}], "inputs": [],
    }


# ── Lane C — no-silent NEEDS_REFINEMENT gate ─────────────────────────────────────
class TestNoSilentGate:
    def test_synth_detect_default_is_noop(self):
        # The deterministic detect scaffold (expr: True) is the audit-P2 silent-green op.
        op = {"id": "chk", "kind": "detect", "params": synthesize_op_params("detect")}
        assert is_unrefined_noop_op(op) is True

    def test_synth_transform_default_is_not_noop(self):
        # The transform scaffold is [drop_rows expr:False, dedupe] — dedupe is real work.
        op = {"id": "tr", "kind": "transform", "params": synthesize_op_params("transform")}
        assert is_unrefined_noop_op(op) is False

    def test_pure_noop_filter_is_noop(self):
        op = {"id": "f", "kind": "transform",
              "params": {"rules": [{"type": "drop_rows", "predicate": "expr: False"}]}}
        assert is_unrefined_noop_op(op) is True

    def test_needs_detail_marker_is_noop(self):
        op = {"id": "op_needs_detail", "kind": "detect",
              "params": {"checks": [{"id": "needs_detail", "predicate": "expr: False",
                                     "severity": "error"}]}}
        assert is_unrefined_noop_op(op) is True

    def test_needs_detail_marker_by_description(self):
        op = {"id": "x", "kind": "detect",
              "description": "⚠ Chưa sinh được chi tiết thao tác",
              "params": {"checks": [{"id": "c", "predicate": "expr: id > 0",
                                     "severity": "warn"}]}}
        assert is_unrefined_noop_op(op) is True

    def test_real_detect_is_not_noop(self):
        op = {"id": "r", "kind": "detect",
              "params": {"checks": [{"id": "dup", "predicate": "expr: id_count > 1",
                                     "severity": "warn"}]}}
        assert is_unrefined_noop_op(op) is False

    def test_real_filter_is_not_noop(self):
        op = {"id": "rf", "kind": "transform",
              "params": {"rules": [{"type": "drop_rows", "predicate": "expr: sku == null"}]}}
        assert is_unrefined_noop_op(op) is False

    def test_real_path_noop_blocks_by_default(self):
        # The HARD gate: push a REAL synthesized no-op op through the REAL validator.
        issues = contract_validate(_def_with_noop_detect())
        codes = [i["code"] for i in issues]
        assert CODE_NEEDS_REFINEMENT in codes
        nr = next(i for i in issues if i["code"] == CODE_NEEDS_REFINEMENT)
        # Where points at the offending op; message is the friendly VI (no op-param names).
        assert nr["where"] == "step:b:op:chk"
        assert "expr" not in nr["message"]  # friendly text, not the raw predicate

    def test_explicit_override_suppresses(self):
        # The logged override path: default is BLOCK, an explicit decision suppresses.
        issues = contract_validate(_def_with_noop_detect(), allow_unrefined=True)
        assert CODE_NEEDS_REFINEMENT not in [i["code"] for i in issues]

    def test_clean_team_has_no_needs_refinement(self):
        a = _spec("a", inputs=[], output="raw",
                  operations=[{"id": "mk", "kind": "transform", "input_ref": None,
                               "params": {"rules": [{"type": "dedupe"}]}}])
        b = _spec("b", inputs=[{"name": "raw", "type": "table"}], output="final",
                  operations=[{"id": "f", "kind": "transform", "input_ref": "raw",
                               "params": {"rules": [{"type": "drop_rows",
                                                     "predicate": "expr: sku == null"}]}}])
        defn = {"id": "wf", "name": "t", "version": "1.0.0", "domain": "finance",
                "steps": [_step("a", a),
                          _step("b", b, depends_on=["a"], inputs={"raw": "${a}"})],
                "edges": [{"from": "a", "to": "b"}], "inputs": []}
        assert CODE_NEEDS_REFINEMENT not in [i["code"] for i in contract_validate(defn)]


class TestOpProvenance:
    def test_provenance_flags_unrefined(self):
        op = {"id": "chk", "kind": "detect", "params": synthesize_op_params("detect")}
        prov = op_provenance(op)
        assert prov["needs_refinement"] is True
        assert prov["synthesized"] is True

    def test_provenance_clean_op(self):
        op = {"id": "r", "kind": "detect",
              "params": {"checks": [{"id": "c", "predicate": "expr: x > 0",
                                     "severity": "warn"}]}}
        prov = op_provenance(op)
        assert prov["needs_refinement"] is False

    def test_provenance_non_dict_safe(self):
        assert op_provenance("not-a-dict") == {"needs_refinement": False, "synthesized": False}


class TestActivateGateClassifiesNeedsRefinement:
    def test_needs_refinement_is_blocking(self):
        from services.api._teams_contract import (
            _hard_contract_issues, _summarize_contract_issues,
        )
        nr = {"code": "NEEDS_REFINEMENT", "severity": "error",
              "where": "step:b:op:chk", "message": "x"}
        defn = {"edges": [{"from": "a", "to": "b"}], "steps": []}
        assert [i["code"] for i in _hard_contract_issues([nr], defn)] == ["NEEDS_REFINEMENT"]
        summary = _summarize_contract_issues([nr], defn)
        assert summary["ok"] is False
        assert summary["counts"]["blocking"] == 1

    def test_only_op_parameter_unresolved_ref_is_blocking(self):
        from services.api._teams_contract import _hard_contract_issues

        defn = {"edges": [{"from": "a", "to": "b"}], "steps": []}
        dangling_param = {
            "code": "UNRESOLVED_REF",
            "where": "step:b:op:f",
            "message": "friendly",
            # Real producer wording (contract_validator.py sub-case b) — anchored so a
            # reword breaks this test loudly instead of silently un-blocking.
            "detail": "op input reference 'nam_sinh' is neither a declared agent "
                      "input nor a prior operation output in this agent",
        }
        ambiguous_fanin = {
            "code": "UNRESOLVED_REF",
            "where": "step:b",
            "message": "friendly",
            "detail": "agent input 'raw' resolves to ${raw} which is not produced upstream",
        }

        assert _hard_contract_issues([dangling_param], defn) == [dangling_param]
        assert _hard_contract_issues([ambiguous_fanin], defn) == []


class TestMapIntakeReadinessMirror:
    def test_empty_filter_blocks_readiness(self):
        # An empty filter is refused at the build's own gate (no-silent holds) — sanity.
        from services.runtime.ai._intake_build_transforms import transform_param_issues

        # Absent mapped ⇒ all transforms treated CONFIRMED (the build narrows later) — the
        # SAME contract map_intake's readiness uses.
        issues = transform_param_issues({"transforms": [{"op": "filter", "params": {}}]}, {})
        assert issues, "an empty filter must produce a readiness issue"

    def test_noop_predicate_filter_mirrors_needs_refinement(self):
        # A filter whose params BUILD a valid-but-no-op op (expr: False) is NOT refused by
        # the build's param gate — it would say "sẵn sàng" then run a no-op. The Gate-0b
        # mirror surfaces the SAME NEEDS_REFINEMENT friendly text the activate gate uses
        # (map == gate parity, R-05).
        from services.runtime.ai._intake_build_transforms import transform_param_issues
        from services.runtime.ai.contract_validator import (
            CODE_NEEDS_REFINEMENT, humanize_issue,
        )

        intake = {"transforms": [{"op": "filter",
                                  "params": {"rules": [{"type": "drop_rows",
                                                        "predicate": "expr: False"}]}}]}
        issues = transform_param_issues(intake, {})
        assert humanize_issue(CODE_NEEDS_REFINEMENT) in issues


# ── Lane B-BE — analyzer mode ────────────────────────────────────────────────────
class TestAnalyzerModeResolution:
    def test_default_is_auto(self, monkeypatch):
        monkeypatch.delenv("AGENTOPS_ANALYZER_MODE", raising=False)
        from services.api.config import analyzer_mode, analyzer_mode_source
        assert analyzer_mode() == "auto"
        assert analyzer_mode_source() == "default"

    def test_env_override(self, monkeypatch):
        from services.api.config import analyzer_mode, analyzer_mode_source
        monkeypatch.setenv("AGENTOPS_ANALYZER_MODE", "rule")
        assert analyzer_mode() == "rule"
        assert analyzer_mode_source() == "env"

    def test_malformed_env_falls_back_to_default(self, monkeypatch):
        from services.api.config import analyzer_mode, analyzer_mode_source
        monkeypatch.setenv("AGENTOPS_ANALYZER_MODE", "wat")
        assert analyzer_mode() == "auto"
        assert analyzer_mode_source() == "default"  # invalid env reads as default

    def test_modes_whitelist(self):
        from services.api.config import ANALYZER_MODES
        assert set(ANALYZER_MODES) == {"auto", "llm", "rule"}


class TestAnalyzerModeForcing:
    def test_rule_forces_mock(self):
        from services.runtime.ai.job_analyzer import _resolve_use_mock
        assert _resolve_use_mock("rule", None, "") == (True, "rule")

    def test_llm_ignores_llm_mock_env(self, monkeypatch):
        from services.runtime.ai.job_analyzer import _resolve_use_mock
        monkeypatch.setenv("LLM_MOCK", "1")
        # mode=llm must NOT silently downgrade to the heuristic.
        assert _resolve_use_mock("llm", None, "") == (False, "llm")

    def test_auto_honours_llm_mock_env(self, monkeypatch):
        from services.runtime.ai.job_analyzer import _resolve_use_mock
        monkeypatch.setenv("LLM_MOCK", "1")
        assert _resolve_use_mock("auto", None, "") == (True, "auto")

    def test_per_call_mock_override_wins(self):
        from services.runtime.ai.job_analyzer import _resolve_use_mock
        assert _resolve_use_mock("llm", True, "")[0] is True

    def test_analyze_rule_echoes_mode(self, monkeypatch):
        monkeypatch.delenv("LLM_MOCK", raising=False)
        from services.runtime.ai.job_analyzer import analyze_requirement
        res = analyze_requirement(
            "Đối soát giao dịch ví điện tử theo mã giao dịch và số tiền", mode="rule",
        )
        assert res["ok"] is True
        assert res["data"]["analyzer_mode"] == "rule"


class TestParallelFrontierKillSwitch:
    def test_default_enabled(self, monkeypatch):
        monkeypatch.delenv("AGENTOPS_PARALLEL_FRONTIER_ENABLED", raising=False)
        from services.api.config import get_parallel_frontier_enabled
        assert get_parallel_frontier_enabled() is True

    def test_env_disables(self, monkeypatch):
        from services.api.config import get_parallel_frontier_enabled
        monkeypatch.setenv("AGENTOPS_PARALLEL_FRONTIER_ENABLED", "false")
        assert get_parallel_frontier_enabled() is False


# ── Lane B-BE — admin analyzer-mode route (R-14) ─────────────────────────────────
_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"
_ANALYZER_KEY = "analyzer.mode"


def _hdr(username: str) -> dict:
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture
def analyzer_client():
    """A TestClient with the analyzer-mode router mounted. The wiring into app.py is an
    Integrate-phase seam (app.py is owned by another lane); the router is self-contained,
    so a test-local ``include_router`` exercises the full handler against the real app."""
    from fastapi.testclient import TestClient
    from services.api.app import app
    from services.api import routes_admin_analyzer

    if not any(getattr(r, "path", None) == "/admin/analyzer-mode" for r in app.routes):
        app.include_router(routes_admin_analyzer.router)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _clear_analyzer_rows():
    """Clear the analyzer-mode tenant_config rows before/after each route test (the app
    store is a singleton — keep tests order-independent)."""
    from services.api.app import get_store

    def _wipe():
        store = get_store()
        with store._conn() as c:
            store._exec(c, "DELETE FROM tenant_config WHERE key = %s", (_ANALYZER_KEY,))
    _wipe()
    yield
    _wipe()


class TestAdminAnalyzerModeRoute:
    def test_get_returns_default(self, analyzer_client, monkeypatch):
        monkeypatch.delenv("AGENTOPS_ANALYZER_MODE", raising=False)
        resp = analyzer_client.get("/admin/analyzer-mode?tenant_id=fptshop", headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        body = resp.json()
        assert body["mode"] == "auto"
        assert body["source"] == "default"
        assert body["modes"] == ["auto", "llm", "rule"]

    def test_put_sets_then_get_reflects_tenant(self, analyzer_client):
        resp = analyzer_client.put(
            "/admin/analyzer-mode",
            json={"tenant_id": "fptshop", "mode": "rule"}, headers=_hdr(_ADMIN),
        )
        assert resp.status_code == 200
        assert resp.json()["mode"] == "rule"
        assert resp.json()["source"] == "tenant"
        got = analyzer_client.get(
            "/admin/analyzer-mode?tenant_id=fptshop", headers=_hdr(_ADMIN)).json()
        assert got["mode"] == "rule" and got["source"] == "tenant"

    def test_put_unknown_mode_400(self, analyzer_client):
        resp = analyzer_client.put(
            "/admin/analyzer-mode",
            json={"tenant_id": "fptshop", "mode": "nope"}, headers=_hdr(_ADMIN),
        )
        assert resp.status_code == 400

    def test_get_requires_tenant_id_422(self, analyzer_client):
        assert analyzer_client.get(
            "/admin/analyzer-mode", headers=_hdr(_ADMIN)).status_code == 422

    def test_get_requires_admin_403(self, analyzer_client):
        assert analyzer_client.get(
            "/admin/analyzer-mode?tenant_id=fptshop",
            headers=_hdr(_NON_ADMIN)).status_code == 403

    def test_put_isolated_per_tenant(self, analyzer_client):
        analyzer_client.put(
            "/admin/analyzer-mode",
            json={"tenant_id": "fptshop", "mode": "llm"}, headers=_hdr(_ADMIN))
        other = analyzer_client.get(
            "/admin/analyzer-mode?tenant_id=long_chau", headers=_hdr(_ADMIN)).json()
        assert other["source"] != "tenant"  # long_chau got no override
