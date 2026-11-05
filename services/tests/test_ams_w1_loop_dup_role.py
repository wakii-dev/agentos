"""#1835 — AMS W1-01 ask-back loop, W6 role already held, bare-keyword routing (offline, no DB).

* W1-01 asks the requester back ONCE: a bot ask-back is itself a ticket update, so the poll
  re-runs W1-01 every interval — when the ticket's LAST comment is already that ask-back,
  ``s05`` is skipped (a requester reply after it re-opens the ask).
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

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"


def _steps(pack: str, wf_id: str) -> dict[str, dict]:
    data = json.loads((PACKS / pack).read_text("utf-8"))
    wf = next(w for w in data["workflows"] if w["id"] == wf_id)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _w1() -> dict[str, dict]:
    return _steps("ams-w1-ticket-coordination.json", "wf_ams_w1_01")


def _sr10() -> dict[str, dict]:
    return _steps("ams-w6-access-config-admin.json", "wf_ams_sr_10_1")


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


ASK = "@nv.mau AMS đã tiếp nhận ticket TADS-1. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: x."


@pytest.mark.parametrize("comments,want", [
    (None, 0),                                                      # no comment yet
    ([{"author": "bot", "body": ASK}], 1),                          # just asked ⇒ wait
    ([{"author": "bot", "body": ASK}, {"author": "nv.mau", "body": "đã bổ sung"}], 0),
    ([{"author": "bot", "body": ASK.replace("TADS-1", "TADS-2")}], 0),  # another ticket
])
def test_asked_already_is_the_last_comment_being_our_ask_back(comments, want):
    got = _derive(_w1()["s07a_project_key"], {"key": "TADS-1", "text": "x", "use_case_code": "",
                                              "target_user": "", "comments": comments})
    assert got["asked_already"] == want


@pytest.mark.parametrize("asked,want", [(0, True), (1, False)])
def test_the_ask_back_is_written_once(asked, want):
    step = _w1()["s05_jira_add_comment"]
    assert "s07a_project_key" in step["depends_on"]
    vars_ = {"s03_evaluator": {"verdict": {"blocked": 1}},
             "s07a_project_key": {"rows_derived": [{"asked_already": asked}]}}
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


def _keywords(kw: str) -> list[str]:
    step = _w1()["s07a_project_key"]
    expr = next(d["expr"] for d in step["params"]["derivations"] if d["as"] == kw)
    body = expr.split("for k in [", 1)[1].split("] if", 1)[0]
    return [re.sub(r"\\(.)", r"\1", lit[1:-1]) for lit in re.findall(r"'(?:[^'\\]|\\.)*'", body)]


def _kw_of(use_case: str) -> str:
    scores = next(d["expr"] for d in _w1()["s07a_project_key"]["params"]["derivations"]
                  if d["as"] == "kw_scores")
    return re.search(r"\['" + re.escape(use_case) + r"', col\['(kw_\d+)'\]\]", scores).group(1)


def test_bare_access_word_is_not_epayment_vocabulary():
    inc = _keywords(_kw_of("INC-17.1"))
    sr = _keywords(_kw_of("SR-10.1"))
    assert not any(re.search(k, "Hỗ trợ phân quyền") for k in inc)
    assert any(re.search(k, "Hỗ trợ phân quyền Confluence") for k in sr)
    assert any(re.search(k, "phân quyền Jira") for k in sr)


def test_ask_back_marker_matches_the_comment_it_dedupes():
    """The ``asked_already`` marker is a literal copy of the ``s05`` comment's opening —
    reword one without the other and the ask-back loop silently returns."""
    steps = _w1()
    expr = next(d["expr"] for d in steps["s07a_project_key"]["params"]["derivations"]
                if d["as"] == "asked_already")
    head, tail = re.search(r"\('([^']*)' \+ cell_text\(col\['key'\]\) \+ '([^']*)'\)",
                           expr).groups()
    body = steps["s05_jira_add_comment"]["params"]["comment_body"]
    assert (head + "${ticket.key}" + tail) in body


@pytest.mark.parametrize("text,want", [
    ("Hỗ trợ phân quyền", ""),                        # no system named ⇒ ask back
    ("Hỗ trợ phân quyền Confluence", "SR-10.1"),
    ("Xin phân quyền Jira", "SR-10.1"),
    ("Phân quyền ePayment không tìm thấy Manager phê duyệt", "INC-17.1"),
])
def test_bare_access_word_asks_back_and_named_systems_route(text, want):
    got = _derive(_w1()["s07a_project_key"], {"key": "TADS-1", "text": text,
                                              "use_case_code": "", "target_user": "",
                                              "comments": None})
    assert got["use_case"] == want


def test_w1_04_handoff_does_not_wait_on_the_skipped_grant():
    """A user who already holds the role skips ``s04a`` — the hand to W1-04 is gated on
    the read-back member, never on the grant step having run."""
    guard = _sr10()["s05c_handoff"]["guard"]
    assert "s04a_jira_add_user_to_project_role" not in guard
    assert "s04f_role_actor.matched.0.name" in guard
