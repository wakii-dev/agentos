"""Tests for the per-skill operation synthesizer (spec: skill-spec-detail-and-io
R-01/R-06). All deterministic, mock=True, no network.

Covers skill_type-aware mock synthesis, merge-only-on-file-input, the keep_rows
filter carrying source_br, that every op has a description, that every produced
chain is schema-valid, and the explicit needs_detail fallback.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import operation_synthesizer as osyn
from services.runtime.ai.operation_synthesizer import (
    BROWSER_ACCESS_METHOD,
    OPS_TOOL,
    _mock_synthesize,
    _needs_detail_op,
    _normalize_fetch_ops,
    _probe_valid,
    is_pending_recording,
    synthesize_operations,
)
from services.runtime.specs.validator import validate_skill_spec


def _synth(**kw):
    """Call synthesize_operations in mock mode with sensible defaults."""
    params = dict(
        skill_name="A",
        mission=kw.pop("mission", ""),
        business_rules=kw.pop("business_rules", []),
        data_sources=kw.pop("data_sources", []),
        inputs=kw.pop("inputs", [{"name": "input", "type": "table"}]),
        outputs=kw.pop("outputs", [{"name": "out", "type": "table"}]),
    )
    params.update(kw)
    params.setdefault("mock", True)
    return synthesize_operations(**params)


def _probe_spec(ops: list[dict], inputs: list[dict]) -> dict:
    return {
        "skill_id": "p",
        "name": "p",
        "skill_type": "transform",
        "version": 1,
        "inputs": inputs,
        "outputs": [{"name": "out", "type": "table"}],
        "operations": ops,
    }


# ── transform: merge chain ──────────────────────────────────────────────────
def test_transform_file_input_merges_with_expected_parts():
    inputs = [{"name": "cqt", "type": "file"}]
    ops = _synth(
        mission="Đối soát: lọc theo ký hiệu hóa đơn",
        business_rules=[{"id": "BR-05"}],
        data_sources=[{"name": "cqt", "expected_parts": 6}],
        inputs=inputs,
        skill_type="transform",
    )

    # first op is a merge of 6 parts, concat mode
    first = ops[0]
    assert first["kind"] == "merge"
    assert first["params"]["expected_parts"] == 6
    assert first["params"]["mode"] == "concat"

    # chain contains transform ops
    kinds = [o["kind"] for o in ops]
    assert "transform" in kinds

    # NO synthetic keep_rows filter — a no-op "expr: True" predicate that LOOKS like a
    # business filter is a misleading placeholder; real filters come from the LLM/edit
    # path with a real predicate, never invented by the deterministic synthesizer.
    keep_ops = [
        o
        for o in ops
        if o["kind"] == "transform"
        and any(r.get("type") == "keep_rows" for r in o["params"]["rules"])
    ]
    assert keep_ops == []


def test_transform_expected_parts_omitted_when_no_count():
    ops = _synth(
        mission="gộp file",
        inputs=[{"name": "f", "type": "file"}],
        data_sources=[],  # no expected_parts/file_count/parts → count unknown
        skill_type="transform",
    )
    assert ops[0]["kind"] == "merge"
    # Unknown count → expected_parts is OMITTED (not a fabricated 1), and the
    # description does not claim "Gộp 1 file".
    assert "expected_parts" not in ops[0]["params"]
    assert "1 file" not in ops[0]["description"]


# ── transform: no file input → no merge ─────────────────────────────────────
def test_transform_table_input_has_no_merge():
    ops = _synth(
        mission="làm sạch bảng",
        inputs=[{"name": "tbl", "type": "table"}],
        skill_type="transform",
    )
    assert all(o["kind"] != "merge" for o in ops)
    assert ops[0]["kind"] == "transform"


def test_transform_without_filter_mission_has_no_keep_rows():
    ops = _synth(
        mission="chỉ làm sạch dữ liệu",  # no lọc/filter/nhóm/thuộc keyword
        inputs=[{"name": "tbl", "type": "table"}],
        business_rules=[{"id": "BR-09"}],
        skill_type="transform",
    )
    keep = [
        o
        for o in ops
        if o["kind"] == "transform"
        and any(r.get("type") == "keep_rows" for r in o["params"]["rules"])
    ]
    assert keep == []


# ── single-op skill_types ────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "skill_type,expected_kind",
    [
        ("fetch", "fetch"),
        ("form_upload", "fetch"),
        ("upload", "fetch"),
        ("detect", "detect"),
        ("report", "report"),
        ("aggregate", "aggregate"),
        # NOTE: reconcile is intentionally NOT here — it needs TWO inputs. A
        # single-input reconcile is a degenerate self-compare (always green) and is
        # now rejected by the validator, so the synthesizer falls back to an explicit
        # needs_detail op. The two-input reconcile case is covered by
        # test_reconcile_two_inputs_get_distinct_refs / test_reconcile_op_has_key_and_refs.
    ],
)
def test_single_op_skill_types(skill_type, expected_kind):
    ops = _synth(
        mission="đối soát giao dịch",
        business_rules=[{"id": "BR-01"}],
        inputs=[{"name": "src", "type": "table"}],
        skill_type=skill_type,
    )
    assert len(ops) == 1
    assert ops[0]["kind"] == expected_kind


def test_report_op_format_is_xlsx():
    ops = _synth(inputs=[{"name": "src", "type": "table"}], skill_type="report")
    assert ops[0]["params"]["format"] == "xlsx"


def test_reconcile_op_has_key_and_refs():
    # A reconcile needs TWO distinct inputs (a single-input reconcile would compare a
    # source to itself and is rejected by the validator → needs_detail fallback).
    ops = _synth(
        inputs=[{"name": "bi", "type": "table"}, {"name": "cqt", "type": "table"}],
        skill_type="reconcile",
    )
    p = ops[0]["params"]
    assert ops[0]["kind"] == "reconcile"
    assert p["key"] == ["id"]
    assert "left_ref" in p and "right_ref" in p
    assert p["left_ref"] != p["right_ref"]


def test_reconcile_two_inputs_get_distinct_refs():
    # Two sources (BI + CQT) → reconcile compares them, NOT a source against itself.
    ops = _synth(
        inputs=[{"name": "bi_table", "type": "table"},
                {"name": "cqt_table", "type": "table"}],
        skill_type="reconcile",
    )
    p = ops[0]["params"]
    assert p["left_ref"] == "bi_table"
    assert p["right_ref"] == "cqt_table"
    assert p["left_ref"] != p["right_ref"]


def test_single_input_reconcile_falls_back_to_needs_detail():
    # A reconcile with ONE input would set left_ref == right_ref (a source compared
    # to itself, always green) — the validator now rejects that, so synthesis emits
    # the explicit needs_detail marker instead of a silent-green self-reconcile.
    ops = _synth(inputs=[{"name": "only_one", "type": "table"}], skill_type="reconcile")
    assert len(ops) == 1
    assert ops[0]["id"] == "op_needs_detail"
    assert ops[0]["description"].startswith("⚠")


def test_transform_multi_source_merges_all_inputs():
    # Several declared sources → a leading merge concatenates ALL of them.
    ops = _synth(
        inputs=[{"name": "src_a", "type": "table"},
                {"name": "src_b", "type": "table"}],
        skill_type="transform",
    )
    assert ops[0]["kind"] == "merge"
    assert ops[0]["input_ref"] == ["src_a", "src_b"]
    assert ops[0]["params"]["expected_parts"] == 2


def test_aggregate_op_has_group_by_and_aggregations():
    ops = _synth(inputs=[{"name": "src", "type": "table"}], skill_type="aggregate")
    p = ops[0]["params"]
    assert p["group_by"]
    assert p["aggregations"]


# ── every op has a description ──────────────────────────────────────────────
@pytest.mark.parametrize(
    "skill_type,inputs",
    [
        ("transform", [{"name": "f", "type": "file"}]),
        ("transform", [{"name": "tbl", "type": "table"}]),
        ("fetch", [{"name": "src", "type": "table"}]),
        ("detect", [{"name": "src", "type": "table"}]),
        ("report", [{"name": "src", "type": "table"}]),
        ("reconcile", [{"name": "src", "type": "table"}]),
        ("aggregate", [{"name": "src", "type": "table"}]),
    ],
)
def test_every_op_has_truthy_description(skill_type, inputs):
    ops = _synth(
        mission="đối soát: lọc theo ký hiệu",
        business_rules=[{"id": "BR-01"}],
        data_sources=[{"name": "src", "expected_parts": 3}],
        inputs=inputs,
        skill_type=skill_type,
    )
    assert ops, "no operations produced"
    for o in ops:
        assert o.get("description"), f"op {o.get('id')} has empty description"
        assert "source_br" in o


# ── every produced chain validates against the skill spec schema ────────────
@pytest.mark.parametrize(
    "skill_type,inputs",
    [
        ("transform", [{"name": "f", "type": "file"}]),
        ("transform", [{"name": "tbl", "type": "table"}]),
        ("fetch", [{"name": "src", "type": "table"}]),
        ("detect", [{"name": "src", "type": "table"}]),
        ("report", [{"name": "src", "type": "table"}]),
        ("reconcile", [{"name": "src", "type": "table"}]),
        ("aggregate", [{"name": "src", "type": "table"}]),
    ],
)
def test_produced_chains_validate(skill_type, inputs):
    ops = _synth(
        mission="đối soát: lọc theo nhóm",
        business_rules=[{"id": "BR-02"}],
        data_sources=[{"name": "src", "file_count": 4}],
        inputs=inputs,
        skill_type=skill_type,
    )
    result = validate_skill_spec(_probe_spec(ops, inputs))
    assert result.ok, [str(e) for e in result.errors]


def test_probe_valid_helper_agrees():
    inputs = [{"name": "f", "type": "file"}]
    ops = _mock_synthesize("transform", "lọc theo ký hiệu", [{"id": "BR-1"}],
                           [{"expected_parts": 2}], inputs)
    assert _probe_valid(ops, inputs, [{"name": "out", "type": "table"}]) is True


# ── needs_detail fallback ───────────────────────────────────────────────────
def test_needs_detail_fallback_when_probe_invalid(monkeypatch):
    monkeypatch.setattr(osyn, "_probe_valid", lambda *a, **k: False)
    ops = _synth(
        mission="lọc theo ký hiệu",
        inputs=[{"name": "f", "type": "file"}],
        data_sources=[{"name": "f", "expected_parts": 6}],
        skill_type="transform",
    )
    assert len(ops) == 1
    assert ops[0]["id"] == "op_needs_detail"
    assert ops[0]["description"].startswith("⚠")


def test_needs_detail_op_shape():
    op = _needs_detail_op([{"name": "x", "type": "table"}])
    assert op["id"] == "op_needs_detail"
    assert op["kind"] == "detect"
    assert op["description"].startswith("⚠")
    assert op["input_ref"] == "x"


# ── exported tool schema ────────────────────────────────────────────────────
def test_ops_tool_schema_shape():
    assert OPS_TOOL["name"] == "submit_operations"
    assert "operations" in OPS_TOOL["input_schema"]["properties"]
    assert OPS_TOOL["input_schema"]["required"] == ["operations"]


# ── browser/portal fetch → valid recording+browser_recording shape (T1) ──────
def _fetch_op(ops):
    fetches = [o for o in ops if o["kind"] == "fetch"]
    assert fetches, f"no fetch op in {ops}"
    return fetches[0]


def _assert_browser_recording(op, *, skill_id=None):
    """The op must be the schema-valid replay shape with the needs-teaching sentinel."""
    p = op["params"]
    assert p["source"] == "recording", p
    assert p["access_method"] == BROWSER_ACCESS_METHOD, p
    assert p.get("recording_id"), p
    assert is_pending_recording(p["recording_id"]), p
    assert "action" not in p and "file_pattern" not in p, p
    if skill_id:
        assert p["recording_id"] == f"rec_pending_{skill_id}"


def test_download_via_browser_mission_yields_valid_recording_fetch():
    # The headline T1 case: a "download a file via the browser" mission must produce a
    # fetch op that PASSES validate_skill_spec with source=recording +
    # access_method=browser_recording + a pending (needs-teaching) recording_id —
    # never source:'browser'.
    inputs = [{"name": "portal", "type": "table"}]
    ops = _synth(
        mission="Đăng nhập cổng đối tác và tải xuống file báo cáo qua trình duyệt",
        inputs=inputs,
        skill_type="fetch",
        skill_id="an_tai_xuat",
    )
    op = _fetch_op(ops)
    _assert_browser_recording(op, skill_id="an_tai_xuat")
    # And it actually validates as a full skill spec.
    result = validate_skill_spec(_probe_spec(ops, inputs))
    assert result.ok, [str(e) for e in result.errors]


def test_browser_fetch_marks_skill_needs_teaching():
    # "Needs teaching" convention: a pending sentinel recording_id (rec_pending_*) lives
    # in the fetch op params — distinct from a real taught recording — so the builder
    # surfaces "Cần dạy" rather than treating the skill as already taught.
    ops = _synth(
        mission="tải dữ liệu từ portal web",
        inputs=[{"name": "src", "type": "table"}],
        skill_type="fetch",
        skill_id="dl1",
    )
    op = _fetch_op(ops)
    assert is_pending_recording(op["params"]["recording_id"])


def test_data_source_access_method_browser_triggers_recording_shape():
    # Even with a neutral mission, a data_source declaring access_method=portal/web_ui
    # forces the browser-recording shape.
    for am in ("browser", "portal", "web_ui", "browser_recording"):
        ops = _synth(
            mission="thu thập dữ liệu",  # no browser keyword
            inputs=[{"name": "src", "type": "table"}],
            data_sources=[{"name": "src", "access_method": am}],
            skill_type="fetch",
            skill_id="ds1",
        )
        _assert_browser_recording(_fetch_op(ops))


def test_plain_upload_fetch_stays_upload():
    # No browser/portal/download signal → an ordinary uploaded-file fetch (source=upload),
    # NOT the recording shape (we don't force everyone to teach a recording).
    ops = _synth(
        mission="nạp file người dùng tải lên",
        inputs=[{"name": "src", "type": "table"}],
        skill_type="fetch",
        skill_id="up1",
    )
    op = _fetch_op(ops)
    assert op["params"]["source"] == "upload"
    assert "recording_id" not in op["params"]


# ── R-4 repair: the EXACT error the user hit (source:'browser') → buildable ──
def test_repair_source_browser_with_unknown_params():
    # The exact invalid op the LLM invented: source:'browser' + action/file_pattern.
    # Repair must map it to the valid recording+browser_recording shape and STRIP the
    # unknown params (additionalProperties:false) — never a raw schema dump.
    bad = [{
        "id": "op_0_fetch", "kind": "fetch", "input_ref": "portal",
        "params": {"source": "browser", "action": "download", "file_pattern": "*.xlsx"},
        "description": "tải file", "source_br": [],
    }]
    repaired = _normalize_fetch_ops(bad, skill_id="x", mission="download via browser",
                                    data_sources=None)
    op = _fetch_op(repaired)
    _assert_browser_recording(op, skill_id="x")
    # It now validates as a full skill spec (the user's error becomes buildable).
    inputs = [{"name": "portal", "type": "table"}]
    result = validate_skill_spec(_probe_spec(repaired, inputs))
    assert result.ok, [str(e) for e in result.errors]


def test_repair_recording_without_recording_id_gets_sentinel():
    # source=recording but no recording_id (schema would reject) → inject the pending
    # sentinel, keeping it valid + flagged needs-teaching.
    bad = [{"id": "op_0_fetch", "kind": "fetch", "input_ref": "src",
            "params": {"source": "recording", "access_method": "browser_recording"},
            "description": "x", "source_br": []}]
    repaired = _normalize_fetch_ops(bad, skill_id="y")
    op = _fetch_op(repaired)
    assert is_pending_recording(op["params"]["recording_id"])
    assert validate_skill_spec(_probe_spec(repaired, [{"name": "src", "type": "table"}])).ok


def test_repair_preserves_real_recording_id():
    # An already-valid recording with a REAL recording_id must be left intact (a taught
    # skill — not pending — must not be downgraded to the sentinel).
    good = [{"id": "op_0_fetch", "kind": "fetch", "input_ref": "src",
             "params": {"source": "recording", "recording_id": "competitor_export_2026_06"},
             "description": "x", "source_br": []}]
    repaired = _normalize_fetch_ops(good, skill_id="z")
    op = _fetch_op(repaired)
    assert op["params"]["recording_id"] == "competitor_export_2026_06"
    assert not is_pending_recording(op["params"]["recording_id"])


def test_repair_unknown_source_no_browser_signal_falls_back_to_upload():
    # An out-of-enum source ('weird') with NO browser keyword/data-source → the safe
    # upload default (a user-provided file), not a forced recording-teach step.
    bad = [{"id": "op_0", "kind": "fetch", "input_ref": "src",
            "params": {"source": "weird", "action": "x"},
            "description": "x", "source_br": []}]
    repaired = _normalize_fetch_ops(bad, skill_id="z", mission="làm sạch dữ liệu", data_sources=None)
    assert repaired[0]["params"] == {"source": "upload"}


def test_repair_keeps_valid_upload_and_api_unchanged():
    ops = [
        {"id": "op_u", "kind": "fetch", "input_ref": "src",
         "params": {"source": "upload"}, "description": "x", "source_br": []},
        {"id": "op_a", "kind": "fetch", "input_ref": "src",
         "params": {"source": "api", "url": "https://x/api"}, "description": "x", "source_br": []},
    ]
    repaired = _normalize_fetch_ops(ops, skill_id="z")
    assert repaired[0]["params"] == {"source": "upload"}
    assert repaired[1]["params"] == {"source": "api", "url": "https://x/api"}


def test_repair_strips_unknown_params_on_valid_source():
    # Even a valid source must not carry forbidden keys.
    bad = [{"id": "op_0", "kind": "fetch", "input_ref": "src",
            "params": {"source": "upload", "action": "x", "file_pattern": "*.csv"},
            "description": "x", "source_br": []}]
    repaired = _normalize_fetch_ops(bad, skill_id="z")
    assert repaired[0]["params"] == {"source": "upload"}


def test_repair_is_noop_for_non_fetch_ops():
    ops = [{"id": "op_t", "kind": "transform", "input_ref": "src",
            "params": {"rules": [{"type": "dedupe"}]}, "description": "x", "source_br": []}]
    assert _normalize_fetch_ops(ops, skill_id="z") == ops


def test_synthesize_repairs_browser_source_end_to_end(monkeypatch):
    # Full path: a non-mock LLM returns the invalid source:'browser' op; synthesize_operations
    # must repair it LOCALLY (no re-prompt needed) and return a valid chain.
    monkeypatch.setattr(osyn, "_llm_call",
                        lambda *a, **k: [{"id": "op_0_fetch", "kind": "fetch", "input_ref": "portal",
                                          "params": {"source": "browser", "action": "download"},
                                          "description": "tải", "source_br": []}])
    inputs = [{"name": "portal", "type": "table"}]
    ops = synthesize_operations(
        "An Tải", "tải file qua trình duyệt", [], [], inputs,
        [{"name": "out", "type": "table"}], skill_type="fetch", skill_id="an_tai", mock=False,
    )
    _assert_browser_recording(_fetch_op(ops), skill_id="an_tai")
    assert validate_skill_spec(_probe_spec(ops, inputs)).ok


def test_pending_recording_helper():
    assert is_pending_recording("rec_pending_abc")
    assert not is_pending_recording("competitor_export_2026_06")
    assert not is_pending_recording("")
    assert not is_pending_recording(None)
