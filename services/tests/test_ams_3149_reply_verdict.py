"""#3149 (spec ams-sr-data-export R-33…R-36, AD-52…AD-55): the verdict of a mail reply.

R-33 — the quoted original mail is cut ONCE (r03_reply_rows.body_own); the regex scorer, the model
       step and the refuse reason all read body_own, so a quoted «xác nhận» never scores agree.
R-34 — ams_data_export_words 1.3.0: ok / okk / oke / okee / oki / okie / okay / okela, được / đc
       agree; a negation before them stays refuse (W7 mail result and the W6 SR-09.1 comment
       scorer read the same table through ams_reply_opinion).
R-35 — the model step runs only when the regex did not decide; the model can only say agree or
       unclear; its agree counts only with a verbatim, negation-free quote of body_own; refuse,
       errors, empty and malformed output ⇒ unclear (the fake below answers all of them).
R-36 — r04 records verdict_source / verdict_evidence; a model verdict shows on the W1-02 card
       (proof_note) and in the «Cần xử lý» note.
Red when reverted: each block pins one of the changes above."""
from __future__ import annotations

import asyncio

import pytest

from services.tests.test_ams_2613_w7_flow import _derive, _library_params, _steps, _table

RESULT_WF = "wf_ams_sr_data_export_mail_result"
QUOTE = ("\n\nFrom: AMS <ams@mock.example>\nSubject: Xin duyệt xuất dữ liệu\n"
         "> Người confirm: Ảnh xác nhận đính kèm\n> Nhờ anh xác nhận giúp em")

def _own(text: str) -> dict:
    return _derive(_steps(RESULT_WF)["r03_reply_rows"],
                   {"items": [{"document": {"text": text}}], "report": []})

def _regex(text: str) -> str:
    own = _own(text)
    out = _derive({"skill_ref": {"skill_id": "ams_reply_opinion", "version": "1.0.0"}},
                  {"comments": own["comments"], "words": _table("ams_data_export_words"),
                   "max_chars": 10000})
    return out["verdicts"][0]["verdict"] if out["verdicts"] else "empty"

# ── R-33 / R-34: the regex scorer on body_own ────────────────────────────────────

@pytest.mark.parametrize("text, verdict", [
    ("okk em", "agree"), ("oke anh", "agree"), ("ok được", "agree"), ("Ok nhé", "agree"),
    ("được em", "agree"), ("okela", "agree"), ("đc em", "agree"), ("okie anh", "agree"),
    ("không ok", "refuse"), ("ko oke", "refuse"), ("chưa được", "refuse"),
    ("không được", "refuse"), ("không đồng ý", "refuse"), ("từ chối", "refuse"),
    ("ok nhưng bổ sung template?", "question"), ("đồng ý nếu cần thì báo em", "question"),
    ("nhờ anh duyệt giúp", "question"),
    ("Anh không đồng ý." + QUOTE, "refuse"),      # quoted «xác nhận» is cut, not agree
    ("Anh từ chối, thiếu BOD." + QUOTE, "refuse"),
    ("okk em" + QUOTE, "agree"),
    ("Đã nhận thư, để anh xem." + QUOTE, "unclear"),  # never agree from the quote
    ("Để anh xem.\n\nVào Th 2, 1 thg 12, 2026 lúc 09:00 AMS <ams@mock.example> đã viết:\n"
     "Nhờ anh xác nhận giúp em", "unclear"),      # Gmail VN header, no '>' lines
    ("Để anh xem.\n\n*From:* AMS\nNhờ anh xác nhận giúp em", "unclear"),  # bold Outlook header
    ("Để anh xem.\n\nOn Mon, Dec 1, 2026 AMS wrote:\nNhờ anh đồng ý giúp em", "unclear"),
    ("\n-----Original Message-----\nNhờ anh xác nhận giúp em", "empty"),
    ("\n________________________________\nTừ: AMS\nxác nhận giúp em", "empty"),
    ("làm được không?", "question"), ("book phòng giúp em", "unclear"),
])
def test_the_regex_scores_the_repliers_own_text(text, verdict):
    assert _regex(text) == verdict

def test_body_own_is_cut_once_and_r04_reads_it():
    own = _own("  Không đồng ý.  \r\n" + QUOTE)
    assert own["body_own"] == "Không đồng ý."
    assert own["comments"][0]["raw"] == "Không đồng ý."
    assert own["own_items"] == [{"text": "Không đồng ý."}]
    r04 = _steps(RESULT_WF)["r04_decide"]
    assert r04["inputs"]["rows"][0]["reply_body"] == "${r03_reply_rows.rows_derived.0.body_own}"
    reason = next(d for d in r04["params"]["derivations"] if d["as"] == "reason")["expr"]
    assert "Original Message" not in reason  # one cut, in r03 (AD-52)

def test_an_empty_own_text_runs_no_model():
    assert _own("\n" + QUOTE.lstrip())["own_items"] == []

def test_the_shared_table_reaches_the_w6_comment_scorer_too():
    import json

    from services.tests.test_ams_2613_w7_flow import PACKS

    w6 = json.loads((PACKS / "ams-w6-access-config-admin.json").read_text("utf-8"))
    used = [s for w in w6["workflows"] for s in w["definition"]["steps"]
            if (s.get("skill_ref") or {}).get("skill_id") == "ams_reply_opinion"]
    assert used and all(s["inputs"]["rows"][0]["words"] == "${table.ams_data_export_words}"
                        for s in used)  # same table, same scorer ⇒ the cases above cover W6
    params = _library_params("ams_reply_opinion", "1.0.0")
    assert params["derivations"]  # the one scorer (no second copy)

# ── R-35: the model step guard ────────────────────────────────────────────────────

@pytest.mark.parametrize("regex, own, runs", [
    ("agree", "ok", False), ("refuse", "không ok", False), ("question", "x?", True),
    ("unclear", "để anh xem", True), (None, "để anh xem", True), ("unclear", "", False),
])
def test_the_model_runs_only_when_the_regex_did_not_decide(regex, own, runs):
    from services.runtime.specs.guard import eval_guard_tristate

    step = _steps(RESULT_WF)["r03c_reply_model"]
    assert step["for_each"]["over"] == "${r03_reply_rows.rows_derived.0.own_items}"
    assert step["for_each"]["on_item_error"] == "continue"  # a model error never reds the run
    assert step["inputs"] == {"document": "${own.text}"}  # body_own only
    vars_ = {"r03b_opinion": {"rows_derived": [{"verdicts": [{"verdict": regex}] if regex else []}]},
             "own": {"text": own}}
    assert eval_guard_tristate(step["guard"], vars_) is runs

def test_the_model_skill_is_the_one_extractor_path_agree_or_unclear():
    import json

    from services.tests.test_ams_2613_w7_flow import PACKS

    step = _steps(RESULT_WF)["r03c_reply_model"]
    assert step["skill_ref"] == {"skill_id": "reply_approval_classify", "version": "1.0.0"}
    lib = json.loads((PACKS / "library-ams-intake.json").read_text("utf-8"))
    skill = next(s for s in lib["skills"] if s["skill_id"] == "reply_approval_classify")
    assert (skill["spec"]["skill_type"], skill["delegation_level"]) == ("extractor", "L0")
    (op,) = skill["spec"]["operations"]
    assert op["kind"] == "extract"
    fields = {f["name"]: f for f in op["params"]["fields"]}
    assert fields["verdict"]["options"] == ["agree", "unclear"]  # never refuse (B chọn b)
    assert fields["evidence"]["type"] == "string"

def test_the_extract_op_redacts_before_the_model_and_fails_closed(monkeypatch):
    """The model step goes through operations/extract.py: a redaction failure stops before any
    model call (the platform path; no second path for this skill)."""
    from services.runtime.ai import job_analyzer
    from services.runtime.operations import extract
    from services.runtime.operations.base import OpContext, OperationError
    from services.runtime.specs.expr_engine import ExprEngine

    called = []

    def boom(*_a, **_k):
        raise RuntimeError("redactor down")

    class NoModel:
        def complete_with_tool(self, **kw):
            called.append(kw)
            raise AssertionError("model called without redaction")

    monkeypatch.setattr(job_analyzer, "apply_redaction", boom)
    monkeypatch.setattr("services.runtime.ai.llm_service.LLMService", NoModel)
    import json

    from services.tests.test_ams_2613_w7_flow import PACKS

    lib = json.loads((PACKS / "library-ams-intake.json").read_text("utf-8"))
    skill = next(s for s in lib["skills"] if s["skill_id"] == "reply_approval_classify")
    params = skill["spec"]["operations"][0]["params"]
    with pytest.raises(OperationError, match="PII"):
        asyncio.run(extract.execute(params, "Em cứ làm theo yêu cầu nhé",
                                    OpContext(expr=ExprEngine(), extra={"tenant_id": "fptshop"})))
    assert called == []

# ── R-35 / R-36: r04 accepts a model agree only with a checked quote ─────────────

BODY = "Em cứ làm theo yêu cầu nhé, anh nắm rồi"

def _item(verdict, evidence):
    return [{"extraction": {"data": {"verdict": verdict, "evidence": evidence},
                            "evidence": {}}}]

def _decide(body: str, regex: str | None, items) -> dict:
    from services.tests.test_ams_3047_w7_comments import SUBJECT, _w1_table

    row = {"status": "replied", "issue_key": "FADS-9701", "summary": "Xuất data",
           "ticket_error": "", "reporter_name": "NV-MOCK-2603", "monitor_name": "giamsatmau",
           "chains": _table("ams_data_export_chains"),
           "verdicts": [{"verdict": regex}] if regex else [],
           "received_at": "2026-12-02T03:00:00+00:00", "sent_at": "2026-12-01T02:00:00+00:00",
           "read_failed": 0, "reply_sender": "Duyet.Vien@mock.example", "subject": SUBJECT,
           "reply_body": body, "request_id": "handoff:wf_ams_sr_06_1.fptshop:ib_mail_send:FADS-9701",
           "routes": _w1_table("ams_use_case_routes"), "replies": _w1_table("ams_reject_replies"),
           "model_items": items, "words": _table("ams_data_export_words")}
    return _derive(_steps(RESULT_WF)["r04_decide"], row)

def test_a_model_agree_with_a_verbatim_quote_is_agree_from_the_model():
    out = _decide(BODY, "unclear", _item("agree", "em cứ làm theo yêu cầu nhé"))
    assert (out["outcome"], out["verdict_source"]) == ("agree", "model")
    assert out["verdict_evidence"] == "em cứ làm theo yêu cầu nhé"
    assert "mô hình tự host" in out["model_note"] and out["verdict_evidence"] in out["model_note"]
    hand = _steps(RESULT_WF)["r05_w102"]["params"]["handoff_inputs"]
    assert hand["proof_note"] == "${r04_decide.rows_derived.0.model_note}"
    from services.tests.test_ams_3047_w7_comments import SUBJECT
    assert out["team_comment"].endswith(SUBJECT)  # the owner's comment text is unchanged

@pytest.mark.parametrize("name, body, items", [
    ("quote not in the reply", BODY, _item("agree", "anh đồng ý")),
    ("quote with a negation", "Em cứ làm thì không được đâu", _item("agree", "Em cứ làm thì không")),
    ("quote with a raw negation", "Khỏi làm em nhé", _item("agree", "Khỏi làm em nhé")),
    ("quote with a refusal", "Em làm đi, anh từ chối phần PII", _item("agree", "anh từ chối phần PII")),
    ("agree without a quote", BODY, _item("agree", None)),
    ("blank quote", BODY, _item("agree", "   ")),
    ("model refuse", BODY, _item("refuse", "anh nắm rồi")),
    ("unknown value", BODY, _item("yes", "anh nắm rồi")),
    ("model unclear", BODY, _item("unclear", None)),
    ("item failed (error / timeout)", BODY, [None]),
    ("step skipped / no items", BODY, []),
    ("malformed extraction", BODY, [{"extraction": "garbage"}]),
    ("quote is a question", "Em cứ làm theo yêu cầu nhé?",
     _item("agree", "Em cứ làm theo yêu cầu nhé?")),
    ("missing data", BODY, [{"extraction": {"evidence": {}}}]),
])
def test_anything_but_a_checked_model_agree_is_unclear(name, body, items):
    out = _decide(body, "unclear", items)
    assert (out["verdict"], out["outcome"], out["verdict_source"], out["verdict_evidence"]) == \
        ("unclear", "unclear", "", ""), name

@pytest.mark.parametrize("regex, outcome", [("agree", "agree"), ("refuse", "refuse")])
def test_a_regex_decision_wins_over_any_model_output(regex, outcome):
    body = "ok em" if regex == "agree" else "không ok"
    out = _decide(body, regex, _item("agree" if regex == "refuse" else "unclear", "ok"))
    assert (out["outcome"], out["verdict_source"], out["model_note"]) == (outcome, "regex", "")

def test_the_review_note_names_the_model_proposal():
    out = _decide(BODY, "question", _item("agree", "anh đồng ý"))
    assert out["outcome"] == "unclear" and "câu trích không đạt kiểm" in out["model_note"]
    case = next(c for c in _steps(RESULT_WF)["r07_needs_review"]["degrade_when_skipped"]["cases"]
                if c["review"] == "mail_reply_unclear")
    assert case["reason"].endswith("${r04_decide.rows_derived.0.model_note}")
