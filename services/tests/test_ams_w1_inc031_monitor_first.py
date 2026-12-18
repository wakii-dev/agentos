"""#2000 — W1-01: a paid-but-not-pushed ticket is INC-03.1, and INC-03.1 takes the standard
AMS path (a ticket with no Monitor goes to W1-02 first, never straight to the use case).

Data gaps, no code change (offline, no DB):

* ``ams_use_case_keywords`` — "[RSA Ecom] Lỗi thanh toán … chưa đẩy shop" scored INC-20.1 = 1
  (rule "RSA Ecom") and INC-03.1 = 0; the new INC-03.1 rule (weight 2) makes INC-03.1 win.
  #2253 (AMS 2026-11-17): INC-20.1 is merged into INC-03.1 — its keyword rows and its route
  are gone, its «không map tiền» is an INC-03.1 row («RSA Ecom» is not carried).
* ``ams_use_case_fields`` — W1-01 ``s07d_fields`` only blocks "no Monitor" for a use case that
  has a row there (before: TADS · SR-10.1 only); TADS · INC-03.1 now has one (blank PL / Epic).
* ``s03_evaluator`` check ``missing_payment_image`` (B 2026-11-13): an INC-03.1 ticket with
  no image attached is "missing info" — the existing ask-back (s05a → s04 → s05, written as
  the ticket Monitor) asks for the payment screenshot; it is not handed to INC-03.1.
  #2333 (R-2): the rule is now the INC-03.1 ``image`` row (source ``image_attachment``) of
  ``ams_required_fields`` (pack W1), read by ``s03r_required``; s03 keeps one ``missing_fields``.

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

PACK = (Path(__file__).resolve().parents[1]
        / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
TITLE = "[AI TEST][RSA Ecom] Lỗi thanh toán đơn hàng thành công nhưng chưa đẩy shop"


def _pack() -> dict:
    return json.loads(PACK.read_text("utf-8"))


def _table(name: str) -> dict:
    return next(t for t in _pack()["tables"] if t["name"] == name)


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in effective_steps(_wf()["definition"]["steps"])}


def _is_new_rule(row: dict) -> bool:
    # #2413: INC-03.1 has a second two-pattern row (TTOL / CK + chưa đẩy); this is the #2000 one
    return row["use_case"] == "INC-03.1" and row["all_of"] == [
        "(?i)thanh\\ toán", "(?i)(chưa|không)\\ đẩy\\ (đơn|shop)"]


def _route(text: str, rules: list[dict] | None = None) -> dict:
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    row = {"key": "TADS-1", "text": text, "use_case_code": "", "target_user": "",
           "comments": None, "attachments": None,
           "kw_rules": _table("ams_use_case_keywords")["rows"] if rules is None else rules}
    out = asyncio.run(derive_column.execute(_steps()["s07a_project_key"]["params"],
                                            pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    got = out.iloc[0].to_dict()
    got["scores"] = {p[0]: p[1] for p in got["kw_scores"]}
    return got


def _fields(**row) -> dict:
    """``s07d_fields`` derivations in order on one row, like the op does."""
    from services.runtime.specs.expr_engine import evaluate

    base = {"key": "TADS-1", "project_key": "TADS", "use_case": "INC-03.1", "route": "",
            "ticket_monitor": "", "ticket_pl": "",
            "fields_cfg": _table("ams_use_case_fields")["rows"],
            # #3260 R-15: s07d_fields always reads ams_open_statuses (status_open)
            "open_cfg": _table("ams_open_statuses")["rows"]}
    col = {**base, **row}
    for d in _steps()["s07d_fields"]["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _guard(expr: str, vars_: dict) -> bool | None:
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(expr, vars_)


def test_paid_but_not_pushed_ticket_routes_to_inc_03_1():
    got = _route(TITLE)
    assert got["use_case"] == "INC-03.1"
    assert got["scores"]["INC-03.1"] == 2
    assert all(v < 2 for u, v in got["scores"].items() if u != "INC-03.1")
    # #2253: INC-20.1 is merged into INC-03.1 — no keyword row scores it any more
    assert "INC-20.1" not in got["scores"]
    assert not [r for r in _table("ams_use_case_keywords")["rows"] if r["use_case"] == "INC-20.1"]


def test_a_not_mapped_money_ticket_routes_to_inc_03_1():
    """#2253 (AMS 2026-11-17): the INC-20.1 wording «không map tiền» is an INC-03.1 row; the
    route table and the dispatcher no longer name INC-20.1 / wf_ams_inc_20_1."""
    got = _route("[RSA Ecom] Đơn không map tiền, không đẩy đơn")
    assert got["use_case"] == "INC-03.1"
    assert got["scores"]["INC-03.1"] == max(got["scores"].values())
    assert [u for u, v in got["scores"].items() if v == got["scores"]["INC-03.1"]] == ["INC-03.1"]
    rows = [r for r in _table("ams_use_case_keywords")["rows"] if r["use_case"] == "INC-03.1"]
    assert {"use_case": "INC-03.1", "all_of": ["(?i)không\\ map\\ tiền"], "none_of": [], "weight": 1,
            "project": ""} in rows
    assert not [r for r in rows if "RSA" in json.dumps(r["all_of"])]  # «RSA Ecom» not carried
    routes = _table("ams_use_case_routes")["rows"]
    assert not [r for r in routes if r["use_case"] == "INC-20.1"
                or r["workflow_id"] == "wf_ams_inc_20_1"]
    assert "wf_ams_inc_20_1" not in _steps()["s07c_action"]["params"]["allowed_targets"]


@pytest.mark.parametrize("text,fires", [
    (TITLE, True),
    ("Thanh toán xong nhưng không đẩy đơn", True),
    ("thanh toán thành công, chưa đẩy đơn sang kho", True),
    ("Lỗi RSA Ecom không đẩy đơn", False),             # no "thanh toán"
    ("Thanh toán lỗi, đẩy shop chậm", False),          # no "chưa|không" before "đẩy"
    ("Chưa đẩy shop", False),
])
def test_the_new_rule_needs_both_phrases(text, fires):
    rule = next(r for r in _table("ams_use_case_keywords")["rows"] if _is_new_rule(r))
    assert rule["weight"] == 2
    assert all(re.search(t, text) for t in rule["all_of"]) is fires


@pytest.mark.parametrize("text", [
    "Hỗ trợ phân quyền Confluence",
    "Phân quyền ePayment không tìm thấy Manager phê duyệt",
    "Lệch báo cáo quỹ",
    "Thiếu phiếu thu đơn COD trên Bravo",
    "Lỗi RSA Ecom không đẩy đơn",
    "Khách chuyển khoản nhưng không đẩy đơn",
])
def test_other_sample_tickets_route_exactly_as_before(text):
    """The new rule needs "thanh toán" AND "(chưa|không) đẩy (đơn|shop)": a ticket without both
    keeps every score, so the same use case."""
    rows = _table("ams_use_case_keywords")["rows"]
    before = _route(text, [r for r in rows if not _is_new_rule(r)])
    after = _route(text)
    assert (after["use_case"], after["scores"]) == (before["use_case"], before["scores"])


def test_a_ticket_that_already_hit_inc_03_1_keeps_it():
    assert _route("Thanh toán online không đẩy đơn")["use_case"] == "INC-03.1"


def test_tads_inc_03_1_without_monitor_goes_to_w1_02_first():
    from services.runtime.triggers.targets import check_declared_inputs

    route = next(r["workflow_id"] for r in _table("ams_use_case_routes")["rows"]
                 if r["use_case"] == "INC-03.1")
    steps = _steps()
    nomon = _fields(route=route, ticket_monitor="")
    assert nomon["applies"] == 1 and nomon["monitor"] == ""
    # #2054: TADS · INC-03.1 is monitor_only — W1-02 gets the Monitor only, no PL/Assignee
    assert nomon["monitor_only"] is True and nomon["assignee_from_monitor"] is False
    assert (nomon["pl"], nomon["epic"], nomon["fields_note"]) == ("", "", "")
    vars_ = {"s07d_fields": {"rows_derived": [nomon]},
             "s07b_route": {"rows_mapped": [{"workflow_id": route}]},
             "s03_evaluator": {"verdict": {"blocked": 0}}}
    assert _guard(steps["s07e_fields_handoff"]["guard"], vars_) is True   # W1-02 first
    assert _guard(steps["s07c_action"]["guard"], vars_) is False          # not the use case
    # a blank PL / Epic is a valid W1-02 hand-off (AMS picks them on the card)
    w2 = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_02")["definition"]
    check_declared_inputs(w2, {"issue_key": "TADS-1", "project_key": "TADS",
                               "issue_type": "Incident", "pl": "", "epic": "",
                               "monitor": "", "assignee": ""})

    # the ticket already has a Monitor ⇒ no detour, straight to the use case workflow
    with_mon = _fields(route=route, ticket_monitor="66096")
    assert with_mon["monitor"] == "66096" and with_mon["assignee"] == ""   # #2054 monitor_only
    vars_["s07d_fields"] = {"rows_derived": [with_mon]}
    assert _guard(steps["s07e_fields_handoff"]["guard"], vars_) is False
    assert _guard(steps["s07c_action"]["guard"], vars_) is True


def test_changed_tables_and_the_workflow_that_binds_them_moved_forward():
    """A published workflow version keeps the table rows it was installed with, and a table
    version only moves forward: table minor bump + a new ``wf_ams_w1_01`` version (patch)."""
    def ver(text: str) -> tuple[int, ...]:
        return tuple(int(x) for x in text.split("."))

    assert ver(_table("ams_use_case_keywords")["version"]) >= (1, 1, 0)
    assert ver(_table("ams_use_case_fields")["version"]) >= (1, 1, 0)
    assert ver(_wf()["version"]) >= (1, 26, 4)


# ── B 2026-11-13: INC-03.1 without a payment image is "missing info" in W1-01 ─────────
#
# The check is DATA in the existing completeness step (s03_evaluator); the ask-back is the
# existing s05a → s04 → s05 path (jira-write = item_actor_pat, actor = the ticket Monitor's
# email); INC-03.1 / W2 are not touched. Red when reverted: each test below.

INC031 = "wf_ams_inc_03_1"
REASON = "thiếu ảnh chụp giao dịch thanh toán (chuyển khoản/QR/ví) của đơn"


def _image_count(attachments) -> int:
    from services.runtime.specs.expr_engine import evaluate

    expr = next(d["expr"] for d in _steps()["s07a_project_key"]["params"]["derivations"]
                if d["as"] == "image_count")
    return evaluate(expr, {"col": {"attachments": attachments}})


@pytest.mark.parametrize("attachments,want", [
    (None, 0), ([], 0),
    ([{"id": "1", "filename": "hoa-don.pdf", "mime_type": "application/pdf"}], 0),
    ([{"id": "1", "filename": "ck.png", "mime_type": "image/png"}], 1),
    ([{"id": "1", "filename": "IMG_01.HEIC", "mime_type": "application/octet-stream"}], 1),
    ([{"id": "1", "filename": "qr.webp"}], 1),                       # no mime type: by name
    ([{"id": "1", "filename": "a.JPG", "mime_type": "image/jpeg"},
      {"id": "2", "filename": "b.txt", "mime_type": "text/plain"},
      {"id": "3", "filename": "c", "mime_type": "image/gif"}], 2),
])
def test_image_count_is_read_from_the_ticket_attachments(attachments, want):
    assert _image_count(attachments) == want


def test_the_image_reaches_the_completeness_step_from_an_always_run_step():
    """#2333: the attachments go to s03r_required (always runs, no extra API call); the INC-03.1
    image rule is a table row whose question is the old reason verbatim."""
    steps = _steps()
    assert "guard" not in steps["s03r_required"]             # runs for every ticket
    row = steps["s03r_required"]["inputs"]["rows"][0]
    assert row["attachments"] == "${s01a_jira_get_issue.attachments?}"   # no extra API call
    assert row["use_case"] == "${s07a_project_key.rows_derived.0.use_case || ''}"
    image = next(r for r in _required_rows() if r["use_case"] == "INC-03.1"
                 and r["field"] == "image")
    assert (image["source"], image["ask"]) == ("image_attachment", REASON)
    facts = steps["s03_evaluator"]["inputs"]["facts"][0]
    assert facts["missing_fields"].startswith("${s03f_required_find_verdict.rows_derived.0.missing_text")  # #3342 (rules + model verdict)
    # the route is the deterministic one (code OR keyword rule), the same as s07c's target
    assert facts["route_workflow"] == "${s07b_route.rows_mapped.0.workflow_id || ''}"


def test_the_required_step_reads_the_image_from_the_attachments():
    assert _missing([]) == [REASON[len("thiếu "):]]
    assert _missing([{"id": "1", "filename": "ck.png", "mime_type": "image/png"}]) == []
    assert _missing([{"id": "1", "filename": "hoa-don.pdf",
                      "mime_type": "application/pdf"}]) == [REASON[len("thiếu "):]]


@pytest.fixture(scope="module")
def lint_ctx():
    import sys

    root = Path(__file__).resolve().parents[2]
    if str(root / "scripts") not in sys.path:
        sys.path.insert(0, str(root / "scripts"))
    from _pack_lint_context import build_context

    return build_context()


CODE = "99000000000000000000301"  # synthetic 23-digit order code


def _required_rows() -> list[dict]:
    return _table("ams_required_fields")["rows"]  # #2333: pack W1 owns it


def _missing(attachments) -> list[str]:
    """``s03r_required`` on an INC-03.1 ticket that names its order code (#2333)."""
    # #2451: #2403 (e0b7d972) — ams_ticket_required_check is a multi-op pipeline; run it whole
    from services.tests._ams_required_check import required_check

    col = {"use_case": "INC-03.1", "required": _required_rows(), "summary": "",
           "description": f"Mã đơn {CODE}", "comments": [], "attachments": attachments,
           "provided": {}, "agent_comment_times": []}
    return list(required_check([col])[0]["missing_list"])


def _verdict(lint_ctx, **facts) -> dict:
    """``s03_evaluator`` on the real library binder + interpreter."""
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    step = _steps()["s03_evaluator"]
    blank = {k: None for k in step["inputs"]["facts"][0]}
    blank.update({f["name"]: None for f in _steps()["s02_detect"]["params"]["fields"]})
    ref = step["skill_ref"]
    spec = bind_usage(lint_ctx.library[(ref["skill_id"], ref["version"])], step["params"])
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"facts": pd.DataFrame([{**blank, **facts}])},
        extra={"run_id": "t", "step_id": "t"}))
    return result.outputs["verdict"]


def _ask_row(verdict: dict, reporter_name: str = "nvmau02", comments=None) -> dict:
    """``s05a_ask_text``: its inputs resolved like the executor does, then derived."""
    from services.runtime.executor import _resolve_value
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    step = _steps()["s05a_ask_text"]
    vars_ = {"ticket": {"key": "TADS-1"},
             "s01a_jira_get_issue": {"comments": comments, "monitor_email": "mon@example.com",
                                     "reporter_name": reporter_name},
             "s03_evaluator": {"verdict": verdict},
             "s03b_ask_reasons": {"rows_derived": [{"ask_text": REASON}]},  # #2333
             "s07a_project_key": {"rows_derived": [{"route_note": ""}]}}
    row = _resolve_value(step["inputs"]["rows"][0], vars_)
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _branch_vars(verdict: dict, monitor: str, ask: dict | None = None) -> dict:
    return {"s03_evaluator": {"verdict": verdict},
            "s07b_route": {"rows_mapped": [{"workflow_id": INC031}]},
            "s07d_fields": {"rows_derived": [_fields(route=INC031, ticket_monitor=monitor)]},
            "s05a_ask_text": {"rows_derived": [ask or {"posted_before": 0}]}}


def test_a_monitor_and_no_image_asks_back_as_the_monitor_and_does_not_route(lint_ctx):
    """(a) INC-03.1 + Monitor + 0 image ⇒ the image row is missing (#2333: s03r_required ⇒
    missing_fields) ⇒ s04 card + s05 comment (body holds the reason, tags the reporter, written
    as the Monitor) ⇒ s07c skipped."""
    missing = ", ".join(_missing([]))
    verdict = _verdict(lint_ctx, route_workflow=INC031, missing_fields=missing)
    assert verdict["blocked"] == 1 and verdict["by_check"]["missing_fields"] == 1
    ask = _ask_row(verdict)
    assert ask["body"] == "" and ask["posted_before"] == 0
    assert ask["monitor_email"] == "mon@example.com"
    steps = _steps()
    assert steps["s05_jira_add_comment"]["for_each"]["actor_from"] == "${item.monitor_email}"
    assert steps["s05_jira_add_comment"]["params"]["comment_body"] == "${item.body}"
    vars_ = _branch_vars(verdict, "66096", ask)
    assert _guard(steps["s04_approval"]["guard"], vars_) is True
    assert _guard(steps["s05_jira_add_comment"]["guard"], vars_) is True
    assert _guard(steps["s07c_action"]["guard"], vars_) is False
    assert _guard(steps["s07e_fields_handoff"]["guard"], vars_) is False
    # asked once: the next poll finds the same text on the ticket ⇒ no second comment
    again = _ask_row(verdict, comments=[{"author": "bot", "body": ask["body"]}])
    assert again["posted_before"] == 1
    assert _guard(steps["s05_jira_add_comment"]["guard"],
                  _branch_vars(verdict, "66096", again)) is False


def test_with_an_image_the_ticket_goes_to_inc_03_1(lint_ctx):
    """(b) an image attached ⇒ not blocked ⇒ s07c hands to wf_ams_inc_03_1, no comment."""
    from services.runtime.executor import _resolve_value

    missing = ", ".join(_missing([{"filename": "ck.png", "mime_type": "image/png"}]))
    verdict = _verdict(lint_ctx, route_workflow=INC031, missing_fields=missing)
    assert verdict["blocked"] == 0 and verdict["by_check"]["missing_fields"] == 0
    steps = _steps()
    vars_ = _branch_vars(verdict, "66096")
    assert _guard(steps["s07c_action"]["guard"], vars_) is True
    assert _guard(steps["s05_jira_add_comment"]["guard"], vars_) is False
    assert _resolve_value(steps["s07c_action"]["params"]["target_workflow"], vars_) == INC031
    assert INC031 in steps["s07c_action"]["params"]["allowed_targets"]


def test_no_monitor_goes_to_w1_02_and_does_not_comment(lint_ctx):
    """(c) no Monitor ⇒ only W1-02 (s07e) — even with the image missing, no comment."""
    verdict = _verdict(lint_ctx, route_workflow=INC031, missing_fields=", ".join(_missing([])))
    assert verdict["blocked"] == 1
    steps = _steps()
    vars_ = _branch_vars(verdict, "")
    assert _guard(steps["s07e_fields_handoff"]["guard"], vars_) is True
    assert _guard(steps["s04_approval"]["guard"], vars_) is False
    assert _guard(steps["s05_jira_add_comment"]["guard"], vars_) is False
    assert _guard(steps["s07c_action"]["guard"], vars_) is False


def test_only_use_cases_with_an_image_row_ask_for_an_image():
    """#2333: which use case needs an image is table data (sheet «Thông tin đầu vào»), not a
    route compare in the evaluator; INC-05.1 has none (its order code only)."""
    rows = _required_rows()
    with_image = {r["use_case"] for r in rows if r["source"] == "image_attachment"}
    assert {"INC-03.1", "INC-03.2"} <= with_image  # INC-08.1: media_attachment (image or clip)
    assert "INC-05.1" not in with_image
    assert not [c for c in _steps()["s03_evaluator"]["params"]["checks"]
                for cond in c["conditions"] if cond["column"] in ("image_count", "use_case")]


@pytest.mark.parametrize("body_start,reporter,want_start", [
    ("AMS đã", "nvmau02", "[~nvmau02] AMS đã"),          # tag added
    ("AMS đã", "", "AMS đã"),                            # reporter unknown: no tag
    ("[~nvmau02] AMS đã", "nvmau02", "[~nvmau02] AMS đã"),  # SR-10.1 s08c tag: not doubled
])
def test_ask_back_tags_the_reporter_once(body_start, reporter, want_start):
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    row = {"key": "TADS-1", "comments": None, "body": body_start + " x.",
           "ticket_monitor_email": "", "reporter_name": reporter}
    out = asyncio.run(derive_column.execute(_steps()["s05a_ask_text"]["params"],
                                            pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    assert out.iloc[0]["body"] == want_start + " x."


def test_an_ask_back_posted_before_the_tag_is_not_posted_again():
    """The dedupe reads the untagged text, so a ticket asked before this change (no tag) is
    not commented a second time."""
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    text = "AMS đã tiếp nhận ticket TADS-1. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: y."
    row = {"key": "TADS-1", "comments": [{"author": "bot", "body": text}], "body": text,
           "ticket_monitor_email": "", "reporter_name": "nvmau02"}
    out = asyncio.run(derive_column.execute(_steps()["s05a_ask_text"]["params"],
                                            pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    assert out.iloc[0]["posted_before"] == 1
