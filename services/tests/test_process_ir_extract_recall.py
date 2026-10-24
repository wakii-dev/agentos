"""teach-compose-v2 x1 — G-S1: the step list is checked against the instruction it came from.

* clauses no element's evidence covers ⇒ ONE more step call for exactly those clauses; an
  answer outside them (a restated covered clause, an unlocated quote) is not a new step;
* a one-table step kind (clean / aggregate) reading N streams ⇒ N steps, one per stream, the
  consumers rewired — before the rule calls, so each side gets its own Rule IR.

Pure parts are tested directly; the wiring through the real gateway with the per-tool double
of ``test_process_ir_extract`` (same fixtures).
"""
from __future__ import annotations

from typing import Any

from services.runtime.ai.process_ir.coverage import (
    answering, merge_in_order, uncovered_clauses,
)
from services.runtime.ai.process_ir.derive import split_per_input
from services.runtime.ai.process_ir.extract import RULE_STEP_KINDS
from services.tests.test_process_ir_extract import (  # noqa: F401 — pytest fixture by import
    SOURCE, STEP, TURN, _ev, _happy, _run, llm,
)

T = ("Em tải file bán hàng, bỏ dòng có trạng thái Huỷ, cộng doanh thu theo cửa hàng. "
     "Rồi xuất file kết quả.")


def _step(sid: str, quote: str, inputs: list[str] | None = None, kind: str = "clean"
          ) -> dict[str, Any]:
    return {"id": sid, "kind": kind, "inputs": inputs or ["src_a"],
            "evidence": [{"turn": 0, "quote": quote}]}


# ── coverage (pure) ─────────────────────────────────────────────────────────

def test_uncovered_clauses_are_the_clauses_no_evidence_overlaps():
    els = [{"id": "src_a", "evidence": [{"turn": 0, "quote": "Em tải file bán hàng"}]},
           _step("stp_drop", "bỏ dòng có trạng thái Huỷ")]
    gaps = uncovered_clauses([T], els)
    assert [g[3] for g in gaps] == ["cộng doanh thu theo cửa hàng", "Rồi xuất file kết quả"]
    t, a, b, text = gaps[0]
    assert (t, T[a:b]) == (0, text)


def test_pasted_data_and_short_clauses_are_not_clauses():
    turn = T + "\nfile.xlsx: Cửa hàng | Doanh thu | Trạng thái\nA, 1, Huỷ"
    covered = [_step("stp_x", T)]
    assert uncovered_clauses([turn], covered) == []  # data block lines are never clauses
    assert uncovered_clauses(["Rồi, sau đó."], []) == []  # < MIN_CLAUSE_WORDS


def test_only_answers_inside_an_uncovered_clause_are_kept():
    gaps = uncovered_clauses([T], [_step("stp_drop", "bỏ dòng có trạng thái Huỷ")])
    new = _step("stp_sum", "cộng doanh thu theo cửa hàng", kind="aggregate")
    again = _step("stp_drop_2", "bỏ dòng có trạng thái Huỷ")       # restates a covered one
    nowhere = _step("stp_ghost", "lọc theo vùng miền")               # quote not in the turn
    assert answering([again, new, nowhere], gaps, [T]) == [new]


def test_recalled_steps_are_placed_where_the_person_said_them():
    first = _step("stp_drop", "bỏ dòng có trạng thái Huỷ")
    last = _step("stp_out", "Rồi xuất file kết quả")
    mid = _step("stp_sum", "cộng doanh thu theo cửa hàng")
    out = merge_in_order([first, last], [mid], [T])
    assert [s["id"] for s in out] == ["stp_drop", "stp_sum", "stp_out"]


# ── one-table kinds per input (pure) ────────────────────────────────────────

def test_a_one_table_step_over_two_streams_becomes_one_step_per_stream():
    steps = [{"id": "stp_gop", "kind": "merge_concat", "inputs": ["src_a", "src_b"]},
             {"id": "stp_lam_sach", "kind": "clean", "inputs": ["stp_gop", "src_bi"],
              "name": "Làm sạch", "evidence": [{"turn": 0, "quote": "Làm sạch hai bên"}]},
             {"id": "stp_doi_soat", "kind": "reconcile", "inputs": ["stp_lam_sach"]}]
    out = split_per_input(steps, RULE_STEP_KINDS, {"stp_gop": "Gộp", "src_bi": "BI"})
    assert [(s["id"], s["inputs"]) for s in out] == [
        ("stp_gop", ["src_a", "src_b"]),               # merge reads N by definition: untouched
        ("stp_lam_sach_stp_gop", ["stp_gop"]),
        ("stp_lam_sach_src_bi", ["src_bi"]),
        ("stp_doi_soat", ["stp_lam_sach_stp_gop", "stp_lam_sach_src_bi"])]
    assert out[2]["name"] == "Làm sạch — BI" and out[2]["evidence"] == steps[1]["evidence"]
    assert steps[1]["inputs"] == ["stp_gop", "src_bi"]  # pure: the input is not mutated


def test_split_ids_stay_unique():
    steps = [{"id": "stp_c_src_a", "kind": "clean", "inputs": ["src_x"]},
             {"id": "stp_c", "kind": "aggregate", "inputs": ["src_a", "src_b"]}]
    ids = [s["id"] for s in split_per_input(steps, RULE_STEP_KINDS, {})]
    assert ids == ["stp_c_src_a", "stp_c_src_a_2", "stp_c_src_b"]


# ── wiring through the real gateway ─────────────────────────────────────────

def test_a_clause_the_step_call_dropped_is_asked_again_before_the_rule_calls(llm):
    script = _happy()
    script["submit_step"] = [{"items": []}, {"items": [STEP]}]  # dropped, then recalled
    double = llm(script)
    res = _run()
    assert [s["id"] for s in res.elements["steps"]] == ["stp_clean"]
    assert res.elements["steps"][0]["rule"]  # recalled BEFORE the rule calls
    step_calls = [c for c in double.calls if c["tool"] == "submit_step"]
    assert len(step_calls) == 2
    recall = step_calls[1]["user_prompt"]
    assert "no known element covers yet" in recall
    assert "- [turn 0] Bỏ các dòng có Trạng thái là Đã hủy" in recall
    assert "Bỏ các dòng" not in step_calls[0]["user_prompt"].split("Known elements")[-1]


def test_no_recall_call_when_every_clause_is_covered(llm):
    script = _happy()
    script["submit_step"] = [{"items": [{**STEP, "evidence": [{"turn": 0, "quote": TURN}]}]}]
    double = llm(script)
    _run()
    assert double.tools().count("submit_step") == 1


def test_one_rule_call_per_stream_after_the_split(llm):
    other = {**SOURCE, "id": "src_portal", "name": "Cổng", "evidence": _ev("trên cổng bán hàng")}
    script = _happy()
    script["submit_source"] = [{"items": [SOURCE, other]}]
    script["submit_step"] = [{"items": [{**STEP, "inputs": ["src_sales", "src_portal"]}]}]
    double = llm(script)
    res = _run()
    assert [(s["id"], s["inputs"]) for s in res.elements["steps"]] == [
        ("stp_clean_src_sales", ["src_sales"]), ("stp_clean_src_portal", ["src_portal"])]
    assert double.tools().count("submit_rule") == 2
