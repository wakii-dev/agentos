"""#3087 (VADS-35414): supplement comments are read from EVERYONE except the comments the bot posted itself.

Bot comments are found ONLY through the ledger (``excluded_indexes`` of ``ticket_agent_comments``), never by author name
(the bot posts under the Monitor's Jira name). A human comment posted AFTER the bot asked about / flagged a value, naming
a different value of the SAME shape, replaces the older value (one shared ``line_text`` expression, W1 s03l + every W2/W5
s00l copy). Red when the fix is reverted: restoring the ``author in authors`` filter, dropping ``excluded_indexes``, or
dropping the supersede rule fails the vectors below.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.tests._pack_step_params import effective_steps

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1, W2, W5 = (PACKS / "ams-w1-ticket-coordination.json", PACKS / "ams-w2-order-payment-investigation.json",
              PACKS / "ams-w5-customer-vaccination-data.json")
FRAGMENTS = PACKS / "authoring/fragments"
LINE_STEP = {"wf_ams_w1_01": "s03l_line_values"}
COPIES = {  # workflow id -> (pack file, fragment)
    "wf_ams_w1_01": (W1, None),
    **{w: (W2, w) for w in ("wf_ams_sr_23_3", "wf_ams_sr_02_1_vac", "wf_ams_sr_02_2_vac", "wf_ams_sr_02_3_vac")},
    **{w: (W5, w) for w in ("wf_ams_sr_14_1", "wf_ams_sr_16_1", "wf_ams_sr_18_1")},
}
VERSIONS = {"wf_ams_w1_01": "1.161.0", "wf_ams_sr_23_3": "1.4.0", "wf_ams_sr_02_1_vac": "1.2.0", "wf_ams_sr_02_2_vac": "1.2.0",
            "wf_ams_sr_02_3_vac": "1.1.0", "wf_ams_sr_14_1": "2.1.0", "wf_ams_sr_16_1": "2.1.0", "wf_ams_sr_18_1": "2.11.2"}
REPORTER = "Nguyễn Minh Đạt"
OLD, NEW = "KM-1126-9999", "KM-1226-0030"
BOT = (f"Chào {REPORTER}, chưa tìm thấy thông tin khuyến mãi {OLD}, vui lòng kiểm tra lại mã khuyến mãi {OLD}.")
ORDER = "58002486461795769764914"
KM = r"km-(?:0[1-9]|1[0-2])[0-9]{2}-[0-9]{4}"

def _load(path):
    return json.loads(path.read_text("utf-8"))

def _step(wid):
    path, _frag = COPIES[wid]
    wf = next(w for w in _load(path)["workflows"] if w["id"] == wid)
    return {s["id"]: s for s in effective_steps(wf["definition"]["steps"])}[LINE_STEP.get(wid, "s00l_line_values")]

def _comment(author, body):
    return {"author": author, "author_name": author, "created": "2026-12-11T08:00:00", "body": body}

def _line(wid, comments, excluded="", description=None):
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    step = _step(wid)
    rule = {"use_case": "UC", "field": "order_code", "label": "x", "pattern": "(?P<line_value>58[0-9]{21})", "tier": ""}
    row = {"required": [rule], "use_case": "UC", "summary": "Kiểm tra khuyến mãi", "description": description or f"Mã đơn: {ORDER}\nCTKM: {OLD}",
           "comments": comments, "reporter": "datnm11", "reporter_name": REPORTER, "supplied": "", "excluded_indexes": excluded, "uc_fields": []}
    params = json.loads(json.dumps(step["params"]))
    return asyncio.run(derive_column.execute(params, pd.DataFrame([row]), OpContext(expr=ExprEngine()))).to_dict("records")[0]["line_text"]

def _km(text):
    import re
    return re.findall(KM, text)

ALL = sorted(COPIES)

@pytest.mark.parametrize("wid", ALL)
def test_a_comment_of_someone_who_is_not_the_reporter_is_read(wid):
    text = _line(wid, [_comment("Lê Thúy Quyên", "bổ sung CTKM KM-1126-0031 ạ")])
    assert "km-1126-0031" in text and f"ma don: {ORDER}" in text


@pytest.mark.parametrize("wid", ALL)
def test_a_bot_comment_is_never_read_even_when_it_quotes_a_code(wid):
    """The bot comments under the Monitor's name = the reporter's name here: only the ledger index drops them."""
    bot = _comment(REPORTER, BOT)
    assert _km(_line(wid, [bot], excluded="0")) == [OLD.lower()]                 # the description's one mention only
    assert _km(_line(wid, [bot, bot], excluded="0\n1")) == [OLD.lower()]
    assert _km(_line(wid, [bot])).count(OLD.lower()) == 3                         # no ledger row => read (name never decides)


@pytest.mark.parametrize("wid", ALL)
def test_vads_35414_sequence_reads_only_the_corrected_promotion(wid):
    thread = [_comment("Monitor", BOT), _comment("Monitor", BOT),
              _comment("Lê Thúy Quyên", f"[{NEW}|https://ci-promotion-vac.frt.vn/promotion/detail/abc]"), _comment("Monitor", BOT)]
    text = _line(wid, thread, excluded="0\n1\n3")
    assert _km(text) == [NEW.lower()] and OLD.lower() not in text
    assert f"ma don: {ORDER}" in text                                              # the rest of the ticket is untouched


@pytest.mark.parametrize("wid", ALL)
def test_two_human_values_without_a_bot_ask_in_between_stay_two(wid):
    text = _line(wid, [_comment("a", f"CTKM {NEW}"), _comment("b", "CTKM KM-1126-0031")])
    assert sorted(set(_km(text))) == sorted({OLD.lower(), NEW.lower(), "km-1126-0031"})        # => the workflow asks again


@pytest.mark.parametrize("wid", ALL)
def test_a_human_who_repeats_the_old_value_after_the_bot_keeps_it(wid):
    thread = [_comment("Monitor", BOT), _comment("Quyên", f"vẫn là {OLD} nhé")]
    assert _km(_line(wid, thread, excluded="0")).count(OLD.lower()) >= 2


@pytest.mark.parametrize("wid", ALL)
def test_a_value_the_bot_never_flagged_is_not_replaced(wid):
    thread = [_comment("Monitor", "Chào anh, em đã nhận phiếu."), _comment("Quyên", f"CTKM {NEW}")]
    assert sorted(set(_km(_line(wid, thread, excluded="0")))) == sorted({OLD.lower(), NEW.lower()})


def test_one_expression_in_every_copy_and_no_author_filter_left():
    exprs = {}
    for wid in ALL:
        ds = {d["as"]: d["expr"] for d in _step(wid)["params"]["derivations"]}
        assert "authors" not in ds, wid
        exprs[wid] = {k: ds[k] for k in ("thread", "bot_tokens", "shape_rx", "superseded", "line_text_all", "line_text")}
        assert "col['authors']" not in json.dumps(ds), wid
    assert all(e == exprs["wf_ams_w1_01"] for e in exprs.values())
    for wid in ALL[1:]:
        path, frag = COPIES[wid]
        if frag:
            fw = _load(FRAGMENTS / f"{frag}.json")["workflow"]
            assert fw["version"] == VERSIONS[wid] == next(w for w in _load(path)["workflows"] if w["id"] == wid)["version"]
    assert _load(W1)["workflows"][0] is not None
    assert next(w for w in _load(W1)["workflows"] if w["id"] == "wf_ams_w1_01")["version"] == VERSIONS["wf_ams_w1_01"]


def test_w5_sr_18_1_requester_comments_read_everyone_but_the_bot():
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    wf = next(w for w in _load(W5)["workflows"] if w["id"] == "wf_ams_sr_18_1")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s00b_ticket_facts")
    assert "authors" not in {d["as"] for d in step["params"]["derivations"]}
    comments = [{"author": "Người khác", "created": "2026-12-11T08:01:00", "body": "Bổ sung ĐÚNG"}, {"author": REPORTER, "created": "2026-12-11T08:02:00", "body": "bot hỏi"}]
    got = {}
    for excluded in ("", "1"):
        row = {k: (v if k == "request_pattern" else "") for k, v in step["inputs"]["rows"][0].items()}
        row.update(comments=comments, excluded_indexes=excluded, reporter="x", reporter_name=REPORTER, rules=[], key="K", ticket_raw="")
        out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine()))).to_dict("records")[0]
        got[excluded] = out["req_comments"]
    assert set(got[""]) == {"bo sung dung", "bot hoi"}
    assert got["1"] == ["bo sung dung"]


@pytest.mark.parametrize("wid", ("wf_ams_inc_03_1", "wf_ams_inc_03_2"))
def test_inc03_requester_comments_take_the_bot_ledger_like_w2(wid):
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    wf = next(w for w in _load(W2)["workflows"] if w["id"] == wid)
    steps = {s["id"]: s for s in wf["definition"]["steps"]}
    assert steps["ib_agent_comments"]["skill_ref"]["skill_id"] == "ticket_agent_comments"
    assert steps["ib_comment_history"]["guard"] == "ib_agent_comments.rows.0"
    assert {"ib_comment_history", "s00a_jira_get_issue"} <= set(steps["s00b_ticket_facts"]["depends_on"])
    assert steps["s00b_ticket_facts"]["inputs"]["rows"][0]["excluded_indexes"] == "${ib_comment_history.rows_derived.0._excluded_indexes?}"
    a, b = "5810000000000000000001A", "58100000000000000000002"
    step = steps["s00b_ticket_facts"]
    comments = [{"author": "người khác", "body": "đơn 1234567890123456789012345 ok"}, {"author": REPORTER, "body": "bot"}]
    out = {}
    for excluded in ("", "1"):
        row = {"reporter": REPORTER, "description": "Đơn", "comments": comments, "attachments": [], "monitor_email": "m@x.vn", "typed": None, "single": None,
               "excluded_indexes": excluded}
        out[excluded] = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine()))).to_dict("records")[0]["requester_comments"]
    assert out[""] == ["đơn 1234567890123456789012345 ok", "bot"] and out["1"] == ["đơn 1234567890123456789012345 ok"]
