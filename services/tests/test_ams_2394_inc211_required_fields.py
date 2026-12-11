"""#2394 — INC-21.1 required data: «mã shop» and «Loại in bom» in the ONE table ``ams_required_fields``
(spec ams-inc-21-1 D-L1 Rev 2 / Rev 3; owner decision Q1 2026-11-21: the print type is required).

Root: the table had only ``sku`` and ``media`` for INC-21.1, so W1-01 let a ticket with no shop / no
print type pass and the use case then ended in ``need_info`` instead of asking the requester.

Offline, no DB: the REAL skill ``ams_ticket_required_check`` (derivations read from
``library-ams-intake.json``, run through ``specs.expr_engine`` in order, so the real wiki/markdown
normalisation and ``fold_text`` apply) against the REAL rows of the table in the W1 pack. Red when the
two rows are removed from the pack.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
SHOP_LABEL, PRINT_LABEL = "mã shop (5 số)", "Loại in bom"
SKU = "10012345"  # an 8-digit product code, present in every sample so only shop / print_type vary


def _pack() -> dict:
    return json.loads(W1.read_text("utf-8"))


def _rows() -> list[dict]:
    return next(t for t in _pack()["tables"] if t["name"] == "ams_required_fields")["rows"]


def _skill_derivations() -> list[dict]:
    lib = json.loads((PACKS / "library-ams-intake.json").read_text("utf-8"))
    sk = next(s for s in lib["skills"] if s["skill_id"] == "ams_ticket_required_check")
    assert sk["version"] == "1.2.0"
    return sk["spec"]["operations"][-1]["params"]["derivations"]


def _check(summary: str = "", description: str = "", comments=None, rows=None) -> dict:
    from services.tests._ams_required_check import required_check

    col = {"use_case": "INC-21.1", "required": rows if rows is not None else _rows(),
           "summary": summary, "description": description, "comments": comments or [],
           "attachments": [{"filename": "loi.png", "mime_type": "image/png"}],
           "provided": {"sku": SKU}, "agent_comment_times": []}
    return required_check([col])[0]


def _missing(**kw) -> list[str]:
    return _check(**kw)["missing_list"]


def test_the_table_carries_both_rows_for_inc_21_1_and_bumped():
    mine = [r for r in _rows() if r["use_case"] == "INC-21.1"]
    assert [r["field"] for r in mine] == ["sku", "media", "shop", "print_type"]
    shop, pt = mine[2], mine[3]
    assert shop["source"] == pt["source"] == "text" and pt["label"] == PRINT_LABEL
    assert shop["ask"] == "Anh/chị bổ sung giúp em mã shop (5 số) đang lỗi"
    # the ask must not contain the words its own pattern looks for (#2331 loop; covered for every
    # row by test_ams_2333 ...own_comment_neither_comments_again_nor_hands_off)
    assert pt["ask"] == "Anh/chị ghi rõ giúp em loại in bom đang lỗi trên ticket"
    assert all(len(r["pattern"]) <= 200 for r in mine)  # regex_match bound
    pack = _pack()
    assert next(t for t in pack["tables"] if t["name"] == "ams_required_fields")["version"] == "1.37.0"  # #2848: INC-11.1 ticket_code tier optional; #2536: + INC-24.1; #2171: 1.1.9 = + INC-14.1 order_code, shop; #2488: 1.1.8 = − SR-22.2 user
    assert next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")["version"] == "1.129.0"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2465: W1-01 1.63.0 (SR-04.2 confirm); #2469: W1-01 1.62.1 (ams_use_case_fields 1.26.0, SR-24.01 monitor_ams_required); #2389: W1-01 1.62.0 (INC-02.2 allowed target); #2450: W1-01 1.61.0 (Oshin không chặn Re-Open); #2389: W1-01 1.60.1 (INC-02.2 fields row, ghép ci); #2420; #2413 R-11; #2411-#2413; #2367 (code in name); #2414; #2375 bump on top


def test_a_complete_ticket_has_nothing_missing():
    assert _missing(summary="31438 Không in được boom giá", description="") == []


@pytest.mark.parametrize("summary,description", [
    ("Không in được boom giá", "||Mã shop||31438||"),
    ("Không in được boom giá", "|h3. +_*Mã shop*_+|30807|"),
    ("Không in được boom giá", "Mã shop: 31221"),
    ("Không in được boom giá", "Cửa hàng 31221 lỗi"),
    ("Không in được boom giá", "Shop - 31221"),
    ("[31221] Không in được boom giá", ""),
    ("31221 Không in được boom giá", ""),
], ids=["jira_table", "h3", "label", "cua_hang", "shop_dash", "bracket_title", "bare_title"])
def test_shop_present(summary, description):
    assert SHOP_LABEL not in _missing(summary=summary, description=description)


@pytest.mark.parametrize("summary,description", [
    ("Không in được boom giá", ""),
    ("In Bom", "boom giá"),
    ("Không in được boom giá", f"Mã sản phẩm {SKU}"),
    ("Không in được boom giá", "Hôm qua có 12345 sản phẩm bị lỗi"),
    ("Không in được boom giá", "Mã shop 12345678"),
    ("Không in được boom giá", "shop 3143"),
], ids=["no_shop", "in_bom", "sku_only", "five_digits_mid_sentence", "eight_digits", "four_digits"])
def test_shop_missing(summary, description):
    assert SHOP_LABEL in _missing(summary=summary, description=description)


@pytest.mark.parametrize("text", ["Không in được boom giá", "Lỗi boom hotsale", "Lỗi bom cấu hình",
                                  "Boom Hot-Sale không ra", "bom gia lỗi", "boom cấu  hình"])
def test_print_type_present(text):
    assert PRINT_LABEL not in _missing(summary="31438 " + text)


@pytest.mark.parametrize("text", ["Không in được boom", "In bom bị trắng", "Lỗi in bom giày"])
def test_print_type_missing(text):
    assert PRINT_LABEL in _missing(summary="31438 " + text)


def test_missing_sentence_names_both_when_neither_is_given():
    row = _check(summary="Không in được boom")
    assert row["missing_list"] == [SHOP_LABEL, PRINT_LABEL]
    assert row["complete"] == 0


def test_other_use_cases_are_unchanged():
    from services.runtime.specs.expr_engine import evaluate

    col = {"use_case": "INC-08.1", "required": _rows(), "summary": "x", "description": "",
           "comments": [], "attachments": [], "provided": {}, "_excluded_indexes": "",
           "_ledger_unresolved": 0, "_excluded_comments": 0}
    for d in _skill_derivations():
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    assert not {SHOP_LABEL, PRINT_LABEL} & set(col["missing_list"])


def test_the_print_type_pattern_is_the_one_shared_with_the_use_case_s00c():
    """Parity pin for worker B's s00c mirror: the exact string, folded text."""
    pt = next(r for r in _rows() if r["use_case"] == "INC-21.1" and r["field"] == "print_type")
    assert pt["pattern"] == r"\bbo{1,2}m\s*gia\b|\bhot\s*-?\s*sale\b|\bcau\s*hinh\b"
