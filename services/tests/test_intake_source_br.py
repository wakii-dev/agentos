"""Rule-attribution propagation: the intake lane must trace the analyzer's op-attributed
business rules onto the built specs so the deterministic rule-coverage DRIFT gate does not
false-block activate.

Both composer lanes now attribute rules the SAME way: the classic lane inline in
``team_compose`` (``detailed_op_for_kind``), the intake lane via the shared
``work_chain.attach_op_source_br`` wired into ``build_from_mapped``. Regression cover for
the session ts_8418f74c732f false-block (BUSINESS_RULE_UNCOVERED on a team whose ops DID
implement the rules — the intake ``transforms`` shape simply carried no ``source_br``).
"""
from __future__ import annotations

from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai.intake_mapper import map_intake
from services.runtime.ai.intake_schema import make_empty
from services.runtime.ai.rule_coverage import evaluate_rule_coverage

TENANT = "fptshop"


def _spec_of(step: dict) -> dict:
    return (step.get("config") or {}).get("skill_spec") or {}


def _filter_intake() -> dict:
    intake = make_empty()
    intake["goal"] = "lọc đơn hàng từ shop"
    intake["sources"] = [
        {"name": "File đầu vào", "kind": "file", "auth": "none", "role": "input",
         "match": "*.xlsx", "description": "Dữ liệu đơn hàng."},
    ]
    intake["transforms"] = [
        {"op": "filter",
         "params": {"column": "Đơn hàng từ Shop", "predicate": "== có"},
         "description": "Giữ lại các dòng có 'Đơn hàng từ Shop' == 'có'."},
    ]
    intake["output"] = [{"name": "Kết quả", "format": "xlsx", "description": "Đã lọc."}]
    return intake


def _analysis() -> dict:
    # Intent SoT attributing BR-01/BR-02 to the transform op — coherent with the intake.
    return {
        "business_rules": [
            {"id": "BR-01", "condition": "Đơn hàng từ Shop == có", "action": "giữ lại"},
            {"id": "BR-02", "condition": "Đơn hàng từ Shop != có", "action": "loại bỏ"},
        ],
        "detailed_operations": [
            {"kind": "transform", "source_br": ["BR-01", "BR-02"],
             "description": "Lọc theo cột Đơn hàng từ Shop."},
            {"kind": "report", "source_br": ["BR-01"], "description": "Xuất kết quả đã lọc."},
        ],
    }


def test_intake_lane_inherits_source_br_and_coverage_is_covered():
    """REVERT-FIX DETECTOR: without ``attach_op_source_br`` the built ops carry NO
    ``source_br`` → evaluate_rule_coverage reports {BR-01, BR-02} uncovered (the exact
    ts_8418f74c732f false-block)."""
    intake, analysis = _filter_intake(), _analysis()
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Lọc shop", analysis=analysis)
    assert res["ok"] is True, res.get("issues")

    specs = [_spec_of(s) for s in res["definition"]["steps"] if _spec_of(s)]
    transform_ops = [
        op for spec in specs for op in spec.get("operations") or []
        if op.get("kind") == "transform"
    ]
    assert transform_ops, "expected a built transform op"
    assert set(transform_ops[0].get("source_br") or []) == {"BR-01", "BR-02"}

    coverage = evaluate_rule_coverage(analysis, specs)
    assert coverage["status"] == "covered", coverage
    assert coverage["uncovered"] == []


def test_intake_lane_without_analysis_stamps_nothing():
    """No ``analysis`` ⇒ no attribution stamped (backward-compatible: existing callers'
    deterministic build path stays byte-identical)."""
    intake = _filter_intake()
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="No analysis")
    assert res["ok"] is True, res.get("issues")
    for step in res["definition"]["steps"]:
        for op in _spec_of(step).get("operations") or []:
            assert not op.get("source_br"), "no source_br without analysis"


def test_extract_inherits_direct_extract_rule_attribution():
    intake = make_empty()
    intake.update({
        "goal": "Trích trường từ văn bản",
        "sources": [{"name": "Văn bản", "kind": "api", "auth": "none", "role": "input",
                     "content_kind": "document", "description": "URL văn bản"}],
        "transforms": [{"op": "extract", "from_ref": "Văn bản",
                        "params": {"fields": [{"name": "Ngày hiệu lực", "type": "date",
                                                "instruction": "Ngày bắt đầu áp dụng"}]},
                        "description": "Trích ngày hiệu lực"}],
    })
    analysis = {
        "business_rules": [{"id": "BR-01", "condition": "Có văn bản",
                            "action": "Trích ngày hiệu lực"}],
        "detailed_operations": [{"kind": "extract", "source_br": ["BR-01"],
                                 "description": "Trích ngày hiệu lực"}],
    }
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    result = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Trích", analysis=analysis)
    assert result["ok"] is True, result.get("issues")
    specs = [_spec_of(step) for step in result["definition"]["steps"] if _spec_of(step)]
    extract_op = next(op for spec in specs for op in spec.get("operations") or []
                      if op.get("kind") == "extract")
    assert extract_op["source_br"] == ["BR-01"]
    assert evaluate_rule_coverage(analysis, specs)["status"] == "covered"


def test_legacy_detect_report_attribution_matches_extract_fields_not_fallback_rules():
    analysis = {
        "business_rules": [
            {"id": "BR-FIELD", "condition": "phân tích văn bản",
             "action": "Trích xuất Ngày có hiệu lực"},
            {"id": "BR-MANUAL", "condition": "không tìm thấy",
             "action": "chuyển xử lý thủ công"},
        ],
        "detailed_operations": [
            {"kind": "detect", "source_br": ["BR-FIELD", "BR-MANUAL"],
             "description": "Legacy field detection"},
            {"kind": "report", "source_br": ["BR-FIELD", "BR-MANUAL"],
             "description": "Legacy structured output"},
        ],
    }
    from services.runtime.ai.work_chain import source_br_for_op

    op = {"kind": "extract", "params": {"fields": [{
        "name": "ngay_co_hieu_luc", "label": "Ngày có hiệu lực",
        "type": "date", "instruction": "Ngày áp dụng",
    }]}}
    assert source_br_for_op(op, analysis) == ["BR-FIELD"]


# --- Vocabulary-gap regression (session ts_0143e03537ce) -----------------------------
# A user-edited reconciliation chain builds ops as run-time PRIMITIVES
# (``derive_column``/``aggregate``/``transform``-drop) whose ``kind`` differs from the
# analyzer SKETCH vocabulary (``transform``/``detect``). Kind-direct match alone leaves
# BR001/BR002/BR003/BR006 uncovered though the ops DO implement them → false-block.
# Column-grounded semantic attribution must close the gap WITHOUT hiding a real gap.


def _recon_analysis() -> dict:
    return {
        "business_rules": [
            {"id": "BR001", "condition": "CHENH_LECH = 0", "action": "Loại bỏ record"},
            {"id": "BR002", "condition": "CHENH_LECH < 0", "action": "KET_QUA = 'HT âm'"},
            {"id": "BR003", "condition": "CHENH_LECH > 0", "action": "KET_QUA = 'Báo có'"},
            {"id": "BR006", "condition": "mọi record", "action": "Tính CHENH_LECH"},
        ],
        "detailed_operations": [
            {"kind": "transform", "source_br": ["BR006"],
             "description": "Tính cột CHENH_LECH = SP_AMOUNT - CT_AMOUNT"},
            {"kind": "detect", "source_br": ["BR001"],
             "description": "Loại bỏ các record có CHENH_LECH = 0"},
            {"kind": "transform", "source_br": ["BR002", "BR003"],
             "description": "Tạo cột KET_QUA dựa trên giá trị CHENH_LECH"},
        ],
    }


def _recon_specs() -> list[dict]:
    # Built ops in the real run-time primitive shape (derivations[].as, rules[].conditions).
    return [
        {"name": "An A", "operations": [
            {"kind": "derive_column", "params": {"derivations": [{"as": "CHENH_LECH",
                                                                  "kind": "sub"}]}}]},
        {"name": "An B", "operations": [
            {"kind": "derive_column", "params": {"derivations": [{"as": "KET_QUA",
                                                                  "expr": "..."}]}}]},
        {"name": "An C", "operations": [
            {"kind": "transform", "params": {"rules": [{"type": "drop_rows", "conditions": [
                {"column": "CHENH_LECH", "op": "==", "value": "0"}]}]}}]},
    ]


def test_vocabulary_gap_coverage_is_covered_for_user_edited_chain():
    """THE REPORTED BUG (ts_0143e03537ce): a user-edited reconciliation chain built as
    ``derive_column`` + drop-``transform`` primitives — whose ``kind`` is absent from the
    analyzer sketch vocabulary — was false-blocked BUSINESS_RULE_UNCOVERED although every
    op implements its rule. Column-grounded attribution must make it covered."""
    analysis = _recon_analysis()
    coverage = evaluate_rule_coverage(analysis, _recon_specs())
    assert coverage["status"] == "covered", coverage
    assert coverage["uncovered"] == []
    assert set(coverage["covered"]) == {"BR001", "BR002", "BR003", "BR006"}


def test_derive_column_inherits_rule_of_the_column_it_creates():
    """The fix mechanism: a ``derive_column`` op (a run-time PRIMITIVE kind, not an
    analyzer sketch kind) inherits the rule of the sketch that creates the column it
    produces — closing the primitive↔sketch vocabulary gap that left it with no
    ``source_br`` before."""
    from services.runtime.ai.work_chain import source_br_for_op

    analysis = _recon_analysis()
    op = {"kind": "derive_column", "params": {"derivations": [{"as": "CHENH_LECH"}]}}
    assert "BR006" in source_br_for_op(op, analysis)


def test_attribution_is_grounded_not_blanket():
    """A ``derive_column`` producing a column NO rule names attributes NOTHING — the match
    is grounded on the column the op acts on, never a blanket pass."""
    from services.runtime.ai.work_chain import source_br_for_op

    analysis = _recon_analysis()
    op = {"kind": "derive_column", "params": {"derivations": [{"as": "FOO_UNRELATED"}]}}
    assert source_br_for_op(op, analysis) == []


def test_drop_rows_removal_column_attributes_removal_rule():
    """A drop-rows ``transform`` whose condition filters on CHENH_LECH attributes the
    detect/removal rule (BR001) via its filtered column."""
    from services.runtime.ai.work_chain import source_br_for_op

    analysis = _recon_analysis()
    drop_op = {"kind": "transform", "params": {"rules": [{"type": "drop_rows", "conditions": [
        {"column": "CHENH_LECH", "op": "==", "value": "0"}]}]}}
    assert "BR001" in source_br_for_op(drop_op, analysis)


def test_keep_rows_removal_column_attributes_removal_rule():
    """A KEEP-rows filter (keep where CHENH_LECH != 0) implements the SAME removal rule as a
    drop-rows (drop where == 0) — session ts_0143e03537ce shape. The removal probe must gate
    on the presence of row conditions, not the drop/keep verb, or BR001 is left uncovered."""
    from services.runtime.ai.work_chain import source_br_for_op

    analysis = _recon_analysis()
    keep_op = {"kind": "transform", "params": {"rules": [{"type": "keep_rows", "match": "all",
        "conditions": [{"column": "CHENH_LECH", "op": "!=", "value": "0"}]}]}}
    assert "BR001" in source_br_for_op(keep_op, analysis)
