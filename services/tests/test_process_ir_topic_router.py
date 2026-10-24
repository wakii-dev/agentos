"""teach-compose-v2 T-34 — topic router (R-33, D-36).

* ≥ 30 teacher sentences routed deterministically (letter / name / id / no reference /
  another skill's column / two references / a locked skill / a data-value letter);
* a turn changes at most one skill (wiring excepted); the cursor + ``focus_stack`` move and
  come back ("quay lại", naming the earlier skill, :func:`release` on lock);
* the classifier only PROPOSES (``pending_route``), never writes the IR, is asked only after
  the turn is booked (PG: the booking is in the stored row when the model is called);
* a turn booked to one skill is never context of another (``context.assemble``).
"""
from __future__ import annotations

import copy
import json
from types import SimpleNamespace
from typing import Any

import pytest
from prometheus_client import REGISTRY

from services.runtime.ai.process_ir import context as lesson_context
from services.runtime.ai.process_ir import lesson_state as ls
from services.runtime.ai.process_ir import topic_router as tr
from services.runtime.ai.process_ir.enums import IR_VERSION, ContextCallKind, RouteKind

AT = "2026-10-23T08:00:00Z"
TENANT = "t_router"
LOCKED = {"state": "locked", "test_digest": "a" * 64, "locked_at": AT, "locked_by": "u1"}


def _ir() -> dict[str, Any]:
    """A (Đơn hàng) → C (Lọc đơn lỗi) → D (So khớp sao kê, with B Sao kê, LOCKED) → E."""
    ev = [{"turn": 0, "quote": "đối soát đơn lỗi"}]
    return {
        "ir_version": IR_VERSION, "params": [], "rules": [], "notifications": [],
        "approvals": [], "questions": [],
        "sources": [
            {"id": "src_don", "letter": "A", "name": "Đơn hàng", "acquire": "upload",
             "columns": ["Mã đơn", "Số tiền", "Trạng thái"], "evidence": ev},
            {"id": "src_bank", "letter": "B", "name": "Sao kê", "acquire": "upload",
             "columns": ["Mã GD", "Số tiền", "Nội dung"], "evidence": ev,
             "review": dict(LOCKED)}],
        "steps": [
            {"id": "stp_loc", "letter": "C", "kind": "clean", "name": "Lọc đơn lỗi",
             "inputs": ["src_don"], "rule": {"steps": []}, "evidence": ev},
            {"id": "stp_doi", "letter": "D", "kind": "reconcile", "name": "So khớp sao kê",
             "inputs": ["stp_loc", "src_bank"], "evidence": ev}],
        "outputs": [{"id": "out_kq", "letter": "E", "name": "Báo cáo", "format": "xlsx",
                     "input": "stp_doi", "columns": ["Mã đơn", "Chênh lệch", "Ghi chú"],
                     "evidence": ev}],
    }


ID = {"A": "src_don", "B": "src_bank", "C": "stp_loc", "D": "stp_doi", "E": "out_kq"}
LETTER = {v: k for k, v in ID.items()}


def _loop(ir: dict[str, Any] | None = None, *, cursor: str | None = "stp_loc",
          phase: str = "skills", n: int = 1) -> dict[str, Any]:
    loop = ls.initial_loop(ir or _ir(), draft_version=0)
    loop["phase"], loop["cursor"] = phase, cursor
    for t in range(n):
        loop = ls.record_turn(loop, turn=t, message_id=None, route=RouteKind.CURSOR,
                              skill_ids=[] if phase == "plan" else [cursor] if cursor else [],
                              at=AT)
    return loop


def _route(text: str, loop: dict[str, Any] | None = None, ir: dict[str, Any] | None = None):
    ir = ir or _ir()
    loop = loop if loop is not None else _loop(ir)
    turns = ["Đối soát đơn lỗi với sao kê."] + [""] * (len(loop["turn_index"]) - 1) + [text]
    turn = len(turns) - 1
    return tr.route(ir, loop, turns, turn=turn, message_id=f"tcm_{turn}", at=AT), turns


def _entry(loop: dict[str, Any], turn: int) -> dict[str, Any]:
    return next(e for e in loop["turn_index"] if e["turn"] == turn)


# ── deterministic routing: ≥ 30 sentences ────────────────────────────────────────────

E, C, W, A_, G = (RouteKind.EXPLICIT, RouteKind.CURSOR, RouteKind.WIRING,
                  RouteKind.AMBIGUOUS, RouteKind.GENERAL)
CASES = [
    # letter
    ("Ở bước D, dung sai 1000 đồng", E, "D", None),
    ("D: so theo Mã đơn", E, "D", None),
    ("bước d thì bỏ qua dòng trống", E, "D", None),
    ("E xuất ra file xlsx", E, "E", None),
    ("A thêm cột Ngày", E, "A", None),
    ("C bỏ các dòng huỷ", E, "C", None),
    # name (accents / case folded)
    ("So khớp sao kê cho lệch 5 nghìn", E, "D", None),
    ("phần so khop sao ke cho lệch 5 nghìn", E, "D", None),
    ("Đơn hàng có thêm cột Kênh", E, "A", None),
    ("Báo cáo đặt tên theo tháng", E, "E", None),
    ("Lọc đơn lỗi bỏ dòng huỷ", E, "C", None),
    # id
    ("stp_doi dung sai 2%", E, "D", None),
    ("out_kq gửi kèm tổng", E, "E", None),
    # no reference, columns of the cursor (or none)
    ("giữ dòng có Trạng thái là Lỗi", C, "C", None),
    ("bỏ các dòng Mã đơn trống", C, "C", None),
    ("số tiền âm thì bỏ", C, "C", None),
    ("thêm điều kiện nữa nhé", C, "C", None),
    ("tại sao dòng 3 bị loại?", C, "C", None),
    ('loại = "A" thì giữ', C, "C", None),  # a quoted letter is a data value
    # another skill's column ⇒ classifier (proposal), booked for no skill
    ("cột Nội dung phải bỏ dấu", A_, "", "classify:B,D"),
    ("Chênh lệch làm tròn 2 số", A_, "", "classify:E"),
    ("Mã GD viết hoa hết", A_, "", "classify:B,D"),
    ("Trạng thái và Nội dung đều cần sạch", A_, "", "classify:C,B,D"),
    # two references: wiring grammar, else ambiguous + buttons
    ("A rồi C", W, "A,C", None),
    ("khi có C và B thì D đối soát", W, "C,B,D", None),
    ("A và B rồi D", W, "A,B,D", None),
    ("B và D cần sửa", A_, "", "ask:route_which:B,D"),
    ("so sánh C với E", A_, "", "ask:route_which:C,E"),
    # a locked skill: correction ⇒ ask to unlock; question ⇒ just routed
    ("bước B thêm cột Phí", E, "B", "unlock:B"),
    ("Sao kê lấy từ sheet 2", E, "B", "unlock:B"),
    ("bước B đọc sheet nào vậy?", E, "B", None),
    ("Sao kê có bao nhiêu dòng không", E, "B", None),
]


@pytest.mark.parametrize("text,route,letters,extra", CASES, ids=[c[0] for c in CASES])
def test_route_table(text: str, route: RouteKind, letters: str, extra: str | None) -> None:
    ir = _ir()
    before = copy.deepcopy(ir)
    d, turns = _route(text, ir=ir)
    turn = len(turns) - 1
    want = [ID[x] for x in letters.split(",")] if letters else []
    assert d.route is route and list(d.skill_ids) == want
    assert _entry(d.loop, turn) == {"turn": turn, "message_id": f"tcm_{turn}", "at": AT,
                                    "route": route.value, "skill_ids": want}
    if route is not RouteKind.WIRING:
        assert len(d.skill_ids) <= 1  # one turn changes at most one skill (R-33)
    assert ir == before  # the router never writes the IR
    kind, _, rest = (extra or "").partition(":")
    assert d.needs_classifier is (kind == "classify")
    if kind == "classify":
        assert [LETTER[c] for c in d.candidates] == rest.split(",")
    if kind == "ask":
        code, _, opts = rest.partition(":")
        assert d.ask["code"] == code and d.ask["options"] == opts.split(",")
    assert (d.loop["pending_unlock"] is not None) is (kind == "unlock")
    if kind == "unlock":
        assert d.loop["pending_unlock"] == {"element_id": ID[rest], "turn": turn}
        assert d.ask["code"] == "unlock" and d.unlock == ID[rest]
    if d.skill_ids and route is RouteKind.EXPLICIT:
        assert d.loop["cursor"] == d.skill_ids[0]
    ls.validate_loop(d.loop)


def test_at_least_thirty_sentences() -> None:
    assert len(CASES) >= 30


def test_explicit_switch_pushes_the_cursor_and_back_pops_it() -> None:
    d, turns = _route("Ở bước D, dung sai 1000 đồng")
    assert d.loop["cursor"] == "stp_doi" and d.loop["focus_stack"] == ["stp_loc"]
    back, _ = _route("quay lại nhé", loop=d.loop)
    assert back.route is RouteKind.CURSOR and back.skill_ids == ("stp_loc",)
    assert back.loop["cursor"] == "stp_loc" and back.loop["focus_stack"] == []


def test_naming_an_earlier_skill_returns_to_it_without_growing_the_stack() -> None:
    d, _ = _route("bước D cho lệch 1000")
    d2, _ = _route("E thêm cột Ghi chú", loop=d.loop)
    assert d2.loop["focus_stack"] == ["stp_loc", "stp_doi"] and d2.loop["cursor"] == "out_kq"
    d3, _ = _route("Lọc đơn lỗi thêm điều kiện", loop=d2.loop)
    assert d3.loop["cursor"] == "stp_loc" and d3.loop["focus_stack"] == []


def test_release_on_lock_returns_to_the_previous_skill() -> None:
    d, _ = _route("bước D cho lệch 1000")
    out = tr.release(d.loop, "stp_doi")
    assert out["cursor"] == "stp_loc" and out["focus_stack"] == []
    assert tr.release(out, "src_don") == out  # not the cursor: nothing moves


def test_a_locked_cursor_asks_to_unlock_on_a_correction() -> None:
    ir = _ir()
    d, turns = _route("thêm cột Phí", loop=_loop(ir, cursor="src_bank"), ir=ir)
    assert d.route is RouteKind.CURSOR and d.skill_ids == ("src_bank",)
    assert d.loop["pending_unlock"] == {"element_id": "src_bank", "turn": len(turns) - 1}


def test_an_ambiguous_name_is_never_guessed() -> None:
    ir = _ir()
    ir["outputs"][0]["name"] = "Lọc đơn lỗi"  # two skills share a name
    d, _ = _route("Lọc đơn lỗi thêm cột", loop=_loop(ir), ir=ir)
    assert d.route is RouteKind.AMBIGUOUS and d.skill_ids == ()
    assert d.ask["code"] == "route_which" and d.ask["options"] == ["C", "E"]
    assert d.loop["cursor"] == "stp_loc"  # nothing moved


def test_without_a_cursor_a_question_is_general_and_a_statement_asks_the_step() -> None:
    q, _ = _route("Tím ơi bài thi là gì?", loop=_loop(cursor=None))
    assert q.route is RouteKind.GENERAL and q.skill_ids == ()
    s, _ = _route("thêm điều kiện nữa", loop=_loop(cursor=None))
    assert s.route is RouteKind.AMBIGUOUS and s.ask["code"] == "route_name"


def test_plan_phase_turns_are_plan_context_for_no_skill() -> None:
    """g6 R2: never ``general`` and never another skill's id in the plan phase."""
    for text in ("A rồi C", "bước D dung sai 1000", "Tím ơi làm sao?"):
        d, _ = _route(text, loop=_loop(cursor=None, phase="plan"))
        assert d.route is RouteKind.CURSOR and d.skill_ids == ()
        assert d.loop["cursor"] is None


def test_turn_outside_the_stored_turns_is_refused() -> None:
    with pytest.raises(tr.RouteError):
        tr.route(_ir(), _loop(), ["x"], turn=1, message_id=None)


def test_route_metric_counts_the_final_route() -> None:
    def n(route: str) -> float:
        return REGISTRY.get_sample_value("agentos_teach_route_total", {"route": route}) or 0.0
    e0, a0 = n("explicit"), n("ambiguous")
    _route("bước D cho lệch 1000")
    _route("cột Nội dung phải bỏ dấu")  # pending classifier: not counted yet
    assert (n("explicit"), n("ambiguous")) == (e0 + 1, a0)


# ── classifier: proposal only ────────────────────────────────────────────────────────

class _Llm:
    def __init__(self, answer: Any, on_call: Any = None) -> None:
        self.answer, self.calls, self.on_call = answer, [], on_call

    def complete_with_tool(self, **kw: Any) -> SimpleNamespace:
        self.calls.append(kw)
        if self.on_call:
            self.on_call(kw)
        return SimpleNamespace(tool_input=copy.deepcopy(self.answer))


class _NoLlm:
    def complete_with_tool(self, **kw: Any) -> None:
        raise AssertionError("the model must not be called")


def _pending_classify(text: str = "cột Nội dung phải bỏ dấu"):
    ir = _ir()
    loop = _loop(ir, n=3)
    turns = ["Đối soát đơn lỗi với sao kê.", "BÍ_MẬT lượt khác về bước C", "lượt 2", text]
    d = tr.route(ir, loop, turns, turn=3, message_id="tcm_3", at=AT)
    assert d.needs_classifier
    return ir, d, turns


def test_classifier_uses_the_assembled_context_and_json_schema() -> None:
    ir, d, turns = _pending_classify()
    llm = _Llm({"skill": "D"})
    choice = tr.classify(ir, d.loop, turns, turn=3, tenant_id=TENANT, llm=llm)
    assert choice == "stp_doi"
    (kw,) = llm.calls
    assert kw["json_schema_output"] is True and kw["feature"] == tr.FEATURE
    assert kw["max_tokens"] == lesson_context.BUDGETS[ContextCallKind.ROUTE_CLASSIFY].output_tokens
    enum = kw["tools"][0]["input_schema"]["properties"]["skill"]["enum"]
    assert enum == ["A", "B", "C", "D", "E", "cursor", "new", "general"]
    assert "[turn 3]" in kw["user_prompt"] and "BÍ_MẬT" not in kw["user_prompt"]


@pytest.mark.parametrize("answer,want", [({"skill": "cursor"}, "stp_loc"),
                                         ({"skill": "new"}, "new"),
                                         ({"skill": "general"}, "general"),
                                         ({"skill": "Z"}, None), ({}, None), (None, None)])
def test_classifier_answers_are_closed(answer: Any, want: str | None) -> None:
    ir, d, turns = _pending_classify()
    assert tr.classify(ir, d.loop, turns, turn=3, tenant_id=TENANT, llm=_Llm(answer)) == want


def test_classifier_refuses_a_turn_not_booked_first() -> None:
    ir, d, turns = _pending_classify()
    with pytest.raises(tr.RouteError):
        tr.classify(ir, _loop(ir, n=3), turns, turn=3, tenant_id=TENANT, llm=_NoLlm())


def test_classifier_over_budget_does_not_call_the_model() -> None:
    ir, d, turns = _pending_classify("cột Nội dung " + "rất dài " * 2000)
    assert tr.classify(ir, d.loop, turns, turn=3, tenant_id=TENANT, llm=_NoLlm()) is None


def test_proposal_waits_for_the_teacher_and_writes_nothing() -> None:
    ir, d, turns = _pending_classify()
    p = tr.propose(ir, d.loop, turn=3, choice="stp_doi", candidates=d.candidates)
    assert p.loop["pending_route"] == {"turn": 3, "proposed": "stp_doi",
                                       "candidates": ["stp_doi", "src_bank"]}
    assert _entry(p.loop, 3)["route"] == "ambiguous" and _entry(p.loop, 3)["skill_ids"] == []
    assert p.loop["cursor"] == "stp_loc" and p.ask["code"] == "route_confirm"
    assert "D «So khớp sao kê»" in p.ask["text"] and ir == _ir()
    # an unconfirmed turn is context of NO skill
    ctx = lesson_context.assemble(ContextCallKind.SKILL_CORRECT, ir=ir, loop=p.loop,
                                  turns=turns, target="stp_doi", current_turn=3)
    assert 3 in ctx.turn_ids  # current turn only (required); never as an O2 turn below
    ctx2 = lesson_context.assemble(ContextCallKind.SKILL_CORRECT, ir=ir, loop=p.loop,
                                   turns=[*turns, "x"], target="stp_doi", current_turn=4)
    assert 3 not in ctx2.turn_ids


@pytest.mark.parametrize("choice,code", [("general", None), ("new", "route_new"),
                                         (None, "route_name")])
def test_non_skill_answers_do_not_propose(choice: str | None, code: str | None) -> None:
    ir, d, _ = _pending_classify()
    p = tr.propose(ir, d.loop, turn=3, choice=choice, candidates=d.candidates)
    assert p.loop["pending_route"] is None
    assert _entry(p.loop, 3)["route"] == ("general" if choice == "general" else "ambiguous")
    assert (p.ask or {}).get("code") == code


def test_confirmation_books_the_turn_to_the_chosen_skill_only() -> None:
    ir, d, turns = _pending_classify()
    p = tr.propose(ir, d.loop, turn=3, choice="stp_doi", candidates=d.candidates)
    ok = tr.confirm_route(ir, p.loop, turns, turn=3, choice="stp_doi")
    assert ok.route is RouteKind.CLASSIFIER_CONFIRMED and ok.loop["pending_route"] is None
    assert _entry(ok.loop, 3)["route"] == "classifier_confirmed"
    assert _entry(ok.loop, 3)["skill_ids"] == ["stp_doi"]
    assert ok.loop["cursor"] == "stp_doi" and ok.loop["focus_stack"] == ["stp_loc"]
    ctx = lesson_context.assemble(ContextCallKind.SKILL_CORRECT, ir=ir, loop=ok.loop,
                                  turns=[*turns, "x"], target="stp_loc", current_turn=4)
    assert 3 not in ctx.turn_ids  # the other skill's context never gets the turn
    ctx_d = lesson_context.assemble(ContextCallKind.SKILL_CORRECT, ir=ir, loop=ok.loop,
                                    turns=[*turns, "x"], target="stp_doi", current_turn=4)
    assert 3 in ctx_d.turn_ids


def test_confirming_a_locked_skill_asks_to_unlock() -> None:
    ir, d, turns = _pending_classify()
    p = tr.propose(ir, d.loop, turn=3, choice="src_bank", candidates=d.candidates)
    ok = tr.confirm_route(ir, p.loop, turns, turn=3, choice="src_bank")
    assert ok.loop["pending_unlock"] == {"element_id": "src_bank", "turn": 3}
    assert ok.unlock == "src_bank" and ir == _ir()


def test_rejection_keeps_the_turn_for_no_skill() -> None:
    ir, d, turns = _pending_classify()
    p = tr.propose(ir, d.loop, turn=3, choice="stp_doi", candidates=d.candidates)
    no = tr.confirm_route(ir, p.loop, turns, turn=3, choice=None)
    assert no.loop["pending_route"] is None and _entry(no.loop, 3)["route"] == "ambiguous"
    assert no.ask["code"] == "route_name" and no.loop["cursor"] == "stp_loc"
    with pytest.raises(tr.RouteError):
        tr.confirm_route(ir, no.loop, turns, turn=3, choice="stp_doi")  # nothing pending


@pytest.mark.parametrize("answer,booked,cursor", [
    ("đúng rồi", ["stp_doi"], "stp_doi"), ("ừ", ["stp_doi"], "stp_doi"),
    ("B", ["src_bank"], "src_bank"), ("không", [], "stp_loc"),
    # the Portal chip / a teacher names the skill behind a cue word (a8 R2: answered at root)
    ("Bước B", ["src_bank"], "src_bank"), ("bước d", ["stp_doi"], "stp_doi"),
    ("Kỹ năng D.", ["stp_doi"], "stp_doi")])
def test_chat_answer_to_a_pending_route(answer: str, booked: list[str], cursor: str) -> None:
    ir, d, turns = _pending_classify()
    p = tr.propose(ir, d.loop, turn=3, choice="stp_doi", candidates=d.candidates)
    a = tr.route(ir, p.loop, [*turns, answer], turn=4, message_id="tcm_4", at=AT)
    assert a.answered == 3 and a.route is RouteKind.GENERAL  # the answer is no skill's text
    assert _entry(a.loop, 3)["skill_ids"] == booked and a.loop["cursor"] == cursor
    assert a.loop["pending_route"] is None and _entry(a.loop, 4)["skill_ids"] == []


@pytest.mark.parametrize("text", ["Bước B sai rồi", "lấy bước B", "Bước BD"])
def test_a_cue_word_answer_must_be_the_whole_turn(text: str) -> None:
    ir, d, turns = _pending_classify()
    p = tr.propose(ir, d.loop, turn=3, choice="stp_doi", candidates=d.candidates)
    a = tr.route(ir, p.loop, [*turns, text], turn=4, message_id=None, at=AT)
    assert a.answered is None and _entry(a.loop, 3)["route"] == "ambiguous"


def test_a_new_topic_supersedes_the_pending_proposal() -> None:
    ir, d, turns = _pending_classify()
    p = tr.propose(ir, d.loop, turn=3, choice="stp_doi", candidates=d.candidates)
    a = tr.route(ir, p.loop, [*turns, "bước E thêm cột Ghi chú"], turn=4, message_id=None,
                 at=AT)
    assert a.loop["pending_route"] is None and _entry(a.loop, 3)["route"] == "ambiguous"
    assert a.route is RouteKind.EXPLICIT and a.skill_ids == ("out_kq",)


# ── PG: the booking is stored before the model is called ─────────────────────────────

@pytest.fixture
def lesson():
    from services.api.teams_session_store import get_teams_session_store

    store = get_teams_session_store()
    sid = store.create_session(TENANT, owner="u1", name="router")
    ir = _ir()
    loop = _loop(ir, n=1)
    store.update(sid, compose_version="v3", team_proposal={"skills": []},
                 process_ir={"ir": ir, "turns": ["Đối soát đơn lỗi với sao kê."],
                             "patches": [], "input_hash": "h", "loop": loop})
    return store, sid


def _add_turn(store, sid: str, text: str) -> int:
    pir = copy.deepcopy(store.get(sid)["process_ir"])
    pir["turns"].append(text)
    store.update(sid, process_ir=pir)
    return len(pir["turns"]) - 1


def test_route_session_books_before_the_classifier_and_never_writes_ir(lesson) -> None:
    store, sid = lesson
    turn = _add_turn(store, sid, "cột Nội dung phải bỏ dấu")
    ir_before = json.dumps(store.get(sid)["process_ir"]["ir"], sort_keys=True)
    seen: list[dict[str, Any]] = []

    def at_call(_kw: dict[str, Any]) -> None:  # what is STORED when the model runs
        seen.append(copy.deepcopy(_entry(store.get(sid)["process_ir"]["loop"], turn)))

    session = store.get(sid)
    out = tr.route_session(session, turn=turn, message_id="tcm_9", tenant_id=TENANT,
                           actor="u1", expect_version=int(session.get("draft_version") or 0),
                           llm=_Llm({"skill": "D"}, at_call), store=store, at=AT)
    assert seen == [{"turn": turn, "message_id": "tcm_9", "at": AT, "route": "ambiguous",
                     "skill_ids": []}]
    stored = store.get(sid)["process_ir"]
    assert stored["loop"]["pending_route"]["proposed"] == "stp_doi"
    assert out.loop["pending_route"] == stored["loop"]["pending_route"]
    assert json.dumps(stored["ir"], sort_keys=True) == ir_before


def test_route_session_without_classifier_saves_once(lesson) -> None:
    store, sid = lesson
    turn = _add_turn(store, sid, "bước D cho lệch 1000")
    session = store.get(sid)
    v = int(session.get("draft_version") or 0)
    out = tr.route_session(session, turn=turn, message_id=None, tenant_id=TENANT, actor="u1",
                           expect_version=v, llm=_NoLlm(), store=store, at=AT)
    assert out.route is RouteKind.EXPLICIT
    after = store.get(sid)
    assert int(after["draft_version"]) == v + 1
    assert after["process_ir"]["loop"]["cursor"] == "stp_doi"
