"""#1835 — AMS W1-01 ask-back loop, W6 role already held, bare-keyword routing (offline, no DB).

* W1-01 asks the requester back ONCE: a bot ask-back is itself a ticket update, so the poll
  re-runs W1-01 every interval — when the ticket already carries that exact ask-back text
  (``s05a_ask_text.posted_before``), ``s05`` is skipped (R-8, ams-w1-auto-access-monitor).
* SR-10.1 reads the project role BEFORE granting: a user who already holds it is not added
  again (Jira answers 404 "already a member" and the run failed) — the read-back, comment
  and hand-off to W1-04 then proceed as for a fresh grant.
* "phân quyền" alone no longer routes to INC-17.1 (ePayment); it is SR-10.1 vocabulary.

Red when reverted: each test below.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from services.tests._pack_step_params import effective_steps

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"


def _steps(pack: str, wf_id: str) -> dict[str, dict]:
    data = json.loads((PACKS / pack).read_text("utf-8"))
    wf = next(w for w in data["workflows"] if w["id"] == wf_id)
    return {s["id"]: s for s in effective_steps(wf["definition"]["steps"])}


def _w1() -> dict[str, dict]:
    return _steps("ams-w1-ticket-coordination.json", "wf_ams_w1_01")


def _sr10() -> dict[str, dict]:
    # #2167: the 1.25.0 grant body lives in the per-system child wf_ams_access_grant
    return _steps("ams-w6-access-config-admin.json", "wf_ams_access_grant")


def _guard(expr: str, vars_: dict) -> bool | None:
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(expr, vars_)


def _derive(step: dict, row: dict) -> dict:
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


ASK = "[~nv.mau] AMS đã tiếp nhận ticket TADS-1. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: x."


@pytest.mark.parametrize("comments,want", [
    (None, 0),                                                      # no comment yet
    ([{"author": "bot", "body": ASK}], 1),                          # just asked ⇒ wait
    # spec ams-w1-auto-access-monitor R-8: the SAME text is never posted twice on a ticket,
    # even after a requester reply (a new / different reason is a new text ⇒ posted)
    ([{"author": "bot", "body": ASK}, {"author": "nv.mau", "body": "đã bổ sung"}], 1),
    ([{"author": "bot", "body": ASK.replace("TADS-1", "TADS-2")}], 0),  # another ticket
    ([{"author": "bot", "body": ASK.replace(": x.", ": y.")}], 0),       # another reason
])
def test_the_same_ask_back_text_is_posted_once_per_ticket(comments, want):
    got = _derive(_w1()["s05a_ask_text"], {"comments": comments, "body": ASK,
                                           "ticket_monitor_email": "", "reporter_name": ""})
    assert got["posted_before"] == want


@pytest.mark.parametrize("posted,want", [(0, True), (1, False)])
def test_the_ask_back_is_written_once(posted, want):
    step = _w1()["s05_jira_add_comment"]
    assert "s05a_ask_text" in step["depends_on"] and "s07b_route" in step["depends_on"]
    # #2451: #1942 (9bcba186) — one comment per s05a row, written as that row's Monitor
    assert step["for_each"]["over"] == "${s05a_ask_text.rows_derived}"
    assert step["for_each"]["max_items"] == 1
    assert step["params"]["comment_body"] == "${item.body}"
    vars_ = {"s03_evaluator": {"verdict": {"blocked": 1}},
             "s07b_route": {"rows_mapped": [{"workflow_id": "wf_ams_inc_01_1"}]},  # #2154: routed
             "s05a_ask_text": {"rows_derived": [{"posted_before": posted}]}}
    assert _guard(step["guard"], vars_) is want


def test_the_role_is_read_before_the_grant_and_a_member_is_not_added_again():
    steps = _sr10()
    order = list(steps)
    pre, member, grant = (steps["s04a0_role_before"], steps["s04a1_role_member_before"],
                          steps["s04a_jira_add_user_to_project_role"])
    assert order.index("s03_approval") < order.index("s04a0_role_before") < \
        order.index("s04a1_role_member_before") < order.index(grant["id"])
    assert pre["skill_ref"] == steps["s04e_jira_get_project_role"]["skill_ref"]
    assert member["skill_ref"] == steps["s04f_role_actor"]["skill_ref"]
    assert member["inputs"]["entries"] == "${s04a0_role_before.actors}"
    assert grant["depends_on"] == ["s04a1_role_member_before"]
    assert grant["guard"].endswith(" and not s04a1_role_member_before.matched.0.name")
    # already a member is not a "not granted" reason: the skip does not degrade the run
    assert grant["degrade_when_skipped"]["unless"].endswith(
        " or s04a1_role_member_before.matched.0.name")
    # the read-back + comment still run and see the member
    assert "s04f_role_actor.matched.0.name" in steps["s05a_jira_add_comment"]["guard"]


def _rules() -> list[dict]:
    data = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    return next(t["rows"] for t in data["tables"] if t["name"] == "ams_use_case_keywords")


def _route(text: str) -> dict:
    return _derive(_w1()["s07a_project_key"], {"key": "TADS-1", "text": text,
                                               "use_case_code": "", "target_user": "",
                                               "comments": None, "kw_rules": _rules(),
                                               "attachments": None})


def test_bare_access_word_is_not_epayment_vocabulary():
    rules = _rules()
    inc = [r for r in rules if r["use_case"] == "INC-17.1"]
    assert not any(all(re.search(t, "Hỗ trợ phân quyền") for t in r["all_of"]) for r in inc)
    assert _route("Hỗ trợ phân quyền Confluence")["use_case"] == "SR-10.1"


def test_generic_words_weigh_low_and_combos_need_no_adjacency():
    """R-1: generic words (space/project/role/PO/shop) weigh 0.25; 'phân quyền' + a system
    name anywhere in the text is a strong SR-10.1 combo."""
    rules = _rules()
    low = {r["all_of"][0] for r in rules if r["weight"] == 0.25}
    assert {"(?i)space", "(?i)project", "(?i)role", r"(?i)\bPO\b"} <= low
    # #2583 (keywords 1.40.0, spec OQ-1/D-1a): «shop» weighs 0.5 and only with a khu-vực context word —
    # the plain «Mã shop» cell in every TADS template no longer scores SR-17.1 at all
    assert any(r["use_case"] == "SR-17.1" and r["all_of"][0] == "(?i)shop" and r["weight"] == 0.5
               and len(r["all_of"]) == 2 for r in rules)
    for text in ("Phân quyền user vào user vào conflu", "Phân quyền user vào jira",
                 "Phân quyền JIRA cho user 42113"):
        assert _route(text)["use_case"] == "SR-10.1", text


def test_a_tie_names_the_tied_use_cases():
    got = _route("Lệch báo cáo quỹ")
    assert got["use_case"] == ""
    assert got["route_reason"] == ("mơ hồ giữa INC-01.1 / INC-05.1 / INC-16.1 / INC-16.2 "
                                   "(điểm từ khoá bằng nhau)")
    assert "AMS chọn quy trình" in got["route_note"]


@pytest.mark.parametrize("text,want", [
    ("Hỗ trợ phân quyền", ""),                        # no system named ⇒ ask back
    ("Hỗ trợ phân quyền Confluence", "SR-10.1"),
    ("Xin phân quyền Jira", "SR-10.1"),
    ("Phân quyền ePayment không tìm thấy Manager phê duyệt", "INC-17.1"),
])
def test_bare_access_word_asks_back_and_named_systems_route(text, want):
    assert _route(text)["use_case"] == want


def test_w1_04_handoff_does_not_wait_on_the_skipped_grant():
    """A user who already holds the role skips ``s04a`` — the hand to W1-04 is gated on
    the read-back member, never on the grant step having run."""
    guard = _sr10()["s05c_handoff"]["guard"]
    assert "s04a_jira_add_user_to_project_role" not in guard
    assert "s04f_role_actor.matched.0.name" in guard
