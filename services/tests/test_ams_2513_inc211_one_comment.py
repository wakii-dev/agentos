"""#2513 (INC-21.1 1.9.0) — a conclusion without PL / team is ONE short requester comment that tags
the reporter; an old-machine code is looked up like any SKU.

Reproduced on CI (INC-21.1 1.8.0): FADS-52691 W1-02 ``run_13d480013e7646a0`` wrote the note
«Sản phẩm có mã 00895190 … Đã kiểm dữ liệu In Bom …» AND W1-04 ``run_9f74eb1daada47bb`` wrote
«Kết quả: SKU 00895190: đã có boom trên màn In Bom.\\nNguyên nhân: …» — two near-identical comments,
neither tagging the reporter (FADS-52689: ``run_618d1c0acad24eeb`` + ``run_d6606622e79641e7``).
s00c put «00030-037672» in bad_codes, so it was never looked up.

Pinned (red on origin/ci):
  * s05f ``reply_text`` = «[~reporter]» + «Đã kiểm … của shop …» + one line per SKU + the requester
    actions once; ``reply_only`` true only when the top conclusion has no PL / team;
  * s05h hands ``reply_only`` / ``reply_text`` / ``reply_greeting`` (the #2497 W1-02 inputs, declared);
  * PL conclusions keep the team note + reply (reply_only false, reply_text empty);
  * s00c looks up 00030-037672; a code PIM does not know says exactly «SKU <code> không tìm thấy trên
    hệ thống. Vui lòng kiểm tra lại mã sản phẩm» and keeps the ticket status.
Offline: the shipped packs, the real ``derive_column`` / ``_resolve_value`` bindings."""
from __future__ import annotations

import json
import re

import pytest

from services.runtime.executor import _resolve_value
from services.tests import test_ams_2498_inc211_sku_tokens as fx
from services.tests import test_s3_w2_inc211 as inc21
from services.tests._golden_fake_engine import PACKS

R = "[~31184]"
CHECKED = "Đã kiểm dữ liệu In Bom, ngành hàng / loại hàng trên PIM và tồn kho ICT của shop 31438."
NOT_FOUND = "SKU 00030-037672 không tìm thấy trên hệ thống. Vui lòng kiểm tra lại mã sản phẩm"
BOOM_ACTION = ("Nhờ anh/chị chọn lý do in «Thường» (lý do «Thay đổi …» chỉ hiện sản phẩm có thay đổi "
               "từ 20:00 hôm trước), đúng loại boom và đúng shop.")


def _render(rows: list[dict], s00c: dict | None = None, reporter: str = "31184") -> dict:
    st = fx.steps(fx.pack())
    lines = inc21._derive_many(st["s05d_sku_lines"]["params"], rows)
    vars_ = {"s05c_conclusion_order": {"rows_sorted": rows}, "s05d_sku_lines": {"rows_derived": lines},
             "s00c_ticket_fields": {"rows_derived": [s00c or {"shop": "31438", "source": "nhập khi chạy",
                                                              "ready": 1}]},
             "s00a_jira_get_issue": {"reporter_name": reporter},
             "s05e_evidence": {"report": {}}, "issue_key": "FADS-1", "run_id": "run_x", "pl": None}
    row = _resolve_value(st["s05f_ticket_text"]["inputs"], vars_, fail_loud=True)["rows"][0]
    return inc21._derive(st["s05f_ticket_text"]["params"], row)


def _row(cid: str, **over) -> dict:
    return dict(fx.branch_rows(fx.pack())[cid], shop="31438", **over)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.;])\s+|\n", text) if s.strip()]


def _assert_one_short_comment(out: dict, n_skus: int) -> list[str]:
    text = out["reply_text"]
    lines = text.split("\n")
    assert lines[0] == R
    assert out["reply_only"] is True and out["reply_greeting"] == R
    assert text.lower().count("nhờ") <= 1, text
    body = [s for s in _sentences(text) if s != R]
    assert len(body) == len(set(body)), text                     # no sentence twice
    assert len(text) <= 300 * n_skus + 50, len(text)
    assert "Kết quả:" not in text and "Nguyên nhân:" not in text
    return lines


def test_fads_52691_boom_shown_is_one_comment_with_the_reporter_tag():
    out = _render([_row("boom_shown", sku="00895190", groups_present_text="BoomGia, BoomGia_Hotsale")])
    lines = _assert_one_short_comment(out, 1)
    assert lines == [R, CHECKED, "SKU 00895190: Dữ liệu In Bom của shop đã có đủ mẫu boom cần in.",
                     BOOM_ACTION]
    assert out["reply_to_testing"] is True


def test_fads_52689_hotsale_and_a_not_found_old_machine_code():
    out = _render([_row("need_info", sku="00030-037672"), _row("no_hotsale_promotion", sku="00001002")])
    lines = _assert_one_short_comment(out, 2)
    assert lines == [R, CHECKED, NOT_FOUND,
                     "SKU 00001002: Shop chưa có chương trình khuyến mãi hotsale áp cho sản phẩm nên màn "
                     "In Bom không có boom hotsale.", "Đây là thiết kế của hệ thống."]
    assert len(out["reply_text"]) <= 600
    assert out["reply_to_testing"] is False                       # not fully answered: keep status


@pytest.mark.parametrize("cids", [["no_stock"], ["no_masterdata"], ["no_hotsale_promotion"],
                                  ["boom_shown", "boom_shown"], ["no_stock", "no_hotsale_promotion"],
                                  ["boom_shown", "lookup_failed"],
                                  ["no_masterdata", "no_hotsale_promotion", "boom_shown"]])
def test_every_conclusion_without_pl_is_one_short_comment(cids):
    rows = [_row(c, sku=f"0000100{i}") for i, c in enumerate(cids)]
    out = _render(rows)
    lines = _assert_one_short_comment(out, len(rows))
    assert lines[1] == CHECKED
    for r in rows:
        assert sum(ln.startswith(f"SKU {r['sku']}") for ln in lines) == 1, out["reply_text"]


def test_need_info_of_the_ticket_asks_once_without_a_checked_line():
    out = _render([fx.branch_rows(fx.pack())["need_info_ticket"]],
                  {"shop": "", "source": "đọc từ tiêu đề + mô tả ticket", "ready": 0})
    lines = _assert_one_short_comment(out, 1)
    assert lines == [R, "Ticket chưa đủ thông tin để kiểm tra: thiếu mã shop, ảnh/clip màn hình In Bom.",
                     "Nhờ anh/chị bổ sung mã shop, mã sản phẩm, loại in boom và ảnh màn hình In Bom."]


@pytest.mark.parametrize("reporter", ["", "Nguyễn A", "x", "a]b"])
def test_no_valid_reporter_means_no_tag_line(reporter):
    out = _render([_row("no_stock")], reporter=reporter)
    assert out["reply_greeting"] == "" and out["reply_text"].split("\n")[0] == CHECKED


def test_three_skus_ask_once_in_one_sentence():
    out = _render([_row("no_masterdata", sku="00001001"), _row("no_hotsale_promotion", sku="00001002"),
                   _row("boom_shown", sku="00001003")])
    lines = _assert_one_short_comment(out, 3)
    assert lines[-2:] == ["Đây là thiết kế của hệ thống.",
                          "Nhờ anh/chị liên hệ ngành hàng log CR để dự án bổ sung định nghĩa in boom cho "
                          "sản phẩm; " + BOOM_ACTION[len("Nhờ anh/chị "):].replace("Chọn", "chọn")]


@pytest.mark.parametrize("n", [1, 2])
def test_every_sku_failed_keeps_the_team_note_and_no_reply(n):
    """Every lookup failed ⇒ no answer for the requester: the internal note stays (as on ci)."""
    out = _render([_row("lookup_failed", sku=f"0000100{i}") for i in range(n)])
    assert (out["reply_text"], out["reply_only"], out["reply_to_testing"]) == ("", False, False)
    assert "chưa tra được dữ liệu lúc chạy" in out["ticket_note"]


@pytest.mark.parametrize("cids", [["not_in_boom_data"], ["price_not_positive"], ["print_config_suspect"],
                                  ["not_in_boom_data", "boom_shown"]])
def test_a_pl_conclusion_keeps_the_team_note_and_the_reply(cids):
    out = _render([_row(c) for c in cids])
    assert out["reply_only"] is False and out["reply_text"] == ""
    assert out["handoff_pl"] and out["ticket_note"].startswith("Đã kiểm dữ liệu In Bom")


def test_the_handoff_carries_the_2497_inputs_w1_02_declares():
    hi = fx.steps(fx.pack())["s05h_handoff"]["params"]
    assert hi["handoff_inputs"]["reply_only"] == "${s05f_ticket_text.rows_derived.0.reply_only}"
    assert hi["handoff_inputs"]["reply_text"] == "${s05f_ticket_text.rows_derived.0.reply_text}"
    assert hi["handoff_inputs"]["reply_greeting"] == "${s05f_ticket_text.rows_derived.0.reply_greeting}"
    assert {"reply_only", "reply_text"} <= set(hi["business_keys"])
    w1 = fx.pack("ams-w1-ticket-coordination")
    inputs = {i["name"]: i for i in next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_02")
              ["definition"]["inputs"]}
    assert inputs["reply_only"]["type"] == "boolean"
    assert {"reply_text", "reply_greeting"} <= set(inputs)


def test_old_machine_code_is_looked_up_like_any_sku():
    got = fx.fields(fx.pack(), fx.FADS_SUMMARY, fx.FADS_DESC, skus=["00001002"])
    assert [x["sku"] for x in got["lookup"]] == ["00001002", "00030-037672"]
    assert "bad_codes" not in got


def test_versions_and_changelog_agree():
    pack = fx.pack()
    overlay = json.loads((PACKS / f"authoring/{fx.W2}.json").read_text("utf-8"))
    assert next(w for w in pack["workflows"] if w["id"] == fx.WF)["version"] == "1.13.1"  # #2535: 1.13.0 (không lỗi ⇒ Support Request); #2518: 1.12.0 (dòng đội quyết định giao đội); #2406: 1.11.0 (lỗi tra theo loại); #2515: 1.10.0 (PL Data chỉ phân loại)
    assert overlay["workflows"][fx.WF]["version"] == "1.13.1"  # #2535: 1.13.0 (không lỗi ⇒ Support Request); #2518: 1.12.0 (dòng đội quyết định giao đội); #2406: 1.11.0 (lỗi tra theo loại); #2515: 1.10.0 (PL Data chỉ phân loại)
    for comments in (pack["_comment"], overlay["pack"]["_comment"]):
        assert sum(c.startswith("#2513 (2026-11-26") for c in comments) == 1
    steps = fx.steps(pack)
    for sid in ("s00c_ticket_fields", "s05d_sku_lines", "s05f_ticket_text", "s05h_handoff"):
        authored = overlay["workflows"][fx.WF]["steps"][sid]
        assert {k: steps[sid].get(k) for k in authored} == authored, sid


def test_pim_without_industry_asks_in_the_one_nhờ_sentence():
    """#2513 review round 2: PIM has the SKU but no ngành hàng ⇒ the requester is told what to do,
    folded into the single «Nhờ anh/chị …» sentence."""
    noind = _row("need_info", sku="00001001", pim_found=1, industry_known=0,
                 missing_reason="mã sản phẩm 00001001: PIM chưa có ngành hàng (cấp 1) nên chưa biết kho "
                                "cần xét 010 / 060")
    out = _render([noind, _row("boom_shown", sku="00001003")])
    lines = _assert_one_short_comment(out, 2)
    assert lines[2] == ("Mã sản phẩm 00001001: PIM chưa có ngành hàng (cấp 1) nên chưa biết kho cần xét "
                        "010 / 060.")
    assert lines[-1].startswith("Nhờ anh/chị liên hệ ngành hàng bổ sung ngành hàng / loại hàng của sản "
                                "phẩm trên PIM; chọn lý do in «Thường»")
