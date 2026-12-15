"""#2463 — W1-01 asks for the SR-05.1 shop code (spec ams-sr-05-1-go-live R-12, AD-13).

``ams_required_fields`` gets ``SR-05.1`` / ``shop_code`` («Mã shop»). The real KSNH ticket carries a
table: one header line («…|Khu Vực|Mã shop|Tên Long Châu|…») and one line per shop with the code
under it. The required check turns every ``|`` into a space before matching, so the row reads the
code from the line(s) under the header that names «mã shop», not from a ``|``. Missing ⇒ the
requester is asked; W1-01 hands no new key (SR-05.1 reads the KSNH table itself).

Offline, no DB: the REAL skill ``ams_ticket_required_check`` against the REAL table of pack W1. The
KSNH cases keep the shape of TADS-67628 (1 shop), TADS-67443 (2 shops) and TADS-67380 (mobile
vaccination points 58xxx); people, addresses and account numbers are placeholders. Red when the row
is removed or its pattern loses the table branch.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
UC = "SR-05.1"
NO_CODE_TITLE = "Tạo kho và shop"  # a title that names no code: the table alone must carry it

KSNH_HEAD = ("|Pháp nhân công ty|ASM|Khu Vực|Mã shop|Tên Long Châu|Tên viết tắt|Địa chỉ|"
             "Địa chỉ viết tắt|Kho tổng quản lý|Kho tổng chia tồn|TK TM FPT|Tên TK FPT|Vùng BH|")
KSNH_INTRO = ("Dear anh chị,\r\nNhờ team Hệ thống update địa chỉ thông tin shop và tạo trên inside "
              "kéo data MRP.. theo thông tin bên dưới giúp em ạ.\r\nEm cảm ơn!\r\n\r\n \r\n")


def _ksnh_row(code: str, area: str) -> str:
    return (f"| HCM|Nguyễn Văn Mẫu|{area}|{code}|LC MAU 1 Đường Mẫu, P. Mẫu|LC{code[-4:]}-MAU-1DM|"
            f"1 Đường Mẫu, P. Mẫu, Tỉnh Mẫu|1 Đường Mẫu, Tỉnh Mẫu|80001|80001|1111001{code}|"
            f"Tiền Việt Nam_LC{code[-4:]}-MAU|II|")


def _ksnh(*shops: tuple[str, str]) -> str:
    return KSNH_INTRO + KSNH_HEAD + "".join("\r\n" + _ksnh_row(c, a) for c, a in shops)


def _pack() -> dict:
    return json.loads(W1.read_text("utf-8"))


def _table() -> dict:
    return next(t for t in _pack()["tables"] if t["name"] == "ams_required_fields")


def _rows() -> list[dict]:
    return _table()["rows"]


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower()


def _check(summary: str, description: str = "", rows=None) -> dict:
    from services.tests._ams_required_check import required_check

    col = {"use_case": UC, "required": rows if rows is not None else _rows(), "summary": summary,
           "description": description, "comments": [], "attachments": [], "provided": {},
           "agent_comment_times": []}
    return required_check([col])[0]


def _complete(summary: str, description: str = "", rows=None) -> bool:
    got = _check(summary, description, rows)
    assert got["missing_list"] in ([], ["Mã shop"]), got["missing_list"]
    return got["complete"] == 1


# ----------------------------------------------------------------------------- the row
def test_the_table_has_the_sr_05_1_shop_code_row_and_is_bumped():
    mine = [r for r in _rows() if r["use_case"] == UC]
    assert [(r["field"], r["label"], r["source"]) for r in mine] == [("shop_code", "Mã shop", "text")]
    assert all(len(r["pattern"]) <= 200 for r in mine)  # regex_match bound (expr_text)
    # #2394: the ask must not contain the words its own pattern looks for (the #2331 comment loop)
    assert mine[0]["ask"] and not re.search(mine[0]["pattern"], _fold(mine[0]["ask"]))
    assert _table()["version"] == "1.31.0"
    assert next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")["version"] == "1.152.1"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only)


def test_w1_01_hands_no_new_key():
    """Scope 3: SR-05.1 reads the KSNH table itself, so the hand-off contract is unchanged."""
    w = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")
    act = next(s for s in w["definition"]["steps"] if s["id"] == "s07c_action")
    assert "reference_shop_code" not in act["params"]["handoff_inputs"]
    assert "ams_optional_fields" not in {t["name"] for t in _pack()["tables"]}


# ----------------------------------------------------------------------------- real KSNH tables
@pytest.mark.parametrize("name, description", [
    ("TADS-67628 shape, 1 shop", _ksnh(("82984", "Miền Tây Nam Bộ - KV22"))),
    ("TADS-67443 shape, 2 shops", _ksnh(("82946", "Miền Đông - KV7"), ("82945", "Hồ Chí Minh 1 - KV7"))),
    ("TADS-67380 shape, 58xxx", _ksnh(("58310", "Miền Bắc 2 - KV1"), ("58311", "Hồ Chí Minh 1 - KV19"))),
])
def test_a_ksnh_table_carries_the_code_without_the_title(name, description):
    assert _complete(NO_CODE_TITLE, description), name


def test_the_table_branch_is_what_reads_it():
    """Red when the pattern loses the header-then-line branch: only the title would be read."""
    row = next(r for r in _rows() if r["use_case"] == UC)
    inline_only = r"\bma\s*shop\b(?!\s*mau)[^a-z0-9]{0,12}((?:58[0-9]{3})|(?:8[0-9]{4}))\b"
    rows = [r for r in _rows() if r["use_case"] != UC] + [{**row, "pattern": inline_only}]
    assert not _complete(NO_CODE_TITLE, _ksnh(("82984", "Miền Tây Nam Bộ - KV22")), rows)


@pytest.mark.parametrize("summary", [
    "Tạo, Cập nhật code shop mới Long Châu 82984",
    "Tạo code shop mới Long Châu 58279-58280",
])
def test_the_title_code_shop_moi_counts(summary):
    assert _complete(summary, "Nhờ team tạo shop giúp em.")


# ----------------------------------------------------------------------------- inline + asked back
@pytest.mark.parametrize("text", [
    "Tạo shop mới. Mã shop: 81234", "mã shop 58123", "Mã shop | 89903 | Long Châu", "MÃ SHOP - 80001",
    "Mã shop\tTên Long Châu\n82984\tLC Mẫu",  # table pasted from Excel (tab)
])
def test_inline_and_pasted_codes_are_complete(text):
    assert _complete(NO_CODE_TITLE, text)


@pytest.mark.parametrize("text", [
    "Tạo shop mới cho khu vực Hà Nội",  # no code at all
    "Mã shop: 12345",  # not 8xxxx / 58xxx
    "Mã shop: 8123",  # 4 digits
    "Mã shop: 812345",  # 6 digits
    "Mã shop: 59123",  # 5 digits but neither 8xxxx nor 58xxx
    "Mã shop mẫu 81234",  # the sample shop is not the shop to create
    "|Mã shop mẫu|Tên|\n|81234|LC Mẫu|",  # a «Mã shop mẫu» header does not count either
    KSNH_INTRO + KSNH_HEAD,  # the header with no shop line under it
])
def test_a_ticket_without_the_new_shop_code_is_asked(text):
    got = _check(NO_CODE_TITLE, text)
    assert got["missing_list"] == ["Mã shop"] and got["complete"] == 0
