"""#2634 — WF-W1-04 1.14.1 picks the Jira transition by its TARGET status (spec
ams-w1-04-transition-target, approved 2026-12-01).

W1-04 1.13.0 picked the transition whose NAME equals ``1. Confirm`` / ``2. In Progress`` /
``3. Testing`` (``entry_by_name``); at 8. Re-Open FADS/TADS offer ``281 name "In Progress" →
to "2. In Progress"``, so nothing moved (FADS-52910 run_4f86101b1dfe49a0). 1.14.1 adds per round
``s0Xt_target`` (``column_derive@1.0.1``): normalised ``to`` (NBSP / case / spaces, accents
kept), ids that are positive integers only, several ids for one target ⇒ no pick, no move
backwards by the rank of the status read at ``s01`` (9. CLOSED / 10. Cancelled never move; an
unknown status runs as before — an approved limit), one stop sentence (``stop_reason``) saying
why the ticket cannot go on from where it stopped. ``s0Xa`` / ``s0Xb`` are unchanged.

Offline, no DB. The REAL steps of the shipped pack: ``s0Xb`` / ``s0Xt`` through the library
(``bind_usage``) and the interpreter, every guard through ``specs.guard.eval_guard_strict`` (as
the engine runs an effectful step), the run status through ``run_terminal``. Jira is a model:
the transitions observed on real tickets on 01/12 (``REAL``) and hypothetical lists. Expected
results are written by hand. Each rule has a mutation test (M1–M7, N*) that edits a COPY of the
pack's steps, asserts the edit happened, and asserts the outcome changes.
"""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pandas as pd
import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
LIB = PACKS / "library-table.json"
ROUNDS = (("s05", "1. Confirm"), ("s06", "2. In Progress"), ("s07", "3. Testing"))
OK, DEG, FAIL, T3 = "succeeded", "degraded", "failed", "3. Testing"
NBSP = "\u00a0"
NO_T3 = "không có bước chuyển '3. Testing' sau các vòng chuyển"
NO_BACK = ("Ticket (trạng thái lúc đọc: 10. Cancelled) đã ở hoặc đã qua trạng thái đích — W1-04 "
           "không chuyển lùi; AMS kiểm tra trạng thái trên Jira.")


def _w104() -> dict:
    return next(w for w in json.loads(W1.read_text("utf-8"))["workflows"]
                if w["id"] == "wf_ams_w1_04")


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _w104()["definition"]["steps"]}


def _lib(skill_id: str, version: str) -> dict:
    return next(e for e in json.loads(LIB.read_text("utf-8"))["skills"]
                if e["skill_id"] == skill_id and e["version"] == version)


def _interpret(step: dict, data: dict) -> dict:
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    ref = step["skill_ref"]
    spec = bind_usage(_lib(ref["skill_id"], ref["version"]), step.get("params") or {})
    frames = {k: pd.DataFrame(v) if isinstance(v, list) else v for k, v in data.items()}
    out = asyncio.run(Interpreter().run_skill_spec(spec, frames,
                                                   extra={"run_id": "t", "step_id": step["id"]}))
    return {k: v.to_dict(orient="records") if hasattr(v, "to_dict") else v
            for k, v in out.outputs.items()}


def _err(msg: str, **_kw) -> RuntimeError:
    return RuntimeError(msg)


def run(jira, start: str, *, ready: int = 1, keep: bool = False, steps: dict | None = None,
        moved: dict | None = None) -> dict:
    """One W1-04 run from the comment on: the pack's s04 … s07c in order. ``jira(status)`` →
    ``[(transition row, destination)]`` (destination None ⇒ Jira refuses it); ``moved`` =
    ``{round index: status someone else set just before that round's read}``."""
    from services.runtime.executor import _resolve_value
    from services.runtime.specs.guard import eval_guard_strict
    from services.runtime.specs.run_terminal import terminal_run_status

    steps = steps or _steps()
    order = ["s04_jira_add_comment"] + [f"{r}{x}" for r, _ in ROUNDS for x in (
        "a_jira_get_transitions", "b_transition", "t_target", "c_jira_transition")]
    vars_ = {"s01_jira_get_issue": {"status": start}, "s01b_reply_check": {"rows_derived": [{
        "ready": ready, "keep_status_run": keep,
        "stop_reason": "" if ready == 1 else "thiếu kết quả của kết luận"}]}}
    state = {"status": start, "writes": [], "pairs": {}}

    def result(status: str, error: str | None) -> dict:
        return {"status": status, "writes": list(state["writes"]), "final": state["status"],
                "error": error or ""}
    for sid in order:
        step = steps[sid]
        try:
            if step.get("guard") and not eval_guard_strict(step["guard"], vars_, raise_with=_err):
                vars_[sid] = {"skipped": True, "guard": step["guard"]}
                continue
            if sid == "s04_jira_add_comment":
                vars_[sid] = {"items": [{"id": "200001"}]}
            elif sid.endswith("a_jira_get_transitions"):
                state["status"] = (moved or {}).get(int(sid[2]) - 5, state["status"])
                state["pairs"][sid[:3]] = jira(state["status"])
                vars_[sid] = {"items": [copy.deepcopy(r) for r, _ in state["pairs"][sid[:3]]]}
            elif sid.endswith("b_transition"):
                vars_[sid] = _interpret(step, {"entries": vars_[sid[:3] + "a_jira_get_transitions"][
                    "items"], "name": step["inputs"]["name"]})
            elif sid.endswith("t_target"):
                vars_[sid] = _interpret(step, {"rows": _resolve_value(
                    step["inputs"]["rows"], vars_, fail_loud=True)})
            else:
                tid = str(_resolve_value(step["params"]["transition_id"], vars_, fail_loud=True))
                dest = next((d for r, d in state["pairs"][sid[:3]]
                             if isinstance(r, dict) and str(r.get("id")) == tid), None)
                state["writes"].append(tid)
                if dest is None:
                    return result(FAIL, f"Jira refused {tid}")
                state["status"] = dest
                vars_[sid] = {"items": [{}], "count": 1}
        except Exception as exc:  # noqa: BLE001 — a failing step fails the run
            return result(FAIL, f"{sid}: {type(exc).__name__}: {exc}")
    status, _, error = terminal_run_status([steps[s] for s in order], {}, degrade_enabled=True,
                                           vars_=vars_)
    return result(status, error)


def R(i, name, to, dest="="):
    return ({"id": i, "name": name, "to": to}, to if dest == "=" else dest)


C = [R("81", "8. Pending", "0. Pending"), R("301", "Cancelled", "10. Cancelled")]
#: transitions read on real FADS / TADS tickets 01/12/2026 (spec §Context; 1–2 tickets each)
REAL = {
    "0. OPEN": C + [R("161", "1. Confirm", "1. Confirm")],
    "0. Pending": C + [R("311", "Reopen", "8. Re-Open"), R("161", "1. Confirm", "1. Confirm")],
    "1. Confirm": C + [R("121", "2. In Progress", "2. In Progress")],
    "2. In Progress": C + [R("131", "3. Testing", "3. Testing")],
    "3. Testing": C + [R("261", "Re-Open", "8. Re-Open"), R("251", "Closed", "9. CLOSED")],
    "8. Re-Open": C + [R("281", "In Progress", "2. In Progress")],
    "9. CLOSED": [],
}


def jira(**over):
    model = {**REAL, **over}
    return lambda status: model.get(status, [])


RE = "8. Re-Open"
#: (id, start, jira, kwargs, (status, writes, final status), required reason or None = no reason)
CASES = [
    ("reopen", RE, jira(), {}, (OK, ["281", "131"], T3), None),
    ("open", "0. OPEN", jira(), {}, (OK, ["161", "121", "131"], T3), None),
    ("pending", "0. Pending", jira(), {}, (OK, ["161", "121", "131"], T3), None),
    ("confirm", "1. Confirm", jira(), {}, (OK, ["121", "131"], T3), None),
    ("in_progress", "2. In Progress", jira(), {}, (OK, ["131"], T3), None),
    ("testing", T3, jira(), {}, (OK, [], T3), None),
    ("closed", "9. CLOSED", jira(), {}, (OK, [], "9. CLOSED"), None),
    ("to_none", RE, jira(**{RE: C + [R("281", "2. In Progress", None, "2. In Progress")]}), {},
     (DEG, [], RE), f"(trạng thái lúc đọc: 8. Re-Open) {NO_T3} — AMS"),
    ("to_missing", RE, jira(**{RE: C + [({"id": "281", "name": "In Progress"}, "2. In Progress")]}),
     {}, (DEG, [], RE), NO_T3),
    ("to_nan", RE, jira(**{RE: C + [R("281", "In Progress", float("nan"), "2. In Progress")]}), {},
     (DEG, [], RE), NO_T3),
    ("to_spaces_nbsp_case", RE, jira(**{RE: C + [R("281", "x", f"  2.{NBSP}in  PROGRESS{NBSP}",
                                                    "2. In Progress")]}), {},
     (OK, ["281", "131"], T3), None),
    ("id_none", RE, jira(**{RE: C + [R(None, "In Progress", "2. In Progress")]}), {},
     (DEG, [], RE), NO_T3),
    ("id_blank_beside_a_good_one", RE,
     jira(**{RE: C + [R("", "In Progress", "2. In Progress"),
                      R("281", "In Progress", "2. In Progress")]}),
     {}, (OK, ["281", "131"], T3), None),
    ("same_id_twice", RE, jira(**{RE: C + [R("281", "In Progress", "2. In Progress")] * 2}), {},
     (OK, ["281", "131"], T3), None),
    ("two_ids_one_target", RE, jira(**{RE: C + [R("281", "In Progress", "2. In Progress"),
                                                R("282", "Start", "2. In Progress")]}), {},
     (DEG, [], RE), "Ticket có nhiều bước chuyển cùng trạng thái đích: 2. In Progress (id 281, "
                    "282) — không tự chọn; AMS chuyển trạng thái trên Jira."),
    ("same_target_other_name", "1. Confirm",
     jira(**{"1. Confirm": C + [R("121", "Bắt đầu xử lý", "2. In Progress")]}), {},
     (OK, ["121", "131"], T3), None),
    ("empty_list", RE, jira(**{RE: []}), {}, (DEG, [], RE), NO_T3),
    ("keep_status", RE, jira(), {"keep": True}, (OK, [], RE), None),
    ("not_ready", RE, jira(), {"ready": 0}, (DEG, [], RE), "thiếu kết quả của kết luận"),
    ("moved_before_round_1", "0. OPEN", jira(), {"moved": {0: "2. In Progress"}},
     (OK, ["131"], T3), None),
    ("refused_by_jira", RE,
     lambda s: [(r, None if r["id"] == "281" else d) for r, d in REAL.get(s, [])], {},
     (FAIL, ["281"], RE), "Jira refused 281"),
    # hypothetical lists (not in the 01/12 sample)
    ("back_testing_to_in_progress", T3,
     jira(**{T3: REAL[T3] + [R("991", "Back", "2. In Progress")]}), {}, (OK, [], T3), None),
    ("back_testing_to_confirm", T3, jira(**{T3: REAL[T3] + [R("993", "Back", "1. Confirm")]}), {},
     (OK, [], T3), None),
    ("closed_offers_testing", "9. CLOSED", jira(**{"9. CLOSED": [R("994", "3. Testing", T3)]}), {},
     (OK, [], "9. CLOSED"), None),
    ("cancelled_offers_confirm", "10. Cancelled",
     jira(**{"10. Cancelled": C + [R("996", "1. Confirm", "1. Confirm")]}), {},
     (DEG, [], "10. Cancelled"),
     "Ticket (trạng thái lúc đọc: 10. Cancelled) đã ở hoặc đã qua trạng thái đích — W1-04 không "
     "chuyển lùi; AMS kiểm tra trạng thái trên Jira."),
    # approved limit (spec AD-5 b): an unknown status is not blocked
    ("unknown_status_runs_as_before", "5. Chờ xử lý",
     jira(**{"5. Chờ xử lý": C + [R("997", "1. Confirm", "1. Confirm")]}), {},
     (OK, ["997", "121", "131"], T3), None),
    ("unknown_status_not_blocked_limit", "4. Done",
     jira(**{"4. Done": C + [R("998", "Back", "2. In Progress")]}), {},
     (OK, ["998", "131"], T3), None),
    ("ambiguous_round_1_later_path", RE, jira(**{RE: REAL[RE] + [R("283", "A", "1. Confirm"),
                                                                 R("284", "B", "1. Confirm")]}), {},
     (OK, ["281", "131"], T3), None),
    ("ambiguous_round_2_after_round_1", "0. OPEN",
     jira(**{"1. Confirm": C + [R("121", "2. In Progress", "2. In Progress"),
                                R("122", "Start", "2. In Progress")]}), {},
     (DEG, ["161"], "1. Confirm"), "2. In Progress (id 121, 122) (đã chuyển tới 1. Confirm) — "
                                   "không tự chọn"),
    # stop reasons A–E (spec AD-6)
    ("A_self_loop_no_testing", "2. In Progress",
     jira(**{"2. In Progress": C + [R("992", "Restart", "2. In Progress")]}), {},
     (DEG, [], "2. In Progress"), f"Ticket (trạng thái lúc đọc: 2. In Progress) {NO_T3} — AMS "
                                  "chuyển trạng thái trên Jira."),
    ("B_ambiguity_passed_then_no_testing", RE,
     jira(**{RE: REAL[RE] + [R("283", "A", "1. Confirm"), R("284", "B", "1. Confirm")],
             "2. In Progress": C}), {},
     (DEG, ["281"], "2. In Progress"), f"(trạng thái lúc đọc: 8. Re-Open) {NO_T3} (đã chuyển tới "
                                       "2. In Progress) — AMS chuyển trạng thái trên Jira."),
    ("C_ambiguity_behind_start", "2. In Progress",
     jira(**{"2. In Progress": C + [R("283", "A", "1. Confirm"), R("284", "B", "1. Confirm")]}),
     {}, (DEG, [], "2. In Progress"), f"(trạng thái lúc đọc: 2. In Progress) {NO_T3} — AMS"),
    ("D_ambiguous_rounds_1_and_2", RE,
     jira(**{RE: C + [R("283", "A", "1. Confirm"), R("284", "B", "1. Confirm"),
                      R("285", "C", "2. In Progress"), R("286", "D", "2. In Progress")]}), {},
     (DEG, [], RE), "Ticket có nhiều bước chuyển cùng trạng thái đích: 1. Confirm (id 283, 284); "
                    "2. In Progress (id 285, 286) — không tự chọn"),
    ("E_cancelled_offers_in_progress", "10. Cancelled",
     jira(**{"10. Cancelled": C + [R("999", "2. In Progress", "2. In Progress")]}), {},
     (DEG, [], "10. Cancelled"), "đã ở hoặc đã qua trạng thái đích — không chuyển lùi"),
    ("E_closed_offers_confirm", "9. CLOSED", jira(**{"9. CLOSED": [R("990", "1. Confirm",
                                                                    "1. Confirm")]}), {},
     (OK, [], "9. CLOSED"), None),
    # independent review F-4 (N2, N1b, N3, N7)
    *[(f"bad_id_{label}", RE, jira(**{RE: C + [R(bad, "In Progress", "2. In Progress")]}), {},
       (DEG, [], RE), NO_T3)
      for label, bad in (("zero", "0"), ("negative", "-5"), ("leading_zero", "0281"),
                         ("letters", "abc"), ("eleven_digits", "12345678901"))],
    *[(f"start_status_{label}_still_blocks_back", start,
       jira(**{start: C + [R("991", "Back", "1. Confirm"), R("131", "3. Testing", T3)]}), {},
       (OK, ["131"], T3), None)
      for label, start in (("nbsp", "2.\u00a0In Progress"), ("spaces", "  2. In   Progress "))],
    ("ambiguous_round_2_behind_start_no_testing", "2. In Progress",
     jira(**{"2. In Progress": C + [R("285", "C", "2. In Progress"),
                                    R("286", "D", "2. In Progress")]}), {},
     (DEG, [], "2. In Progress"), f"Ticket (trạng thái lúc đọc: 2. In Progress) {NO_T3} — AMS"),
    # F-2 (spec 2026-12-02): from 3. Testing on, the stop reason is "no move backwards",
    # whatever Jira offers — an empty list, only Re-Open (real 10. Cancelled list 02/12) or
    # two transitions to one target
    ("ambiguous_round_3_from_cancelled_names_no_ambiguity", "10. Cancelled",
     jira(**{"10. Cancelled": C + [R("287", "E", T3), R("288", "F", T3)]}), {},
     (DEG, [], "10. Cancelled"), NO_BACK),
    ("F2_cancelled_real_list", "10. Cancelled",
     jira(**{"10. Cancelled": C + [R("291", "Re-Open", RE)]}), {}, (DEG, [], "10. Cancelled"),
     NO_BACK),
    ("F2_cancelled_empty", "10. Cancelled", jira(**{"10. Cancelled": []}), {},
     (DEG, [], "10. Cancelled"), NO_BACK),
    ("F2_cancelled_two_ids_to_confirm", "10. Cancelled",
     jira(**{"10. Cancelled": C + [R("11", "M1", "1. Confirm"), R("12", "M2", "1. Confirm")]}),
     {}, (DEG, [], "10. Cancelled"), NO_BACK),
    ("testing_standard_name_empty_list", T3, jira(**{T3: []}), {}, (OK, [], T3), None),
    ("closed_standard_name_empty_list", "9. CLOSED", jira(**{"9. CLOSED": []}), {},
     (OK, [], "9. CLOSED"), None),
    # accepted limit F-1: a non-standard spelling of 3. Testing / 9. CLOSED misses `unless` and
    # degrades; since F-2 the sentence is "no move backwards"
    ("F1_testing_lower_case_degrades", "3. testing", jira(**{"3. testing": []}), {},
     (DEG, [], "3. testing"),
     "Ticket (trạng thái lúc đọc: 3. testing) đã ở hoặc đã qua trạng thái đích — W1-04 không "
     "chuyển lùi; AMS kiểm tra trạng thái trên Jira."),
    ("F1_closed_spaces_degrades", "  9. CLOSED  ", jira(**{"  9. CLOSED  ": []}), {},
     (DEG, [], "  9. CLOSED  "),
     "Ticket (trạng thái lúc đọc:   9. CLOSED  ) đã ở hoặc đã qua trạng thái đích — W1-04 không "
     "chuyển lùi; AMS kiểm tra trạng thái trên Jira."),
]
BY_ID = {c[0]: c for c in CASES}


def _check(got: dict, want: tuple, reason: str | None, start: str) -> None:
    """``reason`` None = no reason, else a required part of it. No two spaces in a row, except
    inside the status name the sentence copies as read (``start``)."""
    assert (got["status"], got["writes"], got["final"]) == want, got
    assert "  " not in got["error"].replace(start, "<status>"), got["error"]
    if reason is None:
        assert got["error"] == "", got["error"]
    else:
        assert reason in got["error"], got["error"]


@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_w1_04_moves_by_target_status(case):
    _cid, start, model, kw, want, reason = case
    _check(run(model, start, **kw), want, reason, start)


def test_the_name_and_read_steps_are_unchanged_and_the_follow_up_stays():
    steps = _steps()
    for r, target in ROUNDS:
        read, pick = steps[f"{r}a_jira_get_transitions"], steps[f"{r}b_transition"]
        assert read["skill_ref"] == {"skill_id": "mcp_jira_jira_get_transitions",
                                     "version": "1.0.0"}
        assert pick["skill_ref"] == {"skill_id": "entry_by_name", "version": "1.0.0"}
        assert pick["inputs"] == {"entries": f"${{{r}a_jira_get_transitions.items}}",
                                  "name": target}
        assert pick["guard"] == read["guard"]  # the follow-up is guarded like its read
        move = steps[f"{r}c_jira_transition"]
        assert "_transition.matched" not in json.dumps(move)
        assert move["depends_on"] == [f"{r}t_target"]
        assert move["guard"].endswith(f" and {r}t_target.rows_derived.0.go")
        assert move["params"]["transition_id"] == f"${{{r}t_target.rows_derived.0.transition_id}}"
        assert steps[f"{r}t_target"]["skill_ref"] == {"skill_id": "column_derive",
                                                      "version": "1.0.1"}
    assert _w104()["version"] == "1.16.0"


def test_the_pack_lints_the_follow_up_of_every_transition_read():
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from _pack_lint_context import build_context
    from _pack_lint_follow_up import check_follow_ups

    findings = check_follow_ups(_w104(), build_context(), "$")
    # #3343 (spec jira-transition-start-date D-5, AD-4): the transition declares the Start Date
    # cluster for EVERY usage; W1-04 is not changed (OQ-3), so its three transitions — and
    # nothing else — are refused until they move to W1-02.
    assert sorted(f.message.split("'")[1] for f in findings) == [
        "s05c_jira_transition", "s06c_jira_transition", "s07c_jira_transition"]
    assert all("[start_date_on_transition]" in f.message and "clock_now" in f.message
               for f in findings)


# ── M1–M7: each rule is red when reverted (a COPY of the pack's steps) ────────

def _mutate(where: tuple[str, ...], old: str, new: str, *, field: str = "derivations") -> dict:
    """``field`` "guard" edits the step guard, "derivations" every expression, a column name
    (e.g. "blocked_cause") only the expression of that column, which must equal ``old``."""
    steps = copy.deepcopy(_steps())
    hits = 0
    for sid in where:
        if field == "guard":
            if old in steps[sid]["guard"]:
                steps[sid]["guard"], hits = steps[sid]["guard"].replace(old, new), hits + 1
            continue
        for d in steps[sid]["params"]["derivations"]:
            if field != "derivations":
                if d["as"] == field and d["expr"] == old:
                    d["expr"], hits = new, hits + 1
            elif old in d["expr"]:
                d["expr"], hits = d["expr"].replace(old, new), hits + 1
    assert hits, f"mutation {old!r} matched nothing — the expression changed"
    return steps


TARGETS = ("s05t_target", "s06t_target", "s07t_target")
MOVE_STEPS = tuple(f"{r}{x}" for r, _ in ROUNDS
                   for x in ("a_jira_get_transitions", "b_transition", "t_target",
                             "c_jira_transition"))
MUTATIONS = {
    "M1_pick_by_name": (TARGETS, "map_value('to', t, None)", "map_value('name', t, None)",
                        "derivations", ["reopen", "same_target_other_name"]),
    "M2_first_of_several": (TARGETS, "if len(col['ids']) == 1", "if len(col['ids']) >= 1",
                            "derivations", ["two_ids_one_target"]),
    "M3_blank_id_kept": (TARGETS, "[i for i in col['hits'] if i != '']", "col['hits']",
                         "derivations", ["id_blank_beside_a_good_one"]),
    "M4_keep_status_ignored": (MOVE_STEPS,
                               " and not s01b_reply_check.rows_derived.0.keep_status_run",
                               "", "guard", ["keep_status"]),
    "M5_moves_backwards": (TARGETS, "!= '' and col['start_rank'] <", "!= '' and -1 <",
                           "derivations", ["back_testing_to_in_progress", "closed_offers_testing",
                                           "cancelled_offers_confirm"]),
    # the reason rule before review lệnh 4: "no move backwards" also for a ticket that has not
    # reached 3. Testing (start 2. In Progress). A (only a self-loop) and C (an ambiguity behind
    # the start) must keep "no transition to 3. Testing"; B / C via amb_parts: test_m6_… below
    "M6_old_reason_rule": (("s07t_target",), "col['start_rank'] >= 3",
                           "col['start_rank'] >= 2", "blocked_cause",
                           ["A_self_loop_no_testing", "C_ambiguity_behind_start"]),
    # F-2 reverted: "no move backwards" only when a transition of round 3 was blocked
    "M7_blocked_cause_needs_a_blocked_step": (
        ("s07t_target",), "col['start_rank'] >= 3",
        "col['transition_id'] != '' and col['start_rank'] >= 3", "blocked_cause",
        ["F2_cancelled_real_list", "F2_cancelled_empty", "F2_cancelled_two_ids_to_confirm",
         "ambiguous_round_3_from_cancelled_names_no_ambiguity",
         "F1_testing_lower_case_degrades"]),
    # independent review F-4: N2 / N1b / N3 / N7
    "N2_any_id_shape": (TARGETS, r"'^\\s*([1-9][0-9]{0,9})\\s*$'", r"'^\\s*(\\S+)\\s*$'",
                        "derivations", ["bad_id_zero", "bad_id_negative", "bad_id_leading_zero",
                                        "bad_id_letters", "bad_id_eleven_digits"]),
    # keep upper_text, drop the NBSP → space and the space collapsing of start_status
    "N1b_start_status_spaces_kept": (TARGETS, "join_text(split_text(upper_text(text_replace("
                                     "cell_text(col['start_status']), '\\u00a0', ' ')), ' '), "
                                     "' ')", "upper_text(cell_text(col['start_status']))",
                                     "derivations",
                                     ["start_status_nbsp_still_blocks_back",
                                      "start_status_spaces_still_blocks_back"]),
    "N3_round_2_ambiguity_always_named": (("s07t_target",),
                                          " and col['last'] < 2 and col['start_rank'] < 2", "",
                                          "derivations",
                                          ["ambiguous_round_2_behind_start_no_testing"]),
    "N7_round_3_ambiguity_always_named": (("s07t_target",),
                                          "col['ambiguous_ids'] and col['start_rank'] < 3",
                                          "col['ambiguous_ids']", "derivations",
                                          ["ambiguous_round_3_from_cancelled_names_no_ambiguity"]),
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_each_rule_is_red_when_reverted(name):
    where, old, new, field, reds = MUTATIONS[name]
    steps = _mutate(where, old, new, field=field)
    for cid in reds:
        _cid, start, model, kw, want, reason = BY_ID[cid]
        with pytest.raises(AssertionError):
            _check(run(model, start, steps=steps, **kw), want, reason, start)


def test_m6_the_reason_order_rule_is_red_on_b_and_c_too():
    """The second half of M6: an ambiguity already passed (B) or behind the start (C) must not
    be named — revert the ``last`` / ``start_rank`` conditions of ``amb_parts``."""
    steps = _mutate(("s07t_target",), " and col['last'] < 1 and col['start_rank'] < 1", "")
    for cid in ("B_ambiguity_passed_then_no_testing", "C_ambiguity_behind_start"):
        _cid, start, model, kw, want, reason = BY_ID[cid]
        with pytest.raises(AssertionError):
            _check(run(model, start, steps=steps, **kw), want, reason, start)
