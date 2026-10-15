"""Tests for LLM worker-edit via whole-spec re-proposal — Wave 1 backend.

Covers ``propose_spec_edit`` (spec: llm-worker-edit-spec-reproposal R-01/R-03/R-05).
Deterministic: always ``mock=True`` (no network, no real LLM).
"""
from __future__ import annotations

import copy
import json

from services.runtime.ai.spec_edit_proposer import propose_spec_edit

# A VALID base spec — fetch op carries the required recording_id.
SPEC = {
    "skill_id": "an_khang_001",
    "name": "An Khang",
    "skill_type": "fetch",
    "version": 1,
    "mission": "Tải dữ liệu CQT.",
    "inputs": [{"name": "src", "type": "string"}],
    "outputs": [{"name": "cqt_raw", "type": "table"}],
    "operations": [
        {"id": "op_fetch", "kind": "fetch",
         "params": {"source": "recording", "recording_id": "rec_x"}}
    ],
    "provenance": {"generated_by": "spec_generator", "confidence": 0.82},
}


def test_proposed_path():
    """A plain, representable instruction → status=proposed with a validated spec."""
    result = propose_spec_edit(SPEC, "Thêm ghi chú kiểm tra dữ liệu sau khi tải.", mock=True)

    assert result["status"] == "proposed"
    assert result["proposed_spec"] is not None
    # R-05: identity preserved.
    assert result["proposed_spec"]["skill_id"] == "an_khang_001"
    # Mission was actually changed (annotation appended).
    assert result["proposed_spec"]["mission"] != SPEC["mission"]
    assert "[chỉnh qua chat]" in result["proposed_spec"]["mission"]
    # Validation passed (fail-closed gate) → no validation errors.
    assert result["validation_errors"] == []
    assert result["change_summary"]
    # Input spec untouched (deep-copied, not mutated).
    assert SPEC["mission"] == "Tải dữ liệu CQT."


def test_decompose_path():
    """Wave 3: splitting into separate per-entity workers → status=decompose with N
    validated, entity-bound specs (the original is replaced at approve)."""
    instruction = "Tách thành nhiều kỹ năng riêng cho HCM HNI DAG, mỗi kỹ năng một entity."
    result = propose_spec_edit(SPEC, instruction, mock=True)

    assert result["status"] == "decompose"
    assert result["remove_skill_id"] == "an_khang_001"
    assert result["entities"] == ["HCM", "HNI", "DAG"]
    specs = result["proposed_specs"]
    assert [s["skill_id"] for s in specs] == ["an_khang_001_hcm", "an_khang_001_hni", "an_khang_001_dag"]
    for s, ent in zip(specs, ["HCM", "HNI", "DAG"]):
        assert s["provenance"]["bound_entity"] == ent
        assert s["provenance"]["decomposed_from"] == "an_khang_001"
        assert s["version"] == 1
        assert "iteration" not in s
    assert result["validation_errors"] == []


def test_not_applicable_passthrough(monkeypatch):
    """The not_applicable FeedbackState (genuinely unsupported ask) is passed through
    with its reason + suggestion intact."""
    import services.runtime.ai.spec_edit_proposer as mod
    monkeypatch.setattr(mod, "_mock_propose", lambda spec, instr: {
        "status": "not_applicable", "change_summary": "x",
        "not_applicable_reason": "unsupported", "suggestion": "try X",
    })
    result = propose_spec_edit(SPEC, "do something impossible", mock=True)
    assert result["status"] == "not_applicable"
    assert result["proposed_spec"] is None
    assert result["suggestion"] == "try X"
    assert result["validation_errors"] == []


def test_iteration_proposed():
    """Wave 2: looping ONE worker over entities IS supported → proposed with an
    `iteration` block (the An Khang case is no longer a dead-end)."""
    instruction = "Cho An Khang lặp qua 3 entity HCM HNI DAG, mỗi entity một session, xuất 6 file."
    result = propose_spec_edit(SPEC, instruction, mock=True)

    assert result["status"] == "proposed", result
    spec = result["proposed_spec"]
    assert spec is not None
    it = spec["iteration"]
    assert it["over"] == ["HCM", "HNI", "DAG"]
    assert it["as"] == "entity"
    assert it["bind_session_by"] == "entity"
    # Still valid + identity preserved + ops not duplicated.
    assert result["validation_errors"] == []
    assert spec["skill_id"] == "an_khang_001"
    assert len(spec["operations"]) == len(SPEC["operations"])


def test_fail_closed_invalid_proposed_spec():
    """A re-proposed spec that fails validate_skill_spec → status=error, no spec.

    Simplest trigger: the current spec's fetch op is missing recording_id, so the
    re-proposed (mission-changed) spec is structurally invalid and the authoritative
    server-side gate rejects it (defense-in-depth, fail-closed).
    """
    bad_spec = copy.deepcopy(SPEC)
    bad_spec["operations"][0]["params"].pop("recording_id")

    result = propose_spec_edit(bad_spec, "Thêm ghi chú kiểm tra.", mock=True)

    assert result["status"] == "error"
    assert result["proposed_spec"] is None
    assert result["validation_errors"]
    # The error must reference the actual schema violation, not be a generic stub.
    assert any("recording_id" in e for e in result["validation_errors"])


def test_identity_preserved_regardless_of_proposal():
    """skill_id stays stable across the edit (R-05), even though mock can't re-key it."""
    result = propose_spec_edit(SPEC, "Cập nhật mô tả nhiệm vụ chút.", mock=True)

    assert result["status"] == "proposed"
    assert result["proposed_spec"]["skill_id"] == SPEC["skill_id"]
    # Version is server-owned — pinned to current here, bumped only at /approve.
    assert result["proposed_spec"]["version"] == SPEC["version"]


def test_provenance_lineage_fully_preserved():
    """R-05: the edit must not silently drop server-owned provenance lineage.

    Even if the model omits provenance entirely (the mock does), generated_by +
    confidence from the ORIGINAL spec must survive into the proposed spec.
    """
    result = propose_spec_edit(SPEC, "Cập nhật mô tả nhiệm vụ chút.", mock=True)

    assert result["status"] == "proposed"
    prov = result["proposed_spec"]["provenance"]
    assert prov["generated_by"] == "spec_generator"
    assert prov["confidence"] == 0.82


def test_decompose_dedupes_and_disambiguates_worker_ids():
    """Two near-duplicate entity codes ('HCM-1' & 'HCM_1' both tokenize to 'hcm_1')
    must still yield UNIQUE schema-valid worker_ids; exact duplicates collapse to one.
    Guards the skill_id==node.id==card.id invariant against spec/graph desync."""
    from services.runtime.ai.spec_edit_proposer import _build_decomposed_specs
    specs, errors = _build_decomposed_specs(SPEC, ["HCM-1", "HCM_1", "HCM-1"])
    assert errors == []
    ids = [s["skill_id"] for s in specs]
    # "HCM-1" appears twice → collapses; "HCM-1" and "HCM_1" collide on token → suffixed.
    assert ids == ["an_khang_001_hcm_1", "an_khang_001_hcm_1_2"]
    assert len(ids) == len(set(ids))  # unique
    # Each id is schema-valid (^[a-z][a-z0-9_]*$ enforced by validate_skill_spec passing).
    assert specs[0]["provenance"]["bound_entity"] == "HCM-1"
    assert specs[1]["provenance"]["bound_entity"] == "HCM_1"


def test_decompose_drops_blank_entities():
    """Blank/whitespace entities are dropped (no worker with an empty bound_entity)."""
    from services.runtime.ai.spec_edit_proposer import _build_decomposed_specs
    specs, errors = _build_decomposed_specs(SPEC, ["HCM", "  ", "HNI"])
    assert errors == []
    assert [s["provenance"]["bound_entity"] for s in specs] == ["HCM", "HNI"]


def test_repair_retry_fixes_invalid_spec(monkeypatch):
    """A model spec that fails validation (extra op param) is repaired in one pass:
    the repair output is re-validated and, if clean, used → status=proposed."""
    import services.runtime.ai.spec_edit_proposer as mod
    monkeypatch.setenv("LLM_MOCK", "0")
    bad = copy.deepcopy(SPEC)
    bad["operations"][0]["params"]["description"] = "junk"  # additionalProperties:false → invalid
    fixed = copy.deepcopy(SPEC)
    fixed["mission"] = "đã sửa"
    monkeypatch.setattr(mod, "_llm_propose",
                        lambda *a, **k: {"status": "proposed", "change_summary": "x", "revised_spec": bad})
    monkeypatch.setattr(mod, "_llm_repair", lambda *a, **k: fixed)
    result = propose_spec_edit(SPEC, "đổi gì đó", llm=object(), mock=False)
    assert result["status"] == "proposed", result
    assert "description" not in result["proposed_spec"]["operations"][0]["params"]
    assert result["proposed_spec"]["mission"] == "đã sửa"


def test_repair_still_invalid_fails_closed(monkeypatch):
    """If repair can't fix it, fail-closed with the validator errors (never a bad spec)."""
    import services.runtime.ai.spec_edit_proposer as mod
    monkeypatch.setenv("LLM_MOCK", "0")
    bad = copy.deepcopy(SPEC)
    bad["operations"][0]["params"]["description"] = "junk"
    monkeypatch.setattr(mod, "_llm_propose",
                        lambda *a, **k: {"status": "proposed", "change_summary": "x", "revised_spec": bad})
    monkeypatch.setattr(mod, "_llm_repair", lambda *a, **k: None)  # repair gives up
    result = propose_spec_edit(SPEC, "đổi gì đó", llm=object(), mock=False)
    assert result["status"] == "error"
    assert result["proposed_spec"] is None
    assert result["validation_errors"]


def _assert_strict_safe(tool: dict):
    """Anthropic rejects strict tools whose nested objects don't set
    additionalProperties:false. We keep `revised_spec`/`skill_specs` loose, so the
    tools must NOT enable strict (else the live API 400s → LLM_UNAVAILABLE)."""
    def _open_objects(node) -> bool:
        if isinstance(node, dict):
            if node.get("type") == "object" and "additionalProperties" not in node:
                return True
            return any(_open_objects(v) for v in node.values())
        if isinstance(node, list):
            return any(_open_objects(v) for v in node)
        return False
    if tool.get("strict"):
        assert not _open_objects(tool.get("input_schema", {})), \
            f"tool {tool.get('name')!r} sets strict but has open nested objects → Anthropic 400"


def test_tool_schemas_strict_safe():
    """Regression: the forced-tool schemas must not 400 the live Anthropic API."""
    from services.runtime.ai.spec_edit_proposer import SPEC_EDIT_TOOL
    from services.runtime.ai.spec_generator import SPEC_TOOL_SCHEMA
    _assert_strict_safe(SPEC_EDIT_TOOL)
    _assert_strict_safe(SPEC_TOOL_SCHEMA)


def test_resynthesize_enriches_skeleton_operations():
    """Open-Q1: 'sinh lại chi tiết operations' rebuilds a thin spec's ops into a detailed,
    described chain (identity preserved) so an already-built team can be upgraded in place."""
    skeleton = {
        "skill_id": "worker_03_transform_cqt", "name": "An Minh", "skill_type": "transform",
        "version": 2, "mission": "Đọc CQT, làm sạch, lọc theo ký hiệu, chuẩn hóa.",
        "inputs": [{"name": "cqt", "type": "file[]", "source": "user"}],
        "outputs": [{"name": "cqt_clean", "type": "table"}],
        "operations": [{"id": "op_0_transform", "kind": "transform", "params": {"rules": [{"type": "dedupe"}]}}],
        "acceptance_criteria": [{"id": "AC-1", "kind": "custom", "expect": "x", "source_br": ["BR-05"]}],
    }
    analysis = {"business_rules": [{"id": "BR-05"}],
                "data_sources": [{"name": "CQT", "type": "file", "expected_parts": 6}]}
    result = propose_spec_edit(skeleton, "sinh lại chi tiết operations", mock=True, analysis=analysis)
    assert result["status"] == "proposed", result
    ops = result["proposed_spec"]["operations"]
    assert len(ops) > 1                                   # enriched beyond the lone dedupe
    assert ops[0]["kind"] == "merge"                     # multi-file → leading merge
    assert ops[0]["params"]["expected_parts"] == 6
    assert all(o.get("description") for o in ops)        # every op described
    assert result["proposed_spec"]["skill_id"] == "worker_03_transform_cqt"  # identity preserved


def test_resynth_hint_not_triggered_by_normal_edit():
    """A normal edit instruction must NOT be mistaken for a re-synthesis."""
    from services.runtime.ai.spec_edit_proposer import _is_resynth
    assert _is_resynth("sinh lại chi tiết operations") is True
    assert _is_resynth("đổi nhiệm vụ thành tải file") is False


def test_llm_propose_restores_all_echoed_fields_not_just_revised_spec(monkeypatch):
    """Regression (the live «NAME_5» leak): a masked sentinel the model echoes into
    change_summary must be RESTORED (unredact applied to the whole output), not only
    to revised_spec."""
    import re
    import services.runtime.ai.spec_edit_proposer as mod
    from services.runtime.ai.llm_service import LLMResponse

    class StubEcho:
        def complete_with_tool(self, **kw):
            m = re.search(r"«[A-Z]+_\d+»", kw["user_prompt"])  # echo a real map token
            tok = m.group(0) if m else "«NAME_404»"
            return LLMResponse(text="", model="stub", usage={}, latency_ms=1,
                tool_input={"status": "proposed", "change_summary": f"Chỉnh cho {tok}",
                            "revised_spec": {**copy.deepcopy(SPEC), "mission": "x"}})

    out = mod._llm_propose(SPEC, "Đối soát hóa đơn cho Nguyễn Văn An", "t1", "vi", StubEcho())
    # No masked sentinel may survive in ANY field of the returned dict.
    assert "«" not in json.dumps(out, ensure_ascii=False), out


def test_llm_propose_gates_unrestorable_leftover_token(monkeypatch):
    """If the model paraphrases a token so unredact can't resolve it, fail-closed —
    the sentinel must NEVER reach a persisted spec / the user."""
    import services.runtime.ai.spec_edit_proposer as mod
    from services.runtime.ai.llm_service import LLMResponse

    class StubLeak:
        def complete_with_tool(self, **kw):
            return LLMResponse(text="", model="stub", usage={}, latency_ms=1,
                tool_input={"status": "proposed", "change_summary": "Thêm bước cho «NAME_9»",
                            "revised_spec": copy.deepcopy(SPEC)})

    out = mod._llm_propose(SPEC, "đổi gì đó vô hại", "t1", "vi", StubLeak())
    assert out["status"] == "error", out
    assert any("NAME_9" in e for e in out.get("validation_errors", [])), out
