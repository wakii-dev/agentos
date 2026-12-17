"""WF-W1-01 access confirmation before the W6 hand-off (spec auto-approve-and-access-confirmation
Part B, R-B1..R-B6, T-4; owner decision 2026-11-03) — offline, no DB.

A ticket W1-01 routes to SR-10.1 (``wf_ams_sr_10_1``) is handed over only when a comment of
someone OTHER than the reporter approves it, with evidence (quote + author). A missing or
invalid confirmation is one more blocking reason of the EXISTING ``s03_evaluator`` ⇒ the one
``s04_approval`` card ⇒ the ``s05`` ask-back comment (tagging the reporter) and no hand-off.
Routing (s07a/s07b, deterministic) now runs before s03 so the access condition is known;
every other ticket runs as before (no extra read, no extraction).

Red when reverted: the ``access_confirm_*`` golden cases, the deterministic checks on the
confirmation facts (self-approval, a quote that is not in the named author's comment — the
extraction double cannot make a model's claim pass), and the request_reason evidence.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
PACK_PATH = ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl"
TENANT = "long_chau"
W6 = "wf_ams_sr_10_1"
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))


def scanner_lines() -> list[str]:
    """The W1-01 golden minus the two FADS order lanes; cases of both tenants (replay with
    ``run_golden_by_tenant``: each case runs in its own ``tenant``)."""
    header, *cases = GOLDEN.read_text("utf-8").splitlines()
    # The two FADS order lanes are exercised by their own fptshop scanner replays.
    return [header, *(line for line in cases if not json.loads(line)["id"].startswith(("sr231_", "sr233_")))]


def replay_scanner(tmp_path, pack, model) -> None:
    """Replay :func:`scanner_lines` — each case in its own tenant — and require strict 1.0."""
    from services.tests._golden_fake_engine import assert_all_strict, run_golden_by_tenant

    results = run_golden_by_tenant(scanner_lines(), tmp_path, pack, model=model)
    assert set(results) == {"fptshop", "long_chau"}
    assert_all_strict(results)


def _pack() -> dict:
    return json.loads(PACK_PATH.read_text(encoding="utf-8"))


def _steps() -> dict[str, dict]:
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")
    return {s["id"]: s for s in wf["definition"]["steps"]}


#: s02_detect double per synthetic ticket (quote-grounded values only).
DETECT: dict[str, dict] = {
    "TADS-9111": {"use_case": "SR-10.1", "use_case_keyword": "phân quyền Confluence"},
    "TADS-9112": {"use_case": "SR-10.1", "use_case_keyword": "phân quyền Confluence"},
    "TADS-9113": {"use_case": "SR-10.1", "use_case_keyword": "phân quyền Confluence"},
    "TADS-9114": {"use_case": "SR-10.1", "use_case_keyword": "phân quyền Confluence"},
    "TADS-9116": {"use_case": "SR-10.1", "use_case_keyword": "phân quyền Confluence"},
    "TADS-9117": {"use_case": "SR-10.1", "use_case_keyword": "phân quyền Confluence"},
    "TADS-9118": {"use_case": "SR-10.1", "use_case_keyword": "phân quyền Confluence"},
    "VADS-9115": {"use_case": "INC-01.1", "use_case_keyword": "thiếu phiếu thu",
                  "order_code": "DH-MAU-9115", "payment_method": "COD"},
    # spec ams-w1-auto-access-monitor (stage 2): no use-case code ⇒ routed by the keyword
    # rules table (token combos + weights); a tie names the tied use cases
    **{f"TADS-{9120 + n}": {} for n in range(1, 6)},
    "VADS-9126": {},
    # SR-10.1 completeness: confirmation + target user + logged into Jira once
    "TADS-9131": {"target_user": "90002"},
    "TADS-9132": {"target_user": "90002"},
    "TADS-9133": {},
    "TADS-9137": {},  # the same ask-back is already on the ticket ⇒ not posted again
    "TADS-9138": {},  # #3230: the requester answered the ask-back and the field is still missing ⇒ asked once more
    "TADS-9134": {"target_user": "90099"},
    "FADS-9136": {"target_user": "90002"},
    "TADS-9150": {"target_user": "90002"},
}
#: s08b_confirm_extract double — what a model would claim (absent = not found ⇒ null).
#: TADS-9112 claims the reporter; TADS-9116 claims someone whose comment does not hold
#: the quote — both must be stopped by the deterministic rule, not by the double.
CONFIRM: dict[str, dict] = {
    "TADS-9111": {"confirmer": "Trưởng nhóm Mẫu",
                  "confirmation_quote": "Tôi đồng ý cấp quyền space TADS cho 90011."},
    "TADS-9112": {"confirmer": "nv.mau02", "confirmation_quote": "Em xác nhận sếp đã đồng ý."},
    "TADS-9116": {"confirmer": "Trưởng nhóm Mẫu",
                  "confirmation_quote": "Trưởng nhóm Mẫu đã đồng ý rồi ạ."},
    # screenshots (1.14.0): the claim is quoted from the image's OCR text, file named
    "TADS-9114": {"confirmer": "Trưởng nhóm Mẫu",
                  "confirmation_quote": "Tôi đồng ý cấp quyền space TADS cho 90011.",
                  "evidence_image": "email-dong-y-mau.png"},
    "TADS-9117": {"confirmer": "nv.mau02", "confirmation_quote": "Em đồng ý cấp quyền.",
                  "evidence_image": "chat-tu-xac-nhan-mau.png"},
    **{key: {"confirmer": "Trưởng nhóm Mẫu",
             "confirmation_quote": f"Tôi đồng ý cấp quyền Jira project {key[:4]} cho {user}."}
       for key, user in (("TADS-9131", "90002"), ("TADS-9133", "90002"),
                         ("TADS-9134", "90099"), ("FADS-9136", "90002"),
                         ("TADS-9137", "90002"), ("TADS-9138", "90002"), ("TADS-9150", "90002"))},
}
#: The self-hosted OCR double (``read_ref`` document mode) per image file name; a file not
#: listed is unreadable — the real reader then raises (no text ⇒ "cần người kiểm chứng").
OCR: dict[str, str] = {
    "email-dong-y-mau.png": "<!-- attachment: 1 -->\n<!-- page: 1 -->\nTừ: Trưởng nhóm Mẫu\n"
                            "Tôi đồng ý cấp quyền space TADS cho 90011.",
    "chat-tu-xac-nhan-mau.png": "<!-- attachment: 1 -->\n<!-- page: 1 -->\nnv.mau02\n"
                                "Em đồng ý cấp quyền.",
}


def fake_read_document(data, params, ctx) -> dict:
    """Stands in for ``_ref_document.read_document`` (MinIO + vision tier) offline."""
    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d) for d in (data if isinstance(data, list)
                                                            else [data])]
    assert len(refs) <= int(params.get("max_files") or 10)
    texts = [OCR.get(str(r).rsplit("/", 1)[-1]) for r in refs]
    if not all(texts):
        raise OperationError("read_ref (document): không đọc được chữ nào từ tệp đính kèm",
                             kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


@pytest.fixture
def ocr_double(monkeypatch):
    from services.runtime.operations import _ref_document

    monkeypatch.setattr(_ref_document, "read_document", fake_read_document)


def _model(vars_: dict, step: dict, spec: dict) -> dict:
    kinds = {op["kind"] for op in spec["operations"]}
    assert "extract" in kinds, sorted(kinds)
    key = str(vars_["ticket"]["key"])
    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    names = [f["name"] for f in op["params"]["fields"]]
    got = (CONFIRM if step["id"] == "s08b_confirm_extract" else DETECT).get(key, {})
    if step["id"] == "s08b_confirm_extract" and got:  # the claim is quoted from the document
        from services.runtime.executor import _resolve_value

        document = str(_resolve_value(step["inputs"]["document"], vars_))
        assert all(str(v) in document for v in got.values()), document
    return {"extraction": {"data": {n: got.get(n) for n in names}}}


@pytest.fixture(scope="module")
def definitions():
    from services.tests._golden_fake_engine import compile_workflows

    return compile_workflows(_pack(), TENANT)


def test_access_confirmation_golden_passes_offline(definitions, tmp_path, ocr_double):
    """The ``access_confirm_*`` cases of the W1-01 golden (with its config line)."""
    from services.tests._golden_fake_engine import assert_all_strict, run_golden_by_tenant

    lines = [ln for ln in GOLDEN.read_text(encoding="utf-8").splitlines() if ln.strip()]
    picked = [lines[0]] + [ln for ln in lines[1:]
                           if json.loads(ln)["id"].startswith("access_confirm_")]
    assert len(picked) == 9
    results = run_golden_by_tenant(picked, tmp_path, _pack(), model=_model)
    assert set(results) == {TENANT}
    assert_all_strict(results)


def test_confirmation_feeds_the_existing_ask_back_and_writes_follow_one_approval():
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")
    order = [s["id"] for s in wf["definition"]["steps"]]
    # #2451: later W1-01 releases added steps (s00 run mode + s06/s06m chat cards #2201/#2380,
    # s03v/s01t #2375, s03r required #2333/#2403, s08k/s08m confirm #2371, s08h-j login #1978,
    # s03b #2141, s07f #2135, s07g #2380); the access path still ends in the one ask-back card
    assert order == ["s00_run_mode", "s01a_jira_get_issue", "s03v_requester_version",
                     "s01t_tracking", "s01b_jira_search", "s01c_jira_get_attachment",
                     "s02_detect", "s07a_project_key", "s07b_route", "s07d_fields",
                     "s08a_confirm_source", "s08d_confirm_image_fetch",
                     "s08e_confirm_image_ocr", "s08f_confirm_image_text",
                     "s08b_confirm_extract", "s08c_confirm_facts", "s08k_confirm_gate",
                     "s08g_jira_get_user_access", "s08h_jira_login_state",
                     "s08i_confluence_find_user", "s08j_access_login_state",
                     "s03r_required_agent_comments", "s03l_comment_history", "s03l_line_values", "s03g_order_guard", "s03r_required", "s03r_required_values",
                     "s03_evaluator",
                     "s03b_ask_reasons", "s05r_reread_comments", "s05k_required_agent_comments", "s05l_comment_history", "s05h_reask_hold", "s05a_ask_text", "s06_chat_confirm",
                     "s06m_chat_confirm_monitor", "s08m_confirm_data", "s07g_chat_decided",
                     "s07f_transition_handoff", "s07e_fields_handoff", "s07r_refused_handoff", "s04_approval",
                     "s05_jira_add_comment", "s07c_action", "s07c_exam_action", "s07c_order_action"]
    assert wf["version"] == "1.163.1"  # #3230: W1-01 1.155.0 (ams_requester_ask_text 1.3.0; s05k ledger re-read + s05l indexes); #3217: 1.154.0; #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2536: W1-01 1.87.0 (INC-24.1 route 1.17.0, keywords 1.28.0, fields 1.32.0, ams_required_fields 1.5.0, allowed target); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2465: W1-01 1.63.0 (SR-04.2 confirm); #2469: W1-01 1.62.1 (ams_use_case_fields 1.26.0, SR-24.01 monitor_ams_required); #2389: W1-01 1.62.0 (INC-02.2 allowed target); #2451: #2450 (12736556)
    steps = _steps()
    # #2451: + the two chat-run cards (#2201, #2380); writes still follow s04 only
    assert [s["id"] for s in steps.values() if s["type"] == "approval"] == [
        "s06_chat_confirm", "s06m_chat_confirm_monitor", "s04_approval"]
    assert steps["s04_approval"]["auto_approve_allowed"] is True
    # R-23: the ask-back card is raised exactly when the ask-back comment (s05) is — so
    # it is skipped in cases (a) no-Monitor-handoff and (c) complete. The guard IS s05's,
    # so mcp_gate sees the approval enforce the write (identical guard).
    assert steps["s04_approval"]["guard"] == steps["s05_jira_add_comment"]["guard"]
    assert steps["s04_approval"]["guard"] == (
        "s03_evaluator.verdict.blocked > 0 and "
        "not s05a_ask_text.rows_derived.0.posted_before and not "
        "(s07d_fields.rows_derived.0.applies == 1 and "
        "(s07d_fields.rows_derived.0.monitor or '') == '') and "
        "(s07b_route.rows_mapped.0.workflow_id or '') != '' and "  # #3013: unknown use case not asked
        "not s01t_tracking.rows_derived.0.skip and not (s08c_confirm_facts.rows_derived.0.listed_refused or False) "
        "and not s05h_reask_hold.rows_derived.0.hold")  # #3252
    # R-23: s07d_fields is an ancestor of the ask-back card so its guard reads only
    # steps decided before the barrier (mcp_gate._decided_before); #2154: so is s07b_route
    assert "s07d_fields" in steps["s04_approval"]["depends_on"]
    assert "s07b_route" in steps["s04_approval"]["depends_on"]
    assert "s01t_tracking" in steps["s04_approval"]["depends_on"]   # #2375
    for sid in ("s08a_confirm_source", "s08b_confirm_extract", "s08c_confirm_facts"):
        assert steps[sid]["guard"] == FLAG  # #2465: the route flag, not the SR-10.1 code
    for sid in IMAGE_STEPS:
        assert steps[sid]["guard"].startswith(f"{FLAG} and {HAS_IMAGES}")
    fetch, ocr = steps["s08d_confirm_image_fetch"], steps["s08e_confirm_image_ocr"]
    assert fetch["skill_ref"]["skill_id"] == "mcp_jira_files_jira_get_attachment"
    assert fetch["for_each"]["max_items"] == 5 and fetch["for_each"]["on_item_error"] == "continue"
    assert ocr["skill_ref"]["skill_id"] == "document_text_extract"
    assert ocr["for_each"]["over"] == "${s08d_confirm_image_fetch.items}"
    assert ocr["for_each"]["on_item_error"] == "continue"
    assert "s08f_confirm_image_text.rows_derived.0.images_text" in \
        steps["s08b_confirm_extract"]["inputs"]["document"]
    checks = {c["id"]: c for c in steps["s03_evaluator"]["params"]["checks"]}
    access = [cid for cid, c in checks.items()
              if {"column": "route_workflow", "op": "==", "value": W6} in c["conditions"]]
    assert access == ["missing_access_confirmation", "access_confirmer_unknown",
                      "access_self_confirmed", "access_not_an_approval",
                      "access_quote_not_in_confirmer_comment", "access_user_not_logged_in",
                      # #2451: target user moved to ams_required_fields (#2333, c883edb5);
                      # per-system first sign-in checks (#2006, e3effdb3)
                      "access_user_never_logged_in", "access_user_never_logged_in_confluence"]
    assert "khác người tạo ticket" in checks["missing_access_confirmation"]["reason"]
    assert "ảnh chụp email/chat" in checks["missing_access_confirmation"]["reason"]
    body = steps["s05a_ask_text"]["inputs"]["rows"][0]["body"]
    assert steps["s05_jira_add_comment"]["params"]["comment_body"] == "${item.body}"
    assert steps["s05_jira_add_comment"]["for_each"]["over"] == "${s05a_ask_text.rows_derived}"
    assert body == "${s03b_ask_reasons.rows_derived.0.ask_body}"  # #2497: one builder
    assert steps["s03b_ask_reasons"]["inputs"]["rows"][0]["mention"] ==         "${s08c_confirm_facts.rows_derived.0.reporter_mention || ''}"
    act = steps["s07c_action"]
    assert act["guard"] == (
        "s03_evaluator.verdict.blocked == 0 and "
        "(s07b_route.rows_mapped.0.workflow_id or '') != '' and not "
        "(s07d_fields.rows_derived.0.applies == 1 and "
        "(s07d_fields.rows_derived.0.monitor or '') == '') and "
        "not s01t_tracking.rows_derived.0.skip and "
        "s07b_route.rows_mapped.0.workflow_id != 'wf_ams_inc_11_1' and "
        "s07b_route.rows_mapped.0.workflow_id != 'wf_ams_sr_23_1' and "
        "s07b_route.rows_mapped.0.workflow_id != 'wf_ams_sr_23_3' and "
        "s07b_route.rows_mapped.0.workflow_id != 'wf_ams_sr_02_1_vac' and "
        "s07b_route.rows_mapped.0.workflow_id != 'wf_ams_sr_02_2_vac'")  # #2086 / #2087: the vaccine workflows have their own VADS lane
    # owner 2026-11-04 (#1831): W1-01 no longer renames the ticket — no update_issue step
    assert "s05_jira_add_comment" in act["depends_on"]
    assert not any("jira_update_issue" in str(s.get("skill_ref")) for s in steps.values())
    assert "s08c_confirm_facts.rows_derived.0.evidence_text" in         act["params"]["handoff_inputs"]["request_reason"]


IMAGE_STEPS = ("s08d_confirm_image_fetch", "s08e_confirm_image_ocr", "s08f_confirm_image_text")
HAS_IMAGES = "(s08a_confirm_source.rows_derived.0.image_count or 0) > 0"


def _guard(expr: str, vars_: dict) -> bool | None:
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(expr, vars_)


@pytest.mark.parametrize(
    "route,applies,monitor,blocked,want_s08,want_cmt,want_act,want_s07e", [
        ("wf_ams_inc_01_1", 0, "", 0, False, False, True, False),   # other use case complete
        ("wf_ams_inc_01_1", 0, "", 1, False, True, False, False),   # other use case blocked
        ("", 0, "", 0, False, False, False, False),                 # no route
        ("", 0, "", 1, False, False, False, False),                 # #2154/#3013 no route blocked: not asked
        (None, 0, "", 1, False, False, False, False),               # #2154/#3013 no route row: not asked
        (W6, 1, "", 1, True, False, False, True),    # (a) no Monitor blocked -> W1-02
        (W6, 1, "", 0, True, False, False, True),    # (a) no Monitor complete -> W1-02
        (W6, 1, "70480", 1, True, True, False, False),   # (b) Monitor + blocked -> comment
        (W6, 1, "70480", 0, True, False, True, False),   # (c) Monitor + complete -> use case
    ])
def test_guards_evaluate_cleanly_on_every_branch(route, applies, monitor, blocked, want_s08,
                                                 want_cmt, want_act, want_s07e):
    """Through the platform guard evaluator, every guard is cleanly True/False for R-23."""
    steps = _steps()
    vars_ = {"s03_evaluator": {"verdict": {"blocked": blocked}},
             "s07b_route": {"rows_mapped": [] if route is None else [
                 {"workflow_id": route, "needs_confirmation": 1 if route == W6 else 0}]},
             "s07d_fields": {"rows_derived": [{"applies": applies, "monitor": monitor}]},
             "s05a_ask_text": {"rows_derived": [{"posted_before": 0}]}}
    for sid in ("s08a_confirm_source", "s08b_confirm_extract", "s08c_confirm_facts"):
        assert _guard(steps[sid]["guard"], vars_) is want_s08, sid
    assert _guard(steps["s05_jira_add_comment"]["guard"], vars_) is want_cmt
    assert _guard(steps["s07c_action"]["guard"], vars_) is want_act
    assert _guard(steps["s07e_fields_handoff"]["guard"], vars_) is want_s07e


FLAG = "(s07b_route.rows_mapped.0.needs_confirmation or 0) == 1"


def _derive(sid: str, row: dict) -> dict:
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(_steps()[sid]["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


COMMENTS = [{"author": "nv.mau02", "created": None, "body": "Nhờ AMS cấp quyền."},
            {"author": "Trưởng nhóm Mẫu", "created": None, "body": "OK, tôi đồng ý cấp quyền."}]


def test_source_lists_every_comment_and_every_image():
    got = _derive("s08a_confirm_source", {
        "reporter": "nv.mau02", "comments": COMMENTS,
        "attachments": [{"id": "1", "filename": "mail.png", "mime_type": "image/png"},
                        {"id": "2", "filename": "a.txt", "mime_type": "text/plain"},
                        {"id": "3", "filename": "chat.JPG", "mime_type": "IMAGE/JPEG"}]})
    assert got["comment_count"] == 2
    assert "[Trưởng nhóm Mẫu] OK, tôi đồng ý cấp quyền." in got["comments_text"]
    assert got["image_list"] == ["mail.png", "chat.JPG"]
    empty = _derive("s08a_confirm_source", {"reporter": "x", "comments": None,
                                            "attachments": None})
    assert (empty["comments_text"], empty["comment_count"], empty["image_files"]) == ("", 0, "")


@pytest.mark.parametrize("confirmer,quote,want", [
    ("Trưởng nhóm Mẫu", "tôi đồng ý cấp quyền", (0, 1, 1)),
    ("nv.mau02", "Nhờ AMS cấp quyền.", (1, 0, 1)),        # the reporter, not an approval
    ("Người Khác", "tôi đồng ý cấp quyền", (0, 1, 0)),    # quote not in that person's comment
    ("", "", (0, 0, 0)),
])
def test_confirmation_facts_are_checked_against_the_comments(confirmer, quote, want):
    got = _derive("s08c_confirm_facts", {"reporter": "nv.mau02", "reporter_name": "nv.mau02",
                                         "comments": COMMENTS,
                                         "confirmer": confirmer, "quote": quote,
                                         "evidence_image": "", "images": None, "use_case": "SR-10.1", "confirmers": []})
    assert (got["confirmer_is_reporter"], got["approval_word"],
            got["quote_in_confirmer_comment"]) == want
    assert (got["evidence_text"] != "") is bool(confirmer and quote)


def test_reporter_mention_only_when_the_reporter_is_known():
    # Jira DC tags by USERNAME ([~nv.mau02]); the display name ([~Nhân viên Mẫu 02]) tags
    # no one (#1803) — so the mention reads reporter_name, never reporter.
    got = _derive("s08c_confirm_facts", {"reporter": "Nhân viên Mẫu 02",
                                         "reporter_name": "nv.mau02", "comments": COMMENTS, "confirmer": "", "quote": "",
                                         "evidence_image": "", "images": None, "use_case": "SR-10.1", "confirmers": []})
    assert got["reporter_mention"] == "[~nv.mau02] "
    assert _derive("s08c_confirm_facts", {"reporter": "Nhân viên Mẫu 02", "reporter_name": "",
                                          "comments": None, "confirmer": "",
                                          "quote": "", "use_case": "SR-10.1", "confirmers": []})["reporter_mention"] == ""


SHOT = [{"file": "mail.png", "text": "Từ: Trưởng nhóm Mẫu Tôi đồng ý cấp quyền."}]


@pytest.mark.parametrize("confirmer,quote,image,want", [
    ("Trưởng nhóm Mẫu", "Tôi đồng ý cấp quyền.", "mail.png", 1),
    ("Người Khác", "Tôi đồng ý cấp quyền.", "mail.png", 0),   # name not in that image
    ("Trưởng nhóm Mẫu", "Tôi đồng ý cấp quyền.", "khac.png", 0),  # another image
    ("Trưởng nhóm Mẫu", "Đồng ý luôn.", "mail.png", 0),           # quote not in the image
])
def test_image_evidence_must_be_in_that_images_ocr_text(confirmer, quote, image, want):
    got = _derive("s08c_confirm_facts", {"reporter": "nv.mau02", "reporter_name": "nv.mau02",
                                         "comments": [],
                                         "confirmer": confirmer, "quote": quote,
                                         "evidence_image": image, "images": SHOT, "use_case": "SR-10.1", "confirmers": []})
    assert got["quote_in_confirmer_comment"] == want
    assert got["evidence_text"].endswith(f"(ảnh {image})")


def test_image_selection_and_unreadable_ocr_degrade_to_no_text():
    src = _derive("s08a_confirm_source", {"reporter": "x", "comments": None, "attachments": [
        {"id": "1", "filename": "a.png", "mime_type": "image/png", "size": 10},
        {"id": "2", "filename": "b.gif", "mime_type": "image/gif", "size": 10},
        {"id": "3", "filename": "c.jpg", "mime_type": "image/jpeg", "size": 3000001}]})
    assert src["image_items"] == [{"id": "1", "filename": "a.png"}]
    assert (src["image_count"], src["image_not_read"]) == (1, ["b.gif", "c.jpg"])
    txt = _derive("s08f_confirm_image_text", {
        "images": [{"id": "1", "filename": "a.png"}, {"id": "4", "filename": "d.png"}],
        "ocr": [{"document": {"text": "<!-- attachment: 1 -->\n<!-- page: 1 -->\nOK đồng ý"}},
                None]})
    assert txt["image_lines"] == ["[ảnh a.png]   OK đồng ý"]
    assert txt["images_unread"] == ["d.png"]
    none = _derive("s08f_confirm_image_text", {"images": [{"id": "1", "filename": "a.png"}],
                                               "ocr": None})
    assert (none["images_text"], none["images_unread"]) == ("", ["a.png"])


@pytest.mark.parametrize("count,shot,want", [
    (0, {"base64": "minio://b/k"}, False), (1, None, False), (1, {"base64": None}, False),
    (1, {"base64": "minio://b/k"}, True)])
def test_image_steps_only_run_for_access_tickets_with_images(count, shot, want):
    steps = _steps()
    vars_ = {"s07b_route": {"rows_mapped": [{"workflow_id": W6, "needs_confirmation": 1}]},
             "s08a_confirm_source": {"rows_derived": [{"image_count": count}]}, "shot": shot}
    assert _guard(steps["s08e_confirm_image_ocr"]["guard"], vars_) is want
    assert _guard(steps["s08d_confirm_image_fetch"]["guard"], vars_) is bool(count)
    other = {**vars_, "s07b_route": {"rows_mapped": [{"workflow_id": "wf_ams_inc_01_1",
                                                      "needs_confirmation": 0}]}}
    for sid in IMAGE_STEPS:
        assert _guard(steps[sid]["guard"], other) is False
