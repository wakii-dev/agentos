"""Output-deliverable exclusion — teams/new bug 2026-06-11.

A ``data_source`` that is a DELIVERABLE the workflow PRODUCES must never be
declared as a run-time input — otherwise the run form demands an UPLOAD for a file
that does not exist until the workflow runs. This was the live ``HDBR_T2604_BCBH``
bug on ``wf_e5277286c1a2`` (LLM spec path): the analyzer lumped the output file into
``data_sources`` with no input/output direction, and the spec then declared it as a
``source: "user"`` input.

The fix is defense-in-depth across the analysis→spec chain:
  1. ``job_analyzer`` carries an optional ``role: input|output`` per data_source
     (authoritative signal — ``_is_generated_source`` already honours it);
  2. ``spec_inputs._GENERATED_SOURCE_MARKERS`` gains FORWARD-OUTPUT phrases
     (deterministic fallback when ``role`` is absent) — adversarially verified NOT
     to re-match the real inputs the bare "đầu ra" token was dropped for;
  3. ``spec_generator._strip_output_deliverable_inputs`` is the cross-path safety net
     that drops a declared input slug-matching an output data_source (covers the LLM
     path) before the run form's top-level inputs are derived;
  4. ``team_composer_mock`` no longer mints a fetch worker for an output source.
"""

import pytest

from services.runtime.specs.ids import slug_skill_id as _slug
from services.runtime.ai.spec_inputs import _is_generated_source
from services.runtime.ai.spec_generator import (
    _strip_output_deliverable_inputs,
    generate_skill_specs,
)
from services.runtime.ai.job_analyzer import ANALYSIS_TOOL_SCHEMA
from services.runtime.ai.job_analyzer_mock import mock_analyze
from services.runtime.ai.injection_defense import validate_output

# The exact live deliverable description that slipped through the old marker list.
_HDBR = "HDBR_T2604_BCBH"
_HDBR_DESC = (
    "File đầu ra sau khi thu thập và xử lý dữ liệu từ hệ thống nội bộ FPT Shop "
    "kỳ T2604 (tháng 04/2026). Định dạng Excel (.xlsx)."
)
_BI = "Hệ thống BI FPT Shop – FAF001"


class TestIsGeneratedSource:
    """The structured ``role`` is authoritative; the phrase scan is the fallback."""

    def test_role_output_is_generated(self):
        assert _is_generated_source({"name": "x", "role": "output"}) is True
        assert _is_generated_source({"name": "x", "role": "OUTPUT"}) is True

    def test_role_input_is_not(self):
        assert _is_generated_source({"name": "x", "role": "input"}) is False

    def test_missing_role_no_marker_defaults_to_input(self):
        assert _is_generated_source(
            {"name": "Báo cáo bán hàng", "description": "dữ liệu giao dịch bán hàng kỳ này"}
        ) is False

    def test_live_bug_caught_by_forward_output_marker_role_absent(self):
        # role omitted (legacy analysis / model that didn't set it) — the forward-output
        # phrase "đầu ra sau khi" / "file đầu ra" fires. This is THE live bug source.
        assert _is_generated_source(
            {"name": _HDBR, "type": "file", "description": _HDBR_DESC}
        ) is True

    @pytest.mark.parametrize("description", [
        "File đầu ra của quá trình đối soát BI ↔ CQT",
        "Kết quả đầu ra của việc tổng hợp số liệu bán hàng",
    ])
    def test_forward_output_markers_positive(self, description):
        assert _is_generated_source({"name": "x", "description": description}) is True

    @pytest.mark.parametrize("name,description", [
        # Adversarially-verified REAL inputs that must NOT be excluded — the bare
        # "đầu ra" / "kết quả" / "xuất ra" tokens recur in legitimate input names.
        ("Báo cáo đầu ra kỳ trước", "Báo cáo đầu ra kỳ kế toán trước, dùng đối chiếu"),
        ("Thuế GTGT đầu ra kỳ trước", "Số thuế GTGT đầu ra kỳ trước"),
        ("Hóa đơn được tạo trên cổng CQT", "Hóa đơn được tạo trên cổng CQT, tải về để đối soát"),
        ("File kết quả kinh doanh kỳ trước", "File kết quả kinh doanh kỳ trước (đầu vào so sánh)"),
        ("File xuất ra từ hệ thống POS", "File xuất ra từ hệ thống POS để nạp vào quy trình"),
        # Senior-review Pass 1: the standalone "file đầu ra" marker was REJECTED for
        # false-matching these prior-output-reused-as-input sources.
        ("File đầu ra của hệ thống ERP cũ", "File đầu ra của hệ thống ERP cũ, dùng làm baseline so sánh"),
        ("Danh sách file đầu ra cần đối chiếu", "Danh sách file đầu ra cần đối chiếu từ kỳ trước"),
    ])
    def test_real_inputs_not_falsely_excluded(self, name, description):
        assert _is_generated_source({"name": name, "description": description}) is False


class TestStripOutputDeliverableInputs:
    """Cross-path safety net — covers the LLM path that declared the output as input."""

    def _analysis(self, hdbr_role="output"):
        hdbr = {"name": _HDBR, "type": "file", "description": _HDBR_DESC}
        if hdbr_role is not None:
            hdbr["role"] = hdbr_role
        return {"data_sources": [
            {"name": _BI, "type": "web_application", "role": "input"},
            hdbr,
        ]}

    def test_excludes_bogus_worker_that_only_consumed_the_output(self):
        out_slug = _slug(_HDBR, "input")
        specs = [{
            "skill_id": "worker_004",
            "inputs": [{"name": out_slug, "type": "file[]", "source": "user"}],
            "operations": [{"id": "op_0_transform", "kind": "transform", "input_ref": out_slug}],
        }]
        kept = _strip_output_deliverable_inputs(specs, self._analysis())
        # only input + only op consumed the output → op cascade-dropped → worker MARKED
        # for the rejected bucket (surfaced, not silently dropped).
        assert len(kept) == 1
        assert kept[0]["operations"] == []
        assert kept[0].get("_excluded_reason")
        assert all(i["name"] != out_slug for i in kept[0]["inputs"])

    def test_merge_mixed_list_prunes_and_keeps_real_operand(self):
        # P1 regression: a merge over [real, output] must keep the real operand, not
        # leave a dangling ref that validate_skill_spec would reject (whole worker killed).
        in_slug, out_slug = _slug(_BI, "input"), _slug(_HDBR, "input")
        specs = [{
            "skill_id": "worker_merge",
            "inputs": [{"name": in_slug, "type": "table"}, {"name": out_slug, "type": "file[]"}],
            "operations": [{"id": "op0", "kind": "merge", "input_ref": [in_slug, out_slug],
                            "params": {"mode": "concat", "expected_parts": 2}}],
        }]
        kept = _strip_output_deliverable_inputs(specs, self._analysis())
        assert len(kept) == 1 and not kept[0].get("_excluded_reason")
        op = kept[0]["operations"][0]
        assert op["input_ref"] == in_slug                 # single survivor unwrapped to scalar
        assert op["params"]["expected_parts"] == 1        # recomputed
        assert [i["name"] for i in kept[0]["inputs"]] == [in_slug]

    def test_reconcile_dropped_side_drops_op_and_cascades(self):
        # P1 regression: reconcile operands live in params.left_ref/right_ref, not
        # input_ref. A dropped side can't be reconciled → op dropped + downstream cascade.
        in_slug, out_slug = _slug(_BI, "input"), _slug(_HDBR, "input")
        specs = [{
            "skill_id": "worker_recon",
            "inputs": [{"name": in_slug, "type": "table"}, {"name": out_slug, "type": "file[]"}],
            "operations": [
                {"id": "op0", "kind": "reconcile",
                 "params": {"left_ref": in_slug, "right_ref": out_slug, "key": "id"}},
                {"id": "op1", "kind": "report", "input_ref": "op0.output"},
            ],
        }]
        kept = _strip_output_deliverable_inputs(specs, self._analysis())
        assert len(kept) == 1
        assert kept[0]["operations"] == []          # reconcile dropped, report cascade-dropped
        assert kept[0].get("_excluded_reason")

    def test_list_input_ref_with_dead_op_link_is_repaired(self):
        # Re-review P1: a surviving op's LIST input_ref must not keep a ".output" link
        # to a cascade-killed op (a dangling ref would get the whole worker rejected).
        in_slug, out_slug = _slug(_BI, "input"), _slug(_HDBR, "input")
        specs = [{
            "skill_id": "worker_cascade_list",
            "inputs": [{"name": in_slug, "type": "table"}, {"name": out_slug, "type": "file[]"}],
            "operations": [
                {"id": "op_clean", "kind": "transform", "input_ref": out_slug,
                 "params": {"rules": [{"type": "drop_rows", "predicate": "expr: x == None"}]}},
                {"id": "op_merge", "kind": "merge", "input_ref": [in_slug, "op_clean.output"],
                 "params": {"mode": "concat", "expected_parts": 2}},
                {"id": "op_rep", "kind": "report", "input_ref": "op_merge.output", "params": {"format": "xlsx"}},
            ],
        }]
        kept = _strip_output_deliverable_inputs(specs, self._analysis())
        assert len(kept) == 1 and not kept[0].get("_excluded_reason")
        op_ids = [o["id"] for o in kept[0]["operations"]]
        assert "op_clean" not in op_ids                  # consumed only the output → killed
        merge = next(o for o in kept[0]["operations"] if o["id"] == "op_merge")
        assert merge["input_ref"] == in_slug             # dead-op link pruned, unwrapped
        assert "op_rep" in op_ids                        # downstream of the live merge survives

    def test_merge_all_operands_dropped_excludes_worker(self):
        # Re-review P2: a merge whose list prunes to EMPTY must not survive as input_ref:[]
        # (a "merge of nothing"); it is killed and the zero-op worker excluded.
        a_slug, b_slug = _slug(_HDBR, "input"), _slug("Bảng tổng hợp đầu ra của quá trình", "input")
        analysis = {"data_sources": [
            {"name": _HDBR, "type": "file", "description": _HDBR_DESC, "role": "output"},
            {"name": "Bảng tổng hợp đầu ra của quá trình", "type": "file", "role": "output"},
        ]}
        specs = [{
            "skill_id": "worker_merge_all_out",
            "inputs": [{"name": a_slug, "type": "file[]"}, {"name": b_slug, "type": "file[]"}],
            "operations": [{"id": "op0", "kind": "merge", "input_ref": [a_slug, b_slug],
                            "params": {"mode": "concat", "expected_parts": 2}}],
        }]
        kept = _strip_output_deliverable_inputs(specs, analysis)
        assert len(kept) == 1
        assert kept[0]["operations"] == []
        assert kept[0].get("_excluded_reason")

    def test_slug_divergence_match(self):
        # P1: LLM declared the input under a NON-slugged name — match on slug(name) too.
        specs = [{
            "skill_id": "a",
            "inputs": [{"name": "HDBR_T2604_BCBH", "type": "file[]"}],
            "operations": [{"id": "op0", "kind": "transform", "input_ref": "HDBR_T2604_BCBH"}],
        }]
        kept = _strip_output_deliverable_inputs(specs, self._analysis())
        assert kept[0]["inputs"] == []

    def test_nameless_output_does_not_sweep_input_named_input(self):
        # P2: a name-less output source slugs to the bare "input" fallback — it must NOT
        # sweep a real input literally named "input".
        analysis = {"data_sources": [
            {"name": "  ", "role": "output"},
            {"name": "Doanh số bán hàng", "role": "input"},
        ]}
        specs = [{"skill_id": "a", "inputs": [{"name": "input", "type": "table"}],
                  "operations": [{"id": "op0", "kind": "transform", "input_ref": "input"}]}]
        kept = _strip_output_deliverable_inputs(specs, analysis)
        assert kept is specs  # no usable output slug → untouched
        assert kept[0]["inputs"] == [{"name": "input", "type": "table"}]

    def test_keeps_real_input_drops_only_the_output(self):
        in_slug, out_slug = _slug(_BI, "input"), _slug(_HDBR, "input")
        specs = [{
            "skill_id": "worker_x",
            "inputs": [
                {"name": in_slug, "type": "table", "source": "user"},
                {"name": out_slug, "type": "file[]", "source": "user"},
            ],
            "operations": [
                {"id": "op_0_transform", "kind": "transform", "input_ref": in_slug},
                {"id": "op_1_report", "kind": "report", "input_ref": "op_0_transform.output"},
            ],
        }]
        kept = _strip_output_deliverable_inputs(specs, self._analysis())
        assert len(kept) == 1
        names = [i["name"] for i in kept[0]["inputs"]]
        assert in_slug in names and out_slug not in names
        # ops that did NOT consume the output survive (the real chain is intact)
        assert [o["id"] for o in kept[0]["operations"]] == ["op_0_transform", "op_1_report"]

    def test_marker_only_path_no_role(self):
        # role stripped → the forward-output marker on the description must still flag it
        out_slug = _slug(_HDBR, "input")
        specs = [{
            "skill_id": "worker_004",
            "inputs": [{"name": out_slug, "type": "file[]", "source": "user"}],
            "operations": [{"id": "op0", "kind": "transform", "input_ref": "${%s}" % out_slug}],
        }]
        kept = _strip_output_deliverable_inputs(specs, self._analysis(hdbr_role=None))
        assert len(kept) == 1 and kept[0]["operations"] == [] and kept[0].get("_excluded_reason")

    def test_noop_when_no_output_sources(self):
        analysis = {"data_sources": [{"name": "cqt_files", "type": "file", "role": "input"}]}
        specs = [{"skill_id": "a", "inputs": [{"name": "cqt_files"}], "operations": []}]
        assert _strip_output_deliverable_inputs(specs, analysis) is specs  # untouched


class TestEndToEndMock:
    """Reconstruct the live team and prove the output never reaches the run form."""

    def _live_analysis(self, with_role=True):
        bi = {"name": _BI, "type": "web_application", "access_method": "portal",
              "description": "Đăng nhập bi.fptshop.com.vn tải CSV kỳ T2604"}
        hdbr = {"name": _HDBR, "type": "file", "description": _HDBR_DESC}
        if with_role:
            bi["role"] = "input"
            hdbr["role"] = "output"
        return {
            "domain_detected": "finance", "confidence": 0.9,
            "data_sources": [bi, hdbr],
            "business_rules": [{"id": "BR-01", "condition": "x", "action": "y", "priority": 1}],
            "decision_points": [], "human_gates": [], "summary": "Tổng hợp số liệu BI kỳ T2604",
            "detailed_operations": [
                {"kind": "transform", "description": "làm sạch",
                 "params_sketch": {"rules": [{"type": "drop_rows", "predicate": "expr: id == null"}]}},
            ],
        }

    def test_output_never_an_input_with_role(self):
        out_slug = _slug(_HDBR, "input")
        res = generate_skill_specs(self._live_analysis(with_role=True), mock=True)
        assert res["ok"], res.get("rejected")
        for spec in res["data"]["skill_specs"]:
            assert all(i["name"] != out_slug for i in spec.get("inputs", [])), \
                f"output deliverable leaked into inputs of {spec['skill_id']}"

    def test_output_never_an_input_marker_only(self):
        out_slug = _slug(_HDBR, "input")
        res = generate_skill_specs(self._live_analysis(with_role=False), mock=True)
        assert res["ok"], res.get("rejected")
        for spec in res["data"]["skill_specs"]:
            assert all(i["name"] != out_slug for i in spec.get("inputs", []))


class TestAnalyzerSchemaRole:
    """role is OPTIONAL (back-compat) + enum-constrained."""

    def _validate(self, ds):
        analysis = {
            "domain_detected": "finance", "confidence": 0.9, "data_sources": [ds],
            "business_rules": [], "decision_points": [], "human_gates": [],
            "summary": "s", "detailed_operations": [{"kind": "transform", "description": "d",
                                                  "quote": "đối soát"}],
        }
        ok, _ = validate_output(analysis, ANALYSIS_TOOL_SCHEMA["input_schema"])
        return ok

    def test_role_input_valid(self):
        assert self._validate({"name": "x", "type": "file", "description": "d", "role": "input"})

    def test_role_output_valid(self):
        assert self._validate({"name": "x", "type": "file", "description": "d", "role": "output"})

    def test_role_omitted_valid_backcompat(self):
        assert self._validate({"name": "x", "type": "file", "description": "d"})

    def test_bad_role_enum_rejected(self):
        assert not self._validate({"name": "x", "type": "file", "description": "d", "role": "deliverable"})


class TestMockRoleParity:
    def test_every_mock_source_is_input(self):
        a = mock_analyze(
            "Đối soát giao dịch ví điện tử ALEPAY, đối chiếu sổ cái kế toán Bravo, "
            "xuất báo cáo Excel chi tiết theo kỳ"
        )
        assert a["data_sources"]
        assert all(ds.get("role") == "input" for ds in a["data_sources"])


class TestRefinerRolePreservation:
    """R-03 — a data_source's role survives a refine round-trip + the prompt tells the
    model to re-classify a source the user clarifies is a deliverable."""

    def test_prompt_instructs_role_preservation(self):
        import services.runtime.ai.analysis_refiner as refiner
        prompt = refiner._SYSTEM_PROMPT.lower()
        assert '"role"' in prompt or "role" in prompt
        assert "output" in prompt and "input" in prompt

    def test_role_survives_refine_roundtrip(self, monkeypatch):
        import services.runtime.ai.analysis_refiner as refiner
        from services.runtime.ai.llm_service import LLMResponse

        analysis = {
            "domain_detected": "finance", "confidence": 0.9,
            "data_sources": [
                {"name": "BI FPT", "type": "api", "description": "nguồn BI", "role": "input"},
                {"name": "HDBR output", "type": "file", "description": "file kết quả", "role": "output"},
            ],
            "business_rules": [], "decision_points": [], "human_gates": [], "summary": "s",
        }

        class _Echo:
            def complete_with_tool(self, **kw):
                # The model echoes the analysis back unchanged (opaque data_sources →
                # role passes through). Proves the refiner does not strip role.
                return LLMResponse(text="", model="stub",
                                   usage={"input_tokens": 1, "output_tokens": 1}, latency_ms=1,
                                   tool_input={"analysis": analysis, "reply": "ok"})

        monkeypatch.setattr("services.api.config.llm_mock_enabled", lambda *a, **k: False)
        monkeypatch.setattr(refiner, "LLMService", lambda *a, **k: _Echo())
        res = refiner.refine_analysis(analysis, "giữ nguyên", tenant_id="t1")
        assert res["ok"]
        roles = {d["name"]: d.get("role") for d in res["data"]["analysis"]["data_sources"]}
        assert roles["HDBR output"] == "output" and roles["BI FPT"] == "input"


def test_refine_tool_schema_can_express_role_like_submit_analysis():
    """AD-5 E2E (2026-10-18): the chat lane writes its analysis through
    ``submit_refined_analysis``. Its ``data_sources`` items were a bare ``object``, so the
    model had no ``role`` to set and the deliverable came back as an upload input
    ("chưa có tệp mẫu cho nguồn 'Báo cáo chênh lệch'"). Both analysis writers must share
    ONE item schema. Red when the refiner falls back to an untyped item."""
    from services.runtime.ai.analysis_refiner import _REFINE_TOOL

    refine_item = _REFINE_TOOL["input_schema"]["properties"]["analysis"]["properties"][
        "data_sources"]["items"]
    analyze_item = ANALYSIS_TOOL_SCHEMA["input_schema"]["properties"]["data_sources"]["items"]
    assert refine_item is analyze_item
    assert refine_item["properties"]["role"]["enum"] == ["input", "output"]
