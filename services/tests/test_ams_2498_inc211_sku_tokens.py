"""#2498 + #2496 (INC-21.1) — a product code that is not an 8-digit SKU is named, never dropped; the
note for the project team is result + reason, the requester reply is unchanged.

Reproduced on CI: ``run_6f4118b8feac43f7`` (FADS-52661, INC-21.1 1.6.7): run input ``sku`` =
«00030-037672 00001002» → ``s00c_ticket_fields.skus`` = ['00001002'], ``missing`` = [] — the SKU
pattern skips «00030-037672», and neither the comment nor the reply named it. E2E FADS-52638
(``run_081e205ec9784e01``): the project-team comment carried the requester reply «[8a] … Nhờ anh/chị
bổ sung …» (``ticket_line`` = ``reply_line``, #2472).

Pinned (red when reverted):
  * s00c: every token of the typed ``sku`` / ``skus`` — else of the ticket's product-code label line
    (mã sản phẩm / mã SP / MSP / SKU, on the folded text) — that is a code (digits, joined by - or _)
    but not an 8-digit SKU is ``bad_codes``; the valid SKUs are still checked; a shop code, a
    warehouse code, a price or a date is never one;
  * s05f: one line «Mã … không phải mã sản phẩm 8 số, chưa kiểm.» in the note and the reply result, a
    request for the right code in the reply cause; no valid SKU ⇒ 8a «thiếu mã sản phẩm» as before;
  * s05d / s05f: the note line of every branch is the team line (no «nhờ», no reply sentence); the
    reply columns of every branch equal origin/ci's (frozen literals, no git ref needed).
  * review round 1: every typed piece (split on whitespace , ;) is checked or named — «a/b» of two SKUs
    is split; the label line goes on to the next line only when that line is all codes; a token read
    from ticket text needs a code shape (>= 5 chars or - / _) and is never phone- or IMEI-shaped, so a
    list marker, a count, a quantity, a phone or an IMEI is not named; a letter-led code (SP12345) is;
    a ticket whose only gap is the malformed code asks once; «chưa tra được» keeps its reason.
  * #2501 (E2E FADS-52661 ``run_50927dab4de24330``, 1.7.0: the run form pre-fills ``skus`` =
    ['00001002'] ⇒ the label line was not read ⇒ «00030-037672» dropped): the label line is read
    for malformed codes even when valid SKUs are typed (the SKUs checked stay the typed ones); in the
    code run after the label «a/b» of two SKUs is split, another «/» or «.» chunk with a 5-digit run
    that is not a price is named whole; a code read from the ticket is named as the user wrote it.

Offline: the shipped packs, the real ``derive_column`` / ``rule_table_decision`` ops, the real
``_resolve_value`` bindings of s00c and s05f.
"""
from __future__ import annotations

import copy
import functools
import json

import pytest

from services.tests import test_s3_w2_inc211 as inc21
from services.tests._golden_fake_engine import PACKS

W2 = "ams-w2-order-payment-investigation"
WF = "wf_ams_inc_21_1"
FADS_SUMMARY = "[AI TEST] Lỗi không in được boom giá sản phẩm - Nhiều sku không in hotsale"
FADS_DESC = "||Shop||31438||\r\n|MSP|00030-037672\r\n00001002|\r\n|Mô tả|Không in được bom cấu hình|"
BAD = "Mã 00030-037672 không phải mã sản phẩm 8 số, chưa kiểm."
#: origin/ci 1.6.7 (52c6958f) per branch of ``branch_rows``: (reply_line, reply_result,
#: reply_cause, handoff_pl, handoff_team) — frozen so no test needs a git ref.
CI_REPLIES = {'boom_shown': ('[8b] SKU 99000106 tại shop 99901 đang có boom BoomGia trên dữ liệu In Bom. '
                'Nhờ anh/chị chọn lý do in "Thường" (lý do "Thay đổi …" chỉ hiện sản phẩm có '
                'thay đổi từ 20:00 hôm trước), đúng loại boom và đúng shop.',
                'SKU 99000106: đã có boom trên màn In Bom.',
                'SKU 99000106: Dữ liệu In Bom của shop đã có đủ mẫu boom cần in; nhờ anh/chị '
                'chọn lý do in «Thường» (lý do «Thay đổi …» chỉ hiện sản phẩm có thay đổi từ '
                '20:00 hôm trước), đúng loại boom và đúng shop.',
                None,
                None),
 'lookup_failed': ('', '', '', None, None),
 'need_info': ('[8a] Ticket chưa đủ thông tin để kiểm tra: thiếu mã sản phẩm 99000106 không có '
               'trên PIM (nhờ kiểm lại mã). Nhờ anh/chị bổ sung mã shop, mã sản phẩm, loại '
               'boom và ảnh màn hình In Bom.',
               'SKU 99000106: chưa đủ thông tin để kiểm tra.',
               'SKU 99000106: Ticket còn thiếu thông tin cần để kiểm tra boom; nhờ anh/chị bổ '
               'sung mã shop, mã sản phẩm, loại in boom và ảnh màn hình In Bom.',
               None,
               None),
 'need_info_ticket': ('[8a] Ticket chưa đủ thông tin để kiểm tra: thiếu mã shop, ảnh/clip màn '
                      'hình In Bom. Nhờ anh/chị bổ sung mã shop, mã sản phẩm, loại boom và ảnh '
                      'màn hình In Bom.',
                      'SKU : chưa đủ thông tin để kiểm tra.',
                      'SKU : Ticket còn thiếu thông tin cần để kiểm tra boom; nhờ anh/chị bổ '
                      'sung mã shop, mã sản phẩm, loại in boom và ảnh màn hình In Bom.',
                      None,
                      None),
 'no_hotsale_promotion': ('[8] SKU 99000106 tại shop 99901 chưa có chương trình khuyến mãi '
                          'hotsale áp cho shop, nên màn In Bom không có boom hotsale. Đây là '
                          'thiết kế của hệ thống.',
                          'SKU 99000106: chưa có chương trình khuyến mãi hotsale áp cho shop.',
                          'SKU 99000106: Shop chưa có chương trình khuyến mãi hotsale áp cho '
                          'sản phẩm nên màn In Bom không có boom hotsale; đây là thiết kế của '
                          'hệ thống.',
                          None,
                          None),
 'no_masterdata': ('[8d] Ngành hàng 09 Máy cũ / loại hàng 100 Máy cũ - ĐTDĐ chưa có mẫu '
                   'BoomGia_Hotsale trong định nghĩa in boom. Nhờ anh/chị liên hệ ngành hàng '
                   'log CR để dự án bổ sung.',
                   'SKU 99000106: chưa có định nghĩa in boom cho ngành hàng / loại hàng của '
                   'sản phẩm.',
                   'SKU 99000106: Mẫu boom cần in chưa được định nghĩa cho sản phẩm này; nhờ '
                   'anh/chị liên hệ ngành hàng log CR để dự án bổ sung định nghĩa in boom cho '
                   'sản phẩm.',
                   None,
                   None),
 'no_stock': ('[8c] SKU 99000106 không có tồn ở kho 99901010 của shop 99901 (các kho có bản '
              'ghi: 99901010: 0 / 0), nên màn In Bom không hiện boom. Đây là thiết kế của hệ '
              'thống.',
              'SKU 99000106: không có tồn ở kho cần xét của shop.',
              'SKU 99000106: Sản phẩm không có tồn ở kho cần xét của shop nên màn In Bom không '
              'hiện boom; đây là thiết kế của hệ thống.',
              None,
              None),
 'not_in_boom_data': ('[5/6 Data] Chuyển Data: SKU 99000106 có tồn 1 ở kho 99901010 nhưng dữ '
                      'liệu boom của shop 99901 không có SKU, trong khi ngành hàng / loại hàng '
                      'đã định nghĩa mẫu BoomGia — nghi pipeline cập nhật danh sách boom '
                      '(update-boom-list-ict) chưa chạy hoặc lệch nguồn tồn giữa tồn kho ICT '
                      'và pipeline boom.',
                      '',
                      '',
                      'Data',
                      None),
 'price_not_positive': ('[5/6 Data] Chuyển Data: giá bán của SKU 99000106 là 0 đ (đổi giá lúc '
                        'chưa có) nên không có boom giá.',
                        '',
                        '',
                        'Data',
                        None),
 'print_config_suspect': ('[5/6 be-rsa] Chuyển be-rsa: SKU 99000106 có đủ mẫu boom (BoomGia, '
                          'typePrintBoomCode chưa có) mà requester báo in ra không có — nghi '
                          'cấu hình in PRINT_BOOM_TEMPLATE_CONFIG thiếu mã loại in của mẫu.',
                          '',
                          '',
                          'ICT1',
                          'be_rsa')}


@functools.lru_cache(maxsize=None)
def pack(stem: str = W2) -> dict:
    """The shipped pack (read once; callers never mutate it)."""
    return json.loads((PACKS / f"{stem}.json").read_text("utf-8"))


def steps(p: dict, wid: str = WF) -> dict[str, dict]:
    return {s["id"]: s for s in next(w for w in p["workflows"] if w["id"] == wid)["definition"]["steps"]}


def fields(p: dict, summary: str, description: str = "", **typed) -> dict:
    """s00r → s00b → s00c of pack ``p`` through their real bindings (typed = run inputs)."""
    from services.runtime.executor import _resolve_value
    from services.runtime.workforce_seed.data_flow import bind_tables
    from services.tests._ams_required_check import required_check

    st = steps(p)
    ticket = {"summary": summary, "description": description, "comments": [],
              "attachments": [{"filename": "loi.png", "mime_type": "image/png"}],
              "monitor_email": "monitor.mau21@mock.example"}
    vars_ = {"s00a_jira_get_issue": ticket, "s00r_required_agent_comments": {"rows": []}, **typed}
    w1 = next(t for t in pack("ams-w1-ticket-coordination")["tables"]
              if t["name"] == "ams_required_fields")["rows"]
    bound = bind_tables(st["s00r_required"]["inputs"], {"ams_required_fields": w1})
    req = required_check([_resolve_value(bound, vars_, fail_loud=True)["rows"][0]])[0]
    vars_["s00r_required"] = {"rows_derived": [req]}
    media = st["s00b_media_check"]
    vars_["s00b_media_check"] = {"rows_derived": [inc21._derive(
        media["params"], _resolve_value(media["inputs"], vars_, fail_loud=True)["rows"][0])]}
    c = st["s00c_ticket_fields"]
    return inc21._derive(c["params"], _resolve_value(c["inputs"], vars_, fail_loud=True)["rows"][0])


_ROWS: dict[int, dict[str, dict]] = {}


def branch_rows(p: dict) -> dict[str, dict]:
    """One s05c row per conclusion of pack ``p`` (its s03d facts, s05a rules, conclusions table),
    plus ``need_info_ticket`` (a ticket that misses a field: one row, no lookup). Cached per pack
    object (``pack`` returns one object per ref); a copy is returned."""
    if id(p) not in _ROWS:
        _ROWS[id(p)] = _branch_rows(p)
    return copy.deepcopy(_ROWS[id(p)])


def _branch_rows(p: dict) -> dict[str, dict]:
    st = steps(p)
    combos = inc21._combinations()
    ticket = dict(combos[0], ready=0, missing_text="mã shop, ảnh/clip màn hình In Bom", sku="")
    facts = inc21._derive_many(st["s03d_sku_facts"]["params"], combos + [ticket])
    rules = st["s05a_detect"]["params"]["rules"]
    got = inc21._decide(rules, [{f: r[f] for f in inc21.FLAGS} for r in facts])
    got[-1] = "need_info_ticket" if got[-1] == "need_info" else got[-1]
    table = {r["conclusion"]: r for r in next(t for t in p["tables"] if t["name"] == "ams_w2_conclusions")
             ["rows"] if r["use_case"] == "INC-21.1"}
    reasons = {r["id"]: r["reason"] for r in rules}
    picked: dict[str, dict] = {}
    for fact, cid in zip(facts, got):
        real = "need_info" if cid == "need_info_ticket" else cid
        if cid and cid not in picked:
            picked[cid] = {**fact, **table.get(real, {}), "check_id": real, "reason": reasons[real]}
    return picked


def render(p: dict, rows: list[dict], s00c: dict | None = None) -> tuple[list[dict], dict]:
    """s05d over ``rows`` (sorted as s05c sorts them), then s05f through its real bindings."""
    from services.runtime.executor import _resolve_value

    st = steps(p)
    lines = inc21._derive_many(st["s05d_sku_lines"]["params"], rows)
    vars_ = {"s05c_conclusion_order": {"rows_sorted": rows}, "s05d_sku_lines": {"rows_derived": lines},
             "s00c_ticket_fields": {"rows_derived": [s00c or {"shop": "99901", "source": "nhập khi chạy",
                                                              "bad_codes_text": "", "bad_only": 0}]},
             "s05e_evidence": {"report": {}}, "issue_key": "FADS-1", "run_id": "run_x", "pl": None}
    row = _resolve_value(st["s05f_ticket_text"]["inputs"], vars_, fail_loud=True)["rows"][0]
    return lines, inc21._derive(st["s05f_ticket_text"]["params"], row)


def notes(p: dict | None = None) -> list[tuple[str, str]]:
    """``[(branch, note)]``: one note per conclusion, plus every SKU of the combinations in one note."""
    p = p or pack()
    rows = branch_rows(p)
    out = [(f"INC-21.1 {cid}", render(p, [row])[1]["ticket_note"]) for cid, row in rows.items()]
    many = sorted((r for c, r in rows.items() if c != "need_info_ticket"),
                  key=lambda r: (r.get("priority") is None, r.get("priority") or 0))
    out.append(("INC-21.1 all SKUs", render(p, many)[1]["ticket_note"]))
    return out


# ── #2498: a product code that is not an 8-digit SKU ─────────────────────────────────────────

@pytest.mark.parametrize("typed", [{"sku": "00030-037672 00001002"},
                                   {"skus": ["00030-037672", "00001002"]}, {}],
                         ids=["typed-sku", "typed-skus", "ticket-msp-line"])
def test_fads_52661_checks_the_valid_sku_and_names_the_other_code(typed):
    got = fields(pack(), FADS_SUMMARY, FADS_DESC, **typed)
    assert (got["skus"], got["run_skus"], got["missing"]) == (["00001002"], ["00001002"], [])
    assert (got["bad_codes"], got["bad_codes_text"]) == (["00030-037672"], "00030-037672")
    row = dict(branch_rows(pack())["no_masterdata"], sku="00001002", shop="31438")
    lines, out = render(pack(), [row], got)
    note = out["ticket_note"].split("\n")
    assert note[0].startswith("Đã kiểm dữ liệu In Bom") and "shop 31438" in note[0]
    assert note[1:] == [lines[0]["team_line"], BAD]
    assert lines[0]["team_line"].startswith("SKU 00001002: ngành hàng ")
    assert out["reply_result"] == ("SKU 00001002: chưa có định nghĩa in boom cho ngành hàng / loại hàng của "
                                   "sản phẩm.\n" + BAD)
    assert out["reply_cause"].split("\n")[-1] == (
        "Mã 00030-037672 không phải mã sản phẩm 8 số nên chưa kiểm; nhờ anh/chị bổ sung đúng mã sản "
        "phẩm 8 số của sản phẩm lỗi.")


def test_a_ticket_with_only_a_malformed_code_stays_8a_and_names_it():
    got = fields(pack(), "Không in được boom giá", "Shop 31438 MSP: 00030-037672", )
    assert (got["skus"], got["missing"], got["bad_codes"]) == ([], ["mã sản phẩm (SKU)"], ["00030-037672"])
    row = dict(branch_rows(pack())["need_info_ticket"], missing_text="mã sản phẩm (SKU)",
               missing_reason="mã sản phẩm (SKU)")
    _lines, out = render(pack(), [row], got)
    assert out["ticket_note"].endswith("thiếu mã sản phẩm (SKU).\n" + BAD)
    assert out["reply_result"].endswith(BAD)
    assert out["reply_cause"] == ("Mã 00030-037672 không phải mã sản phẩm 8 số nên chưa kiểm; nhờ anh/chị "
                                  "bổ sung đúng mã sản phẩm 8 số của sản phẩm lỗi.")  # one request


@pytest.mark.parametrize(("description", "typed"), [
    ("||Shop||31438||\n|MSP|00001002|\nGiá 1.990.000đ, kho 31438010, ngày 12/11/2026", {}),
    ("||Shop||31438||\nMSP: 00001002 31438 1.990.000 12/11/2026 2026-11-12 31438010, 12-11-2026", {}),
    ("Shop 31438 nhiều sku không in hotsale, SKU 00001002, giá 0đ", {}),
    ("Shop 31438 SKU 00001002", {"sku": "31438"}),           # the shop typed in the SKU box
    ("Shop 31438", {"skus": ["00001002", "31438010"]}),       # a warehouse code is 8 digits
])
def test_a_shop_a_warehouse_a_price_or_a_date_is_never_a_malformed_code(description, typed):
    got = fields(pack(), "Không in được boom giá", description, **typed)
    assert got["bad_codes"] == [] and got["bad_codes_text"] == "", got
    assert "00001002" in got["skus"]


@pytest.mark.parametrize(("description", "skus"), [
    ("1. Shop: 31438\n2. MSP: 00001002\n3. Mô tả: không in được boom giá", ["00001002"]),  # list
    ("Shop 31438 boom giá nhiều sku 3 mã 00001002", ["00001002"]),                    # a count
    ("Shop 31438 boom giá SKU:\n00001002\n00001003\n\n12 shop bị lỗi", ["00001002", "00001003"]),
    ("Shop 31438 boom giá MSP 00001002 2 sản phẩm", ["00001002"]),                    # a quantity
    ("Shop 31438 boom giá MSP: 1. 00001002 2. 00001003", ["00001002", "00001003"]),   # numbered
    ("Shop 31438 boom giá MSP 00001002 0901234567", ["00001002"]),                    # a phone
    ("Shop 31438 boom giá MSP 00001002 356789012345678", ["00001002"]),               # an IMEI
])
def test_a_list_marker_a_count_a_phone_or_an_imei_is_never_a_malformed_code(description, skus):
    got = fields(pack(), "Không in được boom giá", description)
    assert (got["skus"], got["bad_codes"]) == (skus, []), got["label_tokens"]


@pytest.mark.parametrize(("description", "typed", "skus", "bad"), [
    ("|Shop|31438|\n|MSP 2|00030-037672|", {}, [], ["00030-037672"]),   # a digit in the label cell
    ("Shop 31438 boom giá MSP: SP12345 00001002", {}, ["00001002"], ["SP12345"]),  # as typed (#2501)
    ("Shop 31438 boom giá", {"sku": "00030/037672"}, [], ["00030/037672"]),
    ("Shop 31438 boom giá", {"sku": "00030.037672"}, [], ["00030.037672"]),
    ("Shop 31438 boom giá", {"sku": "SP12345 00001002"}, ["00001002"], ["SP12345"]),
    ("Shop 31438 boom giá", {"sku": "00001002/00001003"}, ["00001002", "00001003"], []),  # two SKUs
    ("Shop 31438 boom giá", {"sku": "00001002/123"}, [], ["00001002/123"]),
])
def test_every_typed_piece_and_a_letter_led_label_code_is_checked_or_named(description, typed, skus,
                                                                          bad):
    got = fields(pack(), "Không in được boom giá", description, **typed)
    assert (got["skus"], got["bad_codes"]) == (skus, bad)


# ── #2501: the label line is read even with typed / pre-filled SKUs; a/b, dotted, original case ─

def test_fads_52661_prefilled_skus_still_name_the_malformed_label_code():
    got = fields(pack(), FADS_SUMMARY, FADS_DESC, skus=["00001002"])  # the run form's pre-fill
    assert (got["skus"], got["run_skus"], got["missing"]) == (["00001002"], ["00001002"], [])
    assert (got["bad_codes"], got["bad_codes_text"], got["bad_only"]) == (["00030-037672"], "00030-037672", 0)


@pytest.mark.parametrize(("description", "typed", "skus", "bad"), [
    ("Shop 31438 boom giá MSP: 00001002/00001003", {}, ["00001002", "00001003"], []),
    ("Shop 31438 boom giá MSP: 00001002/0003-0376", {}, [], ["00001002/0003-0376"]),
    ("Shop 31438 boom giá MSP: 00030.037672 00001002", {}, ["00001002"], ["00030.037672"]),
    ("Shop 31438 boom giá MSP: 00030.037672 00001002", {"skus": ["00001002"]}, ["00001002"],
     ["00030.037672"]),
    ("Shop 31438 boom giá MSP: SP12345 00001002", {"skus": ["00001002"]}, ["00001002"], ["SP12345"]),
    ("Shop 31438 boom giá MSP: SP12345", {"sku": "sp12345"}, [], ["sp12345"]),   # one name, typed first
    ("Shop 31438 boom giá MSP: 00001002 giá 1.990.000 1.990.000đ 12/11/2026", {"skus": ["00001002"]},
     ["00001002"], []),
])
def test_a_slash_a_dotted_or_a_letter_led_label_code_is_split_or_named_as_written(description, typed,
                                                                                 skus, bad):
    got = fields(pack(), "Không in được boom giá", description, **typed)
    assert (got["skus"], got["bad_codes"]) == (skus, bad), got["label_tokens"]


def test_the_patterns_are_step_data_and_fit_the_regex_bound():
    ders = {d["as"]: d["expr"] for d in steps(pack())["s00c_ticket_fields"]["params"]["derivations"]}
    for name in ("code_token", "code_label"):
        assert len(eval(ders[name])) <= 200  # noqa: S307 — a string literal of the pack
    assert "col['sku_pattern']" in ders["bad_all"] and "col['shop']" in ders["bad_all"]
    assert "typed_tokens" not in ders and "col['typed_pieces']" in ders["typed_all"]


# ── #2496: the note line is for the project team; the reply does not change ──────────────────

def test_every_branch_note_line_is_the_team_line_and_never_the_reply():
    rows = branch_rows(pack())
    assert {"need_info", "need_info_ticket", "boom_shown", "no_stock", "no_masterdata",
            "no_hotsale_promotion", "not_in_boom_data", "price_not_positive", "print_config_suspect",
            "lookup_failed"} <= set(rows)
    for cid, row in rows.items():
        lines, out = render(pack(), [row])
        line = lines[0]
        assert line["ticket_line"] == line["team_line"] != "", cid
        assert out["ticket_note"].split("\n")[1] == line["team_line"], cid
        assert "nhờ" not in line["team_line"].lower() and not line["team_line"].startswith("["), cid
        if line["reply"]:
            assert line["team_line"] != line["reply"] or "Nhờ" not in line["reply"], cid


@pytest.mark.parametrize("cid", sorted(CI_REPLIES))
def test_the_reply_of_every_branch_is_unchanged_from_ci(cid):
    lines, out = render(pack(), [branch_rows(pack())[cid]])
    got = (lines[0]["reply_line"], out["reply_result"], out["reply_cause"], out["handoff_pl"],
           out["handoff_team"])
    assert got == CI_REPLIES[cid]


def test_a_pim_need_info_line_and_a_failed_lookup_line_keep_their_reason():
    rows = branch_rows(pack())
    lines, _out = render(pack(), [rows["need_info"]])
    assert lines[0]["team_line"] == ("Ticket chưa đủ thông tin để kiểm tra: mã sản phẩm 99000106 không "
                                     "có trên PIM.")
    lines, _out = render(pack(), [rows["lookup_failed"]])
    assert lines[0]["team_line"] == ("SKU 99000106: chưa tra được dữ liệu lúc chạy (Bảng tra cứu định "
                                     "nghĩa in boom (ams_boom_masterdata) đang rỗng) nên chưa kết luận "
                                     "SKU này.")


def test_two_skus_name_the_ticket_conclusion_once_from_the_top_sku():
    rows = branch_rows(pack())
    lines, out = render(pack(), [rows["not_in_boom_data"], rows["no_stock"]])
    note = out["ticket_note"].split("\n")
    assert note[1:3] == [ln["team_line"] for ln in lines]
    assert note[3] == (f"Kết luận của ticket (SKU {rows['not_in_boom_data']['sku']}): thiếu dữ liệu boom dù "
                       "ngành hàng / loại hàng đã định nghĩa mẫu.")
    assert len(note) == 4 and out["handoff_pl"] == "Data"


# ── version, changelog, copies ───────────────────────────────────────────────────────────────

def test_republished_with_a_changelog_and_the_copies_agree():
    fin = pack()
    wf = next(w for w in fin["workflows"] if w["id"] == WF)
    assert wf["version"] == "1.8.0"
    assert any(c.startswith("#2498 / #2496 (2026-11-26") for c in fin["_comment"])
    assert any(c.startswith("#2501 (2026-11-26") for c in fin["_comment"])
    overlay = json.loads((PACKS / f"authoring/{W2}.json").read_text("utf-8"))
    assert overlay["workflows"][WF]["version"] == "1.8.0"
    assert any(c.startswith("#2498 / #2496 (2026-11-26") for c in overlay["pack"]["_comment"])
    assert any(c.startswith("#2501 (2026-11-26") for c in overlay["pack"]["_comment"])
    finished = steps(fin)
    for sid in ("s00c_ticket_fields", "s03d_sku_facts", "s05d_sku_lines", "s05f_ticket_text"):
        authored = overlay["workflows"][WF]["steps"][sid]
        assert {k: finished[sid].get(k) for k in authored} == authored, sid
    draft = steps(json.loads((PACKS / f"drafts/{W2}.json").read_text("utf-8")))
    assert draft["s00c_ticket_fields"] == finished["s00c_ticket_fields"]
