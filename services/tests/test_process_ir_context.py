"""teach-compose-v2 T-31 — budgeted context assembler (R-29, R-30, D-33).

``process_ir/context.py`` decides what a model sees in a long lesson: the lesson state is the
source of truth, the required part (target IR + current turn + its evidence turns +
vocabulary) always goes, the optional parts are cut item by item in the fixed order
O4 → O2 → O3 → O1, and a required part over budget never reaches the model
(``CONTEXT_BUDGET_EXCEEDED`` + a split question). Also pinned: byte-for-byte determinism,
turns routed to other skills / general turns never selected, locked skills only as read-only
summaries, original turn indices in the request schema, and the v3 plan-phase budget gate in
``extract``. The LLM is a recording double (``complete_with_tool``); assembler tests are pure.
"""
from __future__ import annotations

import ast
import copy
from pathlib import Path
from typing import Any

import pytest
from prometheus_client import REGISTRY

from services.runtime.ai.process_ir import context as ctx
from services.runtime.ai.process_ir import extract as ex
from services.runtime.ai.process_ir import prompts
from services.runtime.ai.process_ir.enums import ContextCallKind, ContextPart, IrElement

K = ContextCallKind

TURNS = [
    "Mỗi ngày em tải file don_hang.xlsx trên cổng bán hàng.",                   # 0  A
    "Bỏ các dòng có Trạng thái là Đã hủy.",                                     # 1  B
    "Tải sao kê ngân hàng sao_ke.xlsx.",                                        # 2  C
    "Ghép đơn với sao kê theo Mã đơn.",                                         # 3  D
    "Hôm nay em làm 3 kho, chờ 5 phút nhé.",                                    # 4  general
    "Ở bước B nhớ bỏ cả dòng Trạng thái là Trả hàng.",                          # 5  B
    "Bước D ghép theo cả Ngày.",                                                # 6  D
    "B: nếu Thành tiền âm thì cũng bỏ.",                                        # 7  B
    "Không rõ là bước nào.",                                                    # 8  ambiguous
    "B: giữ lại dòng có Ghi chú.",                                              # 9  B
    "Bước B còn sai, dòng Đã hủy vẫn còn.",                                     # 10 B
    "B lại: bỏ dòng Trạng thái Lỗi.",                                           # 11 B
    "Sửa B: bỏ dòng thiếu Mã đơn.",                                             # 12 B (current)
]
CURRENT = 12


def _ev(turn: int, quote: str) -> list[dict[str, Any]]:
    assert quote in TURNS[turn]
    return [{"turn": turn, "quote": quote}]


def _ir(**review: str) -> dict[str, Any]:
    ir = {
        "ir_version": "2.1",
        "sources": [
            {"id": "src_don", "letter": "A", "name": "Đơn hàng", "acquire": "upload",
             "sample_file": "don_hang.xlsx", "columns": ["Mã đơn", "Trạng thái", "Thành tiền"],
             "evidence": _ev(0, "tải file don_hang.xlsx")},
            {"id": "src_sao_ke", "letter": "C", "name": "Sao kê", "acquire": "upload",
             "sample_file": "sao_ke.xlsx", "columns": ["Mã đơn", "Số tiền"],
             "evidence": _ev(2, "Tải sao kê ngân hàng")}],
        "steps": [
            {"id": "stp_loc", "letter": "B", "name": "Lọc đơn huỷ", "kind": "clean",
             "inputs": ["src_don"],
             "rule": {"steps": [{"drop_rows": {"cmp": "eq", "left": {"col": "Trạng thái"},
                                               "right": {"lit": "Đã hủy"}}}]},
             "evidence": _ev(1, "Bỏ các dòng có Trạng thái là Đã hủy")},
            {"id": "stp_ghep", "letter": "D", "name": "Ghép sao kê", "kind": "join",
             "inputs": ["stp_loc", "src_sao_ke"],
             "join": {"keys": [{"left": "Mã đơn", "right": "Mã đơn"}]},
             "evidence": _ev(3, "Ghép đơn với sao kê theo Mã đơn")}],
        "outputs": [{"id": "out_kq", "letter": "E", "name": "Báo cáo", "format": "xlsx",
                     "input": "stp_ghep", "evidence": _ev(3, "Ghép đơn")}],
        "notifications": [], "approvals": [], "params": [], "questions": [],
    }
    for eid, state in review.items():
        for section in ("sources", "steps", "outputs"):
            for el in ir[section]:
                if el["id"] == eid:
                    el["review"] = {"state": state}
    return ir


def _entry(turn: int, route: str, *skills: str) -> dict[str, Any]:
    return {"turn": turn, "message_id": f"tcm_{turn}", "at": "2026-10-23T08:00:00Z",
            "route": route, "skill_ids": list(skills)}


LOOP = {"lesson_schema": "1", "phase": "skills", "cursor": "stp_loc", "focus_stack": [],
        "turn_index": [_entry(0, "cursor", "src_don"), _entry(1, "cursor", "stp_loc"),
                       _entry(2, "cursor", "src_sao_ke"), _entry(3, "cursor", "stp_ghep"),
                       _entry(4, "general"), _entry(5, "explicit", "stp_loc"),
                       _entry(6, "explicit", "stp_ghep"), _entry(7, "explicit", "stp_loc"),
                       _entry(8, "ambiguous", "stp_loc"),  # ambiguous never selected
                       _entry(9, "explicit", "stp_loc"), _entry(10, "explicit", "stp_loc"),
                       _entry(11, "explicit", "stp_loc"), _entry(12, "explicit", "stp_loc")],
        "skills": {}}
SAMPLES = [{"file": "don_hang.xlsx", "columns": ["Mã đơn", "Trạng thái", "Thành tiền"],
            "rows": [["D1", "Đã hủy", 100], ["D2", "Hoàn tất", 200], ["D3", "Lỗi", -5],
                     ["D4", "Hoàn tất", 7]]},
           {"file": "sao_ke.xlsx", "columns": ["Mã đơn", "Số tiền"],
            "rows": [["D1", 100], ["D2", 200]]}]
#: kind → target used in the per-kind cases (edit kinds edit B; others route around B / none).
TARGETS = {K.PLAN_ELEMENT: None, K.SKILL_CORRECT: "stp_loc", K.RULE_CORRECT: "stp_loc",
           K.SKILL_ADD: None, K.WIRING_FALLBACK: "stp_loc", K.ROUTE_CLASSIFY: "stp_loc"}
BIG = ctx.Budget(1_000_000, None)


def _assemble(kind: K, *, budget: ctx.Budget | None = None, ir: dict | None = None,
              loop: dict | None = None, target: Any = "default", **kw: Any):
    return ctx.assemble(kind, ir=ir or _ir(), loop=loop or LOOP, turns=TURNS, samples=SAMPLES,
                        target=TARGETS[kind] if target == "default" else target,
                        current_turn=CURRENT, budget=budget, **kw)


def _metric(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


def _part_items(c: ctx.AssembledContext, required: set[int]) -> dict[ContextPart, int]:
    return {ContextPart.OTHER_SKILL_LINES: len(c.other_skills),
            ContextPart.SKILL_TURNS: len(set(c.turn_ids) - required),
            ContextPart.SAMPLE_ROWS: sum(len(r) for r in c.sample_rows.values()),
            ContextPart.NEIGHBOUR_SUMMARIES: len(c.summaries)}


# ── per kind: fits / cut in order / required over budget ────────────────────

@pytest.mark.parametrize("kind", list(K))
def test_within_budget_nothing_is_cut(kind):
    c = _assemble(kind, budget=BIG)
    assert c.trimmed == () and c.est_tokens == ctx.estimate_tokens(c.text)
    assert CURRENT in c.turn_ids and c.sample_rows and c.enums["turn_ids"] == list(c.turn_ids)
    assert ctx.BUDGETS[kind].input_tokens > 0  # every kind has a documented budget


@pytest.mark.parametrize("kind", list(K))
def test_optional_parts_are_cut_in_the_fixed_order(kind):
    full = _assemble(kind, budget=BIG)
    # required turns: the target's evidence (turn 1 for B) + the current turn; no target ⇒
    # every selected turn is required (plan phase) or only the current one (new skill)
    required = {1, CURRENT} if TARGETS[kind] else set(full.turn_ids)
    seen_orders: set[tuple[str, ...]] = set()
    for limit in range(full.est_tokens, 0, -7):
        try:
            c = _assemble(kind, budget=ctx.Budget(limit, None))
        except ctx.ContextBudgetExceeded:
            break
        assert c.est_tokens <= limit
        items = _part_items(c, required | {CURRENT})
        for part in map(ContextPart, c.trimmed):
            earlier = ctx.CUT_ORDER[:ctx.CUT_ORDER.index(part)]
            assert all(items[p] == 0 for p in earlier), (limit, c.trimmed, items)
        assert list(c.trimmed) == [p.value for p in ctx.CUT_ORDER if p.value in c.trimmed]
        seen_orders.add(c.trimmed)
    assert len(seen_orders) >= 3  # the sweep really went through several cut stages
    present = [p.value for p, n in _part_items(full, required | {CURRENT}).items() if n]
    assert max(seen_orders, key=len) == tuple(present)  # every present part cut, in order


def test_o4_goes_first_then_o2_oldest_first():
    full = _assemble(K.SKILL_CORRECT, budget=BIG)
    assert full.turn_ids == (1, 5, 7, 9, 10, 11, 12)  # evidence 1 + 5 older (6 max) + current
    one_less = _assemble(K.SKILL_CORRECT, budget=ctx.Budget(full.est_tokens - 1, None))
    assert one_less.trimmed == (ContextPart.OTHER_SKILL_LINES.value,)
    assert one_less.turn_ids == full.turn_ids
    no_others = ctx.estimate_tokens(ctx.render(full.turns, full.element, full.summaries, (),
                                               full.sample_rows, full.enums))
    cut = _assemble(K.SKILL_CORRECT, budget=ctx.Budget(no_others - 1, None))
    assert cut.other_skills == () and cut.trimmed[:2] == ("other_skill_lines", "skill_turns")
    assert 5 not in cut.turn_ids and 11 in cut.turn_ids  # oldest older turn dropped first


@pytest.mark.parametrize("kind", list(K))
def test_required_over_budget_refuses_before_any_model_call(kind):
    before = _metric("agentos_teach_context_budget_exceeded_total", kind=kind.value)
    with pytest.raises(ctx.ContextBudgetExceeded) as err:
        _assemble(kind, budget=ctx.Budget(10, None))
    exc = err.value
    assert exc.code == "CONTEXT_BUDGET_EXCEEDED" and exc.kind is kind and exc.budget == 10
    assert exc.need > 10 and exc.question["text"]
    assert exc.question["element_id"] == TARGETS[kind]
    assert _metric("agentos_teach_context_budget_exceeded_total", kind=kind.value) == before + 1


def test_split_question_names_the_skill():
    with pytest.raises(ctx.ContextBudgetExceeded) as err:
        _assemble(K.SKILL_CORRECT, budget=ctx.Budget(10, None))
    assert "B «Lọc đơn huỷ»" in err.value.question["text"]


def test_default_budgets_are_the_d33_table():
    assert {k: (b.input_tokens, b.output_tokens) for k, b in ctx.BUDGETS.items()} == {
        K.PLAN_ELEMENT: (12_000, None), K.SKILL_CORRECT: (6_000, None),
        K.RULE_CORRECT: (6_000, 2_500), K.SKILL_ADD: (5_000, None),
        K.WIRING_FALLBACK: (2_500, 600), K.ROUTE_CLASSIFY: (1_500, 64)}
    assert ctx.CUT_ORDER == tuple(ContextPart)  # enum declared in O4→O2→O3→O1


def test_estimate_is_utf8_bytes_over_three():
    assert ctx.estimate_tokens("abc") == 1 and ctx.estimate_tokens("abcd") == 2
    assert ctx.estimate_tokens("đã") == 2  # 'đ' and 'ã' are 2 bytes each → 4/3 → 2
    assert ctx.estimate_tokens("ab", "cd") == 2


# ── determinism ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("kind", list(K))
def test_same_inputs_same_context_byte_for_byte(kind):
    a = _assemble(kind, budget=ctx.Budget(400, None)) if kind is not K.PLAN_ELEMENT \
        else _assemble(kind)
    shuffled = {**LOOP, "turn_index": list(reversed(LOOP["turn_index"]))}
    b = _assemble(kind, budget=a.budget, loop=copy.deepcopy(shuffled))
    assert a.text.encode() == b.text.encode() and a == b


# ── what never reaches the model ────────────────────────────────────────────

def test_turns_of_other_skills_general_and_ambiguous_are_never_selected():
    c = _assemble(K.SKILL_CORRECT, budget=BIG)
    assert not {2, 3, 4, 6, 8} & set(c.turn_ids)  # C/D turns, general, ambiguous
    assert "3 kho" not in c.text and "theo cả Ngày" not in c.text
    for t, text in c.turns.items():  # only stored instruction text, original index
        assert text == TURNS[t] and f"[turn {t}]\n{text}" in c.text


def test_only_lesson_state_inputs_no_transcript_parameter():
    import inspect
    params = set(inspect.signature(ctx.assemble).parameters)
    assert params == {"kind", "ir", "loop", "turns", "samples", "target", "current_turn",
                      "budget"}


def test_locked_neighbour_is_a_read_only_summary_never_full_ir():
    c = _assemble(K.SKILL_CORRECT, budget=BIG, ir=_ir(src_don="locked"))
    by_letter = {s["letter"]: s for s in c.summaries}
    assert set(by_letter) == {"A", "D"}  # input A + consumer D are the neighbours
    assert by_letter["A"]["read_only"] is True and by_letter["D"]["read_only"] is False
    assert "tải file don_hang.xlsx" not in c.text.split("Skill being taught")[1]  # no A IR
    assert c.element["id"] == "stp_loc" and "evidence" in c.element


@pytest.mark.parametrize("kind", [K.SKILL_CORRECT, K.RULE_CORRECT])
def test_an_edit_context_for_a_locked_skill_is_refused(kind):
    with pytest.raises(ctx.LockedTargetError):
        _assemble(kind, budget=BIG, ir=_ir(stp_loc="locked"))


def test_without_a_target_every_skill_is_a_summary():
    c = _assemble(K.WIRING_FALLBACK, budget=BIG, target=None)
    assert [s["letter"] for s in c.summaries] == ["A", "C", "B", "D", "E"]  # compile order
    assert c.other_skills == () and c.turn_ids == (CURRENT,)


def test_non_edit_kinds_carry_no_full_ir():
    for kind in (K.WIRING_FALLBACK, K.ROUTE_CLASSIFY, K.SKILL_ADD, K.PLAN_ELEMENT):
        c = _assemble(kind, budget=BIG)
        assert c.element is None and "Skill being taught" not in c.text


def test_skill_summary_is_deterministic_json_from_ir():
    s = ctx.skill_summary(_ir(), "stp_ghep", samples=SAMPLES)
    assert s == {"letter": "D", "name": "Ghép sao kê", "kind": "join", "state": "proposed",
                 "inputs": ["B", "C"], "output_columns": ["Mã đơn", "Trạng thái",
                                                          "Thành tiền", "Số tiền"],
                 "rule_digest": '{"join":{"keys":[{"left":"Mã đơn","right":"Mã đơn"}]}}',
                 "read_only": False}
    out = ctx.skill_summary(_ir(), "out_kq", samples=SAMPLES)
    assert out["kind"] == "output" and out["inputs"] == ["D"] and out["rule_digest"] == ""


def test_sample_rows_are_those_feeding_the_target_capped():
    c = _assemble(K.SKILL_CORRECT, budget=BIG)
    assert set(c.sample_rows) == {"don_hang.xlsx"}
    assert len(c.sample_rows["don_hang.xlsx"]) == ctx.MAX_SAMPLE_ROWS
    assert c.enums["columns"] == ["Mã đơn", "Trạng thái", "Thành tiền"]


def test_a_turn_outside_the_stored_turns_fails_loud():
    ir = _ir()
    ir["steps"][0]["evidence"] = [{"turn": 99, "quote": "x"}]
    with pytest.raises(ValueError, match="outside process_ir.turns"):
        _assemble(K.SKILL_CORRECT, budget=BIG, ir=ir)
    with pytest.raises(ValueError, match="not a skill"):
        _assemble(K.SKILL_CORRECT, budget=BIG, target="stp_nope")


def test_metrics_tokens_and_trimmed_are_recorded():
    name = "agentos_teach_context_tokens_count"
    before = _metric(name, kind="skill_correct")
    trim_before = _metric("agentos_teach_context_trimmed_total", kind="skill_correct",
                          part="other_skill_lines")
    full = _assemble(K.SKILL_CORRECT, budget=BIG)
    _assemble(K.SKILL_CORRECT, budget=ctx.Budget(full.est_tokens - 1, None))
    assert _metric(name, kind="skill_correct") == before + 2
    assert _metric("agentos_teach_context_trimmed_total", kind="skill_correct",
                   part="other_skill_lines") == trim_before + 1


# ── original turn indices in the request schema / prompt ────────────────────

def test_request_schema_evidence_turn_is_the_selected_original_indices():
    c = _assemble(K.SKILL_CORRECT, budget=BIG)
    schema = prompts.element_schema(IrElement.STEP, turns=c.turn_ids, source_ids=["src_don"])
    turn = schema["$defs"]["ProcessIrTurnEvidence"]["properties"]["turn"]
    assert turn["enum"] == list(c.turn_ids) == [1, 5, 7, 9, 10, 11, 12]
    v2 = prompts.element_schema(IrElement.STEP, turns=3)  # v2 unchanged: a count
    assert v2["$defs"]["ProcessIrTurnEvidence"]["properties"]["turn"]["enum"] == [0, 1, 2]
    with pytest.raises(ValueError):
        prompts.element_schema(IrElement.STEP, turns=())


def test_turn_blocks_keep_original_indices():
    assert prompts.turn_blocks({7: "b", 2: "a"}) == "[turn 2]\na\n\n[turn 7]\nb"
    assert prompts.turn_blocks(["a", "b"]) == "[turn 0]\na\n\n[turn 1]\nb"
    user = prompts.user_prompt(turns={5: "x"}, files={})
    assert "[turn 5]\nx" in user and "[turn 0]" not in user


# ── purity (grep gate in code form) ─────────────────────────────────────────

def test_context_module_imports_no_gateway_and_no_chat_store():
    tree = ast.parse(Path(ctx.__file__).read_text(encoding="utf-8"))
    names = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    names += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    for banned in ("llm_service", "teams_chat_store", "gateway", "psycopg", "httpx"):
        assert not any(banned in n for n in names), banned
    text = Path(ctx.__file__).read_text(encoding="utf-8")
    assert "complete_with_tool" not in text and "llm_service" not in text


# ── extract: v3 plan phase under the plan_element budget ────────────────────

class _Resp:
    def __init__(self, tool_input: Any) -> None:
        self.tool_input = tool_input


class _Llm:
    """Records every gateway call; answers an empty element list (or no rule)."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def complete_with_tool(self, **kw: Any) -> _Resp:
        self.calls.append(kw)
        if kw["tools"][0]["name"] == "submit_rule":
            return _Resp({"pending": "rule_needs_values"})
        return _Resp({"items": []})


@pytest.fixture
def no_db_redaction(pg_store):
    yield pg_store


def test_v3_plan_extraction_over_budget_never_calls_the_model(no_db_redaction):
    llm = _Llm()
    long_turn = "Bỏ các dòng có Trạng thái là Đã hủy. " * 1200  # ≈ 47 KB ≫ 12 000 tokens
    before = _metric("agentos_teach_context_budget_exceeded_total", kind="plan_element")
    with pytest.raises(ctx.ContextBudgetExceeded) as err:
        ex.extract_process_ir([long_turn], tenant_id="t1", llm=llm, plan_budget=True)
    assert llm.calls == [] and err.value.kind is K.PLAN_ELEMENT
    assert err.value.question["text"] == ctx.PLAN_SPLIT_QUESTION_VI
    assert _metric("agentos_teach_context_budget_exceeded_total",
                   kind="plan_element") == before + 1


def test_v2_extraction_is_not_budget_gated(no_db_redaction):
    llm = _Llm()
    long_turn = "Bỏ các dòng có Trạng thái là Đã hủy. " * 1200
    res = ex.extract_process_ir([long_turn], tenant_id="t1", llm=llm)
    assert llm.calls and res.elements["steps"] == []  # v2 path unchanged (no gate)


def test_v3_plan_extraction_within_budget_observes_every_call(no_db_redaction):
    llm = _Llm()
    name = "agentos_teach_context_tokens_count"
    before = _metric(name, kind="plan_element")
    ex.extract_process_ir(TURNS[:2], tenant_id="t1", llm=llm, plan_budget=True)
    # params, sources, steps (+ recall step), outputs, notifications, approvals; params,
    # sources, notifications, approvals ask CONSENSUS_SAMPLES answers but are gated once
    asked = len({(c["tools"][0]["name"], c["user_prompt"]) for c in llm.calls})
    assert asked >= 6 and _metric(name, kind="plan_element") - before == asked
    assert all(c["max_tokens"] == ex.MAX_TOKENS[IrElement(c["feature"].split(".")[1])]
               for c in llm.calls)

