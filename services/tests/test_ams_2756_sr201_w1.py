"""#2756 SR-20.1 «Cung cấp file KEY phần mềm» (FADS; spec ams-sr-20-1-software-key R-1, R-5, R-6, AD-4, AD-5, AD-7): the W1 rows
that route an SR-20.1 ticket, gate its required data (ONE ask for everything missing), name its first approver and pick the
rejection sentence of WF-W1-02. SYNTHETIC tickets only (no real order codes, names or keys).
Red when reverted: without the SR-20.1 rows of ``ams_required_fields`` the gate asks nothing; without the FADS rows of
``ams_use_case_keywords`` the sheet title no longer routes; without ``ams_reject_replies`` a rejection says the INC-19.1 sentence.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.tests._ams_required_check import required_check
from services.tests._golden_fake_engine import _interpret, compiled_definition, load_pack_file
from services.tests.test_ams_2077_sr223_routing import _table as _pack_table
from services.tests.test_ams_2578_inc12_w1_keywords import _score_row

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
UC, WF = "SR-20.1", "wf_ams_sr_20_1"
ORDER = "58000000000000000020101"  # synthetic 23-digit FPT Shop-shaped order code
BODY = f"Mã đơn hàng: {ORDER}\nMã SP: 00920101 - SL: 1"


def _pack():
    return json.loads(W1.read_text("utf-8"))


def _rows(name):
    return _pack_table(name, _pack())["rows"]


def _wf(wf_id):
    return next(w for w in _pack()["workflows"] if w["id"] == wf_id)


def _check(description, summary="Cung cấp file KEY phần mềm", provided=None, rows=None):
    rules = [r for r in (rows if rows is not None else _rows("ams_required_fields")) if r["use_case"] == UC]
    (out,) = required_check([dict(use_case=UC, required=rules, provided=provided or {}, description=description, summary=summary,
                                  comments=[], attachments=[], agent_comment_times=[])])
    return out


def _missing(out):
    return [r["field"] for r, p in zip(out["rules"], out["present"], strict=True) if p == 0]


def _route(text, rows=None, project="FADS"):
    return _score_row(text, _rows("ams_use_case_keywords") if rows is None else rows, project=project)


# ── R-1: required data, ONE ask (cmt 0) ─────────────────────────────────────────────────────────────────────────────────
def test_the_sr201_rows_are_order_code_sku_quantity_and_the_confirmation():
    rows = [r for r in _rows("ams_required_fields") if r["use_case"] == UC]
    assert [(r["field"], r["source"]) for r in rows] == [
        ("order_code", "text"), ("sku", "text"), ("quantity", "text"), ("confirmation_approved", "text")]
    assert rows[3]["pattern"] == "" and "NhaNT4" in rows[3]["ask"]  # present only when W1-01's confirm gate says ok
    assert all(r["ask"].strip() and len(r["pattern"]) <= 200 for r in rows)
    def pattern_of(use_case, field):
        return next(r["pattern"] for r in _rows("ams_required_fields") if r["use_case"] == use_case and r["field"] == field)
    assert rows[1]["pattern"] == pattern_of("INC-21.1", "sku") and rows[0]["pattern"] == pattern_of("SR-23.2", "order_code")


def test_a_complete_ticket_with_the_confirmation_asks_nothing():
    out = _check(BODY, provided={"confirmation_approved": "ok"})
    assert out["complete"] == 1 and _missing(out) == [], out["missing_text"]


@pytest.mark.parametrize("body, missing", [
    ("Mã SP: 00920101 - SL: 1", ["order_code", "confirmation_approved"]),
    (f"Mã đơn hàng: {ORDER}\nSL: 1", ["sku", "confirmation_approved"]),
    (f"Mã đơn hàng: {ORDER}\nMã SP: 00920101", ["quantity", "confirmation_approved"]),
    ("Nhờ xuất key", ["order_code", "sku", "quantity", "confirmation_approved"]),
])
def test_everything_missing_is_in_one_list_so_one_comment_asks_it(body, missing):
    out = _check(body)
    assert _missing(out) == missing and out["complete"] == 0
    assert out["missing_text"].count(",") == len(missing) - 1  # one sentence, every label


def test_the_order_code_is_not_read_as_a_sku_and_a_sku_is_not_read_as_a_quantity():
    out = _check(f"Mã đơn hàng: {ORDER}", provided={"confirmation_approved": "ok"})
    assert _missing(out) == ["sku", "quantity"]


def test_the_ask_texts_do_not_satisfy_their_own_pattern():
    from services.runtime.text_utils import strip_accents_vi
    for r in (r for r in _rows("ams_required_fields") if r["use_case"] == UC and r["pattern"]):
        assert not re.search(r["pattern"], strip_accents_vi(r["ask"]).lower()), (r["field"], r["ask"])


def test_red_when_the_sr201_rows_are_removed_nothing_is_gated():
    rows = [r for r in _rows("ams_required_fields") if r["use_case"] != UC]
    assert _check("Nhờ xuất key", rows=rows)["complete"] == 1


# ── AD-4: confirmation = ams_confirmers + needs_confirmation, image still accepted ──────────────────────────────────────
def test_the_route_needs_a_confirmation_and_concludes():
    assert [r for r in _rows("ams_use_case_routes") if r["use_case"] == UC] == [
        {"use_case": UC, "workflow_id": WF, "needs_confirmation": 1, "concludes": True}]


def test_the_first_approver_is_5368_and_no_person_name_is_stored():
    from services.runtime.workforce_seed.pack_tables import person_like
    rows = [r for r in _rows("ams_confirmers") if r["use_case"] == UC]
    assert [(r["username"], r["active"]) for r in rows] == [("5368", True)]
    assert not person_like(rows[0]["label"])


W1_01 = "wf_ams_w1_01"
_COMPILED: dict = {}


def _derive(step_id: str, row: dict) -> dict:
    if not _COMPILED:
        _COMPILED.update({s["id"]: s for s in compiled_definition(load_pack_file(W1.name), W1_01)["steps"]})
    out = _interpret(_COMPILED[step_id]["config"]["skill_spec"], {"rows": [row]}, "run_t", step_id)
    frame = next(iter(out.values()))
    return (frame.get("records") or [frame])[0] if isinstance(frame, dict) and "records" in frame else frame


def _facts(comments, *, confirmer="", quote="", image="", images=None):
    return _derive("s08c_confirm_facts", {
        "reporter": "Reporter Mẫu", "reporter_name": "nvmau20", "comments": comments, "confirmer": confirmer, "quote": quote,
        "evidence_image": image, "images": images, "use_case": UC, "confirmers": _rows("ams_confirmers"),
        "refusals": _rows("ams_confirm_refusals")})


def test_a_comment_of_5368_confirms():
    got = _facts([{"author": "Người duyệt", "author_name": "5368", "created": None, "body": "Đồng ý xuất key"}],
                 confirmer="Người duyệt", quote="Đồng ý xuất key")
    assert (got["use_listed"], got["ok_allowed"]) == (1, 1)


def test_another_users_comment_does_not_confirm():
    got = _facts([{"author": "Người khác", "author_name": "99001", "created": None, "body": "đồng ý"}],
                 confirmer="Người khác", quote="đồng ý")
    assert (got["use_listed"], got["ok_allowed"]) == (0, 0)


def test_without_a_listed_comment_an_image_confirmation_is_accepted_so_no_new_column_is_needed():
    img = [{"file": "mail.png", "text": "Anh Mẫu: đồng ý xuất key phần mềm"}]
    got = _facts([], confirmer="Anh Mẫu", quote="đồng ý xuất key phần mềm", image="mail.png", images=img)
    assert (got["image_confirm"], got["ok_allowed"]) == (1, 1)


# ── AD-7: routing ────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("title", [
    "Cung cấp file KEY phần mềm",
    "Nhờ xuất key phần mềm cho đơn hàng",
    "[30001] Cấp file key bản quyền cho khách",
])
def test_the_sheet_title_routes_to_sr201_in_fads(title):
    use_case, scores = _route(title + "\n" + BODY)
    assert use_case == UC, scores


def test_the_rows_count_only_in_fads():
    assert _route("Cung cấp file KEY phần mềm\n" + BODY, project="TADS")[0] != UC


@pytest.mark.parametrize("text", [
    "Đơn mua key online chưa gửi key cho khách, đang xử lý",
    "Giao dịch key pending chưa hoàn tất",
])
def test_a_pending_key_delivery_is_not_sr201(text):
    use_case, scores = _route(text)
    assert use_case != UC and UC not in scores, scores


def test_red_when_the_fads_rows_are_removed_the_title_leaves_sr201():
    rows = [r for r in _rows("ams_use_case_keywords") if r["use_case"] != UC]
    assert _route("Cung cấp file KEY phần mềm\n" + BODY, rows)[0] != UC


def test_sr201_is_monitor_first_and_w1_01_hands_it_over():
    assert [r for r in _rows("ams_use_case_fields") if r["use_case"] == UC] == [
        {"project": "FADS", "use_case": UC, "pl": "", "epic": "", "assignee": "", "monitor_only": True, "monitor_ams_required": False,
         "ack_comment": "", "required_in_use_case": False, "labels": [], "final_assign_manual": False}]  # #2991 resync: ack_comment (#2841), required_in_use_case (#2798)
    act = next(s for s in _wf(W1_01)["definition"]["steps"] if s["id"] == "s07c_action")
    assert WF in act["params"]["allowed_targets"]


def test_the_ict5_assignee_comes_from_the_pl_table_not_from_the_workflow():
    rows = [r for r in _rows("ams_assignee_by_pl") if r.get("project") == "FADS" and r.get("pl") == "ICT5"]
    assert [r["assignee"] for r in rows] == ["VanLTB8"]


# ── AD-5 / R-5: the rejection sentence is data, by use case; default unchanged ──────────────────────────────────────────
W1_02 = "wf_ams_w1_02"
_COMPILED_02: dict = {}


def _reject(use_case: str, reason: str = "mail từ chối do đơn đã đổi trả", reporter: str = "nvmau20") -> str:
    if not _COMPILED_02:
        _COMPILED_02.update({s["id"]: s for s in compiled_definition(load_pack_file(W1.name), W1_02)["steps"]})
    out = _interpret(_COMPILED_02["s05ks_reject_ask"]["config"]["skill_spec"], {"rows": [
        {"key": "FADS-1", "reason": reason, "reporter_name": reporter, "use_case": use_case,
         "replies": _rows("ams_reject_replies")}]}, "run_t", "s05ks_reject_ask")
    frame = next(iter(out.values()))
    row = (frame.get("records") or [frame])[0] if isinstance(frame, dict) and "records" in frame else frame
    return row["comment_body"]


def test_sr201_rejection_says_the_ad5_sentence_with_the_reason():
    assert _reject(UC) == ("Dear anh/chị [~nvmau20], yêu cầu xuất data key phần mềm đã bị anh Khôi từ chối, nhờ anh chị kiểm tra "
                           "lại thông tin đơn hàng giúp em. Lý do: mail từ chối do đơn đã đổi trả")


def test_without_a_reporter_username_the_tag_is_dropped_cleanly():
    assert _reject(UC, reporter="").startswith("Dear anh/chị, yêu cầu xuất data key phần mềm")


@pytest.mark.parametrize("use_case", ["", "INC-19.1"])
def test_another_use_case_keeps_the_old_sentence_word_for_word(use_case):
    assert _reject(use_case, reason="thiếu sao kê") == (
        "[~nvmau20] AMS chưa xác nhận được chứng từ thanh toán đã gửi: thiếu sao kê. Nhờ anh/chị bổ sung hoặc gửi lại chứng từ "
        "(giao dịch / sao kê / xác nhận của kế toán) để AMS kiểm tra tiếp.")


def test_w1_02_declares_use_case_and_reads_the_reply_table():
    declared = {i["name"]: i for i in _wf(W1_02)["definition"]["inputs"]}
    assert declared["use_case"]["handoff_only"] is True and declared["use_case"]["required"] is False
    step = next(s for s in _wf(W1_02)["definition"]["steps"] if s["id"] == "s05ks_reject_ask")
    assert step["inputs"]["rows"][0]["replies"] == "${table.ams_reject_replies}"
    assert step["guard"].endswith("and reject_asks_reporter")  # only a lane that asks for it


# ── versions ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_versions_follow_the_changed_tables_and_workflows_in_both_pack_files():
    versions = {t["name"]: t["version"] for t in _pack()["tables"]}
    assert {k: versions[k] for k in ("ams_use_case_routes", "ams_confirmers", "ams_required_fields", "ams_use_case_keywords",
                                     "ams_use_case_fields", "ams_reject_replies")} == {
        "ams_use_case_routes": "1.24.0", "ams_confirmers": "1.1.0", "ams_required_fields": "1.37.0",
        "ams_use_case_keywords": "1.47.0", "ams_use_case_fields": "1.59.0", "ams_reject_replies": "1.0.0"}
    # #2977 resync: routes 1.22.0 (ci pack), keywords 1.43.0 (#2909), fields 1.53.0 (#2746/#2798/#2841)
    auth = json.loads((PACKS / "authoring/ams-w1-ticket-coordination.json").read_text("utf-8"))
    assert _wf(W1_01)["version"] == auth["workflows"][W1_01]["version"] == "1.138.0"  # TADS-68600 INC-06.1 OCR image-type; #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641)
    assert _wf(W1_02)["version"] == auth["workflows"][W1_02]["version"] == "1.73.0"  # #2934: W1-02 1.65.0
