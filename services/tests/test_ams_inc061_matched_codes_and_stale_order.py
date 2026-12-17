"""TADS-69078 + TADS-69076 (chị Ngân, 2026-12-17): comment chuyển dự án của INC-06.1.

TADS-69078 — câu cuối «Đơn hiện đã khớp: nhờ team kiểm tra thêm nguyên nhân lệch…» không
nói đơn nào, trong khi bảng có nhiều đơn. Nay câu đó nêu mã đơn: một đơn «Đơn <mã> hiện đã
khớp: …», nhiều đơn «Các đơn <mã>, <mã> hiện đã khớp: …».

TADS-69076 — BU bỏ mã đơn trên Description và đưa mã khác ở bình luận kèm ảnh. W1-01 nhận
đúng mã mới (`s03o_order_pick`), nhưng lượt chuyển use case vẫn truyền `order_code` thẳng từ
`s02_detect`, tức mã của Description; INC-06.1 lại tự quét tiêu đề / mô tả / bình luận ⇒ CẢ
HAI mã vào bảng, kể cả đơn sai (không có ảnh cổng nào của nó). Nay:

  * W1-01 `s03o_order_pick` xuất `handoff_order_code` = mã đã thay nếu có, không thì đúng giá
    trị cũ của `s02_detect`; `s07c_action` truyền nó qua `order_code`. KHÔNG thêm khoá bàn
    giao mới: mọi workflow đích phải khai báo đủ input của lượt bàn giao;
  * INC-06.1 `s00b_ticket_facts`: mã được truyền sang là mã 23 số mà KHÔNG có trên Description
    (trong khi Description CÓ mã khác) ⇒ chỉ kiểm đúng mã đó. Còn lại quét như cũ.

Offline, no DB.
"""
import json
from pathlib import Path

from services.runtime.specs.expr_engine import evaluate

PACKS = Path("services/runtime/workforce_seed/packs")
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
FRAG = PACKS / "authoring/fragments/wf_ams_inc_06_1.json"

DESC_CODE = "80006924811796617440188"   # mã sai trên Description (TADS-69076)
NEW_CODE = "80006130321795590616525"    # mã BU bổ sung ở bình luận, có trong ảnh
OTHER = "80006729301796176606344"


def _pack(p):
    return json.loads(p.read_text("utf-8"))


def _wf(p, wf_id):
    return next(w for w in _pack(p)["workflows"] if w.get("id") == wf_id)


def _steps(p, wf_id):
    return {s["id"]: s for s in _wf(p, wf_id)["definition"]["steps"]}


# ---------------------------------------------------------------- TADS-69078


def _ticket_text(rows, ranked=None, facts=None, has_pl=1, n_dropped=0):
    """Chạy các derivation của s03c_ticket_text cần cho câu «… hiện đã khớp»."""
    st = _steps(W2, "wf_ams_inc_06_1")["s03c_ticket_text"]
    exprs = {d["as"]: d["expr"] for d in st["params"]["derivations"]}
    col = {"rows": rows, "ranked": rows if ranked is None else ranked,
           "facts": facts or [], "has_pl": has_pl, "n_dropped": n_dropped}
    for name in ("n_mismatch", "n_match", "match_rows", "match_codes", "match_sentence"):
        col[name] = evaluate(exprs[name], {"col": col})
    return col


def _row(code, check_id):
    return {"order_code": code, "check_id": check_id}


def test_one_matched_order_is_named_in_the_closing_sentence():
    col = _ticket_text([_row(OTHER, "carrier_mismatch"), _row(NEW_CODE, "carrier_match")])
    assert col["match_codes"] == [NEW_CODE]
    assert col["match_sentence"] == (
        f"Đơn {NEW_CODE} hiện đã khớp: nhờ team kiểm tra thêm nguyên nhân lệch "
        "tại thời điểm người báo ghi nhận.")


def test_several_matched_orders_are_listed():
    col = _ticket_text([_row(OTHER, "carrier_mismatch"), _row(NEW_CODE, "carrier_match"),
                        _row(DESC_CODE, "carrier_match")])
    assert col["match_sentence"] == (
        f"Các đơn {NEW_CODE}, {DESC_CODE} hiện đã khớp: nhờ team kiểm tra thêm nguyên nhân "
        "lệch tại thời điểm người báo ghi nhận.")


def test_no_matched_order_keeps_the_sentence_away():
    assert _ticket_text([_row(OTHER, "carrier_mismatch")])["match_sentence"] == ""


def test_every_order_matched_keeps_the_sentence_away_the_rows_already_say_it():
    assert _ticket_text([_row(NEW_CODE, "carrier_match")])["match_sentence"] == ""


def test_the_sentence_is_only_for_a_hand_over():
    assert _ticket_text([_row(OTHER, "carrier_mismatch"), _row(NEW_CODE, "carrier_match")],
                        has_pl=0)["match_sentence"] == ""


def test_the_note_uses_the_sentence_instead_of_the_old_fixed_text():
    for p, wf_id in ((W2, "wf_ams_inc_06_1"),):
        st = _steps(p, wf_id)["s03c_ticket_text"]
        note = next(d for d in st["params"]["derivations"] if d["as"] == "ticket_note")["expr"]
        assert "col['match_sentence']" in note
        assert "Đơn hiện đã khớp" not in note


# ---------------------------------------------------------------- TADS-69076


def _pick(description, comments, image_texts, use_case="INC-06.1", detect=DESC_CODE):
    st = _steps(W1, "wf_ams_w1_01")["s03o_order_pick"]
    col = {"use_case": use_case, "description": description, "comments": comments,
           "image_texts": [{"text": t} for t in image_texts], "excluded_indexes": "",
           "carrier_ok_in": "", "carrier_all_in": "1", "order_code_in": DESC_CODE,
           "order_code_detect": detect}
    for de in st["params"]["derivations"]:
        col[de["as"]] = evaluate(de["expr"], {"col": col})
    return col


def test_w1_01_hands_over_the_code_that_replaced_the_description_one():
    col = _pick(f"nhờ kiểm tra đơn sau: {DESC_CODE}",
                [{"body": NEW_CODE}], [f"chi tiet don hang {NEW_CODE} da huy"])
    assert col["code_replaced"] == NEW_CODE
    assert col["handoff_order_code"] == NEW_CODE


def test_without_a_replacement_the_value_of_s02_detect_is_handed_over_unchanged():
    col = _pick(f"nhờ kiểm tra đơn sau: {DESC_CODE}", [], [f"don hang {DESC_CODE}"])
    assert col["code_replaced"] == ""
    assert col["handoff_order_code"] == DESC_CODE


def test_the_detect_value_is_handed_over_byte_for_byte():
    """5 workflow đích khai báo order_code BẮT BUỘC (INC-01.1, 05.1, 10.1, 15.2, 16.1):
    chuỗi rỗng phải đi tiếp là chuỗi rỗng, null phải đi tiếp là null."""
    for detect in ("", None, "SO-123", "  80006924811796617440188  "):
        assert _pick("không có mã", [], [], detect=detect)["handoff_order_code"] == detect \
            or (detect is None and _pick("không có mã", [], [],
                                         detect=detect)["handoff_order_code"] is None)


def test_every_hand_over_target_declares_order_code():
    w1 = _pack(W1)
    st = next(s for w in w1["workflows"] if w["id"] == "wf_ams_w1_01"
              for s in w["definition"]["steps"] if s["id"] == "s07c_action")
    found = {w["id"]: w for p in (w1, _pack(W2)) for w in p["workflows"]}
    for t in st["params"]["allowed_targets"]:
        if t in found:
            assert "order_code" in {i["name"] for i in found[t]["definition"]["inputs"]}, t


def test_another_use_case_hands_over_exactly_what_s02_detect_found():
    col = _pick(f"đơn {DESC_CODE}", [{"body": NEW_CODE}], [f"don hang {NEW_CODE}"],
                use_case="SR-23.3", detect="SO-123")
    assert col["handoff_order_code"] == "SO-123"


def test_the_hand_over_reads_the_step_and_adds_no_new_input_key():
    w1 = _pack(W1)
    st = next(s for w in w1["workflows"] if w["id"] == "wf_ams_w1_01"
              for s in w["definition"]["steps"] if s["id"] == "s07c_action")
    assert st["params"]["handoff_inputs"]["order_code"] == \
        "${s03o_order_pick.rows_derived.0.handoff_order_code?}"
    assert "order_codes" not in st["params"]["handoff_inputs"]
    assert "s03o_order_pick" in st["depends_on"]
    # mọi workflow đích phải khai báo đủ input của lượt bàn giao
    sent = set(st["params"]["handoff_inputs"])
    packs = [w1] + [_pack(W2)]
    for target in st["params"]["allowed_targets"]:
        wf = next((w for p in packs for w in p["workflows"] if w["id"] == target), None)
        if wf is not None:
            assert sent <= {i["name"] for i in wf["definition"]["inputs"]}, target


def _orders(description, comments, order_code="", order_codes_in=None, excluded=""):
    st = _steps(W2, "wf_ams_inc_06_1")["s00b_ticket_facts"]
    exprs = {d["as"]: d["expr"] for d in st["params"]["derivations"]}
    col = {"summary": "[AI TEST] Lệch trạng thái giao hàng", "description": description,
           "comments": comments, "excluded_indexes": excluded, "order_code": order_code,
           "order_codes_in": order_codes_in, "max_orders": 10}
    for name in ("raw", "desc_codes", "input_code", "human_codes", "desc_superseded",
                 "scanned_codes", "all_codes", "unique_codes", "order_codes"):
        col[name] = evaluate(exprs[name], {"col": col})
    return col


def test_the_wrong_order_of_tads_69076_no_longer_reaches_the_table():
    got = _orders(f"nhờ kiểm tra đơn sau: {DESC_CODE}", [{"body": NEW_CODE}],
                  order_code=NEW_CODE)
    assert got["desc_superseded"] == 1
    assert got["order_codes"] == [NEW_CODE]


def test_two_orders_on_the_description_are_both_still_checked():
    """TADS-69078: hai đơn cùng trên Description — mã truyền sang là một trong hai."""
    got = _orders(f" - {OTHER} (Xanh SM)\r\n - {NEW_CODE} (Ahamove)", [], order_code=OTHER)
    assert got["desc_superseded"] == 0
    assert got["order_codes"] == [OTHER, NEW_CODE]


def test_a_description_without_any_code_is_read_as_before():
    """#3163 / TADS-68904: mô tả không có mã, BU bổ sung ở bình luận."""
    got = _orders("nhờ kiểm tra đơn sau:\r\n - \r\n", [{"body": NEW_CODE}], order_code=NEW_CODE)
    assert got["desc_superseded"] == 0
    assert got["order_codes"] == [NEW_CODE]


def test_nothing_handed_over_is_read_as_before():
    got = _orders(f"đơn {OTHER}", [], order_code="")
    assert (got["desc_superseded"], got["order_codes"]) == (0, [OTHER])


def test_a_value_that_is_not_a_long_chau_code_never_supersedes():
    got = _orders(f"đơn {OTHER}", [], order_code="SO-123")
    assert (got["desc_superseded"], got["order_codes"]) == (0, [OTHER])


def test_a_code_no_human_comment_ever_gave_never_supersedes():
    """Chốt chặn: chỉ mã BU ĐƯA Ở BÌNH LUẬN mới được thay mã Description — mã s02_detect
    nhặt ở chỗ khác (tiêu đề, bình luận của bot) không làm rụng đơn trên Description."""
    got = _orders(f"đơn {OTHER}", [], order_code=NEW_CODE)
    assert got["desc_superseded"] == 0
    assert set(got["order_codes"]) == {OTHER, NEW_CODE}


def test_a_code_only_the_bot_said_never_supersedes():
    bot = {"body": f"||Đơn||Kết quả||\n|{NEW_CODE}|Khớp|"}
    got = _orders(f"đơn {OTHER}", [bot], order_code=NEW_CODE, excluded="0")
    assert got["desc_superseded"] == 0


def test_superseding_drops_only_the_description_codes_not_the_other_new_ones():
    """BU đưa hai mã mới trong bình luận: bỏ mã sai trên Description, GIỮ cả hai mã mới."""
    second = "80006729301796176606399"
    got = _orders(f"nhờ kiểm tra đơn sau: {DESC_CODE}",
                  [{"body": f"{NEW_CODE} và {second}"}], order_code=NEW_CODE)
    assert got["desc_superseded"] == 1
    assert got["order_codes"] == [NEW_CODE, second]
    assert DESC_CODE not in got["order_codes"]


def test_superseding_never_adds_a_code_the_old_scan_would_not_have_found():
    got = _orders(f"nhờ kiểm tra đơn sau: {DESC_CODE}", [{"body": NEW_CODE}],
                  order_code=NEW_CODE)
    assert set(got["order_codes"]) <= set(got["scanned_codes"])


def test_the_fragment_and_the_pack_say_the_same_thing():
    frag = json.loads(FRAG.read_text("utf-8"))["workflow"]
    pack_wf = _wf(W2, "wf_ams_inc_06_1")
    assert frag["version"] == pack_wf["version"] == "2.12.0"
    for sid in ("s00b_ticket_facts", "s03c_ticket_text"):
        a = next(s for s in frag["definition"]["steps"] if s["id"] == sid)
        b = next(s for s in pack_wf["definition"]["steps"] if s["id"] == sid)
        assert a["params"]["derivations"] == b["params"]["derivations"]


def test_versions_pinned():
    assert _wf(W1, "wf_ams_w1_01")["version"] == "1.168.0"
    assert json.loads((PACKS / "authoring/ams-w1-ticket-coordination.json")
                      .read_text("utf-8"))["workflows"]["wf_ams_w1_01"]["version"] == "1.168.0"
    assert _pack(W2)["pack_version"] == "0.7.97"
