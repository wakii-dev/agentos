"""#3039 — INC-09.1 theo sheet AMS (spec ams-inc-09-1-aegis, Changelog 10/12/2026). Chạy biểu thức / bảng của PACK
THÀNH PHẨM qua engine thật (``_inc091_pipeline``): ảnh lỗi bắt buộc hỏi một lần, mã đơn đọc cả bình luận mới nhất
của requester, PL ICT1 ở cột riêng của bảng guidance, đơn trả chưa xong ⇒ đội ICT (1. Confirm), dữ liệu lệch ⇒ Monitor, và
biên giao WF-W1-02. Thuần (không PG): ``pytest --noconftest``."""
from __future__ import annotations

import copy
import json

import pytest

from services.tests import _inc091_pipeline as P

A, B = "000000000000000000000011", "000000000000000000000022"
W1_PACK = P.ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
GUIDE = "ams_w4_inc_09_1_guidance"


@pytest.fixture(scope="module")
def pack() -> dict:
    return P.load_pack()


def _w1() -> dict:
    return json.loads(W1_PACK.read_text(encoding="utf-8"))


# ── mã đơn: tiêu đề + mô tả, rồi bình luận mới nhất có mã của mọi người trừ bot (#3334) ──────────────────────────────────────
def _comment(body: str, author_name: str = "nv.mau", author: str = "Nguyễn Văn Mẫu") -> dict:
    return {"author": author, "author_name": author_name, "body": body}


def _code(pack: dict, comments: list, description: str = "Trả hàng lỗi", single=None, **over) -> dict:
    row = {"issue_key": "FADS-1", "single": single, "summary": "Hủy hợp đồng boltech thất bại",
           "description": description, "comments": comments, "excluded_indexes": "", **over}
    return P.derive(P.steps(pack)["s00c_order_code"], [row])[0]


@pytest.mark.parametrize(("comments", "description", "codes"), [
    ([_comment(f"đơn {A}")], "Trả hàng lỗi", [A]),  # W1 asked, the requester answered with a comment
    ([_comment(f"đơn {B}")], f"Đơn {A}", [A]),  # exactly one code on the ticket wins over a comment
    ([_comment(f"đơn bán {A}, đơn trả {B}")], "Trả hàng lỗi", [A, B]),
    ([_comment(f"đơn bán {A}, đơn trả {B}"), _comment(f"kiểm tra giúp đơn {A}"), _comment("em cảm ơn")],
     "Trả hàng lỗi", [A]),  # the NEWEST comment holding a code answers the A5 question
    ([_comment(f"đơn {A}", author_name="nv.khac")], "Trả hàng lỗi", [A]),  # #3334: another account, same display name
    ([_comment(f"đơn {A}", author_name="nv.khac", author="Người Khác")], "Trả hàng lỗi", [A]),  # FADS-54183
    ([_comment(f"đơn {B}")], f"Đơn {A} và {B}", [B]),
    ([_comment("em cảm ơn")], f"Đơn {A} và {B}", [A, B]),
], ids=["mã trong bình luận", "mô tả thắng", "hai mã ⇒ A5", "bình luận mới nhất", "tài khoản khác, trùng tên",
        "người khác (#3334)", "mô tả 2 mã", "bình luận không mã"])
def test_the_order_code_is_read_from_the_newest_comment_of_anyone_but_the_bot(pack, comments, description, codes):
    got = _code(pack, comments, description)
    assert got["count"] == len(codes)
    assert got["code"] == (codes[0] if len(codes) == 1 else "")
    for key in ("comments", "excluded_indexes"):
        assert got[key] is None, key


def test_a_code_handed_by_w1_still_wins_and_an_unnamed_author_is_read_too(pack):
    assert _code(pack, [_comment(f"đơn {B}")], single=A)["code"] == A
    got = _code(pack, [{"author": "", "author_name": "", "body": f"đơn {A}"}])
    assert got["count"] == 1  # #3334: the author does not matter, only the bot's own comments are skipped
    # a ticket too long to read still takes the code the requester wrote in a comment (not A6)
    assert _code(pack, [_comment(f"đơn {A}")], description="x" * 10001)["code"] == A


def test_dropping_the_comment_read_loses_the_answer(pack):
    broken = copy.deepcopy(pack)
    d = next(d for d in P.steps(broken)["s00c_order_code"]["params"]["derivations"] if d["as"] == "comment_codes")
    d["expr"] = "[]"
    assert _code(broken, [_comment(f"đơn {A}")])["count"] == 0


# ── ảnh/clip lỗi bắt buộc, hỏi một lần ───────────────────────────────────────────────────────────────────────
def _media(pack: dict, filenames: list[str]) -> bool:
    row = {"handoff_from": "wf_ams_w1_01", "monitor_email": "mon@mock.example",
           "ticket_attachments": [{"filename": f} for f in filenames]}
    return P.derive(P.steps(pack)["s00b_media_check"], [row])[0]["has_media"]


def _gate(pack: dict, count: int, has_media: bool, **over) -> dict:
    row = {"code": A if count == 1 else "", "count": count, "from_w1": 1, "has_media": has_media, "has_monitor": 1,
           "monitor": "mon@mock.example", "text_too_long": False, "typed_invalid": 0, "image_codes": None, "readable_count": None,
           "error_image_found": None, **over}
    return P.derive(P.steps(pack)["s00e_scope"], [row])[0]


@pytest.mark.parametrize(("count", "has_media", "gate"), [
    (1, True, ""), (1, False, "A7"), (0, True, "A4"), (0, False, "A4m"), (2, True, "A5"), (2, False, "A5m")])
def test_no_media_asks_once_and_calls_no_ict_system(pack, count, has_media, gate):
    got = _gate(pack, count, has_media)
    assert (got["gate"], got["go"]) == (gate, 0 if gate else 1)
    assert bool(got["scope_items"]) is (gate == "")


def test_an_agentos_evidence_image_is_not_the_requesters_media(pack):
    assert _media(pack, ["boltech-evidence-run_0123456789abcdef.png"]) is False
    assert _media(pack, ["boltech-evidence-run_0123456789abcdef.png", "loi.mp4"]) is True


@pytest.mark.parametrize("verdict", ["A7", "A4m", "A5m"])
def test_the_media_questions_go_to_the_requester_with_one_text(pack, verdict):
    pl = P.Pipeline(copy.deepcopy(pack))
    decided = pl.decide([{"code": "", "verdict": verdict}])
    got = pl.pick([{**d, "code": ""} for d in decided], codes_text=f"{A}, {B}")
    assert (got["route"], got["greeting"], got["handoff_pl"]) == ("requester", True, "")
    assert "ảnh/clip màn hình lỗi" in got["reply_action"] and "{codes}" not in got["reply_cause"]
    if verdict != "A7":
        assert "mã đơn hàng" in got["reply_action"]  # code and image in the SAME question


# ── bảng guidance: định tuyến, PL, chữ ───────────────────────────────────────────────────────────────────────
def test_the_guidance_rows_carry_the_route_the_pl_and_every_text(pack):
    rows = P.table(pack, GUIDE)
    assert not [r["conclusion"] for r in rows if r["route"] in ("ict5", "q2") or "ICT5" in json.dumps(r, ensure_ascii=False)]
    for r in rows:
        replies = [r["reply_result"], r["reply_cause"], r["reply_action"]]
        if r["route"] == "team":  # #3215: the order's return is still open ⇒ the ICT team, PL ICT1
            assert (r["team"], r["pl"], r["greeting"]) == ("ict", "ICT1", False), r["conclusion"]
            assert r["guidance"] and not any(replies), r["conclusion"]
        elif r["route"] == "requester":
            assert (r["team"], r["pl"]) == ("", ""), r["conclusion"]
            assert all(replies), r["conclusion"]
        elif r["route"] == "monitor":
            assert (r["team"], r["pl"], r["greeting"]) == ("", "", False), r["conclusion"]
            assert all(replies), r["conclusion"]
        else:
            assert (r["team"], r["pl"]) == ("", ""), r["conclusion"]


def test_a_monitor_conclusion_beats_the_open_return_on_an_order_with_many_packages(pack):
    """#3215 Q3: any pending return sends the order to Bước 5, but a Monitor conclusion (data gap) is smaller."""
    pl = P.Pipeline(copy.deepcopy(pack))
    got = pl.pick([{"code": "00925035", "check_id": "return_open_handoff"},
                   {"code": "00925036", "check_id": "return_status_unknown"}])
    assert (got["final"], got["route"], got["handoff_pl"]) == ("return_status_unknown", "monitor", "")
    got = pl.pick([{"code": "00925035", "check_id": "return_done"}, {"code": "00925036", "check_id": "return_open_handoff"}])
    assert (got["final"], got["route"], got["handoff_pl"], got["team"]) == ("return_open_handoff", "team", "ICT1", "ict")


def test_the_pl_of_a_team_hand_over_is_ict1_from_the_guidance_table_and_a_typed_pl_does_not_override_it(pack):
    pl = P.Pipeline(copy.deepcopy(pack))
    got = pl.pick([{"code": "00925035", "check_id": "return_open_handoff"}], pl_in="ICT5")
    assert (got["route"], got["team"], got["conclusion_pl"], got["handoff_pl"]) == ("team", "ict", "ICT1", "ICT1")
    wf = next(w for w in pack["workflows"] if w["id"] == P.WF)
    assert "${table.ams_w4_conclusions}" not in json.dumps(wf, ensure_ascii=False)
    for name in ("ams_pl_tenant", "ams_assignee_by_pl"):
        assert any("ICT1" in r.values() for r in P.table(_w1(), name)), name


def _w1_02_step0() -> tuple[dict, dict]:
    w1 = _w1()
    wf = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_02")
    return w1, wf["definition"]["steps"][0]


def test_w1_02_takes_the_open_return_as_a_team_hand_over_to_confirm():
    """W4 → W1-02 boundary (#3215 T9): what s06g hands on a team conclusion — team ict, PL ICT1, NO classify-only /
    reply-only / testing flag ⇒ W1-02 treats it as a team hand-over (assignee = the team's PIC, 1. Confirm)."""
    w1, step = _w1_02_step0()
    row = {k: None for k in step["inputs"]["rows"][0]}
    row.update(issue_key="FADS-1", monitor="mon", assignee="", handoff_parent="run_1", pl="ICT1",
               assignee_team="ict", pl_classify_only=False, reply_to_testing=False,
               pl_hold_cfg=copy.deepcopy(P.table(w1, "ams_pl_placeholders")))
    got = P.derive(step, [row])[0]
    assert (got["team_handover"], got["uc_unassigned"], got["confirmed_run"]) == (True, False, True)
    assert any(r["project"] == "FADS" and r["team"] == "ict" and r["assignee"] == "VanLTB8"
               for r in P.table(w1, "ams_team_pic"))


def test_w1_02_still_takes_the_old_classify_only_hand_over_unchanged():
    """The route 'team' replaced q2 in W4 only: W1-02's classify-only branch (used by the other use cases) is intact."""
    w1, step = _w1_02_step0()
    row = {k: None for k in step["inputs"]["rows"][0]}
    row.update(issue_key="FADS-1", monitor="mon", assignee="", handoff_parent="run_1", pl="ICT1",
               assignee_team="", pl_classify_only=True, reply_to_testing=True, reply_text="x",
               pl_hold_cfg=copy.deepcopy(P.table(w1, "ams_pl_placeholders")))
    got = P.derive(step, [row])[0]
    assert (got["team_handover"], got["pl_classify_run"], got["uc_unassigned"]) == (False, True, True)


@pytest.mark.parametrize(("monitor_only", "awaiting", "due_written"), [
    (False, True, False),  # #3215 Q6: Bước 8, the requester must answer ⇒ no Due date
    (False, False, True), (True, False, False), (None, None, True)], ids=["requester", "plain", "monitor", "absent"])
def test_w1_02_writes_no_due_date_when_the_requester_must_answer(monitor_only, awaiting, due_written):
    w1, _ = _w1_02_step0()
    wf = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_02")
    transform = next(s for s in wf["definition"]["steps"] if s["id"] == "s02e_transform")
    wanted = ("monitor_only_on", "due_write")
    mini = {"id": "mini", "params": {"derivations": [d for d in transform["params"]["derivations"] if d["as"] in wanted]}}
    got = P.derive(mini, [{"monitor_only": monitor_only, "awaiting_requester": awaiting, "due_date": "2026-12-20"}])[0]
    assert (got["due_write"] != "") is due_written


# ── #3328 (AMS 17/12, FADS-54187): the mã đơn read from the requester's pictures is compared with the description ──
IMG_OTHER = "314381048821772182139999"
A8_ACTION = ("Nhờ anh/chị check lại thông tin báo lỗi đang không khớp với thông tin check được trên hệ thống. "
             "Nếu vẫn tiếp tục có nhu cầu kiểm tra, Anh/Chị vui lòng update lại mô tả lỗi/ upload lại hình ảnh "
             "đính kèm cho chính xác ạ.")


def _images(pack: dict, attachments: list[dict]) -> list[dict]:
    row = {"handoff_from": "wf_ams_w1_01", "monitor_email": "mon@mock.example", "ticket_attachments": attachments}
    return P.derive(P.steps(pack)["s00b_media_check"], [row])[0]["image_items"]


def _image_codes(pack: dict, texts: list | None) -> dict:
    ocr = None if texts is None else [None if t is None else {"document": {"text": t}} for t in texts]
    return P.derive(P.steps(pack)["s00m_image_codes"], [{"ocr": ocr, "ocr_report": None}])[0]


def test_only_the_requesters_readable_images_are_downloaded_up_to_ten(pack):
    atts = [{"id": "1", "filename": "Loi.PNG", "size": 1000}, {"id": "2", "filename": "b.jpeg", "size": 5},
            {"id": "3", "filename": "boltech-evidence-run_0123456789abcdef.png", "size": 5},
            {"id": "4", "filename": "clip.mp4", "size": 9}, {"id": "5", "filename": "to.png", "size": 3_000_001},
            {"id": "6", "filename": "anh.heic", "size": 9}]
    assert _images(pack, atts) == [{"id": "1", "filename": "Loi.PNG"}, {"id": "2", "filename": "b.jpeg"}]
    many = [{"id": str(i), "filename": f"{i}.png", "size": 1} for i in range(15)]
    assert len(_images(pack, many)) == 10


def test_the_order_codes_in_the_pictures_are_the_20_to_25_digit_runs_once_each(pack):
    got = _image_codes(pack, [f"Đơn {A}\nSĐT 0912345678", f"mã {IMG_OTHER} và {A}", "1" * 26, "2" * 19, None, ""])
    assert got["image_codes"] == [A, IMG_OTHER] and got["read_count"] == 4 and got["ocr"] is None
    assert _image_codes(pack, [None, None])["image_codes"] == [] and _image_codes(pack, [])["read_count"] == 0
    assert _image_codes(pack, None)["image_codes"] == []


def _scope(pack: dict, codes, **over) -> tuple:
    got = _gate(pack, over.pop("count", 1), over.pop("has_media", True), image_codes=codes, **over)
    return got["gate"], got["go"]


@pytest.mark.parametrize(("codes", "gate"), [
    ([IMG_OTHER], "A8"), ([IMG_OTHER, "314381048821772182138888"], "A8"),
    ([A], ""), ([IMG_OTHER, A], ""), ([], ""), (None, "")], ids=[
    "another code", "two other codes", "same code", "same among others", "0 code read", "no read"])
def test_a_picture_with_another_order_code_stops_at_a8_and_a_picture_without_one_never_does(pack, codes, gate):
    assert _scope(pack, codes) == (gate, 0 if gate else 1)


def test_a8_comes_after_the_older_gates(pack):
    assert _scope(pack, [IMG_OTHER], has_monitor=0, monitor="") == ("A2", 0)
    assert _scope(pack, [IMG_OTHER], count=2) == ("A5", 0)
    assert _scope(pack, [IMG_OTHER], count=0) == ("A4", 0)
    assert _scope(pack, [IMG_OTHER], typed_invalid=1, from_w1=0) == ("A3m", 0)


def test_a8_asks_the_requester_with_the_ams_sentence_and_changes_nothing_on_the_ticket(pack):
    pl = P.Pipeline(copy.deepcopy(pack))
    got = pl.pick([{**d, "code": ""} for d in pl.decide([{"code": "", "verdict": "A8"}])], order_code=A)
    assert (got["final"], got["route"], got["greeting"], got["handoff_pl"], got["team"]) == (
        "ticket_image_order_mismatch", "requester", True, "", "")
    assert got["reply_action"] == A8_ACTION
    assert A in got["reason"] and A in got["reply_cause"] and A in got["reply_result"]
    assert "{" not in got["reply_result"] + got["reply_cause"] + got["reason"]


def test_the_picture_steps_run_only_when_there_is_something_to_compare_and_never_fail_the_run(pack):
    st = P.steps(pack)
    base = ("s00b_media_check.rows_derived.0.has_monitor == 1 and s00c_order_code.rows_derived.0.ready == 1 "
            "and s00b_media_check.rows_derived.0.image_count > 0")
    for sid in ("s00j_get_attachment", "s00k_image_ocr", "s00m_image_codes"):
        assert st[sid]["guard"].startswith(base), sid
    assert st["s00j_get_attachment"]["for_each"]["over"] == "${s00b_media_check.rows_derived.0.image_items}"
    assert st["s00k_image_ocr"]["for_each"]["over"] == "${s00j_get_attachment.items}"
    for sid in ("s00j_get_attachment", "s00k_image_ocr"):
        assert st[sid]["for_each"]["on_item_error"] == "continue" and st[sid]["for_each"]["max_items"] == 10, sid
    assert st["s00m_image_codes"]["inputs"]["rows"][0]["ocr"] == "${s00k_image_ocr.items?}"
    assert st["s00e_scope"]["inputs"]["rows"][0]["image_codes"] == "${s00m_image_codes.rows_derived.0.image_codes?}"
    assert "s00m_image_codes" in st["s00e_scope"]["depends_on"]


def _sub(step: dict, name: str, old: str, new: str) -> None:
    d = next(x for x in step["params"]["derivations"] if x["as"] == name)
    assert old in d["expr"], (name, old)
    d["expr"] = d["expr"].replace(old, new)


A8_MUTANTS = {
    "no mismatch": lambda s: _sub(s, "image_mismatch", "1 if", "0 if"),
    "any code blocks": lambda s: _sub(s, "image_mismatch", "not in", "in"),
    "0 codes block": lambda s: _sub(s, "image_mismatch", "len(col['image_codes'] or []) > 0 and ", ""),
    "gate ignores it": lambda s: _sub(s, "gate", "'A8' if col['image_mismatch'] == 1", "'A7' if False"),
}


@pytest.mark.parametrize("label", A8_MUTANTS)
def test_each_a8_mutation_is_caught(pack, label):
    broken = copy.deepcopy(pack)
    A8_MUTANTS[label](P.steps(broken)["s00e_scope"])
    cases = ([IMG_OTHER], [A], [], None)
    assert [_scope(broken, c) for c in cases] != [_scope(pack, c) for c in cases], label


# ── #3340 (AMS FADS-54218): A9 — a readable picture must show the mRSA «hủy hợp đồng … thất bại» error ───────────────
# Texts are what the sample pictures say (docs/INC-09-1-anh-rsa: the mRSA return screen and a web RSA order page).
MRSA_TEXT = ("09:57 Hủy hợp đồng boltech thất bại : Hủy hợp đồng thất bại từ nhà cung cấp. Tiền mặt Chuyển khoản "
             "Biên bản trả hàng Xem trước Nhân viên trả hàng 10488 - NV Cua Hang Tiền trả khách 0đ Hoàn tất")
RSA_TEXT = (f"Trang chủ / Quản lý đơn hàng / Chi tiết đơn hàng {A} Hoàn tất Tiến trình đơn hàng Giao hàng thành công "
            "iPhone 17 256GB Xanh Mist Bảo hành rơi vỡ Bolttech cho iPhone 15.000.001 - 25.000.000 6 tháng 1 Gói")
OCR_SERVICE_FAILED = {"status": "failed", "error": "ocr_service_failed:timeout"}
OCR_NO_TEXT = {"status": "failed", "error": "image_no_text"}
OCR_BAD = {"status": "failed", "error": "image_bad"}


def _a9(pack: dict, texts: list | None, report=None, **over) -> tuple:
    """s00m (real ops on the pack) → s00e (real ops): the gate for the pictures the run read."""
    ocr = None if texts is None else [None if t is None else {"document": {"text": t}} for t in texts]
    m = P.derive(P.steps(pack)["s00m_image_codes"], [{"ocr": ocr, "ocr_report": report}])[0]
    got = _gate(pack, over.pop("count", 1), over.pop("has_media", True), image_codes=m["image_codes"],
                readable_count=m["readable_count"], error_image_found=m["error_image_found"], **over)
    return got["gate"], got["go"]


@pytest.mark.parametrize(("texts", "report", "gate"), [
    ([MRSA_TEXT, RSA_TEXT], None, ""),                              # mRSA error + web RSA ⇒ goes on
    ([RSA_TEXT, MRSA_TEXT], None, ""),
    ([MRSA_TEXT], None, ""),
    ([RSA_TEXT], None, "A9"),                                       # only the web RSA picture
    ([RSA_TEXT, RSA_TEXT.replace("Hoàn tất", "Đã hủy")], None, "A9"),
    ([""], [OCR_NO_TEXT], "A9"),                                    # downloaded, OCR read nothing
    ([None, None], [OCR_NO_TEXT, OCR_NO_TEXT], "A9"),
    ([None], [OCR_BAD], "A9"),                                      # a corrupt picture
    ([RSA_TEXT, None], [None, OCR_NO_TEXT], "A9"),
    ([], None, ""),                                                 # nothing downloaded / no picture
    ([None, None], None, ""),                                       # jira-files failed for every picture
    ([None, None], [{"status": "skipped"}, {"status": "skipped"}], ""),   # too big / cut: s00k skipped them
    (None, None, ""),                                               # s00m skipped
    ([None, None], [OCR_SERVICE_FAILED, OCR_SERVICE_FAILED], ""),   # the OCR service was down
    ([None], [{"status": "failed", "error": "read_ref: storage unreachable"}], ""),   # any other infra failure
    ([RSA_TEXT, None], [None, OCR_SERVICE_FAILED], "A9"),           # one picture was read
    ([MRSA_TEXT, None], None, ""),
    ([RSA_TEXT, None], None, "A9"),                                 # one failed download, the other read
], ids=["mrsa+rsa", "rsa+mrsa", "mrsa only", "rsa only", "rsa x2", "empty ocr", "two empty", "bad image",
        "read+empty", "no download", "all failed", "skipped", "s00m skipped", "ocr down", "infra failure",
        "read+ocr down", "mrsa+failed", "rsa+failed"])
def test_a9_stops_only_when_a_readable_picture_exists_and_none_shows_the_cancel_error(pack, texts, report, gate):
    assert _a9(pack, texts, report) == (gate, 0 if gate else 1)


@pytest.mark.parametrize(("text", "found"), [
    (MRSA_TEXT, 1), ("HỦY HỢP ĐỒNG BOLTECH THẤT BẠI", 1), ("Huy hop dong that bai", 1),
    ("Hủy hợp đồng\nBoltech", 1), ("hủy hợp đồng bolttech", 1),       # OCR may drop «thất bại»: the vendor name stands in
    (RSA_TEXT, 0), ("Hợp đồng bảo hành Bolttech: Hoàn tất", 0), ("Hủy đơn hàng thất bại", 0), ("Hủy hợp đồng", 0),
    ("Giao hàng thất bại", 0), ("", 0)])
def test_the_error_keywords_match_the_cancel_screen_and_not_the_order_page(pack, text, found):
    got = P.derive(P.steps(pack)["s00m_image_codes"], [{"ocr": [{"document": {"text": text}}],
                                                        "ocr_report": None}])[0]
    assert got["error_image_found"] == found and got["readable_count"] == 1


def test_a9_comes_after_a8_and_the_older_gates(pack):
    assert _a9(pack, [RSA_TEXT.replace(A, IMG_OTHER)]) == ("A8", 0)                # a picture of ANOTHER order wins
    assert _a9(pack, [RSA_TEXT]) == ("A9", 0)
    assert _a9(pack, [RSA_TEXT], has_monitor=0, monitor="") == ("A2", 0)
    assert _a9(pack, [RSA_TEXT], count=2) == ("A5", 0)
    assert _a9(pack, [RSA_TEXT], count=0) == ("A4", 0)
    assert _a9(pack, [RSA_TEXT], typed_invalid=1, from_w1=0) == ("A3m", 0)
    assert _a9(pack, [MRSA_TEXT.replace("boltech", f"boltech {IMG_OTHER}")]) == ("A8", 0)   # error shown, wrong order


def test_no_picture_at_all_still_asks_for_media_with_a7_not_a9(pack):
    assert _a9(pack, [], has_media=False) == ("A7", 0)
    assert _a9(pack, [], has_media=True) == ("", 1)                                     # e.g. a clip only


def test_a9_asks_the_requester_for_the_mrsa_error_picture_and_changes_nothing_on_the_ticket(pack):
    pl = P.Pipeline(copy.deepcopy(pack))
    got = pl.pick([{**d, "code": ""} for d in pl.decide([{"code": "", "verdict": "A9"}])], order_code=A)
    assert (got["final"], got["route"], got["greeting"], got["handoff_pl"], got["team"]) == (
        "ticket_missing_error_image", "requester", True, "", "")
    assert got["reply_action"].startswith("Nhờ anh/chị cung cấp thêm giúp hình ảnh/video thao tác")
    assert "mRSA báo lỗi hủy hợp đồng" in got["reply_action"] and "AMS" not in got["reply_action"]
    assert A in got["reply_result"] and "{" not in got["reply_result"] + got["reply_cause"] + got["reason"]


def test_a9_reads_what_the_picture_steps_produce(pack):
    st = P.steps(pack)
    row = st["s00m_image_codes"]["inputs"]["rows"][0]
    assert row["ocr"] == "${s00k_image_ocr.items?}" and row["ocr_report"] == "${s00k_image_ocr.report?}"
    row = st["s00e_scope"]["inputs"]["rows"][0]
    assert row["readable_count"] == "${s00m_image_codes.rows_derived.0.readable_count?}"
    assert row["error_image_found"] == "${s00m_image_codes.rows_derived.0.error_image_found?}"


A9_MUTANTS = {
    "no A9": (lambda s: _sub(s, "gate", "('A9' if col['error_image_missing'] == 1 else ", "(''  if False else "), "s00e_scope"),
    "always missing": (lambda s: _sub(s, "error_image_missing", "== 0", "== 5"), "s00e_scope"),
    "no readable check": (lambda s: _sub(s, "error_image_missing", "(col['readable_count'] or 0) > 0 and ", ""),
                          "s00e_scope"),
    "any text is the error": (lambda s: _sub(s, "error_image_found", "regex_match(t, 'huy hop dong') and ", ""),
                              "s00m_image_codes"),
    "needs both words": (lambda s: _sub(s, "error_image_found", "(regex_match(t, 'that bai') or regex_match(t, 'bolt?tech'))",
                                        "regex_match(t, 'that bai') and regex_match(t, 'bolt?tech')"), "s00m_image_codes"),
    "infra failure counts": (lambda s: _sub(s, "readable_count", "(image_no_text|image_bad)", ".*"), "s00m_image_codes"),
    "no-text pictures do not count": (lambda s: _sub(s, "readable_count", "len([r for r in", "0 * len([r for r in"),
                                      "s00m_image_codes"),
}
A9_CASES = [([MRSA_TEXT, RSA_TEXT], None), ([RSA_TEXT], None), ([""], [OCR_NO_TEXT]), ([None], [OCR_BAD]),
            ([], None), ([None], None), ([None], [{"status": "skipped"}]), ([None], [OCR_SERVICE_FAILED]),
            ([None], [{"status": "failed", "error": "read_ref: storage unreachable"}]),
            ([RSA_TEXT.replace("Bolttech", "")], None), (["Hủy hợp đồng thất bại"], None), (["Hủy hợp đồng Boltech"], None)]


@pytest.mark.parametrize("label", A9_MUTANTS)
def test_each_a9_mutation_is_caught(pack, label):
    fix, sid = A9_MUTANTS[label]
    broken = copy.deepcopy(pack)
    fix(P.steps(broken)[sid])
    assert [_a9(broken, *c) for c in A9_CASES] != [_a9(pack, *c) for c in A9_CASES], label
