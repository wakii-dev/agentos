"""Tests for ``services.runtime.ai.intake_builder`` (spec teams-new-intake-mapping-layer
R-01 deterministic builder, R-04 validate gate, R-09 IntakeSpec SoT).

Covers, per the task brief:
  * THE example() intake (tax-recon: portal+file → join→group→filter → report) builds
    a CONTRACT-VALID WorkflowDefinition (the build runs contract_validate internally;
    a green build ⇒ no build-hard issue) — end-to-end through map_intake → build.
  * A PORTAL source yields a ``fetch`` op (browser-recording replay) + a DECLARED
    login session — NOT an upload; the recording starts as the pending sentinel.
  * A FILE source binds as a run-form UPLOAD on a WIRED ingest skill (R-02 option b),
    surfaced to the definition's top-level ``inputs`` — NO orphan node (every node has
    an incoming or outgoing edge), and its run-upload resolves correctly (NOT mis-wired
    to the portal output by the sole-dependency heuristic).
  * An intake whose CONFIRMED mapping references a GENUINELY UNBUILT op REFUSES with a
    clear issue (map-or-refuse) — NO fake op is emitted, no crash (R-07). (derive/pivot
    are now BUILT — the example's derive maps to the derive_column op end-to-end.)
  * BACK-COMPAT / DETERMINISM — same (intake, mapped) ⇒ byte-identical definition.
  * FAIL-CLOSED GATE — a build that would produce a build-hard contract issue
    (a join with no join_key → MISSING_OP_PARAM / GRAPH_INVALID) returns
    {ok: False, issues:[...]} and NEVER raises (R-04).

All deterministic, no I/O — runs identically in mock and live CI.
"""
from __future__ import annotations

import copy
import json

import pytest

from services.runtime.ai.contract_validator import (
    CODE_MISSING_OP_PARAM,
    contract_validate,
)
from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai.intake_mapper import map_intake
from services.runtime.ai.intake_schema import example, make_empty, validate_intake
from services.runtime.ai.spec_workflow import derive_required_sessions

TENANT = "fptshop"
NAME = "Đối soát hóa đơn"


# ── helpers ──────────────────────────────────────────────────────────────────────


def _build_example():
    """Build the tax-recon example end-to-end (extract→map→build), confirming all
    buildable mappings. With derive/pivot now BUILT, the example's derive step maps
    to the ``derive_column`` op and is emitted as a real node (đối-soát end-to-end)."""
    intake = example()
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name=NAME)
    return intake, mapped, res


def _steps_by_id(definition: dict) -> dict[str, dict]:
    return {s["id"]: s for s in definition["steps"]}


def _spec_of(step: dict) -> dict:
    return (step.get("config") or {}).get("skill_spec") or {}


def _stable(definition: dict) -> str:
    return json.dumps(definition, sort_keys=True, ensure_ascii=False)


# ── 1. The example intake builds a contract-valid WorkflowDefinition ──────────────


def test_example_builds_contract_valid_definition():
    _, _, res = _build_example()
    assert res["ok"] is True, res.get("issues")
    definition = res["definition"]

    # A real, runnable WorkflowDefinition shape.
    assert definition["name"] == NAME
    assert isinstance(definition["steps"], list) and definition["steps"]
    assert definition["id"]  # a non-empty workflow id

    # The build already ran contract_validate (build-hard issues → GRAPH_INVALID →
    # ok:False). Re-assert the FULL contract is green (no orphan / unresolved ref /
    # missing op param / undeclared session) with the team's own declared sessions.
    sessions = [s for s in derive_required_sessions(definition) if not s.get("pending")]
    assert contract_validate(definition, required_sessions=sessions) == []


def test_example_decomposes_into_the_expected_skill_chain():
    _, _, res = _build_example()
    steps = _steps_by_id(res["definition"])

    # portal-fetch + file-ingest + join + group + derive + filter + report. With
    # derive now built (derive_column), the FULL đối-soát chain is emitted.
    assert "cong_bi" in steps                  # portal fetch skill
    assert "file_cqt" in steps                 # file ingest skill
    assert "transform_0_join" in steps         # join → merge
    assert "transform_1_group" in steps        # group → aggregate
    assert "transform_2_derive" in steps       # derive → derive_column
    assert "transform_3_filter" in steps       # filter → transform
    assert "report_output" in steps            # output → report


def test_derive_op_wired_with_derivations_from_intake_params():
    _, _, res = _build_example()
    op = _spec_of(_steps_by_id(res["definition"])["transform_2_derive"])["operations"][0]
    assert op["kind"] == "derive_column"
    # The golden example now uses the STRUCTURED no-expression derive shape (the taught +
    # buildable form, P1-D parity) over the SPACED grouped SUM columns — _normalize_derivations
    # composes it to a col["…"] - col["…"] expr the engine accepts (a bare spaced name would be
    # a SyntaxError). The derive_column op carries the composed canonical derivations.
    assert op["params"]["derivations"] == [
        {"as": "CL", "expr": 'num(col["sum_Tiền chưa VAT"]) - num(col["sum_Tiền VAT"])',
         "_vec": {"op": "-", "left": "sum_Tiền chưa VAT", "right": "sum_Tiền VAT"}}
    ]


def test_join_op_wired_with_join_key_and_both_inputs():
    _, _, res = _build_example()
    join = _steps_by_id(res["definition"])["transform_0_join"]
    op = _spec_of(join)["operations"][0]

    assert op["kind"] == "merge"
    assert op["params"]["mode"] == "join"
    assert op["params"]["join_key"] == ["Số HĐ", "Ký hiệu"]  # join_key from intake params
    assert op["params"]["join_how"] == "outer"
    # The join consumes BOTH source producers (portal output + ingest output) — its
    # input_ref is the 2-element list, and each wired input resolves by convention.
    assert op["input_ref"] == ["cong_bi_data", "file_cqt_data"]
    assert join["inputs"]["cong_bi_data"] == "${cong_bi_data}"
    assert join["inputs"]["file_cqt_data"] == "${file_cqt_data}"


def test_group_op_wired_with_group_by_and_aggregations():
    _, _, res = _build_example()
    op = _spec_of(_steps_by_id(res["definition"])["transform_1_group"])["operations"][0]
    assert op["kind"] == "aggregate"
    assert op["params"]["group_by"] == ["Ngày", "Ký hiệu", "Số HĐ"]
    # The intake's agg map {col: func} normalized to the op's {field,func,as} list.
    aggs = op["params"]["aggregations"]
    assert {a["field"] for a in aggs} == {"Tiền chưa VAT", "Tiền VAT"}
    assert all(a["func"] == "sum" and a["as"] for a in aggs)


def test_filter_op_wired_as_keep_rows_conditions():
    _, _, res = _build_example()
    op = _spec_of(_steps_by_id(res["definition"])["transform_3_filter"])["operations"][0]
    assert op["kind"] == "transform"
    # Depth-2 (Q3): the STRUCTURED {mode, match, conditions[]} filter STORES its
    # conditions as the run-time representation the executor evaluates natively — NOT a
    # derived predicate string. The example's "chỉ giữ dòng lệch" filter on the mapped
    # discrepancy column (CL).
    assert op["params"]["rules"] == [
        {"type": "keep_rows", "conditions": [{"column": "CL", "op": "!=", "value": "0"}], "match": "all"}
    ]


def test_guided_filter_composes_column_into_full_predicate():
    """Phase 6 guided FilterPicker shape — `{column, predicate: "<cmp> <value>"}` —
    is COMPOSED into the full expression the expr engine evaluates. Without this the
    column choice is silently dropped and the bare comparator crashes at run."""
    from services.runtime.ai._intake_build_parts import _filter_rules

    # comparator + numeric value → bare number, column prefixed.
    assert _filter_rules({"column": "CL", "predicate": "!= 0"}) == [
        {"type": "keep_rows", "predicate": "CL != 0"}
    ]
    # comparator + text value → single-quoted (the accountant typed plain text).
    assert _filter_rules({"column": "Trang_thai", "predicate": "== Hủy"}) == [
        {"type": "keep_rows", "predicate": "Trang_thai == 'Hủy'"}
    ]
    # contains → the engine's `in` form (value always quoted).
    assert _filter_rules({"column": "Ten", "predicate": "contains FPT"}) == [
        {"type": "keep_rows", "predicate": "'FPT' in Ten"}
    ]
    # a FULL predicate (expr: escape or column-embedded) passes through UNCHANGED.
    assert _filter_rules({"column": "CL", "predicate": "expr: CL != 0"}) == [
        {"type": "keep_rows", "predicate": "expr: CL != 0"}
    ]
    assert _filter_rules({"predicate": "CL != 0"}) == [
        {"type": "keep_rows", "predicate": "CL != 0"}
    ]


def test_reconcile_accepts_schema_vocabulary_left_right():
    """The IntakeSchema (and the FE ReconcilePicker) say `left`/`right`; the op wants
    `left_ref`/`right_ref`. The builder must alias them (like on→join_key) so a picker
    fill is never a silent no-op that leaves MISSING_OP_PARAM unresolved."""
    from services.runtime.ai._intake_build_parts import _build_transform_op

    op, issue = _build_transform_op(
        "op_rec", "reconcile",
        {"left": "bi_data", "right": "cqt_data", "key": ["So_HD"]},
        input_refs=["bi_data"],
    )
    assert issue is None
    assert op["params"]["left_ref"] == "bi_data"
    assert op["params"]["right_ref"] == "cqt_data"
    assert op["params"]["key"] == ["So_HD"]
    # The explicit *_ref spelling still WINS over the alias when both are present.
    op2, _ = _build_transform_op(
        "op_rec", "reconcile",
        {"left_ref": "a", "left": "b", "right_ref": "c", "right": "d", "key": ["k"]},
        input_refs=[],
    )
    assert op2["params"]["left_ref"] == "a" and op2["params"]["right_ref"] == "c"


# ── 2. A portal source → a fetch op + a declared session (NOT an upload) ──────────


def test_portal_source_yields_fetch_op_and_declared_session():
    _, _, res = _build_example()
    definition = res["definition"]
    portal = _steps_by_id(definition)["cong_bi"]
    spec = _spec_of(portal)

    # A fetch skill (recording replay), NOT a form_upload.
    assert spec["skill_type"] == "fetch"
    assert spec["inputs"] == []  # a source root has no upstream input
    fetch_ops = [o for o in spec["operations"] if o["kind"] == "fetch"]
    assert len(fetch_ops) == 1
    params = fetch_ops[0]["params"]
    assert params["source"] == "recording"
    assert params["access_method"] == "browser_recording"
    # The recording starts as the not-yet-taught sentinel (honest "Cần dạy").
    assert params["recording_id"].startswith("rec_pending")

    # The login session is DECLARED — derive_required_sessions surfaces it as a
    # browser_replay requirement (pending until taught), so the contract gate's
    # UNDECLARED_SESSION never trips for the eventual real replay.
    sessions = derive_required_sessions(definition)
    portal_sessions = [s for s in sessions if s.get("skill_id") == "cong_bi"]
    assert len(portal_sessions) == 1
    assert portal_sessions[0]["kind"] == "browser_replay"
    assert portal_sessions[0]["pending"] is True


def test_portal_source_is_not_modeled_as_an_upload():
    _, _, res = _build_example()
    portal = _steps_by_id(res["definition"])["cong_bi"]
    spec = _spec_of(portal)
    # No upload input field, no upload op — a portal is a fetch, never an upload.
    assert all(i.get("source") != "upload" for i in spec.get("inputs", []))
    assert not any(o.get("params", {}).get("source") == "upload" for o in spec["operations"])


# ── 3. A file source binds as a run-form upload on a WIRED node (NO orphan) ────────


def test_file_source_binds_as_run_input_not_orphan_node():
    _, _, res = _build_example()
    definition = res["definition"]
    steps = _steps_by_id(definition)

    # The file source is a WIRED ingest skill (R-02 option b): bound input + wired
    # output — NOT a standalone receiver. Its upload surfaces on the run form.
    ingest = steps["file_cqt"]
    spec = _spec_of(ingest)
    assert spec["skill_type"] == "form_upload"
    upload_inputs = [i for i in spec["inputs"] if i.get("source") == "upload"]
    assert len(upload_inputs) == 1
    upload_name = upload_inputs[0]["name"]

    # The upload is surfaced to the definition's top-level run inputs (the run form),
    # carrying the source's glob as ``accept`` so the FileDrop filters extensions.
    run_inputs = {i["name"]: i for i in definition["inputs"]}
    assert upload_name in run_inputs
    assert run_inputs[upload_name]["accept"] == "*.xlsx"

    # NO orphan node: every node has at least one incident edge (the R-02 invariant —
    # zero-in AND zero-out is forbidden).
    edges = definition["edges"]
    touched = {e["source"] for e in edges} | {e["target"] for e in edges}
    for node in definition["nodes"]:
        assert node["id"] in touched, f"node {node['id']} is an orphan (no edge)"

    # The ingest node feeds the join (wired output), and the upload value is NOT
    # mis-bound to the portal output (the sole-dependency-heuristic trap).
    assert {"source": "file_cqt", "target": "transform_0_join"} in edges
    join = steps["transform_0_join"]
    assert join["inputs"]["file_cqt_data"] == "${file_cqt_data}"  # not ${cong_bi_data}


def test_folder_source_binds_as_file_array_upload():
    intake = make_empty()
    intake["goal"] = "Gộp nhiều file trong thư mục"
    intake["sources"] = [
        {"name": "Thư mục CQT", "kind": "folder", "auth": "none", "match": "*.xlsx",
         "role": "input", "description": "Thư mục chứa nhiều file CQT."},
    ]
    intake["transforms"] = [
        {"op": "merge", "params": {"mode": "concat"}, "description": "Gộp các phần."},
    ]
    intake["output"] = [{"name": "Tổng hợp", "format": "xlsx", "description": "Hợp nhất."}]
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Gộp thư mục")
    assert res["ok"] is True, res.get("issues")
    run_inputs = res["definition"]["inputs"]
    folder_upload = next(i for i in run_inputs if i["name"].endswith("_upload"))
    # A folder is a file[] (a glob of like-shaped parts).
    assert folder_upload["type"] == "file[]"
    assert folder_upload["accept"] == "*.xlsx"


# ── 4. An unbuilt op refuses with an issue — NO fake op (R-07) ─────────────────────


def test_confirmed_unbuilt_op_refuses_without_fake_op():
    # A CONFIRMED (unknown=False) transform entry that references a GENUINELY UNBUILT
    # op ('teleport' — the registry has no such op). The mapper would normally route
    # this to unmapped[], but the builder is the SECOND fail-closed gate: a confirmed
    # unbuilt op must REFUSE, never emit a fake transform op. (derive/pivot are now
    # BUILT, so an unbuilt verb is the right way to exercise this gate.)
    intake = make_empty()
    intake["goal"] = "phép không dựng được"
    intake["sources"] = [
        {"name": "File A", "kind": "file", "auth": "none", "role": "input", "description": "a"},
    ]
    intake["transforms"] = [{"op": "teleport", "params": {}, "description": "Dịch chuyển."}]
    intake["output"] = [{"name": "R", "format": "xlsx", "description": "r"}]
    forced_mapped = {
        "mapped": [
            {"element_ref": "sources[0]", "primitive_kind": "source", "primitive": "upload",
             "confidence": 0.9, "rationale": "x", "unknown": False},
            # The user CONFIRMED a verb the engine cannot build (unknown=False).
            {"element_ref": "transforms[0]", "primitive_kind": "transform", "primitive": "",
             "confidence": 0.9, "rationale": "x", "unknown": False},
        ],
        "unmapped": [],
        "readiness": {"ok": True, "issues": []},
    }
    res = build_from_mapped(intake, forced_mapped, tenant_id=TENANT, name="Unbuilt test")
    assert res["ok"] is False
    assert "definition" not in res
    assert res["issues"] and any("teleport" in i for i in res["issues"])


def test_derive_in_example_now_builds_as_derive_column():
    # With derive built, the example's derive (transforms[2]) is mapped buildable and
    # emitted as a real derive_column op — no longer skipped, no longer in unmapped[].
    _, mapped, res = _build_example()
    assert res["ok"] is True
    assert not any(u.get("needs_capability") == "derive_column" for u in mapped["unmapped"])
    # Exactly one derive_column op is emitted, with the intake's derivation.
    derive_ops = [
        op
        for step in res["definition"]["steps"]
        for op in _spec_of(step).get("operations", [])
        if op.get("kind") == "derive_column"
    ]
    assert len(derive_ops) == 1
    # The golden derive now uses the structured no-expression form over the SPACED grouped
    # SUM columns (P1-D parity), composed to a col["…"] expr the engine accepts.
    assert derive_ops[0]["params"]["derivations"] == [
        {"as": "CL", "expr": 'num(col["sum_Tiền chưa VAT"]) - num(col["sum_Tiền VAT"])',
         "_vec": {"op": "-", "left": "sum_Tiền chưa VAT", "right": "sum_Tiền VAT"}}
    ]


# ── 5. Back-compat / determinism — same input ⇒ same definition ───────────────────


def test_deterministic_same_input_same_definition():
    a = build_from_mapped(example(), map_intake(example(), tenant_id=TENANT).as_dict(),
                          tenant_id=TENANT, name=NAME)
    b = build_from_mapped(example(), map_intake(example(), tenant_id=TENANT).as_dict(),
                          tenant_id=TENANT, name=NAME)
    assert a["ok"] and b["ok"]
    assert _stable(a["definition"]) == _stable(b["definition"])


def test_build_does_not_mutate_its_inputs():
    intake = example()
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    intake_before = copy.deepcopy(intake)
    mapped_before = copy.deepcopy(mapped)
    build_from_mapped(intake, mapped, tenant_id=TENANT, name=NAME)
    assert intake == intake_before
    assert mapped == mapped_before


# ── 5b. CHAIN-WIRING (ISSUE A): [join, derive, filter] → report consumes the TERMINAL ─


def _two_source_intake(transforms: list[dict]) -> dict:
    """Two file sources + a transform chain + one output — the minimal đối-soát shape
    for exercising the Pass-2 chain loop / Pass-3 report wiring."""
    intake = make_empty()
    intake["goal"] = "đối soát hai nguồn"
    intake["sources"] = [
        {"name": "BI", "kind": "file", "auth": "none", "role": "input",
         "match": "*.xlsx", "description": "Dữ liệu BI."},
        {"name": "CQT", "kind": "file", "auth": "none", "role": "input",
         "match": "*.xlsx", "description": "Dữ liệu CQT."},
    ]
    intake["transforms"] = transforms
    intake["output"] = [{"name": "Chênh lệch", "format": "xlsx", "description": "Lệch."}]
    return intake


def _join_derive_filter_intake() -> dict:
    return _two_source_intake([
        {"op": "join", "params": {"on": ["So_HD"], "how": "outer"},
         "description": "Ghép BI và CQT theo số HĐ."},
        {"op": "derive", "params": {"field": "CL", "expr": "Tien_BI - Tien_CQT"},
         "description": "Tính chênh lệch."},
        {"op": "filter", "params": {"column": "CL", "predicate": "!= 0"},
         "description": "Lọc dòng lệch."},
    ])


def test_join_derive_filter_chain_report_consumes_terminal_filter():
    # ISSUE A root case: a [join, derive, filter] chain MUST build all 3 transform steps
    # AND the report MUST consume the TERMINAL filter's output — NOT the derive (the
    # reported defect, where the filter was absent and the report consumed derive, so the
    # result was unfiltered, keeping CL=0 rows). Every confirmed buildable transform is a
    # real wired step; the report's input is transform_2_filter's output.
    intake = _join_derive_filter_intake()
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Đối soát chuỗi")
    assert res["ok"] is True, res.get("issues")
    steps = _steps_by_id(res["definition"])

    # All THREE transforms present as real wired steps — none silently dropped.
    assert "transform_0_join" in steps
    assert "transform_1_derive" in steps
    assert "transform_2_filter" in steps

    # The report consumes the TERMINAL (filter) output, never the non-terminal derive.
    report = steps["report_output"]
    report_op = _spec_of(report)["operations"][0]
    assert report_op["input_ref"] == "transform_2_filter_out"
    # Data input is exactly the terminal output; the only other key is the optional
    # fetch-receipt pass-through that spec_workflow adds to every single-dep step.
    assert report["inputs"] == {
        "transform_2_filter_out": "${transform_2_filter_out}",
        "_fetch_receipt": "${transform_2_filter.fetch_receipt?}",
    }

    # The edge into the report comes from the filter node, and the filter is fed by derive
    # (the chain is linear + topologically coherent: join → derive → filter → report).
    edges = res["definition"]["edges"]
    assert {"source": "transform_2_filter", "target": "report_output"} in edges
    assert {"source": "transform_1_derive", "target": "transform_2_filter"} in edges
    assert {"source": "transform_0_join", "target": "transform_1_derive"} in edges
    # The report is NOT fed by the derive (the exact reported mis-wire).
    assert {"source": "transform_1_derive", "target": "report_output"} not in edges


def test_join_derive_filter_chain_filter_op_present_and_non_empty():
    # The TERMINAL filter op must be a real keep_rows op with NON-EMPTY rules composed
    # from the {column, predicate} shape — not an empty/no-op filter (which would keep
    # every row, leaving the result unfiltered).
    intake = _join_derive_filter_intake()
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Đối soát filter")
    assert res["ok"] is True, res.get("issues")
    filter_op = _spec_of(_steps_by_id(res["definition"])["transform_2_filter"])["operations"][0]
    assert filter_op["kind"] == "transform"
    rules = filter_op["params"]["rules"]
    assert rules, "filter rules must be non-empty (never a no-op keep-all filter)"
    # The {column: 'CL', predicate: '!= 0'} composed into the full discrepancy predicate.
    assert rules == [{"type": "keep_rows", "predicate": "CL != 0"}]


def test_chain_terminal_advances_past_every_transform():
    # Each ADDED transform must move the terminal the report consumes — so adding a step
    # never leaves the report on a stale upstream. Check the 2-step prefix vs the 3-step
    # chain: the report's input advances join_out → derive_out → filter_out.
    two = _two_source_intake([
        {"op": "join", "params": {"on": ["So_HD"], "how": "outer"}, "description": "Ghép."},
        {"op": "derive", "params": {"field": "CL", "expr": "Tien_BI - Tien_CQT"},
         "description": "Tính."},
    ])
    res2 = build_from_mapped(two, map_intake(two, tenant_id=TENANT).as_dict(),
                             tenant_id=TENANT, name="2 bước")
    assert res2["ok"] is True, res2.get("issues")
    op2 = _spec_of(_steps_by_id(res2["definition"])["report_output"])["operations"][0]
    assert op2["input_ref"] == "transform_1_derive_out"  # terminal = derive here

    three = _join_derive_filter_intake()
    res3 = build_from_mapped(three, map_intake(three, tenant_id=TENANT).as_dict(),
                             tenant_id=TENANT, name="3 bước")
    op3 = _spec_of(_steps_by_id(res3["definition"])["report_output"])["operations"][0]
    assert op3["input_ref"] == "transform_2_filter_out"  # terminal advanced to filter


def test_empty_predicate_filter_in_chain_uses_doisoat_default_not_dropped():
    # A filter whose {column} is set but predicate is EMPTY must NOT be dropped nor emit a
    # no-op: it composes the đối-soát default (<column> != 0, the discrepancy rows). The
    # filter stays the terminal the report consumes.
    intake = _two_source_intake([
        {"op": "join", "params": {"on": ["So_HD"], "how": "outer"}, "description": "Ghép."},
        {"op": "derive", "params": {"field": "CL", "expr": "Tien_BI - Tien_CQT"},
         "description": "Tính."},
        {"op": "filter", "params": {"column": "CL", "predicate": ""}, "description": "Lọc."},
    ])
    res = build_from_mapped(intake, map_intake(intake, tenant_id=TENANT).as_dict(),
                            tenant_id=TENANT, name="Lọc mặc định")
    assert res["ok"] is True, res.get("issues")
    steps = _steps_by_id(res["definition"])
    assert "transform_2_filter" in steps
    filter_op = _spec_of(steps["transform_2_filter"])["operations"][0]
    assert filter_op["params"]["rules"] == [{"type": "keep_rows", "predicate": "CL != 0"}]
    assert _spec_of(steps["report_output"])["operations"][0]["input_ref"] == "transform_2_filter_out"


def test_unbuildable_filter_in_chain_refuses_not_silent_dropped():
    # A filter with NEITHER column NOR predicate cannot be built. The build must REFUSE
    # with a clear issue (map-or-refuse) — NEVER silently drop the filter and ship a chain
    # whose report consumes the derive (the reported unfiltered-output defect).
    intake = _two_source_intake([
        {"op": "join", "params": {"on": ["So_HD"], "how": "outer"}, "description": "Ghép."},
        {"op": "derive", "params": {"field": "CL", "expr": "Tien_BI - Tien_CQT"},
         "description": "Tính."},
        {"op": "filter", "params": {}, "description": "Lọc."},
    ])
    res = build_from_mapped(intake, map_intake(intake, tenant_id=TENANT).as_dict(),
                            tenant_id=TENANT, name="Lọc rỗng")
    assert res["ok"] is False
    assert "definition" not in res
    assert any("lọc" in i.lower() for i in res["issues"])


def test_filter_rules_or_issue_composes_and_refuses_correctly():
    # The unit contract behind the chain fix: {column, predicate} composition + an honest
    # refusal when NOTHING usable is present. Covers the shapes the live extractor emits.
    from services.runtime.ai._intake_build_parts import filter_rules_or_issue

    def rules(p):
        r, issue = filter_rules_or_issue(p)
        assert issue is None, issue
        return r

    # comparator aliases the spreadsheet/extractor emit → normalized engine operators.
    assert rules({"column": "CL", "predicate": "!= 0"}) == [{"type": "keep_rows", "predicate": "CL != 0"}]
    assert rules({"column": "CL", "predicate": "<> 0"}) == [{"type": "keep_rows", "predicate": "CL != 0"}]
    assert rules({"column": "CL", "predicate": "khác 0"}) == [{"type": "keep_rows", "predicate": "CL != 0"}]
    # empty predicate (column present) → the đối-soát discrepancy default.
    assert rules({"column": "CL", "predicate": ""}) == [{"type": "keep_rows", "predicate": "CL != 0"}]
    assert rules({"column": "CL"}) == [{"type": "keep_rows", "predicate": "CL != 0"}]
    # text equality value → single-quoted.
    assert rules({"column": "Trang_thai", "predicate": "== Hủy"}) == [
        {"type": "keep_rows", "predicate": "Trang_thai == 'Hủy'"}
    ]
    # a bare value with a column (no comparator) → equality on that column.
    assert rules({"column": "Trang_thai", "predicate": "Hủy"}) == [
        {"type": "keep_rows", "predicate": "Trang_thai == 'Hủy'"}
    ]
    # full predicate / expr / explicit rules pass through.
    assert rules({"predicate": "CL != 0"}) == [{"type": "keep_rows", "predicate": "CL != 0"}]
    assert rules({"column": "CL", "predicate": "expr: CL != 0"}) == [
        {"type": "keep_rows", "predicate": "expr: CL != 0"}
    ]
    # NOTHING usable → an honest refusal (no empty/no-op op).
    empty_rules, issue = filter_rules_or_issue({})
    assert empty_rules == [] and issue is not None
    empty_rules2, issue2 = filter_rules_or_issue({"column": "", "predicate": ""})
    assert empty_rules2 == [] and issue2 is not None


# ── 6. Fail-closed gate — a build-hard contract issue returns issues, never crashes ─


def test_join_without_join_key_returns_issue_not_crash():
    # A join with NO join_key produces a MISSING_OP_PARAM / GRAPH_INVALID at the
    # build-time contract gate. build_from_mapped must CATCH the ValueError and return
    # {ok: False, issues:[...]} surfacing the contract issue — never propagate a crash.
    intake = make_empty()
    intake["goal"] = "join thiếu khóa"
    intake["sources"] = [
        {"name": "A", "kind": "file", "auth": "none", "role": "input", "description": "a"},
        {"name": "B", "kind": "file", "auth": "none", "role": "input", "description": "b"},
    ]
    intake["transforms"] = [{"op": "join", "params": {}, "description": "join no key"}]
    intake["output"] = [{"name": "R", "format": "xlsx", "description": "r"}]
    mapped = {
        "mapped": [
            {"element_ref": "sources[0]", "primitive_kind": "source", "primitive": "upload",
             "confidence": 0.9, "rationale": "x", "unknown": False},
            {"element_ref": "sources[1]", "primitive_kind": "source", "primitive": "upload",
             "confidence": 0.9, "rationale": "x", "unknown": False},
            {"element_ref": "transforms[0]", "primitive_kind": "transform", "primitive": "merge",
             "confidence": 0.9, "rationale": "x", "unknown": False},
        ],
        "unmapped": [],
        "readiness": {"ok": True, "issues": []},
    }
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="No key join")
    assert res["ok"] is False
    assert "definition" not in res
    # Issue-1: the user-facing issues are FRIENDLY VI — NO raw "GRAPH_INVALID" / "join_key"
    # / ${refs} / skill_ids leak. A join missing its key maps to the "chọn cột … khớp" line.
    assert res["issues"]
    joined = " ".join(res["issues"])
    assert "GRAPH_INVALID" not in joined and "join_key" not in joined
    assert "${" not in joined and "<op>" not in joined
    assert any("khớp" in i and "Bước gộp" in i for i in res["issues"])


def test_multi_source_single_input_first_transform_refuses():
    # R-07 honesty guard (senior-review patch): 2 confirmed sources feeding a
    # filter-only chain — filter consumes ONE table, so building it would SILENTLY
    # drop source B's data at run. The build must REFUSE with a clear "add a
    # join/merge first" issue, never ship a silent-drop definition.
    intake = make_empty()
    intake["goal"] = "lọc 2 nguồn"
    intake["sources"] = [
        {"name": "File A", "kind": "file", "auth": "none", "role": "input", "description": "a"},
        {"name": "File B", "kind": "file", "auth": "none", "role": "input", "description": "b"},
    ]
    intake["transforms"] = [
        {"op": "filter", "params": {"predicate": "expr: x > 0"}, "description": "Lọc."},
    ]
    intake["output"] = [{"name": "R", "format": "xlsx", "description": "r"}]
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Lọc 2 nguồn")
    assert res["ok"] is False
    assert "definition" not in res
    # The issue names the dropped source ref and points at the fix (a merge step).
    assert any("file_b_data" in i for i in res["issues"])
    assert any("join/merge" in i or "gộp" in i for i in res["issues"])


def test_multi_source_without_any_transform_refuses_clearly():
    # 2 sources, NO transform, one output: the report can only consume one source —
    # the other would be a detached orphan. The builder refuses FIRST with a clear,
    # actionable issue (not just the raw GRAPH_INVALID orphan message).
    intake = make_empty()
    intake["goal"] = "xuất 2 nguồn"
    intake["sources"] = [
        {"name": "File A", "kind": "file", "auth": "none", "role": "input", "description": "a"},
        {"name": "File B", "kind": "file", "auth": "none", "role": "input", "description": "b"},
    ]
    intake["transforms"] = []
    intake["output"] = [{"name": "R", "format": "xlsx", "description": "r"}]
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Xuất 2 nguồn")
    assert res["ok"] is False
    assert any("gộp" in i for i in res["issues"])


def test_empty_confirmation_refuses_with_clear_issue():
    # No CONFIRMED mappings ⇒ nothing buildable ⇒ a clear refusal, not an empty/crash.
    intake = example()
    empty_mapped = {"mapped": [], "unmapped": [], "readiness": {"ok": False, "issues": []}}
    res = build_from_mapped(intake, empty_mapped, tenant_id=TENANT, name=NAME)
    assert res["ok"] is False
    assert res["issues"]


def test_missing_tenant_or_name_raises_value_error():
    # tenant_id / name misuse is a CALLER bug (the only raise) — distinct from a build
    # outcome, which always returns {ok, ...}.
    intake = example()
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    with pytest.raises(ValueError):
        build_from_mapped(intake, mapped, tenant_id="", name=NAME)
    with pytest.raises(ValueError):
        build_from_mapped(intake, mapped, tenant_id=TENANT, name="")


# ── 7. Issue-1: a reconcile naming a SOURCE display-name resolves to its output ────


def _reconcile_by_source_name_intake(left_name: str, right_name: str) -> tuple[dict, dict]:
    """Two file sources + a reconcile whose left/right NAME the sources by their DISPLAY
    name (what the FE ReconcilePicker shows) — the exact reported "BI FPTShop" shape. The
    builder must resolve each display-name to that source's produced output ref."""
    intake = make_empty()
    intake["goal"] = "Đối soát hai nguồn theo tên hiển thị"
    intake["sources"] = [
        {"name": "BI FPTShop", "kind": "file", "auth": "none", "role": "input",
         "match": "*.xlsx", "description": "Dữ liệu BI."},
        {"name": "File CQT", "kind": "file", "auth": "none", "role": "input",
         "match": "*.xlsx", "description": "Dữ liệu CQT."},
    ]
    intake["transforms"] = [
        {"op": "reconcile",
         "params": {"left": left_name, "right": right_name, "key": ["So_HD"]},
         "description": "Đối soát BI và CQT."},
    ]
    intake["output"] = [{"name": "Chênh lệch", "format": "xlsx", "description": "Lệch."}]
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    return intake, mapped


def test_reconcile_left_right_naming_a_source_resolves_to_its_output():
    # The EXACT reported case: a reconcile left_ref naming "BI FPTShop" (a source display
    # name) used to fail "left_ref 'BI FPTShop' does not resolve to an input …". It must
    # now resolve to that source's produced output ref and build cleanly.
    intake, mapped = _reconcile_by_source_name_intake("BI FPTShop", "File CQT")
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Đối soát tên nguồn")
    assert res["ok"] is True, res.get("issues")
    recon = next(
        s for s in res["definition"]["steps"] if s["id"].startswith("transform_0_reconcile")
    )
    op = _spec_of(recon)["operations"][0]
    assert op["kind"] == "reconcile"
    # The display-names resolved to the two sources' produced output refs (slug + _data),
    # NOT the raw display strings — so the contract gate's UNRESOLVED_REF never trips.
    assert op["params"]["left_ref"] == "bi_fptshop_data"
    assert op["params"]["right_ref"] == "file_cqt_data"
    # Both producers are wired to the reconcile (its 2 inputs both resolve).
    edges = res["definition"]["edges"]
    assert {"source": "bi_fptshop", "target": recon["id"]} in edges
    assert {"source": "file_cqt", "target": recon["id"]} in edges


def test_reconcile_source_name_matching_is_case_and_space_tolerant():
    # A user/FE may type the source name with different case/whitespace — it must still
    # resolve to the produced output (no silent UNRESOLVED_REF on a benign spelling diff).
    intake, mapped = _reconcile_by_source_name_intake("  bi  fptshop ", "file cqt")
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Đối soát fold case")
    assert res["ok"] is True, res.get("issues")
    op = _spec_of(next(
        s for s in res["definition"]["steps"] if s["id"].startswith("transform_0_reconcile")
    ))["operations"][0]
    assert op["params"]["left_ref"] == "bi_fptshop_data"
    assert op["params"]["right_ref"] == "file_cqt_data"


def test_reconcile_already_naming_output_ref_is_unchanged():
    # A reconcile already naming the produced output ref (not the display name) is a
    # no-op pass-through — the resolution must not corrupt an already-correct ref.
    intake, mapped = _reconcile_by_source_name_intake("bi_fptshop_data", "file_cqt_data")
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Đối soát ref")
    assert res["ok"] is True, res.get("issues")
    op = _spec_of(next(
        s for s in res["definition"]["steps"] if s["id"].startswith("transform_0_reconcile")
    ))["operations"][0]
    assert op["params"]["left_ref"] == "bi_fptshop_data"
    assert op["params"]["right_ref"] == "file_cqt_data"


def test_resolve_source_name_refs_does_not_mutate_input_params():
    # The resolver is pure: it returns a NEW params dict, never mutating the caller's
    # intake (determinism / no-mutate invariant).
    from services.runtime.ai.intake_builder import _resolve_source_name_refs

    params = {"left": "BI FPTShop", "right": "File CQT", "key": ["So_HD"]}
    before = copy.deepcopy(params)
    out = _resolve_source_name_refs(
        "reconcile", params, {"BI FPTShop": "bi_data", "File CQT": "cqt_data"}
    )
    assert params == before  # input untouched
    assert out["left"] == "bi_data" and out["right"] == "cqt_data"
    # A non-reconcile verb returns params unchanged (shallow-copied).
    assert _resolve_source_name_refs("join", params, {}) == params


# ── 8. Issue-1: build-failure + spec-invalid messages are FRIENDLY (no leaks) ──────


def test_build_failure_humanizer_maps_codes_to_friendly_lines():
    from services.runtime.ai.intake_builder import _humanize_build_failure
    from services.runtime.ai.contract_validator import humanize_issue, CODE_MISSING_OP_PARAM

    # The gate embeds the FRIENDLY message per hard issue; the humanizer must surface the
    # precise per-param friendly line (and never the code / op path / skill id).
    raw = (
        "contract validation failed: "
        f"MISSING_OP_PARAM at step:transform_0_join:op:op_join_0: "
        f"{humanize_issue(CODE_MISSING_OP_PARAM, 'join_key')}"
    )
    lines = _humanize_build_failure(raw)
    assert lines == [humanize_issue(CODE_MISSING_OP_PARAM, "join_key")]
    for tok in ("MISSING_OP_PARAM", "join_key", "op_join_0", "step:", "${"):
        assert all(tok not in ln for ln in lines)


def test_build_failure_humanizer_unknown_text_degrades_to_generic():
    from services.runtime.ai.intake_builder import _humanize_build_failure

    lines = _humanize_build_failure("some totally opaque internal error 0xDEAD")
    # No recognizable code → ONE generic friendly line, never the raw text.
    assert len(lines) == 1
    assert "0xDEAD" not in lines[0]
    assert lines[0].startswith("Cấu hình luồng") or "không hợp lệ" in lines[0]


def test_friendly_spec_issue_names_step_label_not_skill_id():
    from services.runtime.ai.intake_builder import _friendly_spec_issue

    msg = _friendly_spec_issue({"skill_id": "transform_2_reconcile", "name": "Bước đối soát"})
    assert "Bước đối soát" in msg
    # NEVER the skill_id / op path.
    assert "transform_2_reconcile" not in msg and "operations/" not in msg


# ── 9. MULTI-OUTPUT report fan-out (ALEPAY's 7 deliverables) ───────────────────────


def _multi_output_intake(outputs: list[dict]) -> dict:
    """Two file sources joined into one terminal table + N declared outputs — the minimal
    multi-deliverable shape (e.g. ALEPAY produces several report files from one recon)."""
    intake = make_empty()
    intake["goal"] = "đối soát rồi xuất nhiều báo cáo"
    intake["sources"] = [
        {"name": "BI", "kind": "file", "auth": "none", "role": "input",
         "match": "*.xlsx", "description": "Dữ liệu BI."},
        {"name": "CQT", "kind": "file", "auth": "none", "role": "input",
         "match": "*.xlsx", "description": "Dữ liệu CQT."},
    ]
    intake["transforms"] = [
        {"op": "join", "params": {"on": ["So_HD"], "how": "outer"},
         "description": "Ghép BI và CQT."},
    ]
    intake["output"] = outputs
    return intake


def _report_steps(definition: dict) -> list[dict]:
    """Every built ``report`` skill step, in definition order."""
    return [
        s for s in definition["steps"]
        if (_spec_of(s).get("skill_type") == "report")
    ]


def test_three_outputs_build_three_wired_report_steps_all_consuming_terminal():
    # The core multi-output case: 3 declared outputs ⇒ 3 report steps, each a real wired
    # step consuming the TERMINAL transform (the join output here), each contract-valid.
    intake = _multi_output_intake([
        {"name": "Báo cáo lệch", "format": "xlsx", "description": "Các dòng lệch."},
        {"name": "Báo cáo khớp", "format": "csv", "description": "Các dòng khớp."},
        {"name": "Tổng hợp", "format": "pdf", "description": "Bản tóm tắt."},
    ])
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Xuất nhiều báo cáo")
    assert res["ok"] is True, res.get("issues")
    definition = res["definition"]

    # The terminal transform the reports all consume is the join's output.
    terminal_ref = "transform_0_join_out"

    reports = _report_steps(definition)
    assert len(reports) == 3, [s["id"] for s in reports]

    # Each report is a DISTINCT, indexed skill/op id (no collision).
    report_ids = {s["id"] for s in reports}
    assert report_ids == {"report_output_0", "report_output_1", "report_output_2"}

    filenames = set()
    formats = []
    for step in reports:
        spec = _spec_of(step)
        op = spec["operations"][0]
        # Every report consumes the SAME terminal transform output.
        assert op["kind"] == "report"
        assert op["input_ref"] == terminal_ref
        assert step["inputs"] == {
            terminal_ref: "${" + terminal_ref + "}",
            "_fetch_receipt": "${transform_0_join.fetch_receipt?}",
        }
        # And is wired by a real edge from the terminal node (a fan-out).
        assert {"source": "transform_0_join", "target": step["id"]} in definition["edges"]
        delivery = op["params"]["deliverables"][0]
        filenames.add(delivery["filename"])
        formats.append(delivery["format"])

    # DISTINCT filenames per output, formats preserved from each declared output.
    assert len(filenames) == 3
    assert set(formats) == {"xlsx", "csv", "pdf"}

    # The full contract is green (no orphan / unresolved ref / undeclared session) —
    # every report node is reachable from the terminal, none is detached.
    sessions = [s for s in derive_required_sessions(definition) if not s.get("pending")]
    assert contract_validate(definition, required_sessions=sessions) == []


def test_three_report_specs_are_schema_valid():
    # Each fanned-out report skill_spec must itself pass validate_skill_spec (the build's
    # second gate would have refused otherwise, but assert it directly for the contract).
    from services.runtime.specs.validator import validate_skill_spec

    intake = _multi_output_intake([
        {"name": "A", "format": "xlsx", "description": "a"},
        {"name": "B", "format": "csv", "description": "b"},
        # TD-0203: a CAPABILITIES format (was "json"; see test_intake_builder_report_formats).
        {"name": "C", "format": "md", "description": "c"},
    ])
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="3 spec")
    assert res["ok"] is True, res.get("issues")
    for step in _report_steps(res["definition"]):
        result = validate_skill_spec(_spec_of(step))
        assert result.ok, [f"{e.path}: {e.message}" for e in result.errors]



def test_single_output_unchanged_back_compat():
    # BACK-COMPAT: a lone output keeps the HISTORIC ids/shape — skill_id ``report_output``,
    # op/output ``report_file`` — byte-identical to the pre-multi-output build.
    intake = _multi_output_intake([
        {"name": "Báo cáo lệch", "format": "xlsx", "description": "Các dòng lệch."},
    ])
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Một báo cáo")
    assert res["ok"] is True, res.get("issues")

    reports = _report_steps(res["definition"])
    assert len(reports) == 1
    report = reports[0]
    assert report["id"] == "report_output"  # NOT report_output_0
    spec = _spec_of(report)
    op = spec["operations"][0]
    assert op["id"] == "report_file"          # historic op id
    assert spec["outputs"][0]["name"] == "report_file"
    assert op["input_ref"] == "transform_0_join_out"
    # Filename has NO _<i> disambiguator on the single-output path.
    assert op["params"]["deliverables"][0]["filename"] == "bao_cao_lech.xlsx"


def test_output_columns_are_lowered_to_exact_report_projection():
    intake = _multi_output_intake([{
        "name": "Lịch đã chuyển đổi",
        "format": "xlsx",
        "description": "Chỉ xuất đúng ba cột theo yêu cầu.",
        "columns": ["Mã nhân viên", "Mã ca", "Ngày"],
    }])
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Lịch ba cột")
    assert res["ok"] is True, res.get("issues")
    report = _report_steps(res["definition"])[0]
    params = _spec_of(report)["operations"][0]["params"]
    assert params["columns"] == ["Mã nhân viên", "Mã ca", "Ngày"]


def test_example_single_output_remains_report_output_id():
    # The tax-recon example() declares ONE output — its report step id stays the historic
    # ``report_output`` (this is what test_example_decomposes_into_the_expected_skill_chain
    # and the run-path callers rely on). Guard it stays back-compat after the fan-out.
    _, _, res = _build_example()
    steps = _steps_by_id(res["definition"])
    assert "report_output" in steps
    assert "report_output_0" not in steps


def test_multi_output_distinct_filenames_even_for_same_named_outputs():
    # Two outputs with the SAME declared name still get DISTINCT files (the _<i>
    # disambiguator) so they never overwrite each other.
    intake = _multi_output_intake([
        {"name": "Báo cáo", "format": "xlsx", "description": "x"},
        {"name": "Báo cáo", "format": "xlsx", "description": "y"},
    ])
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Trùng tên")
    assert res["ok"] is True, res.get("issues")
    reports = _report_steps(res["definition"])
    filenames = {
        _spec_of(s)["operations"][0]["params"]["deliverables"][0]["filename"]
        for s in reports
    }
    assert filenames == {"bao_cao_0.xlsx", "bao_cao_1.xlsx"}


def test_multi_output_is_deterministic():
    # Same (intake, mapped) ⇒ byte-identical multi-output definition (determinism).
    intake = _multi_output_intake([
        {"name": "Lệch", "format": "xlsx", "description": "a"},
        {"name": "Khớp", "format": "csv", "description": "b"},
        {"name": "Tóm tắt", "format": "pdf", "description": "c"},
    ])
    a = build_from_mapped(intake, map_intake(intake, tenant_id=TENANT).as_dict(),
                          tenant_id=TENANT, name="Det")
    b = build_from_mapped(_multi_output_intake([
        {"name": "Lệch", "format": "xlsx", "description": "a"},
        {"name": "Khớp", "format": "csv", "description": "b"},
        {"name": "Tóm tắt", "format": "pdf", "description": "c"},
    ]), map_intake(intake, tenant_id=TENANT).as_dict(), tenant_id=TENANT, name="Det")
    assert a["ok"] and b["ok"]
    assert _stable(a["definition"]) == _stable(b["definition"])


def test_multi_output_no_transform_single_source_fans_out_from_source():
    # N outputs with NO transform and a SINGLE source: the terminal is the lone source,
    # and every report fans out from it (each consuming the source output, distinct file).
    intake = make_empty()
    intake["goal"] = "xuất nhiều bản từ một nguồn"
    intake["sources"] = [
        {"name": "Dữ liệu", "kind": "file", "auth": "none", "role": "input",
         "match": "*.xlsx", "description": "Một nguồn."},
    ]
    intake["transforms"] = []
    intake["output"] = [
        {"name": "Bản 1", "format": "xlsx", "description": "a"},
        {"name": "Bản 2", "format": "csv", "description": "b"},
    ]
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Nhiều bản một nguồn")
    assert res["ok"] is True, res.get("issues")
    definition = res["definition"]
    reports = _report_steps(definition)
    assert len(reports) == 2
    src_out = "du_lieu_data"
    for step in reports:
        op = _spec_of(step)["operations"][0]
        assert op["input_ref"] == src_out
        assert {"source": "du_lieu", "target": step["id"]} in definition["edges"]
    # Contract green — both reports wired from the source, no orphan.
    sessions = [s for s in derive_required_sessions(definition) if not s.get("pending")]
    assert contract_validate(definition, required_sessions=sessions) == []


def test_multi_branch_transforms_reread_raw_source():
    """Multi-BRANCH DAG (P3 real-BRD gap): two transforms that each NAME the raw source via
    `input_ref` RE-READ it (not the linear prior output), then a reconcile combines the two
    branches. The intake_builder transform-chain was LINEAR (each transform consumed only the
    prior output); the BCQ cash BRD needs ≥2 independent pipelines over the same raw source.
    Verifies both branch filters depend on the SOURCE (not on each other) and the reconcile
    fans both in."""
    intake = example()
    intake["sources"] = [
        {"name": "BCQ", "kind": "file", "role": "input"},
        {"name": "Ket qua", "kind": "file", "role": "output"},
    ]
    intake["transforms"] = [
        {"op": "filter", "params": {"input_ref": "bcq_data", "column": "Loai", "predicate": "== 'GOM'"}, "description": "Nhánh GOM"},
        {"op": "filter", "params": {"input_ref": "bcq_data", "column": "Loai", "predicate": "== 'Thu'"}, "description": "Nhánh Thu"},
        {"op": "reconcile", "params": {"left_ref": "transform_0_filter_out", "right_ref": "transform_1_filter_out", "key": ["Ma"]}, "description": "Đối soát 2 nhánh"},
    ]
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Multi-branch BCQ")
    assert res["ok"] is True, res.get("issues")
    steps = _steps_by_id(res["definition"])
    # BOTH branch filters re-read the raw source (depend on it), NOT on each other (linear).
    assert steps["transform_0_filter"]["depends_on"] == ["bcq"]
    assert steps["transform_1_filter"]["depends_on"] == ["bcq"]
    # The reconcile fans BOTH branches in (the combine), and the report consumes it.
    assert set(steps["transform_2_reconcile"]["depends_on"]) == {"transform_0_filter", "transform_1_filter"}
    assert steps["report_output"]["depends_on"] == ["transform_2_reconcile"]
    # Contract-valid (no orphan / unresolved ref).
    sessions = [s for s in derive_required_sessions(res["definition"]) if not s.get("pending")]
    assert contract_validate(res["definition"], required_sessions=sessions) == []


def test_branched_dag_example_is_buildable():
    """intake-dag-wiring R-2/R-6: the shipped ``_BRANCHED_DAG_EXAMPLE`` (the worked DAG the
    extractor tool teaches the LLM to imitate via input_examples) must itself BUILD — its
    filter predicates must be the buildable bare-comparator form (not a raw 'expr: <col> …'
    string the expr engine rejects for diacritic/spaced columns) and its reconcile key must be
    a LIST (a scalar string is split char-by-char by the builder)."""
    from services.runtime.ai.intake_schema_defs import _BRANCHED_DAG_EXAMPLE

    assert validate_intake(_BRANCHED_DAG_EXAMPLE) == []
    mapped = map_intake(_BRANCHED_DAG_EXAMPLE, tenant_id=TENANT).as_dict()
    res = build_from_mapped(_BRANCHED_DAG_EXAMPLE, mapped, tenant_id=TENANT, name="Branched example")
    assert res["ok"] is True, res.get("issues")
    steps = _steps_by_id(res["definition"])
    # The two branch filters each read their OWN source; the reconcile fans both in.
    assert set(steps["transform_2_reconcile"]["depends_on"]) == {"transform_0_filter", "transform_1_filter"}
    # The reconcile key reached the op as a one-element list (NOT char-split).
    recon_spec = (steps["transform_2_reconcile"].get("config") or {}).get("skill_spec") or {}
    recon_key = recon_spec["operations"][0]["params"].get("key")
    assert recon_key == ["Số HĐ"], recon_key


def _dag_refs_branched_intake() -> dict:
    """The branched đối-soát shape authored the way the LLM now emits it (intake-dag-wiring):
    two filters each naming THEIR source via top-level from_ref, a reconcile fanning the two
    branch tails via top-level left_ref/right_ref ('Tn' step ids)."""
    return _two_source_intake([
        {"op": "filter", "params": {"column": "Trạng thái", "predicate": "== 'Hợp lệ'"},
         "from_ref": "BI", "description": "Nhánh BI"},
        {"op": "filter", "params": {"column": "Đã cấp số", "predicate": "== True"},
         "from_ref": "CQT", "description": "Nhánh CQT"},
        {"op": "reconcile", "params": {"key": ["So_HD"]},
         "left_ref": "T1", "right_ref": "T2", "description": "Đối soát 2 nhánh"},
    ])


def test_top_level_dag_refs_wire_branched_chain():
    """intake-dag-wiring R-1: a transform's TOP-LEVEL from_ref / left_ref / right_ref (naming a
    SOURCE by display-name or a prior step 'Tn') wires a BRANCHED DAG — the extractor's ref
    grammar, translated by normalize_transform_refs into the builder's input_ref/left/right.
    Same shape as test_multi_branch_transforms_reread_raw_source, authored as the LLM emits it."""
    intake = _dag_refs_branched_intake()
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="DAG refs")
    assert res["ok"] is True, res.get("issues")
    steps = _steps_by_id(res["definition"])
    # Each branch filter re-reads ITS OWN source (from_ref re-routes off the linear prior).
    assert steps["transform_0_filter"]["depends_on"] == ["bi"]
    assert steps["transform_1_filter"]["depends_on"] == ["cqt"]
    # The reconcile fans BOTH branch tails in (left_ref=T1, right_ref=T2).
    assert set(steps["transform_2_reconcile"]["depends_on"]) == {"transform_0_filter", "transform_1_filter"}
    assert steps["report_output"]["depends_on"] == ["transform_2_reconcile"]


def test_top_level_refs_join_fans_in_two_branches():
    """A mid-chain JOIN (not the first transform) with top-level left_ref/right_ref naming two
    prior steps fans BOTH in — _multi_input_refs now resolves join like reconcile."""
    intake = _two_source_intake([
        {"op": "filter", "params": {"column": "x", "predicate": "== 1"},
         "from_ref": "BI", "description": "b1"},
        {"op": "filter", "params": {"column": "y", "predicate": "== 1"},
         "from_ref": "CQT", "description": "b2"},
        {"op": "join", "params": {"on": ["So_HD"], "how": "inner"},
         "left_ref": "T1", "right_ref": "T2", "description": "Ghép hai nhánh"},
    ])
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Join refs")
    assert res["ok"] is True, res.get("issues")
    steps = _steps_by_id(res["definition"])
    assert set(steps["transform_2_join"]["depends_on"]) == {"transform_0_filter", "transform_1_filter"}


def test_dag_refs_build_is_deterministic():
    """R-5: the ref-resolution path is deterministic (string lookups only) → byte-identical."""
    intake = _dag_refs_branched_intake()
    a = build_from_mapped(intake, map_intake(intake, tenant_id=TENANT).as_dict(),
                          tenant_id=TENANT, name="DAG")
    b = build_from_mapped(intake, map_intake(intake, tenant_id=TENANT).as_dict(),
                          tenant_id=TENANT, name="DAG")
    assert a["ok"] and b["ok"]
    assert _stable(a["definition"]) == _stable(b["definition"])


def test_unresolvable_dag_ref_refuses_not_miswires():
    """R-4: a from_ref naming a source/step that does NOT exist is a clear refusal, NEVER a
    silent fall-back to linear-prior wiring (which would feed the wrong data into the op)."""
    intake = _two_source_intake([
        {"op": "join", "params": {"on": ["So_HD"]},
         "left_ref": "BI", "right_ref": "CQT", "description": "Ghép"},
        {"op": "filter", "params": {"column": "CL", "predicate": "!= 0"},
         "from_ref": "Khong ton tai", "description": "Lọc"},
    ])
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Bad ref")
    assert res["ok"] is False
    assert any("không tồn tại" in s for s in res.get("issues", [])), res.get("issues")


def test_join_asymmetric_keys_and_key_normalize_pass_through():
    """A join whose key columns have DIFFERENT names per side (the inferred Số RSA↔OrderCode
    case the JoinSuggest pre-fills) + a value-normalize must reach the merge op as
    left_on/right_on + key_normalize — so the join works on raw exports (a leading Excel-TEXT
    apostrophe) WITHOUT a separate normalize-derive. Same-name joins still emit join_key."""
    from services.runtime.ai._intake_build_transforms import _build_transform_op

    op, issue = _build_transform_op(
        "op_j", "join",
        {"left_on": "So_RSA", "right_on": "OrderCode", "key_normalize": "strip_apostrophe"},
        input_refs=["a", "b"],
    )
    assert issue is None
    assert op["params"]["mode"] == "join"
    assert op["params"]["left_on"] == ["So_RSA"] and op["params"]["right_on"] == ["OrderCode"]
    assert op["params"]["key_normalize"] == ["strip_apostrophe"]
    assert "join_key" not in op["params"]  # asymmetric → no same-name key

    same, _ = _build_transform_op("op_j2", "join", {"on": "Ma"}, input_refs=["a", "b"])
    assert same["params"]["join_key"] == ["Ma"] and "left_on" not in same["params"]

    rec, _ = _build_transform_op(
        "op_r", "reconcile",
        {"left_ref": "x", "right_ref": "y", "key": ["Ma"], "key_normalize": "strip_apostrophe"},
        input_refs=[],
    )
    assert rec["params"]["key_normalize"] == ["strip_apostrophe"]


def test_build_transform_op_union_with_columns_and_output_name():
    """merge mode=union: two DIFFERENTLY-NAMED key columns (one per input frame) become
    ONE op with union_columns (aligned to input order) + as (the output column name) —
    the WF-A đối-soát 'Ma_Doi_soat' key-spine case (PaymentRequestCode ⋃ Mã đối soát)."""
    from services.runtime.ai._intake_build_transforms import _build_transform_op

    op, issue = _build_transform_op(
        "op_u", "merge",
        {"mode": "union", "union_columns": ["PaymentRequestCode", "Mã đối soát"],
         "as": "Ma_Doi_soat"},
        input_refs=["bravo_data", "frt_data"],
    )
    assert issue is None
    assert op["kind"] == "merge"
    assert op["params"] == {
        "mode": "union",
        "union_columns": ["PaymentRequestCode", "Mã đối soát"],
        "as": "Ma_Doi_soat",
    }
    assert op["input_ref"] == ["bravo_data", "frt_data"]


def test_build_transform_op_union_accepts_on_alias_for_union_columns():
    """The extractor may spell the column list as ``on`` (mirroring join's ``on``) —
    accepted as an alias for ``union_columns`` so a slight prompt variance still builds."""
    from services.runtime.ai._intake_build_transforms import _build_transform_op

    op, issue = _build_transform_op(
        "op_u2", "merge", {"mode": "union", "on": "PaymentRequestCode"},
        input_refs=["a"],
    )
    assert issue is None
    assert op["params"]["union_columns"] == ["PaymentRequestCode"]
    # No explicit `as` → defaults to the first union column (schema-level default;
    # the builder itself just omits the key when unset, letting the op default it).
    assert "as" not in op["params"] or op["params"]["as"] == "PaymentRequestCode"


def test_join_accepts_paired_on_as_asymmetric_left_right():
    """The extractor's natural spelling of an asymmetric key is a NESTED pair inside
    ``on`` — e.g. ``on: [["Ma_Doi_soat", "PaymentRequestCode"]]`` (left ↔ differently-
    named right). This must resolve to left_on/right_on, NOT an empty join_key (the
    silent-wrong path the real WF-A BRD hit — on:[[...]] previously dropped the key)."""
    from services.runtime.ai._intake_build_transforms import _build_transform_op

    op, issue = _build_transform_op(
        "op_j", "join",
        {"on": [["Ma_Doi_soat", "PaymentRequestCode"]], "how": "left"},
        input_refs=["a", "b"],
    )
    assert issue is None
    assert op["params"]["mode"] == "join"
    assert op["params"]["join_how"] == "left"
    assert op["params"]["left_on"] == ["Ma_Doi_soat"]
    assert op["params"]["right_on"] == ["PaymentRequestCode"]
    assert "join_key" not in op["params"]


def test_join_flat_on_list_stays_a_symmetric_composite_key():
    """A FLAT ``on`` list (no nesting) is a composite SAME-name key — must NOT be
    mis-parsed as a paired asymmetric key (the two shapes must never collide)."""
    from services.runtime.ai._intake_build_transforms import _build_transform_op

    op, issue = _build_transform_op(
        "op_j2", "join", {"on": ["Ngay", "Ma"]}, input_refs=["a", "b"],
    )
    assert issue is None
    assert op["params"]["join_key"] == ["Ngay", "Ma"]
    assert "left_on" not in op["params"] and "right_on" not in op["params"]


def test_union_engine_end_to_end_key_spine_from_two_named_sources():
    """Full build_from_mapped E2E: the WF-A 'UNION of PaymentRequestCode ⋃ Mã đối
    soát → distinct Ma_Doi_soat' step builds as ONE merge/union op wired from BOTH
    sources, followed by an asymmetric join back onto each side — the exact shape
    the real BRD (BRD_DoisoatTTOL_V4) needed and previously could not build."""
    intake = make_empty()
    intake["goal"] = "đối soát BC_113_BRAVO và BaoCaoQuy_FRT theo Mã đối soát"
    intake["sources"] = [
        {"name": "BC_113_BRAVO", "kind": "file", "auth": "none", "role": "input",
         "match": "*.xlsx", "description": "Sổ Bravo."},
        {"name": "BaoCaoQuy_FRT", "kind": "file", "auth": "none", "role": "input",
         "match": "*.csv", "description": "Báo cáo quỹ FRT."},
    ]
    intake["transforms"] = [
        {"op": "merge",
         "params": {"mode": "union",
                    "union_columns": ["PaymentRequestCode", "Mã đối soát"],
                    "as": "Ma_Doi_soat"},
         "left_ref": "BC_113_BRAVO", "right_ref": "BaoCaoQuy_FRT",
         "description": "Hợp nhất danh sách mã thành Ma_Doi_soat duy nhất."},
    ]
    intake["output"] = [{"name": "Check", "format": "xlsx", "description": "Kết quả."}]

    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    assert mapped["readiness"]["ok"] is True, mapped["readiness"]

    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Đối soát TTOL")
    assert res["ok"] is True, res.get("issues")

    steps = _steps_by_id(res["definition"])
    union_step = steps["transform_0_merge"]
    op = _spec_of(union_step)["operations"][0]
    assert op["kind"] == "merge"
    assert op["params"]["mode"] == "union"
    assert op["params"]["union_columns"] == ["PaymentRequestCode", "Mã đối soát"]
    assert op["params"]["as"] == "Ma_Doi_soat"
    # Wired from BOTH sources (a fan-in op, not a linear single-prev chain).
    assert set(union_step["inputs"].values()) == {
        "${bc_113_bravo_data}", "${baocaoquy_frt_data}",
    }


def test_filter_composes_startswith_and_in_set_predicates():
    """The guided FilterPicker gains startswith + in-set (membership) — the validated BR-05
    'Tích hợp' case keeps rows whose key is in a fixed value set. The composer builds an
    engine-evaluable predicate; contains/comparators are unaffected."""
    from services.runtime.ai._intake_filter_rules import filter_rules_or_issue
    from services.runtime.specs.expr_engine import evaluate_bool

    rules, issue = filter_rules_or_issue({"column": "TransName", "predicate": "startswith Thu"})
    assert issue is None and rules[0]["predicate"] == "TransName.startswith('Thu')"
    assert evaluate_bool(rules[0]["predicate"], {"TransName": "Thu tiền"}) is True

    rules2, _ = filter_rules_or_issue({"column": "kh3", "predicate": "in MDA, MHA, TSA"})
    assert rules2[0]["predicate"] == "kh3 in ['MDA', 'MHA', 'TSA']"
    assert evaluate_bool(rules2[0]["predicate"], {"kh3": "TSA"}) is True
    assert evaluate_bool(rules2[0]["predicate"], {"kh3": "ZZZ"}) is False

    # contains + bare comparator still compose as before (no regression).
    r3, _ = filter_rules_or_issue({"column": "Dien_giai", "predicate": "contains Zalopay"})
    assert r3[0]["predicate"] == "'Zalopay' in Dien_giai"


# ── 10. Degrade-to-editable-draft: RESOLVABLE inputs (spec intake-resolvable-inputs) ──
#
# An IMPERFECT extraction (an ambiguous branch source, an incomplete union) must produce a
# DRAFT + typed ``unresolved[]`` with ok=True — NOT a dead-end refuse. A GENUINELY-unbuildable
# op still refuses (fail-loud). The ``unresolved`` contract is a list of FLAT dicts:
#   {step_id, transform_index, kind: source_choice|op_param, label, field, options}


def test_ambiguous_first_filter_degrades_to_source_choice_not_refuse():
    # (a) 2 sources, a first FILTER with no from_ref, and a fan-in join downstream: the
    # ambiguity (which source does the filter read?) is RESOLVABLE → a source_choice
    # unresolved + a DRAFT (ok=True), NOT the old capacity refuse. The DRAFT is wired to
    # the FIRST source as a placeholder; the user picks the real source.
    intake = _two_source_intake([
        {"op": "filter", "params": {"column": "Status", "predicate": "== 'OK'"},
         "description": "Lọc theo trạng thái."},
        {"op": "join", "params": {"on": ["Key"], "how": "outer"},
         "description": "Ghép hai nguồn."},
    ])
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Degrade nguồn")

    assert res["ok"] is True, res.get("issues")          # DEGRADE, not dead-end
    assert res["definition"] is not None
    source_choices = [u for u in res["unresolved"] if u["kind"] == "source_choice"]
    assert len(source_choices) == 1
    u = source_choices[0]
    # The FLAT contract shape Stage-2 FE depends on (verbatim).
    assert u["step_id"] == "T1"
    assert u["transform_index"] == 0
    assert u["field"] == "from_ref"
    assert u["options"] == ["BI", "CQT"]                 # source display-names, intake order
    assert isinstance(u["label"], str) and u["label"]
    # The DRAFT filter node exists + is wired to the FIRST source as a placeholder.
    steps = _steps_by_id(res["definition"])
    assert "transform_0_filter" in steps
    assert steps["transform_0_filter"]["depends_on"] == ["bi"]


def test_bare_union_degrades_to_op_param_unresolved():
    # (b) A bare {"mode":"union"} (the extractor's incomplete union) resolves union_columns
    # EMPTY. The op is BUILDABLE (the schema requires the key present, not non-empty) so the
    # DRAFT union node is KEPT (mode stays 'union') + an op_param unresolved emitted — ok=True.
    intake = _two_source_intake([
        {"op": "merge", "params": {"mode": "union"},
         "description": "Hợp nhất danh sách khóa."},
    ])
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Union rỗng")

    assert res["ok"] is True, res.get("issues")
    assert res["definition"] is not None
    op_params = [u for u in res["unresolved"] if u["kind"] == "op_param"]
    assert len(op_params) == 1
    u = op_params[0]
    assert u["step_id"] == "T1"
    assert u["transform_index"] == 0
    assert u["field"] == "union_columns"                 # EXACT field Stage-2 keys on
    assert u["options"] == []                            # FE sources columns from samples
    # The union node is KEPT as a DRAFT (mode 'union', union_columns empty) — merge.py can
    # execute it once the columns are filled; the build did NOT strip/refuse it.
    op = _spec_of(_steps_by_id(res["definition"])["transform_0_merge"])["operations"][0]
    assert op["kind"] == "merge" and op["params"]["mode"] == "union"
    assert op["params"]["union_columns"] == []


def test_clean_single_source_no_unresolved_and_deterministic():
    # (c) A clean single-source chain emits NO unresolved + builds byte-identically across
    # runs (determinism; the degrade path must not perturb a non-ambiguous build).
    intake = make_empty()
    intake["goal"] = "lọc một nguồn"
    intake["sources"] = [
        {"name": "Data", "kind": "file", "auth": "none", "role": "input",
         "match": "*.xlsx", "description": "Một nguồn."},
    ]
    intake["transforms"] = [
        {"op": "filter", "params": {"column": "CL", "predicate": "!= 0"},
         "description": "Lọc lệch."},
    ]
    intake["output"] = [{"name": "R", "format": "xlsx", "description": "r"}]
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    a = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Sạch")
    b = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Sạch")
    assert a["ok"] is True and b["ok"] is True
    assert a["unresolved"] == [] and b["unresolved"] == []
    assert _stable(a["definition"]) == _stable(b["definition"])


def test_clean_example_build_emits_no_unresolved():
    # No-regression: the tax-recon example() (first transform is a join fan-in — never a
    # single-input capacity case, and it has a join_key) emits NO unresolved.
    _, _, res = _build_example()
    assert res["ok"] is True, res.get("issues")
    assert res["unresolved"] == []


def test_unknown_op_still_refuses_even_with_degrade():
    # (d) A GENUINELY-unbuildable op ('teleport' — no engine op) STILL refuses (fail-loud,
    # map-or-refuse): the degrade path never rescues a capability gap into a draft.
    intake = make_empty()
    intake["goal"] = "phép không dựng được"
    intake["sources"] = [
        {"name": "File A", "kind": "file", "auth": "none", "role": "input", "description": "a"},
    ]
    intake["transforms"] = [{"op": "teleport", "params": {}, "description": "Dịch chuyển."}]
    intake["output"] = [{"name": "R", "format": "xlsx", "description": "r"}]
    forced_mapped = {
        "mapped": [
            {"element_ref": "sources[0]", "primitive_kind": "source", "primitive": "upload",
             "confidence": 0.9, "rationale": "x", "unknown": False},
            {"element_ref": "transforms[0]", "primitive_kind": "transform", "primitive": "",
             "confidence": 0.9, "rationale": "x", "unknown": False},
        ],
        "unmapped": [], "readiness": {"ok": True, "issues": []},
    }
    res = build_from_mapped(intake, forced_mapped, tenant_id=TENANT, name="Teleport")
    assert res["ok"] is False
    assert "definition" not in res
    assert any("teleport" in i for i in res["issues"])
    # The contract still carries unresolved (default []) — it never turns an unbuildable
    # op into a resolvable draft.
    assert res.get("unresolved") == []


def test_multi_source_single_input_no_fanin_still_refuses_no_degrade():
    # FAIL-LOUD preserved (the constraint's "multi-source with NO buildable fan-in still
    # refuses"): 2 sources + only a single-input filter (no join/merge/reconcile) is a
    # genuine dead-end (silent data drop) → REFUSE, NOT a source_choice degrade.
    intake = _two_source_intake([
        {"op": "filter", "params": {"column": "x", "predicate": "> 0"}, "description": "Lọc."},
    ])
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="No fanin")
    assert res["ok"] is False
    assert "definition" not in res
    assert res.get("unresolved") == []                   # NO degrade — a genuine dead-end
    assert any("gộp" in i or "join/merge" in i for i in res["issues"])


def test_degraded_draft_build_is_deterministic():
    # Determinism on the DEGRADE path: same (intake, mapped) ⇒ byte-identical definition +
    # identical unresolved (intake order; no dict/set ordering).
    def _mk():
        return _two_source_intake([
            {"op": "filter", "params": {"column": "Status", "predicate": "== 'OK'"},
             "description": "Lọc."},
            {"op": "join", "params": {"on": ["Key"], "how": "outer"}, "description": "Ghép."},
        ])
    a = build_from_mapped(_mk(), map_intake(_mk(), tenant_id=TENANT).as_dict(),
                          tenant_id=TENANT, name="Det")
    b = build_from_mapped(_mk(), map_intake(_mk(), tenant_id=TENANT).as_dict(),
                          tenant_id=TENANT, name="Det")
    assert a["ok"] and b["ok"]
    assert _stable(a["definition"]) == _stable(b["definition"])
    assert a["unresolved"] == b["unresolved"]


def test_probe_traced_session_degrades_five_unresolved():
    # The live traced session ts_c2fb248f8803 shape (4 single-input filters/normalize with
    # no from_ref + a bare union, over 2 sources): the whole build DEGRADES to a draft with
    # 4 source_choice + 1 op_param unresolved (ok=True), instead of the old 4-issue refuse.
    # Synthetic reconstruction (NO real internal URLs) of the traced structure.
    intake = make_empty()
    intake["goal"] = "đối soát hai nguồn có bước hợp nhất"
    intake["sources"] = [
        {"name": "Sổ A", "kind": "file", "auth": "none", "role": "input",
         "match": "*.xlsx", "description": "Nguồn A."},
        {"name": "Báo cáo B", "kind": "file", "auth": "none", "role": "input",
         "match": "*.csv", "description": "Nguồn B."},
        {"name": "Kết quả", "kind": "file", "auth": "none", "role": "output",
         "description": "File kết quả."},
    ]
    intake["transforms"] = [
        {"op": "filter", "params": {"column": "Ma", "predicate": "!= ''"}, "description": "Lọc A."},
        {"op": "filter", "params": {"column": "Loai", "predicate": "== 'Ví'"}, "description": "Lọc B1."},
        {"op": "filter", "params": {"column": "Loai", "predicate": "== 'CK'"}, "description": "Lọc B2."},
        {"op": "normalize", "params": {"ops": ["trim"], "field": "SoTien"}, "description": "Chuẩn hóa."},
        {"op": "merge", "params": {"mode": "union"}, "description": "Hợp nhất khóa."},
    ]
    intake["output"] = [{"name": "Kết quả", "format": "xlsx", "from_ref": "T5",
                         "description": "Danh sách hợp nhất."}]
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Đối soát degrade")
    assert res["ok"] is True, res.get("issues")
    assert res["definition"] is not None
    kinds = [(u["step_id"], u["kind"], u["field"]) for u in res["unresolved"]]
    assert kinds == [
        ("T1", "source_choice", "from_ref"),
        ("T2", "source_choice", "from_ref"),
        ("T3", "source_choice", "from_ref"),
        ("T4", "source_choice", "from_ref"),
        ("T5", "op_param", "union_columns"),
    ]
    # Every source_choice offers BOTH producer sources, in intake order.
    for u in res["unresolved"]:
        if u["kind"] == "source_choice":
            assert u["options"] == ["Sổ A", "Báo cáo B"]


def _traced_degrade_intake():
    """The live traced session ts_c2fb248f8803 SHAPE — 4 single-input branch steps (no
    from_ref) over 2 sources + a bare union. Synthetic (no real internal URLs)."""
    intake = make_empty()
    intake["goal"] = "đối soát hai nguồn có bước hợp nhất"
    intake["sources"] = [
        {"name": "Sổ A", "kind": "file", "auth": "none", "role": "input",
         "match": "*.xlsx", "description": "Nguồn A."},
        {"name": "Báo cáo B", "kind": "file", "auth": "none", "role": "input",
         "match": "*.csv", "description": "Nguồn B."},
        {"name": "Kết quả", "kind": "file", "auth": "none", "role": "output",
         "description": "File kết quả."},
    ]
    intake["transforms"] = [
        {"op": "filter", "params": {"column": "Ma", "predicate": "!= ''"}, "description": "Lọc A."},
        {"op": "filter", "params": {"column": "Loai", "predicate": "== 'Ví'"}, "description": "Lọc B1."},
        {"op": "filter", "params": {"column": "Loai", "predicate": "== 'CK'"}, "description": "Lọc B2."},
        {"op": "normalize", "params": {"ops": ["trim"], "field": "SoTien"}, "description": "Chuẩn hóa."},
        {"op": "merge", "params": {"mode": "union"}, "description": "Hợp nhất khóa."},
    ]
    intake["output"] = [{"name": "Kết quả", "format": "xlsx", "from_ref": "T5",
                         "description": "Danh sách hợp nhất."}]
    return intake


def test_batch_resolution_converges_to_zero_unresolved():
    # THE SHIPPED DESIGN (spec intake-resolvable-inputs): Stage-1 DEGRADE + BATCH resolution.
    # A degraded build leaves a DRAFT + typed unresolved[]; the user fills EVERY panel pick,
    # then ONE rebuild converges to unresolved==[]. (Pass 2 consolidation: the prior review's
    # INCREMENTAL single-step "keep sibling gaps" mechanism was reverted — it regressed batch
    # convergence, leaving 3 gaps after a full resolution. The FE all-filled rebuild gate makes
    # the single-step ordering edge unreachable, so BATCH is the only resolution path.)
    base = _traced_degrade_intake()
    mapped = map_intake(base, tenant_id=TENANT).as_dict()

    # R0 — build as extracted: DEGRADES to a DRAFT (ok=True) with ≥2 gaps, never a dead-end.
    r0 = build_from_mapped(copy.deepcopy(base), mapped, tenant_id=TENANT, name="Batch")
    assert r0["ok"] is True, r0.get("issues")
    assert r0["definition"] is not None
    assert len(r0["unresolved"]) >= 2
    # The traced shape surfaces 4 source_choice branch gaps + 1 union op_param (intake order).
    assert [(u["step_id"], u["kind"]) for u in r0["unresolved"]] == [
        ("T1", "source_choice"), ("T2", "source_choice"),
        ("T3", "source_choice"), ("T4", "source_choice"), ("T5", "op_param"),
    ]

    # BATCH — apply ALL surfaced resolutions AT ONCE (from_ref on every branch-start step +
    # union_columns/as on the union), then ONE rebuild → CONVERGES to unresolved==[].
    resolved = copy.deepcopy(base)
    for idx, ref in ((0, "Sổ A"), (1, "Báo cáo B"), (2, "Báo cáo B"), (3, "Sổ A")):
        resolved["transforms"][idx]["from_ref"] = ref
    resolved["transforms"][4]["params"]["union_columns"] = ["Ma", "Ma"]
    resolved["transforms"][4]["params"]["as"] = "Ma_Doi_soat"
    r1 = build_from_mapped(resolved, mapped, tenant_id=TENANT, name="Batch")
    assert r1["unresolved"] == []                        # batch converges (no residual gap)
    # …but this resolution leaves a branch feeding NOTHING — the DEAD_END_STEP gate refuses
    # it. A source-named from_ref reads that source's branch HEAD (intake-source-ref-lineage
    # R-1): A = T1→T4→T5→report, B = T2→T3 — ONE dead end, T3 (TD-0193: was 3, pre-R-1).
    assert r1["ok"] is False
    assert len([i for i in r1["issues"] if "không chuyển kết quả" in i]) == 1


def test_unresolved_model_flat_shape_and_step_id_derivation():
    # The reusable model's FLAT dict shape + step_id derivation (== f"T{transform_index+1}").
    from services.runtime.ai._intake_resolvable import (
        source_choice_unresolved,
        op_param_union_columns_unresolved,
        incomplete_union_unresolved,
    )

    sc = source_choice_unresolved(0, "filter", ["Nguồn A", "Nguồn B"])
    assert sc == {
        "step_id": "T1", "transform_index": 0, "kind": "source_choice",
        "label": sc["label"], "field": "from_ref", "options": ["Nguồn A", "Nguồn B"],
    }
    assert isinstance(sc["label"], str) and sc["label"]

    op = op_param_union_columns_unresolved(4, "merge")
    assert op["step_id"] == "T5" and op["transform_index"] == 4
    assert op["kind"] == "op_param" and op["field"] == "union_columns" and op["options"] == []

    # incomplete_union_unresolved fires ONLY for a merge/union with empty union_columns.
    empty_union = {"operations": [{"kind": "merge", "params": {"mode": "union", "union_columns": []}}]}
    assert incomplete_union_unresolved(empty_union, 4, "merge") is not None
    full_union = {"operations": [{"kind": "merge", "params": {"mode": "union", "union_columns": ["K"]}}]}
    assert incomplete_union_unresolved(full_union, 4, "merge") is None
    join_op = {"operations": [{"kind": "merge", "params": {"mode": "join", "join_key": ["K"]}}]}
    assert incomplete_union_unresolved(join_op, 4, "join") is None


# ── join_inputs resolvable (spec intake-branch-wiring-trial-gate R-2, TD-0032 B2) ──


def _mapped_refs(refs: list[str]) -> dict:
    """A minimal confirmed MappedProposal: each element_ref confirmed (unknown=False)."""
    return {"mapped": [{"element_ref": r, "unknown": False} for r in refs]}


def test_midchain_join_missing_refs_degrades_to_join_inputs_not_silent_single_input():
    """A 2-input JOIN (left_on/right_on) with NO left_ref/right_ref, mid-chain over 2
    sources, must DEGRADE to a ``join_inputs`` unresolved DRAFT (wired to 2 producers) —
    NOT silently linear-wire to ONE input (the B2 defect that dropped the join's 2nd
    table). The build stays ok=True (degrade, never dead-end) with no orphan source."""
    intake = {
        "sources": [
            {"name": "A", "kind": "file", "role": "input"},
            {"name": "B", "kind": "file", "role": "input"},
        ],
        "transforms": [
            {"op": "filter", "from_ref": "A",
             "params": {"mode": "keep", "match": "all",
                        "conditions": [{"op": "!=", "value": "", "column": "k"}]}},
            {"op": "join",
             "params": {"how": "left", "left_on": ["k"], "right_on": ["k"]}},
        ],
        "output": [{"name": "Out", "format": "xlsx", "columns": ["k"]}],
    }
    mapped = _mapped_refs(["sources[0]", "sources[1]", "transforms[0]", "transforms[1]"])
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name=NAME)
    kinds = [u.get("kind") for u in res.get("unresolved", [])]
    assert "join_inputs" in kinds, f"expected a join_inputs gap, got {kinds}"
    # Degrade — never dead-end — and no orphaned source (the 2nd producer is wired).
    assert res.get("ok") is True, res.get("issues")
    join_gap = next(u for u in res["unresolved"] if u["kind"] == "join_inputs")
    assert join_gap["field"] == "join_refs"
    assert join_gap["step_id"] == "T2"
    assert join_gap["options"]  # candidate producers to pick from


def test_join_with_explicit_refs_does_not_emit_join_inputs():
    """No-regression: a join whose left_ref/right_ref RESOLVE (a prior step + a source)
    wires both explicitly and emits NO join_inputs gap (the degrade path is additive —
    only fires when refs are absent/unresolvable)."""
    intake = {
        "sources": [
            {"name": "A", "kind": "file", "role": "input"},
            {"name": "B", "kind": "file", "role": "input"},
        ],
        "transforms": [
            {"op": "filter", "from_ref": "A",
             "params": {"mode": "keep", "match": "all",
                        "conditions": [{"op": "!=", "value": "", "column": "k"}]}},
            {"op": "join", "left_ref": "T1", "right_ref": "B",
             "params": {"how": "left", "left_on": ["k"], "right_on": ["k"]}},
        ],
        "output": [{"name": "Out", "format": "xlsx", "columns": ["k"]}],
    }
    mapped = _mapped_refs(["sources[0]", "sources[1]", "transforms[0]", "transforms[1]"])
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name=NAME)
    kinds = [u.get("kind") for u in res.get("unresolved", [])]
    assert "join_inputs" not in kinds, f"explicit-ref join must not degrade, got {kinds}"


def test_clean_single_source_chain_emits_no_unresolved_determinism():
    """No-regression: a clean single-source linear chain builds byte-identically with
    NO unresolved (the degrade paths never fire when nothing is ambiguous)."""
    intake = {
        "sources": [{"name": "A", "kind": "file", "role": "input"}],
        "transforms": [
            {"op": "filter",
             "params": {"mode": "keep", "match": "all",
                        "conditions": [{"op": "!=", "value": "", "column": "k"}]}},
        ],
        "output": [{"name": "Out", "format": "xlsx", "columns": ["k"]}],
    }
    mapped = _mapped_refs(["sources[0]", "transforms[0]"])
    r1 = build_from_mapped(intake, mapped, tenant_id=TENANT, name=NAME)
    r2 = build_from_mapped(intake, mapped, tenant_id=TENANT, name=NAME)
    assert r1.get("ok") is True and not r1.get("unresolved")
    assert _stable(r1["definition"]) == _stable(r2["definition"])  # determinism


# ── R-3 deterministic from_ref inference (spec intake-branch-wiring-trial-gate) ──


def _two_source_branch_intake():
    """2 sources (A, B) + a branch filter referencing a column UNIQUE to B, with NO
    from_ref → ambiguous. A downstream merge fans them in (so degrade, not refuse)."""
    return {
        "sources": [
            {"name": "A", "kind": "file", "role": "input"},
            {"name": "B", "kind": "file", "role": "input"},
        ],
        "transforms": [
            {"op": "filter",  # index 0 — no from_ref, references 'onlyB' (unique to B)
             "params": {"mode": "keep", "match": "all",
                        "conditions": [{"op": "!=", "value": "", "column": "onlyB"}]}},
            {"op": "merge", "params": {"mode": "union", "union_columns": ["k"]},
             "left_ref": "T1", "right_ref": "A"},
        ],
        "output": [{"name": "Out", "format": "xlsx", "columns": ["k"]}],
    }


def test_inference_resolves_branch_source_from_unique_column_match():
    """R-3: when the branch step's referenced column belongs to EXACTLY ONE known source
    header (source_columns), the builder INFERS that source (wires to it) and emits NO
    source_choice gap — no manual pick needed."""
    intake = _two_source_branch_intake()
    mapped = _mapped_refs(["sources[0]", "sources[1]", "transforms[0]", "transforms[1]"])
    src_cols = {"A": ["k", "onlyA"], "B": ["k", "onlyB"]}  # 'onlyB' unique to B
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name=NAME, source_columns=src_cols)
    kinds = [u.get("kind") for u in res.get("unresolved", [])]
    assert "source_choice" not in kinds, f"inference should resolve the branch, got {kinds}"


def test_inference_absent_falls_back_to_source_choice():
    """No-regression: WITHOUT source_columns (header unknown), the ambiguous branch step
    still DEGRADES to a source_choice gap (the existing degrade behaviour is unchanged)."""
    intake = _two_source_branch_intake()
    mapped = _mapped_refs(["sources[0]", "sources[1]", "transforms[0]", "transforms[1]"])
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name=NAME)  # no source_columns
    kinds = [u.get("kind") for u in res.get("unresolved", [])]
    assert "source_choice" in kinds, f"no headers → must degrade to source_choice, got {kinds}"


def test_inference_ambiguous_column_stays_source_choice():
    """R-3 strict: a referenced column present in ≥2 source headers is NOT uniquely
    inferable → the builder keeps the source_choice gap (never mis-infers)."""
    intake = _two_source_branch_intake()
    mapped = _mapped_refs(["sources[0]", "sources[1]", "transforms[0]", "transforms[1]"])
    src_cols = {"A": ["k", "onlyB"], "B": ["k", "onlyB"]}  # 'onlyB' in BOTH → ambiguous
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name=NAME, source_columns=src_cols)
    kinds = [u.get("kind") for u in res.get("unresolved", [])]
    assert "source_choice" in kinds, f"ambiguous match must NOT infer, got {kinds}"


def test_two_source_fanin_merge_carries_expected_parts():
    # T-2 / R-2 (spec intake-source-binding): the intake fan-in merge (join) over 2 sources
    # carries expected_parts=2 so a mis-wired single-input merge fails CLOSED at runtime
    # (merge.py) rather than silently concatenating one frame ("join mất vế 2"). Defense-in-depth
    # complementing MR-372's build-time join_inputs gate.
    intake = _two_source_intake([
        {"op": "join", "params": {"on": ["Key"], "how": "outer"}, "description": "Ghép."},
    ])
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Fan-in EP")
    assert res["ok"] is True, res.get("issues")
    join_op = _spec_of(_steps_by_id(res["definition"])["transform_0_join"])["operations"][0]
    assert join_op["kind"] == "merge"
    assert join_op["params"]["mode"] == "join"
    assert join_op["params"]["expected_parts"] == 2   # == the number of wired sources
    assert join_op["input_ref"] == ["bi_data", "cqt_data"]


def test_union_fanin_does_not_carry_expected_parts():
    # T-2 preserves mode=union UNTOUCHED (its per-column projection has its own guard, and the
    # union unit contract asserts an exact params dict): a bare union over 2 sources degrades to
    # op_param (union_columns) WITHOUT an expected_parts key added.
    intake = _two_source_intake([
        {"op": "merge", "params": {"mode": "union"}, "description": "Hợp nhất khóa."},
    ])
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="Union no EP")
    assert res["ok"] is True, res.get("issues")
    union_op = _spec_of(_steps_by_id(res["definition"])["transform_0_merge"])["operations"][0]
    assert union_op["params"]["mode"] == "union"
    assert "expected_parts" not in union_op["params"]
