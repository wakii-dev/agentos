"""teach-compose-v2 T-33 — durable lesson state (R-28, R-29, R-31, D-22, D-32, D-35).

``process_ir.loop`` on a real PG ``team_sessions`` row, written only through
``teams_draft_mutations.mutate_draft`` with ``expect_version``:

* a 150-turn lesson saved and read back from a NEW store (another session / device) is
  byte-equal (canonical JSON) and leaves IR / turns / patches / trial untouched;
* two writers on the same version ⇒ exactly one wins, the other gets ``DraftStaleError``;
* a v2 session (``process_ir`` without ``loop``) is upgraded deterministically (pinned);
* a locked skill is immutable: drifted digest on read, re-stamped digest on save, a model
  edit / removal / model-sourced unlock ⇒ ``LockedElementTouched`` (nothing written);
* the module never imports the gateway / chat store and never writes ``team_sessions``
  except through ``mutate_draft`` (AST gate).
"""
from __future__ import annotations

import ast
import copy
import json
import threading
from pathlib import Path
from typing import Any

import pytest
from prometheus_client import REGISTRY

from services.api.teams_draft_mutations import DraftStaleError
from services.runtime.ai.process_ir import lesson_state as ls
from services.runtime.ai.process_ir.enums import IR_VERSION, IrEditSource, RouteKind

TENANT = "t_lesson"
AT = "2026-10-23T08:00:00Z"
MODULE = Path(ls.__file__)


def _review(state: str) -> dict[str, Any]:
    if state != "locked":
        return {"state": state}
    return {"state": "locked", "test_digest": "a" * 64, "locked_at": AT, "locked_by": "u1"}


def _ir(*, locked: bool = True) -> dict[str, Any]:
    """A small IR 2.1: source A → step B (locked when ``locked``) → output C."""
    return {
        "ir_version": IR_VERSION, "params": [], "rules": [], "notifications": [],
        "approvals": [], "questions": [],
        "sources": [{"id": "src_sales", "letter": "A", "acquire": "upload",
                     "sample_file": "ban_hang.xlsx", "name": "Bán hàng",
                     "evidence": [{"turn": 0, "quote": "file ban hàng"}]}],
        "steps": [{"id": "stp_clean", "letter": "B", "kind": "clean", "inputs": ["src_sales"],
                   "name": "Bỏ dòng huỷ", "evidence": [{"turn": 0, "quote": "bỏ dòng huỷ"}],
                   "review": _review("locked" if locked else "testing")}],
        "outputs": [{"id": "out_result", "letter": "C", "name": "Kết quả", "format": "xlsx",
                     "input": "stp_clean", "evidence": [{"turn": 0, "quote": "xuất"}]}],
    }


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _rejected(source: str) -> float:
    return REGISTRY.get_sample_value("agentos_teach_locked_edit_rejected_total",
                                     {"source": source}) or 0.0


@pytest.fixture
def lesson():
    """A PG teams session holding a v2 ``process_ir`` (no ``loop``) with 150 redacted turns."""
    from services.api.teams_session_store import get_teams_session_store

    store = get_teams_session_store()
    sid = store.create_session(TENANT, owner="u1", name="lesson")
    turns = ["Lấy file ban hàng, bỏ dòng huỷ rồi xuất."] + [
        f"Lượt {i}: dòng có Trạng thái Đã hủy thì bỏ, giữ Thành tiền ≥ {i * 1000}."
        for i in range(1, 150)]
    store.update(sid, compose_version="v3", team_proposal={"skills": []},
                 process_ir={"ir": _ir(), "turns": turns, "patches": [], "input_hash": "h"})
    return store, sid


def _book(loop: dict[str, Any], n: int) -> dict[str, Any]:
    for i in range(n):
        skill = ("stp_clean", "src_sales", "out_result")[i % 3]
        loop = ls.record_turn(loop, turn=i, message_id=f"tcm_{i:04d}x", at=AT,
                              route=RouteKind.CURSOR if i % 5 else RouteKind.EXPLICIT,
                              skill_ids=[skill])
    loop["phase"], loop["cursor"], loop["focus_stack"] = "skills", "out_result", ["src_sales"]
    loop["skills"]["stp_clean"]["open_questions"] = ["q_rule_needs_values"]
    loop["skills"]["out_result"] = {"element_digest": "b" * 64, "open_questions": [],
                                    "corrections": 7, "last_test": {
                                        "test_digest": "c" * 64, "result": "fail", "at": AT}}
    loop["pending_unlock"] = {"element_id": "stp_clean", "turn": n - 1}
    return loop


def _save(store, sid, loop, *, actor="u1", expect=None):
    session = store.get(sid)
    version = int(session.get("draft_version") or 0) if expect is None else expect
    return ls.save(session, loop, tenant_id=TENANT, actor=actor, expect_version=version, at=AT)


# ── digest ───────────────────────────────────────────────────────────────────────────

def test_element_digest_ignores_review_and_letter_only():
    step = _ir()["steps"][0]
    base = ls.element_digest(step)
    assert len(base) == 64
    assert ls.element_digest({**step, "review": {"state": "proposed"}, "letter": "Z"}) == base
    assert ls.element_digest({**step, "name": "Bỏ dòng hủy"}) != base
    assert ls.element_digest(dict(reversed(list(step.items())))) == base  # canonical order


# ── load / upgrade ───────────────────────────────────────────────────────────────────

def test_v2_session_is_upgraded_deterministically(lesson):
    store, sid = lesson
    session = store.get(sid)
    first, again = ls.load(session), ls.load(store.get(sid))
    assert _canon(first) == _canon(again)
    step = _ir()["steps"][0]
    assert first == {
        "lesson_schema": "1", "phase": "plan", "cursor": None, "focus_stack": [],
        "turn_index": [],
        "skills": {"stp_clean": {"element_digest": ls.element_digest(step),
                                 "open_questions": [], "corrections": 0, "last_test": None}},
        "letter_high_water": "C", "pending_route": None, "pending_unlock": None,
        "wiring": {}, "exam": None,
        "resume": {"updated_at": ls.UPGRADED_AT, "updated_by": None,
                   "draft_version": int(session.get("draft_version") or 0)}}


def test_upgrade_letters_a_2_0_ir_and_tracks_the_high_water():
    ir = _ir(locked=False)
    for section in ("sources", "steps", "outputs"):
        for el in ir[section]:
            del el["letter"]
            el.pop("review", None)
    ir["ir_version"] = "2.0"
    loop = ls.initial_loop(ir, draft_version=4)
    assert loop["letter_high_water"] == "C" and loop["skills"] == {}
    assert loop["resume"]["draft_version"] == 4
    ls.validate_loop(loop)


def test_load_refuses_a_session_without_process_ir():
    with pytest.raises(ls.LessonStateInvalid, match="no process IR"):
        ls.load({"session_id": "ts_x", "draft_version": 1})


def test_load_refuses_an_out_of_contract_loop(lesson):
    store, sid = lesson
    state = store.get(sid)["process_ir"]
    loop = ls.load(store.get(sid))
    bad = {**loop, "lesson_schema": "2"}
    with pytest.raises(ls.LessonStateInvalid, match="lesson_schema"):
        ls.load({"process_ir": {**state, "loop": bad}})
    leaky = {**loop, "turn_index": [{"turn": 0, "message_id": None, "at": AT, "route": "cursor",
                                     "skill_ids": [], "text": "chat text"}]}
    with pytest.raises(ls.LessonStateInvalid):  # R-29: the index never carries chat text
        ls.load({"process_ir": {**state, "loop": leaky}})


def test_load_refuses_a_locked_skill_whose_ir_drifted(lesson):
    store, sid = lesson
    state = copy.deepcopy(store.get(sid)["process_ir"])
    state["loop"] = ls.load({"process_ir": state})
    state["ir"]["steps"][0]["name"] = "Đổi tên lén"
    with pytest.raises(ls.LockedElementTouched) as exc:
        ls.load({"process_ir": state})
    assert exc.value.element_ids == ("stp_clean",)
    del state["loop"]["skills"]["stp_clean"]
    with pytest.raises(ls.LessonStateInvalid, match="without lesson bookkeeping"):
        ls.load({"process_ir": state})


# ── turn index ───────────────────────────────────────────────────────────────────────

def test_record_turn_is_idempotent_by_message_id():
    loop = ls.initial_loop(_ir(), draft_version=0)
    once = ls.record_turn(loop, turn=0, message_id="tcm_abc", at=AT, route="cursor",
                          skill_ids=["stp_clean", "stp_clean"])
    assert once["turn_index"] == [{"turn": 0, "message_id": "tcm_abc", "at": AT,
                                   "route": "cursor", "skill_ids": ["stp_clean"]}]
    assert loop["turn_index"] == []  # pure
    assert ls.record_turn(once, turn=0, message_id="tcm_abc", at="2027-01-01T00:00:00Z",
                          route="general", skill_ids=[]) == once
    with pytest.raises(ls.LessonStateInvalid, match="already booked as turn 0"):
        ls.record_turn(once, turn=1, message_id="tcm_abc", route="cursor", skill_ids=[])
    with pytest.raises(ls.LessonStateInvalid, match="turn 0 already booked"):
        ls.record_turn(once, turn=0, message_id="tcm_other", route="cursor", skill_ids=[])
    with pytest.raises(ValueError):
        ls.record_turn(once, turn=1, message_id=None, route="nowhere", skill_ids=[])


# ── save: round trip, resume, concurrency ────────────────────────────────────────────

def test_150_turn_lesson_round_trips_byte_equal_on_a_new_store(lesson):
    from services.api.teams_session_store import TeamsSessionStore
    from services.api.teams_trial_state import read_trial_authority

    store, sid = lesson
    before = store.get(sid)
    loop = _book(ls.load(before), 150)
    saved = _save(store, sid, loop)
    after = store.get(sid)
    assert after["draft_version"] == int(before.get("draft_version") or 0) + 1
    assert saved["resume"] == {"updated_at": AT, "updated_by": "u1",
                               "draft_version": after["draft_version"]}
    # another session / device: a brand-new store connection reads the same bytes
    from services.api.config import get_db_url

    other = TeamsSessionStore(get_db_url()).get(sid)
    assert _canon(ls.load(other)) == _canon(saved)
    assert _canon({**loop, "resume": saved["resume"]}) == _canon(saved)
    for key in ("ir", "turns", "patches", "input_hash"):  # only the loop moved
        assert _canon(other["process_ir"][key]) == _canon(before["process_ir"][key])
    assert other["team_proposal"] == before["team_proposal"]
    assert read_trial_authority(other).generation == read_trial_authority(before).generation
    size = len(json.dumps(other["process_ir"], ensure_ascii=False).encode("utf-8"))
    print(f"\nlesson state 150 turns: process_ir={size} B, "
          f"loop={len(json.dumps(other['process_ir']['loop']).encode())} B")
    assert size < 256 * 1024  # D-32: index points at messages, never copies chat text


def test_turn_by_turn_saves_chain_versions_and_unchanged_save_writes_nothing(lesson):
    store, sid = lesson
    loop = ls.load(store.get(sid))
    for i in range(12):
        loop = ls.record_turn(loop, turn=i, message_id=f"tcm_{i}a", at=AT, route="cursor",
                              skill_ids=["stp_clean"])
        loop = _save(store, sid, loop)
        assert loop["resume"]["draft_version"] == store.get(sid)["draft_version"]
    version = store.get(sid)["draft_version"]
    again = ls.record_turn(loop, turn=11, message_id="tcm_11a", route="cursor",
                           skill_ids=["stp_clean"])  # a retried chat turn
    assert _save(store, sid, again) == loop
    assert store.get(sid)["draft_version"] == version  # no write, no bump


def test_two_writers_on_one_version_one_gets_stale(lesson):
    store, sid = lesson
    session = store.get(sid)
    version = int(session.get("draft_version") or 0)
    base = ls.load(session)
    mine = ls.record_turn(base, turn=0, message_id="tcm_dev1", at=AT, route="cursor",
                          skill_ids=["stp_clean"])
    theirs = ls.record_turn(base, turn=0, message_id="tcm_dev2", at=AT, route="general",
                            skill_ids=[])
    ls.save(session, mine, tenant_id=TENANT, actor="u1", expect_version=version, at=AT)
    with pytest.raises(DraftStaleError):
        ls.save(session, theirs, tenant_id=TENANT, actor="u2", expect_version=version, at=AT)
    stored = ls.load(store.get(sid))
    assert [e["message_id"] for e in stored["turn_index"]] == ["tcm_dev1"]


def test_concurrent_writers_never_clobber_silently(lesson):
    store, sid = lesson
    session = store.get(sid)
    version = int(session.get("draft_version") or 0)
    base = ls.load(session)
    gate = threading.Barrier(2)
    outcome: dict[str, str] = {}

    def write(name: str) -> None:
        loop = ls.record_turn(base, turn=0, message_id=f"tcm_{name}", at=AT, route="cursor",
                              skill_ids=["stp_clean"])
        gate.wait()
        try:
            ls.save(session, loop, tenant_id=TENANT, actor=name, expect_version=version, at=AT)
            outcome[name] = "ok"
        except DraftStaleError:
            outcome[name] = "stale"

    threads = [threading.Thread(target=write, args=(n,)) for n in ("a1", "b2")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(outcome.values()) == ["ok", "stale"]
    winner = next(n for n, o in outcome.items() if o == "ok")
    stored = ls.load(store.get(sid))
    assert stored["resume"]["updated_by"] == winner
    assert stored["turn_index"][0]["message_id"] == f"tcm_{winner}"
    assert store.get(sid)["draft_version"] == version + 1


def test_save_requires_an_int_expected_version(lesson):
    store, sid = lesson
    with pytest.raises(TypeError):
        ls.save(store.get(sid), ls.load(store.get(sid)), tenant_id=TENANT, actor="u1",
                expect_version=None)  # type: ignore[arg-type]


@pytest.mark.parametrize("breakage, error, match", [
    (lambda lp: lp["turn_index"].append({"turn": 150, "message_id": None, "at": AT,
                                         "route": "cursor", "skill_ids": []}),
     ls.LessonStateInvalid, "past process_ir.turns"),
    (lambda lp: lp.update(cursor="stp_gone"), ls.LessonStateInvalid, "unknown skill"),
    (lambda lp: lp.update(pending_route={"turn": 0, "proposed": "src_sales",
                                         "candidates": ["stp_x"]}),
     ls.LessonStateInvalid, "unknown skill"),
    (lambda lp: lp["skills"]["stp_clean"].update(element_digest="f" * 64),
     ls.LockedElementTouched, "stp_clean"),
    (lambda lp: lp.update(phase="cooking"), ls.LessonStateInvalid, "phase"),
])
def test_save_refuses_and_writes_nothing(lesson, breakage, error, match):
    store, sid = lesson
    before = store.get(sid)
    loop = ls.load(before)
    breakage(loop)
    with pytest.raises(error, match=match):
        _save(store, sid, loop)
    assert _canon(store.get(sid)) == _canon(before)


# ── lock rule (D-35) ─────────────────────────────────────────────────────────────────

def test_model_edit_of_a_locked_skill_is_rejected_and_counted():
    before = _ir()
    after = copy.deepcopy(before)
    after["steps"][0]["inputs"] = []
    start = _rejected("tim_proposal")
    with pytest.raises(ls.LockedElementTouched) as exc:
        ls.assert_locked_untouched(before, after, source=IrEditSource.TIM_PROPOSAL)
    assert exc.value.element_ids == ("stp_clean",) and exc.value.code == "LOCKED_ELEMENT_TOUCHED"
    assert _rejected("tim_proposal") == start + 1


@pytest.mark.parametrize("source", [s.value for s in IrEditSource])
def test_removing_or_changing_a_locked_skill_is_rejected_for_every_source(source):
    before = _ir()
    removed = copy.deepcopy(before)
    removed["steps"] = []
    changed = copy.deepcopy(before)
    changed["steps"][0]["name"] = "Khác"
    assert ls.locked_touched(before, removed, source=source) == ("stp_clean",)
    assert ls.locked_touched(before, changed, source=source) == ("stp_clean",)


def test_unlock_is_review_only_and_never_from_a_model():
    before = _ir()
    unlocked = copy.deepcopy(before)
    unlocked["steps"][0]["review"] = {"state": "proposed", "stale_reason": "unlocked"}
    # explicit (non-model) unlock: digest unchanged ⇒ allowed
    ls.assert_locked_untouched(before, unlocked, source=IrEditSource.UPSTREAM_CHANGE)
    # the same review change coming out of a model is refused
    for source in (IrEditSource.TEACHER_TURN, IrEditSource.TIM_PROPOSAL,
                   IrEditSource.WIRING_LLM_CONFIRMED):  # D-35's model-sourced provenances
        assert ls.locked_touched(before, unlocked, source=source) == ("stp_clean",)
    # once unlocked, the next edit may change the skill (two consecutive edits, D-35)
    edited = copy.deepcopy(unlocked)
    edited["steps"][0]["inputs"] = []
    ls.assert_locked_untouched(unlocked, edited, source=IrEditSource.TEACHER_TURN)


def test_unlocked_skills_and_letters_are_free():
    before = _ir()
    after = copy.deepcopy(before)
    after["sources"][0]["name"] = "Nguồn khác"
    after["steps"][0]["letter"] = "Q"
    assert ls.locked_touched(before, after, source=IrEditSource.TEACHER_TURN) == ()
    assert ls.locked_ids(before) == ("stp_clean",)


# ── gates ────────────────────────────────────────────────────────────────────────────

def test_module_is_deterministic_and_writes_only_through_mutate_draft():
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    imported = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names = {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
             for a in n.names}
    banned = ("llm_service", "llm_openai_compat", "teams_chat_store", "psycopg")
    assert not [m for m in imported if any(b in m for b in banned)], imported
    assert "complete_with_tool" not in MODULE.read_text(encoding="utf-8")
    assert "mutate_draft" in names
    calls = {n.func.attr for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not calls & {"update", "locked_session", "merge", "execute", "update_session"}
    src = MODULE.read_text(encoding="utf-8").lower()
    assert "insert into" not in src and "update team_sessions" not in src
