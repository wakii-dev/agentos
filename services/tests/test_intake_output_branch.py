"""Per-output ``from_ref`` routing — the empty-main-report fix (intake-dag-wiring, output branch).

Root cause this pins: ``intake_builder`` Pass 3 wired EVERY declared output to the TERMINAL
(last) transform. When a process BRANCHES — a MAIN "summary BY X" report that must read an
aggregate step + a SIDE-BRANCH QC report that reads a QC filter step — both reports collapsed
onto the last (QC, near-empty) transform, so the MAIN report came out EMPTY while the run still
reported ``succeeded``. The generic fix: a deliverable may NAME its producer via ``from_ref``
(a source display-name or a prior step id ``"Tn"`` — the SAME vocabulary transforms use), and
the builder routes each report to its OWN producer.

These tests are GENERIC (a region-summary + null-cost-QC pattern, NOT any one workflow): they
assert the BUILDER wires by from_ref, refuses an unresolvable ref, and stays byte-identical when
from_ref is absent (back-compat). Deterministic, no I/O — identical in mock and live CI.
"""
from __future__ import annotations

import copy
import json

from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai.intake_mapper import map_intake

TENANT = "fptshop"
NAME = "Tổng hợp doanh thu theo vùng"


def _branched_intake() -> dict:
    """ONE source → clean(T1) → [aggregate-by-region(T2, from T1)] + [QC null-cost(T3, from T1)];
    outputs: main summary reads T2 (the aggregate), QC list reads T3 (the QC filter)."""
    return {
        "goal": "Tổng hợp doanh thu theo vùng và liệt kê dòng thiếu giá vốn.",
        "sources": [
            {"name": "Báo cáo bán hàng", "kind": "file", "auth": "none", "match": "*.csv",
             "role": "input", "description": "Giao dịch bán hàng theo ngày."},
            {"name": "Doanh thu theo vùng", "kind": "file", "auth": "none", "role": "output",
             "description": "Bảng tổng hợp doanh thu từng vùng."},
            {"name": "Dòng thiếu giá vốn", "kind": "file", "auth": "none", "role": "output",
             "description": "Các dòng thiếu giá vốn để kiểm tra."},
        ],
        "sessions": [],
        "transforms": [
            {"op": "filter",
             "params": {"mode": "keep", "match": "all",
                        "conditions": [{"column": "Doanh thu", "op": "!=", "value": "0"}]},
             "description": "Giữ dòng doanh thu khác 0."},
            {"op": "group",
             "params": {"by": ["Vùng"], "agg": {"Doanh thu": "sum", "Giá vốn": "sum"}},
             "from_ref": "T1", "description": "Tổng hợp doanh thu, giá vốn theo vùng."},
            {"op": "filter",
             "params": {"mode": "keep", "match": "all",
                        "conditions": [{"column": "Giá vốn", "op": "==", "value": "null"}]},
             "from_ref": "T1", "description": "Phát hiện dòng thiếu giá vốn."},
        ],
        "output": [
            {"name": "Doanh thu theo vùng", "format": "xlsx", "from_ref": "T2",
             "description": "Bảng tổng hợp doanh thu, giá vốn theo vùng."},
            {"name": "Dòng thiếu giá vốn", "format": "xlsx", "from_ref": "T3",
             "description": "Các dòng thiếu giá vốn."},
        ],
        "schedule": {"mode": "manual"},
    }


def _build(intake: dict) -> dict:
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    return build_from_mapped(intake, mapped, tenant_id=TENANT, name=NAME)


def _steps(defn: dict) -> dict[str, dict]:
    return {s["id"]: s for s in defn["steps"]}


def _op_kind(step: dict) -> str:
    ops = ((step.get("config") or {}).get("skill_spec") or {}).get("operations") or []
    return ops[0].get("kind") if ops else ""


def _incoming_source(defn: dict, target_id: str) -> str:
    srcs = [e["source"] for e in defn["edges"] if e["target"] == target_id]
    assert len(srcs) == 1, f"{target_id} must have exactly one incoming edge, got {srcs}"
    return srcs[0]


def _skill_spec(step: dict) -> dict:
    return (step.get("config") or {}).get("skill_spec") or {}


def _first_op(step: dict) -> dict:
    ops = _skill_spec(step).get("operations") or []
    return ops[0] if ops else {}


# ── 1. from_ref routes each report to its OWN producer ────────────────────────────


def test_main_report_reads_aggregate_qc_report_reads_qc_filter():
    res = _build(_branched_intake())
    assert res["ok"] is True, res.get("issues")
    defn = res["definition"]
    steps = _steps(defn)

    # report_output_0 == outputs[0] (the MAIN summary, from_ref T2 → the aggregate step).
    # report_output_1 == outputs[1] (the QC list, from_ref T3 → the QC filter step).
    main_src = _incoming_source(defn, "report_output_0")
    qc_src = _incoming_source(defn, "report_output_1")

    # The MAIN report is fed by the AGGREGATE op (NOT a filter) — the root-cause assertion:
    # before the fix it was fed by the terminal QC filter and came out empty.
    assert _op_kind(steps[main_src]) == "aggregate", (
        f"main report fed by {main_src} (op={_op_kind(steps[main_src])}), expected aggregate"
    )
    # The QC report is fed by the QC FILTER (a transform op).
    assert _op_kind(steps[qc_src]) == "transform"
    # They are DISTINCT producers — the main report is NOT starved by the QC subset.
    assert main_src != qc_src

    # The main report's declared input_ref is the aggregate's produced output (shape check).
    main_report = steps["report_output_0"]
    main_in = ((main_report.get("config") or {}).get("skill_spec") or {})["operations"][0]["input_ref"]
    agg_out = ((steps[main_src].get("config") or {}).get("skill_spec") or {})["outputs"][0]["name"]
    assert main_in == agg_out


# ── 2. back-compat: NO from_ref ⇒ historic terminal fan-out (both read the last transform) ──


def test_without_from_ref_both_reports_read_terminal():
    intake = _branched_intake()
    for o in intake["output"]:
        o.pop("from_ref", None)
    for t in intake["transforms"]:
        t.pop("from_ref", None)  # plain linear chain T1→T2→T3
    res = _build(intake)
    assert res["ok"] is True, res.get("issues")
    defn = res["definition"]
    main_src = _incoming_source(defn, "report_output_0")
    qc_src = _incoming_source(defn, "report_output_1")
    # Both reports read the SAME terminal node (the historic single-terminal fan-out).
    assert main_src == qc_src


# ── 3. unresolvable from_ref ⇒ fail-loud refusal (R-4: never silent terminal fallback) ──


def test_unresolvable_output_from_ref_refuses():
    intake = _branched_intake()
    intake["output"][0]["from_ref"] = "T99"  # no such step
    res = _build(intake)
    assert res["ok"] is False
    assert any("T99" in str(i) for i in res["issues"]), res["issues"]


# ── 4. determinism: same intake ⇒ byte-identical wiring ───────────────────────────


def test_branched_build_is_deterministic():
    a = _build(_branched_intake())
    b = _build(copy.deepcopy(_branched_intake()))
    assert a["ok"] and b["ok"]
    assert json.dumps(a["definition"], sort_keys=True, ensure_ascii=False) == \
        json.dumps(b["definition"], sort_keys=True, ensure_ascii=False)


# ── 5. SIDE-TAP: a side/QC transform with NO explicit from_ref (only an OUTPUT names it) ──
#       must NOT advance the linear backbone — the QC-filter-empties-the-main-chain defect.
#
# Distinct from §1: there the branch transforms carry their OWN `from_ref` (T2/T3 read T1
# explicitly), so they wire off the linear prior by the EXISTING explicit-ref path. HERE the
# QC branch T2 has NO transform-level ref — only the side OUTPUT names it (from_ref=T2). Before
# the fix the builder chained T1→T2→T3→T4→T5 linearly, so T3 consumed the near-empty QC output
# of T2 and the main compute chain (revenue → derive → group) collapsed → downstream
# "column not found". The fix detects T2 as a SIDE TAP (output-referenced, non-terminal) and
# wires it WITHOUT advancing the backbone, so T3 keeps reading T1. Generic: keyed purely on the
# from_ref↔step-id shape (synthetic column/op names; no use-case markers).


def _side_tap_intake() -> dict:
    """ONE source → T1 filter (scope) → T2 filter (QC SIDE branch, NO transform-level from_ref)
    → T3 filter (valid rows) → T4 derive → T5 group. Two outputs: the MAIN reads the terminal
    T5 (group), the SIDE reads the MIDDLE T2 (the QC branch) via from_ref. T2 is referenced ONLY
    by the side output — the exact shape Fix B targets. Synthetic names — no use-case hardcode."""
    return {
        "goal": "Tổng hợp theo nhóm, kèm một nhánh kiểm tra phụ.",
        "sources": [
            {"name": "Nguồn dữ liệu", "kind": "file", "auth": "none", "match": "*.csv",
             "role": "input", "description": "Dữ liệu giao dịch thô."},
            {"name": "Bảng tổng hợp", "kind": "file", "auth": "none", "role": "output",
             "description": "Kết quả tổng hợp chính."},
            {"name": "Dòng cần kiểm tra", "kind": "file", "auth": "none", "role": "output",
             "description": "Nhánh kiểm tra phụ (QC)."},
        ],
        "sessions": [],
        "transforms": [
            # T1 — main-backbone head (scope filter).
            {"op": "filter",
             "params": {"mode": "keep", "match": "all",
                        "conditions": [{"column": "scope", "op": "==", "value": "1"}]},
             "description": "Giới hạn phạm vi."},
            # T2 — SIDE/QC branch. NO transform-level from_ref; only the side OUTPUT names it.
            {"op": "filter",
             "params": {"mode": "keep", "match": "all",
                        "conditions": [{"column": "val", "op": "==", "value": "null"}]},
             "description": "Nhánh phát hiện dữ liệu thiếu (kiểm tra)."},
            # T3 — main-backbone continues (keep valid rows). MUST read T1, not the QC tap T2.
            {"op": "filter",
             "params": {"mode": "keep", "match": "all",
                        "conditions": [{"column": "val", "op": "!=", "value": "null"}]},
             "description": "Giữ các dòng hợp lệ."},
            # T4 — derive a computed column off the valid rows.
            {"op": "derive",
             "params": {"as": "computed", "kind": "sub", "left": "a", "right": "b"},
             "description": "Tính cột phái sinh."},
            # T5 — terminal aggregate (the MAIN summary producer).
            {"op": "group",
             "params": {"by": ["region"], "agg": {"amount": "sum"}},
             "description": "Tổng hợp theo nhóm."},
        ],
        "output": [
            # MAIN reads the terminal aggregate T5.
            {"name": "Bảng tổng hợp", "format": "xlsx", "from_ref": "T5",
             "description": "Kết quả tổng hợp chính."},
            # SIDE reads the MIDDLE QC branch T2 (the tap) — the only reference to T2.
            {"name": "Dòng cần kiểm tra", "format": "xlsx", "from_ref": "T2",
             "description": "Nhánh kiểm tra phụ."},
        ],
        "schedule": {"mode": "manual"},
    }


def test_side_tap_does_not_advance_backbone_and_both_outputs_resolve():
    res = _build(_side_tap_intake())
    assert res["ok"] is True, res.get("issues")
    defn = res["definition"]
    steps = _steps(defn)

    # ALL FIVE transforms are real wired steps — the side tap is NOT dropped (count unchanged).
    transform_ids = sorted(sid for sid in steps if sid.startswith("transform_"))
    assert transform_ids == [
        "transform_0_filter", "transform_1_filter", "transform_2_filter",
        "transform_3_derive", "transform_4_group",
    ], transform_ids

    # ── CORE Fix-B assertion: the post-tap transform T3 reads T1's node (the main upstream),
    #    NOT the side/QC tap T2. Before the fix the chain was T1→T2→T3 (linear), so T3 consumed
    #    the near-empty QC output and the main chain collapsed.
    assert steps["transform_2_filter"]["depends_on"] == ["transform_0_filter"]
    assert "transform_1_filter" not in (steps["transform_2_filter"]["depends_on"] or [])
    assert _incoming_source(defn, "transform_2_filter") == "transform_0_filter"

    # The tap itself reads the CURRENT upstream (T1) — it taps OFF the backbone, not from nothing.
    assert steps["transform_1_filter"]["depends_on"] == ["transform_0_filter"]

    # The main backbone past the tap is intact + linear: T1 → T3 → T4 → T5.
    assert steps["transform_3_derive"]["depends_on"] == ["transform_2_filter"]
    assert steps["transform_4_group"]["depends_on"] == ["transform_3_derive"]

    # ── Both outputs still resolve to their OWN producer (report_output_0 == outputs[0] MAIN,
    #    report_output_1 == outputs[1] SIDE): main ← terminal aggregate T5, side ← QC tap T2.
    assert _incoming_source(defn, "report_output_0") == "transform_4_group"
    assert _op_kind(steps["transform_4_group"]) == "aggregate"
    assert _incoming_source(defn, "report_output_1") == "transform_1_filter"
    assert _op_kind(steps["transform_1_filter"]) == "transform"

    # DISTINCT producers — the main summary is NOT starved by the QC tap (the reported defect).
    assert _incoming_source(defn, "report_output_0") != _incoming_source(defn, "report_output_1")


def test_side_tap_build_is_deterministic():
    a = _build(_side_tap_intake())
    b = _build(copy.deepcopy(_side_tap_intake()))
    assert a["ok"] and b["ok"]
    assert json.dumps(a["definition"], sort_keys=True, ensure_ascii=False) == \
        json.dumps(b["definition"], sort_keys=True, ensure_ascii=False)


# ── 6. unit contract for the pure tap-detection helper (output_branch_tap_steps) ──────


def test_output_branch_tap_steps_detects_referenced_non_terminal_only():
    from services.runtime.ai._intake_build_wiring import output_branch_tap_steps

    # 5 transforms (filter×3, derive, group), all confirmed; outputs read T2 (middle) + T5 (last).
    transforms = [
        {"op": "filter"}, {"op": "filter"}, {"op": "filter"}, {"op": "derive"}, {"op": "group"},
    ]
    confirmed = {f"transforms[{i}]" for i in range(5)}
    outputs = [{"from_ref": "T5"}, {"from_ref": "T2"}]
    # T2 is referenced + non-terminal → a tap; T5 is referenced but IS the terminal → NOT a tap.
    assert output_branch_tap_steps(outputs, transforms, confirmed) == {"T2"}

    # No output from_ref ⇒ no taps (back-compat: plain linear chain).
    assert output_branch_tap_steps([{"name": "x"}], transforms, confirmed) == set()
    # An output referencing ONLY the terminal ⇒ no taps (terminal is never a tap).
    assert output_branch_tap_steps([{"from_ref": "T5"}], transforms, confirmed) == set()
    # Two middle taps both detected (T2 + T3), terminal T5 excluded.
    assert output_branch_tap_steps(
        [{"from_ref": "T2"}, {"from_ref": "T3"}, {"from_ref": "T5"}], transforms, confirmed
    ) == {"T2", "T3"}


def test_output_branch_tap_steps_terminal_follows_confirmed_set():
    from services.runtime.ai._intake_build_wiring import output_branch_tap_steps

    transforms = [{"op": "filter"}, {"op": "filter"}, {"op": "group"}]
    # When only T1+T2 are confirmed, the terminal is T2 — so a ref to T2 is NOT a tap, but a
    # ref to T1 (non-terminal) IS. (T3 unconfirmed → not the terminal here.)
    confirmed = {"transforms[0]", "transforms[1]"}
    assert output_branch_tap_steps([{"from_ref": "T1"}, {"from_ref": "T2"}], transforms, confirmed) == {"T1"}
    # A ref to an UNBUILDABLE/unknown step id never matches a real step → no tap, no crash.
    assert output_branch_tap_steps([{"from_ref": "T99"}], transforms, confirmed) == set()
    # Defensive: non-list inputs degrade to empty (never raises).
    assert output_branch_tap_steps(None, None, set()) == set()


# ── 7. THREE-PLACE WIRING CONSISTENCY for the post-tap (revenue-analogue) transform ──
#
# The reported defect had a SECOND face beyond "the tap advanced the backbone": a workflow
# step wires its input in THREE places that MUST agree —
#   (1) the step-level node-inputs namespace   step['inputs'] = {name: '${ref}'}
#   (2) the skill_spec.inputs[].name
#   (3) the op's input_ref                       (+ the incoming DAG edge)
# A MANUAL re-wire that changed (2)+(3)+edge but NOT (1) made interpreter._resolve_ref raise
# 'unresolved input_ref' (it resolves the op input_ref against the node-inputs namespace).
# The COMPOSER cannot drift like that because spec_workflow._wire_inputs DERIVES (1) from (2),
# and (3) == (2) for a single-input op — all three come from the SAME (non-advanced) prev_output
# the tap left in place. These tests PROVE that and guard the invariant. Generic — synthetic
# names, no use-case literals.


def test_post_tap_transform_three_wiring_places_reference_shared_source_not_tap():
    res = _build(_side_tap_intake())
    assert res["ok"] is True, res.get("issues")
    defn = res["definition"]
    steps = _steps(defn)

    shared = "transform_0_filter"   # T1 main-backbone head (the shared source)
    tap = "transform_1_filter"      # T2 side/validation tap (named only by a side output)
    revenue = "transform_2_filter"  # T3 post-tap transform — MUST read the shared source

    shared_out = _skill_spec(steps[shared])["outputs"][0]["name"]
    tap_out = _skill_spec(steps[tap])["outputs"][0]["name"]

    rev = steps[revenue]
    place1 = rev.get("inputs")                                       # node-inputs namespace
    place2 = [i["name"] for i in _skill_spec(rev).get("inputs", [])]  # skill_spec.inputs
    place3 = _first_op(rev).get("input_ref")                         # op input_ref

    # (3) op.input_ref is the SHARED source output — the tap did NOT advance prev_output.
    assert place3 == shared_out, f"op.input_ref={place3!r} should be the shared source {shared_out!r}"
    assert place3 != tap_out, "op.input_ref must NOT point at the side/validation tap (downstream-chain-emptied defect)"

    # (2) skill_spec.inputs names EXACTLY the shared source output, and == op.input_ref.
    assert place2 == [shared_out] == [place3]

    # (1) the node-inputs namespace has a KEY == op.input_ref (else interpreter raises
    #     'unresolved input_ref'), bound to ${shared_out} — NOT ${tap_out}. This is the
    #     place the manual re-wire forgot; the composer derives it from (2)/(3) so it agrees.
    assert isinstance(place1, dict)
    assert place3 in place1, f"node-inputs namespace {place1!r} is MISSING op.input_ref {place3!r}"
    assert place1[place3] == "${" + shared_out + "}"
    assert place1[place3] != "${" + tap_out + "}"

    # (4) the incoming DAG edge is from the shared source, not the tap.
    assert _incoming_source(defn, revenue) == shared
    assert _incoming_source(defn, revenue) != tap


def test_built_branched_definition_resolves_through_real_interpreter():
    """End-to-end: parse_workflow accepts the built definition AND the REAL interpreter
    (Interpreter._resolve_data → _resolve_ref) resolves EVERY built step's op refs against
    the node-inputs namespace the executor seeds — proving no 'unresolved input_ref' for the
    branched (side-tap) build, i.e. the three wiring places are interpreter-coherent."""
    import re

    import pandas as pd

    from services.runtime.dsl import parse_workflow
    from services.runtime.specs.interpreter import Interpreter, InterpreterError

    res = _build(_side_tap_intake())
    assert res["ok"] is True, res.get("issues")
    defn = res["definition"]
    parse_workflow(defn)  # the built definition is a structurally valid WorkflowDefinition

    steps = _steps(defn)
    # ctx.vars analogue: each declared step-output name → a synthetic frame (what the
    # executor flattens prior step outputs into before resolving ${ref} bindings).
    outputs = {
        o["name"]: pd.DataFrame({"_probe": [1]})
        for st in steps.values()
        for o in _skill_spec(st).get("outputs", []) or []
        if o.get("name")
    }
    ref_pat = re.compile(r"\$\{\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\}")
    interp = Interpreter()
    for sid, st in steps.items():
        op = _first_op(st)
        if not op:
            continue
        # Seed the namespace exactly as the executor: resolve each step['inputs'] ${ref}.
        ns: dict[str, object] = {}
        for in_name, binding in (st.get("inputs") or {}).items():
            m = ref_pat.fullmatch(str(binding).strip()) if isinstance(binding, str) else None
            target = m.group(1) if m else in_name
            ns[in_name] = outputs.get(target, pd.DataFrame({"_probe": [1]}))
        try:
            interp._resolve_data(op, ns)  # raises InterpreterError on an unresolved ref
        except InterpreterError as exc:  # the exact 'unresolved input_ref' failure class
            raise AssertionError(f"{sid}: interpreter could not resolve op input_ref: {exc}")
        except Exception:  # noqa: BLE001 — a non-ref error still proves the ref RESOLVED
            pass
