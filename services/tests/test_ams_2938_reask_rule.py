"""#2938 (FADS-53349): W1-01 re-asked the requester three times on one ticket (15:42, 15:45,
16:12) with a list that changed each time — the extraction flaps, ``posted_before`` compared the
WHOLE ask text, so every new list looked like a new question.

Rule (``ams_requester_ask_text`` 1.2.0 — and 1.3.0, which keeps every blocking rule below byte for byte, #3230 —
one place, generic for every use case): once an earlier
ask of AgentOS is on the ticket (a comment whose id is in the ledger and which holds an item of
the use case's ask list), post a new ask only if
  (a) somebody other than AgentOS changed the ticket after it — a comment after it, or Jira
      ``updated`` later than it (an edited summary / description, a new file), AND
  (b) the missing list is not «everything asked before, plus maybe more» (a re-shuffle).
Not touched here: the WORDING of the W1 comments (#2934) and the 1.1.0 rule when the caller
passes no ledger (``reask_after_reply`` keeps its meaning, minus (b)).

Pure: the library skill through the loader's binder + interpreter, and the W1-01 wiring. Each
case is red when the 1.2.0 columns are reverted to the 1.1.0 ``posted_before``.

#3230 (owner 2026-12-15, binding: ZERO behaviour change for every other use case): the cases below run the
skill W1-01 pins NOW (1.3.0) with the SAME inputs as origin/ci wired them (no ``excluded_indexes``) and
must give the same answer — ``test_1_3_0_is_1_2_0_row_for_row_without_the_ledger_of_indexes`` pins it
against 1.2.0 on every row of this file. The ONE added rule (a person's comment after the latest ask of
AgentOS ⇒ asked again, with the generic sentence) needs ``excluded_indexes``: test_ams_3230_reask_after_reply.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd

from services.runtime.skills.contract_trial import bind_usage
from services.runtime.specs.interpreter import Interpreter

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
LIB = PACKS / "library-ams-intake.json"

ASK_MD = "thiếu mã đơn hàng"
ASK_PHONE = "thiếu SĐT"
ASK_IMG = "thiếu ảnh"
UNIVERSE = [ASK_MD, ASK_PHONE, ASK_IMG]
ASKED = f"[~nv.r] Nhờ cung cấp {ASK_MD}, {ASK_PHONE}"
T_ASK = "2026-12-09T15:42:00.000+0700"
LEDGER = [{"created": "2026-12-09T08:42:00.123456Z", "id": "101"}]
OWN_COMMENT = {"id": "101", "body": ASKED, "created": T_ASK}
REQUESTER_COMMENT = {"id": "102", "body": "đã gửi mã đơn", "created": "2026-12-09T15:50:00.000+0700"}


def _entry(version: str) -> dict:
    return next(s for s in json.loads(LIB.read_text("utf-8"))["skills"]
                if (s["skill_id"], s["version"]) == ("ams_requester_ask_text", version))


def _ask(rows: list[dict], version: str = "1.3.0") -> list[dict]:
    spec = bind_usage(_entry(version), {})
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"rows": pd.DataFrame(rows)}, extra={"run_id": "t", "step_id": "t"}))
    return result.outputs["rows_derived"].to_dict("records")


def _row(*, body: str, asks_now: list[str], comments: list[dict], updated: str = T_ASK,
         reask_after_reply: int = 0) -> dict:
    return {"key": "FADS-1", "body": body, "comments": comments,
            "ticket_monitor_email": "monitor@mock.example", "reporter_name": "nv.r",
            "reask_after_reply": reask_after_reply, "agent_comment_times": LEDGER,
            "ask_universe": UNIVERSE, "asks_now": asks_now, "updated": updated}


def _one(**kw) -> dict:
    return _ask([_row(**kw)])[0]


# ── the rule ────────────────────────────────────────────────────────────────
def test_an_unchanged_ticket_is_never_asked_again_even_with_another_list():
    got = _one(body=f"Nhờ cung cấp {ASK_PHONE}", asks_now=[ASK_PHONE], comments=[OWN_COMMENT])
    assert (got["posted_before"], got["changed"], got["reask_blocked"]) == (1, 0, 1)
    flap = _one(body=f"Nhờ cung cấp {ASK_IMG}, {ASK_MD}, {ASK_PHONE}",
                asks_now=[ASK_IMG, ASK_MD, ASK_PHONE], comments=[OWN_COMMENT])
    assert flap["posted_before"] == 1  # a longer list is no news either


def test_a_requester_comment_with_less_still_missing_is_asked_again_with_the_rest():
    got = _one(body=f"Nhờ cung cấp {ASK_PHONE}", asks_now=[ASK_PHONE],
               comments=[OWN_COMMENT, REQUESTER_COMMENT], updated=REQUESTER_COMMENT["created"])
    assert (got["human_after"], got["reshuffle"], got["posted_before"]) == (1, 0, 0)
    assert got["body"] == f"[~nv.r] Nhờ cung cấp {ASK_PHONE}"


def test_a_reply_that_fixes_nothing_does_not_trigger_the_same_list_again():
    got = _one(body=f"Nhờ cung cấp {ASK_PHONE}, {ASK_MD}", asks_now=[ASK_MD, ASK_PHONE],
               comments=[OWN_COMMENT, REQUESTER_COMMENT], updated=REQUESTER_COMMENT["created"])
    assert (got["human_after"], got["reshuffle"], got["posted_before"]) == (1, 1, 1)


def test_a_reply_plus_more_missing_items_is_still_a_reshuffle():
    got = _one(body=f"Nhờ cung cấp {ASK_MD}, {ASK_PHONE}, {ASK_IMG}",
               asks_now=[ASK_MD, ASK_PHONE, ASK_IMG],
               comments=[OWN_COMMENT, REQUESTER_COMMENT], updated=REQUESTER_COMMENT["created"])
    assert (got["reshuffle"], got["posted_before"]) == (1, 1)


def test_a_different_item_after_a_reply_is_new_information():
    got = _one(body=f"Nhờ cung cấp {ASK_IMG}", asks_now=[ASK_IMG],
               comments=[OWN_COMMENT, REQUESTER_COMMENT], updated=REQUESTER_COMMENT["created"])
    assert (got["reshuffle"], got["posted_before"]) == (0, 0)


def test_an_edited_description_or_a_new_file_moves_updated_and_counts_as_a_change():
    later = _one(body=f"Nhờ cung cấp {ASK_PHONE}", asks_now=[ASK_PHONE],
                 comments=[OWN_COMMENT], updated="2026-12-09T16:12:00.000+0700")
    assert (later["human_after"], later["edited"], later["posted_before"]) == (0, 1, 0)
    same_minute = _one(body=f"Nhờ cung cấp {ASK_PHONE}", asks_now=[ASK_PHONE],
                       comments=[OWN_COMMENT], updated="2026-12-09T15:42:00.987+0700")
    assert (same_minute["edited"], same_minute["posted_before"]) == (0, 1)  # the ask's own bump


def test_another_own_comment_after_the_ask_is_no_requester_change():
    conclusion = {"id": "103", "body": "Kết luận của AgentOS", "created": "2026-12-09T15:44:00.000+0700"}
    rows = _row(body=f"Nhờ cung cấp {ASK_PHONE}", asks_now=[ASK_PHONE],
                comments=[OWN_COMMENT, conclusion])
    rows["agent_comment_times"] = LEDGER + [{"created": "2026-12-09T08:44:00.000000Z", "id": "103"}]
    got = _ask([rows])[0]
    assert (got["human_after"], got["posted_before"]) == (0, 1)


def test_the_ask_is_found_by_ledger_id_and_an_item_not_by_text_alone():
    human_quote = {"id": "104", "body": ASKED, "created": T_ASK}  # a person quoting it: not AgentOS
    got = _one(body=f"Nhờ cung cấp {ASK_PHONE}", asks_now=[ASK_PHONE], comments=[human_quote])
    assert (got["ask_pos"], got["reask_blocked"], got["posted_before"]) == (-1, 0, 0)


# ── what stays as it was ────────────────────────────────────────────────────
def test_without_the_ledger_inputs_the_skill_is_the_1_1_0_rule():
    rows = [{"key": "FADS-1", "body": f"Nhờ cung cấp {ASK_PHONE}", "comments": [OWN_COMMENT],
             "ticket_monitor_email": "", "reporter_name": "", "reask_after_reply": 0}]
    new, old = _ask(rows)[0], _ask(rows, "1.1.0")[0]
    assert new["posted_before"] == old["posted_before"] == 0  # another text ⇒ asked, as in 1.1.0
    same = [dict(rows[0], body=ASKED)]
    assert _ask(same)[0]["posted_before"] == _ask(same, "1.1.0")[0]["posted_before"] == 1


def test_reask_after_reply_still_asks_again_after_a_reply_with_the_same_list():
    body = f"Nhờ cung cấp {ASK_PHONE}, {ASK_MD}"
    again = _one(body=body, asks_now=[ASK_MD, ASK_PHONE], reask_after_reply=1,
                 comments=[OWN_COMMENT, REQUESTER_COMMENT], updated=REQUESTER_COMMENT["created"])
    assert (again["reshuffle"], again["posted_before"]) == (1, 0)
    quiet = _one(body=body, asks_now=[ASK_MD, ASK_PHONE], reask_after_reply=1,
                 comments=[OWN_COMMENT])
    assert quiet["posted_before"] == 1  # nothing changed: never again


# ── the W1-01 wiring (the wording of the comments is #2934's and untouched) ─
def _steps() -> dict[str, dict]:
    wf = next(w for w in json.loads(W1.read_text("utf-8"))["workflows"] if w["id"] == "wf_ams_w1_01")
    return {s["id"]: s for s in wf["definition"]["steps"]}


def test_s05a_pins_1_3_0_and_hands_it_the_ledger_the_universe_and_the_current_list():
    step = _steps()["s05a_ask_text"]
    assert step["skill_ref"] == {"skill_id": "ams_requester_ask_text", "version": "1.3.0"}
    row = step["inputs"]["rows"][0]
    assert row["agent_comment_times"] == "${s03r_required_agent_comments.rows}"
    # #3230: the per-ask flag stays exactly as origin/ci wired it (one source: the s03b column)
    assert row["reask_after_reply"] == "${s03b_ask_reasons.rows_derived.0.reask_after_reply || 0}"
    assert row["ask_universe"] == "${s03b_ask_reasons.rows_derived.0.ask_universe}"
    assert row["asks_now"] == "${s03b_ask_reasons.rows_derived.0.unique_asks}"
    assert row["updated"] == "${s01a_jira_get_issue.updated || ''}"
    assert "s03r_required_agent_comments" in step["depends_on"]


def test_s03b_lists_every_question_the_use_case_can_ask():
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    step = _steps()["s03b_ask_reasons"]
    row = {k: "" for k in step["inputs"]["rows"][0]}
    row.update(rules=[{"ask": ASK_MD, "label": "mã đơn hàng", "ask_alt": "", "ask_alt_when": ""},
                      {"ask": "", "label": "SĐT", "ask_alt": "", "ask_alt_when": ""},
                      {"ask": ASK_IMG, "label": "ảnh", "ask_alt": "thiếu ảnh RSA",
                       "ask_alt_when": "go"}],
                present=[0, 0, 0], reasons=[], missing_hit=1, route_unknown=0, styles=[],
                summary_order_codes=[], desc_order_codes=[], order_mismatch=0)
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine()))).iloc[0].to_dict()
    assert out["ask_universe"] == [ASK_MD, "SĐT", ASK_IMG, "thiếu ảnh RSA"]


def test_the_library_ships_1_3_0_next_to_the_kept_1_2_0_and_1_1_0():
    versions = sorted(s["version"] for s in json.loads(LIB.read_text("utf-8"))["skills"]
                      if s["skill_id"] == "ams_requester_ask_text")
    assert versions == ["1.0.0", "1.1.0", "1.2.0", "1.3.0"]
    assert json.loads(LIB.read_text("utf-8"))["pack_version"] == "1.25.0"  # #3342 ams_required_value_find; #3339; #3318 ams_mail_title_write; #3259; #3260; #3230 = 1.20.0 (1.13.0 was #2938)


def test_1_3_0_is_1_2_0_row_for_row_without_the_ledger_of_indexes():
    """#3230 owner constraint: every blocking rule of 1.2.0 is untouched — the rows of the cases above, plus the flag."""
    asks = [[ASK_PHONE], [ASK_MD, ASK_PHONE], [ASK_MD, ASK_PHONE, ASK_IMG], [ASK_IMG]]
    comment_sets = [[OWN_COMMENT], [OWN_COMMENT, REQUESTER_COMMENT], [{**OWN_COMMENT, "id": "104"}], [],
                    [OWN_COMMENT, {"id": "103", "body": "Kết luận của AgentOS", "created": "2026-12-09T15:44:00.000+0700"}]]
    rows = [_row(body="Nhờ cung cấp " + ", ".join(a), asks_now=a, comments=c, updated=u, reask_after_reply=f)
            for a in asks for c in comment_sets for u in (T_ASK, REQUESTER_COMMENT["created"], "2026-12-09T16:12:00.000+0700")
            for f in (0, 1)]
    old, new = _ask(rows, "1.2.0"), _ask(rows, "1.3.0")
    cols = ("posted_before", "body", "monitor_email", "ask_pos", "human_after", "edited", "changed", "reshuffle", "reask_blocked", "posted_exact")
    assert [{k: o[k] for k in cols} for o in old] == [{k: n[k] for k in cols} for n in new]
    assert {int(n["posted_before"]) for n in new} == {0, 1} and not any(int(n["reasked"]) for n in new)
