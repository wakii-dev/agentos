"""WF-HR-07a ``wf_hr_07a`` 1.5.0 / 1.7.0 — no conversion and no rule on column C: the HR code is the
contract to sign, its symbol comes from sheet HĐ of BU's file 13/11, a fixed table keyed by the
code, the 500 cap (spec ``hr-07a-econtract-import-prep`` AD-34 / AD-32 / AD-30 / AD-31, R-1 /
R-2 / R-4 / R-7; BU 14/11 "chỉ cần check điều kiện mẫu cột D có tồn tại là được, cột C em đừng
ràng rule gì cả"; B: a code the workflow cannot look up is still refused).

Pinned (each check red when it is removed from a COPY of the pack — the row then passes
silently, which is what the check prevents):
  * the contract to sign is the code HR wrote (trimmed), for every template; the fixed table
    keyed by it (thời hạn, chặn 2 HĐ, ký hiệu tên tài liệu, Loai_HD) is exactly the spec's
    table, cell by cell; a code with no value there ⇒ E-TEMPLATE naming the code, never a
    blank guess — and never "outside the 7 codes";
  * any code with any of the 4 templates is valid (0005 + HD24T, BU's case: PR4, HĐ12TH,
    Loai_HD 12 tháng) — no (code, template) pair; the 4 templates are the fill branches;
  * sheet HĐ without a code ⇒ every row of that code is refused naming it, no workflow change
    (R-4); sheet HĐ giving one code two symbols ⇒ E-FILE;
  * s04j trims the code, so the group key is the join's trimmed key: a spaced copy of a code
    in sheet HĐ never doubles an HR row;
  * 1.7.0 (AD-36, BU table "Rule chặn loại HĐLD hr07a.xlsx"): the contract to sign must fit
    Inside's ``currentContract`` — every (current, to sign) pair of the 7 codes × the 10 codes
    of the table, each ``v6_ky_tiep_*`` check red when removed; no current contract ⇒ no rule;
    a current code outside the table ⇒ refused naming it; a code to sign that cannot be looked
    up keeps its own reason only;
  * 500 rows run (time and largest step payload printed), 501 stop at s01;
  * 1.9.0 (AD-39 / AD-40 / AD-41, HR LC form V3): the mapping sheet is "Phân loại HĐ" (A code,
    B symbol, E contract type name); Loai_HD is DATA of column E (grouped by code like the
    symbol; one code two names ⇒ E-FILE), no longer a fixed table; it is printed on HD12T
    too, so a code with no name there is refused for HD12T, HD24T, HD24T_PLBN; 0024 = 06
    months, HĐ06TH.
The per-row tests re-run the REAL compiled steps on the frames the golden batch bound, as
``…_pack_golden.py`` does.
"""
from __future__ import annotations

import copy
import json
import re
import time

import pytest

from services.tests.test_hr_07a_econtract_import_pack import (  # noqa: F401 - fixture
    BRANCHES, FILES, FRAGMENT, GOLDEN, INTAKES, QUALIFIED, TEMPLATES, WF, _pack, _steps, batch,
    rows,
)
from services.tests.test_hr_07a_econtract_import_pack_golden import (
    JOINED, SPACED_IDS, UNKNOWN_TEMPLATE, _chain, _is_valid, _outputs, _reasons, _run_steps,
    _verdicts, _with_inside, _without_check,
)
from services.tests.test_hr_bhxh_decrease_pack import _records, _run

#: spec §Design table (1.5.0; 1.9.0 AD-41: 0024 = 06 months, HĐ06TH): contract to sign →
#: (thời hạn, chặn, ký hiệu tên TL)
SPEC_TABLE = {
    "0018": ("Theo chức danh", "Không", "HĐTV"),
    "0004": ("Theo chức danh", "Không", "HĐTV"),
    "0024": ("6", "Có", "HĐ06TH"),
    "0005": ("12", "Có", "HĐ12TH"),
    "0006": ("24", "Có", "HĐ24TH"),
    "0007": ("36", "Có", "HĐ36TH"),
    "0008": ("Không thời hạn", "Không", "HĐKXĐTH"),
}
#: 1.9.0 (AD-39): Loai_HD = column E "Tên loại Hợp đồng" of sheet "Phân loại HĐ" (synthetic
#: mapping = HR LC's file V3); a trial code has none
TYPE_NAME = {
    "0024": "Hợp đồng lao động xác định thời hạn",
    "0005": "Hợp đồng lao động xác định thời hạn 12 tháng",
    "0006": "Hợp đồng lao động xác định thời hạn 24 tháng",
    "0007": "Hợp đồng lao động xác định thời hạn 36 tháng",
    "0008": "Hợp đồng lao động không xác định thời hạn",
}
TEMPLATE_CODES = ["HDTV", "HD12T", "HD24T", "HD24T_PLBN"]
ROW = "NV-MOCK-0702"  # r02: 0005 + HD12T, valid
BU_CASE = "NV-MOCK-0719"  # r21: 0005 + HD24T (BU's screenshot 14/11), valid
A = "Mã loại Hợp đồng"
NO_SYMBOL = "Sheet Phân loại HĐ không có ký hiệu Hợp đồng của mã loại HĐ '{}'"
NO_TERM = "Chưa có thời hạn của mã loại HĐ '{}' trong quy trình"
NO_DOC_NAME = "Chưa có ký hiệu tên tài liệu của mã loại HĐ '{}' trong quy trình"
NO_LOAI_HD = "Sheet Phân loại HĐ không có Tên loại Hợp đồng (Loai_HD) của mã loại HĐ '{}'"
TWO_NAMES = "Sheet Phân loại HĐ ghi nhiều Tên loại Hợp đồng khác nhau cho loại HĐ {}"
TWO_SYMBOLS = "Sheet Phân loại HĐ ghi nhiều Ký hiệu Hợp đồng khác nhau cho loại HĐ {}"
A_RAW = "Mã loại Hợp đồng hiện tại"  # column A of sheet "Phân loại HĐ" as read (s04h)
AFTER_JOIN = SPACED_IDS[SPACED_IDS.index(JOINED) + 1:]  # s06a … s09_*


def _derived(got: dict, code: str, step: str = "s06a_dates") -> dict:
    [row] = [r for r in rows(got[step]["rows_derived"]) if r["ma_nv"] == code]
    return row


def _case(batch, case: str) -> dict:
    return batch[2][case]["run"]["outputs"]


def _filed(outputs: dict, branch: str) -> dict[str, dict]:
    key = "contractnumber" if branch == "ppx" else "so_tai_lieu"
    return {r[key].split("/")[0]: r for r in rows(outputs[f"s10_{branch}"]["rows_templated"])}


def _edited_step(step_id: str, column: str, expr) -> dict:
    """A COPY of the pack with one s06 derivation's expression rewritten by ``expr``."""
    pack = copy.deepcopy(_pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"] if s["id"] == step_id)
    [der] = [d for d in step["params"]["derivations"] if d["as"] == column]
    der["expr"] = expr(der["expr"])
    return pack


# ── the fixed table keyed by the code HR wrote (OQ-B20, OQ-B22, OQ-B23, AD-34) ─


@pytest.mark.parametrize(("typed", "sign"), [
    *((c, c) for c in SPEC_TABLE), (" 0005 ", "0005"), ("0007 ", "0007"),
    ("0012", "0012"), ("0014", "0014"), ("5", "5"), ("", "")])
def test_the_fixed_table_is_the_spec_table(batch, typed, sign):
    """Every cell of the table, read the way s06a reads it: the contract to sign IS the code
    HR wrote, trimmed; a code outside the 7 gives no value (its row is E-TEMPLATE)."""
    edited = copy.deepcopy(_outputs(batch))
    [row] = [r for r in rows(edited[JOINED]["rows_mapped"]) if r["ma_nv"] == ROW]
    row["ma_loai_hd"] = typed
    got = _derived(_run_steps(edited, ["s06a_dates"]), ROW)
    assert got["ma_hd_ky"] == sign
    assert (got["thoi_han"], got["chan_2hd"], got["ky_hieu_ten_tl"]) == \
        SPEC_TABLE.get(sign, ("", "", ""))


def test_the_contract_to_sign_is_the_code_hr_wrote_for_every_template(batch):
    """No conversion (BU 13/11): every row signs its own code, and its symbol is the one sheet
    HĐ gives that code (0007 ⇒ PR5, 36 months; 0024 ⇒ PR3, 06 months since 1.9.0)."""
    out = _outputs(batch)
    signs = {r["ma_nv"]: (r["ma_loai_hd"], r["ma_hd_ky"], r["ky_hieu_hd"])
             for r in rows(out["s06a_dates"]["rows_derived"])}
    assert all(wrote.strip() == sign for wrote, sign, _ in signs.values())
    assert {c: signs[c][2] for c in ("NV-MOCK-0701", ROW, "NV-MOCK-0703", "NV-MOCK-0704",
                                     "NV-MOCK-0705", "NV-MOCK-0718", "NV-MOCK-0721")} == {
        "NV-MOCK-0701": "THV", ROW: "PR4", "NV-MOCK-0703": "PR6", "NV-MOCK-0704": "PR2",
        "NV-MOCK-0705": "PR2", "NV-MOCK-0718": "PR5", "NV-MOCK-0721": "PR3"}
    hd24t, hd12t = _filed(out, "hd24t"), _filed(out, "hd12t")
    assert (hd24t["NV-MOCK-0718"]["hieu_luc_hd"], hd24t["NV-MOCK-0718"]["loai_hd"]) == (
        "15-11-2026 đến ngày 14-11-2029", TYPE_NAME["0007"])
    assert hd24t["NV-MOCK-0718"]["ten_tai_lieu"].endswith(" - HĐ36TH")
    assert (hd12t["NV-MOCK-0721"]["hieu_luc_hd"], hd12t["NV-MOCK-0721"]["loai_hd"]) == (
        "15-11-2026 đến ngày 14-05-2027", TYPE_NAME["0024"])
    assert hd12t["NV-MOCK-0721"]["ten_tai_lieu"].endswith(" - HĐ06TH")
    assert hd12t["NV-MOCK-0721"]["so_tai_lieu"] == "NV-MOCK-0721/15112026/PR3/FLC"


# ── no rule on column C (AD-34, BU 14/11) ────────────────────────────────────


def test_any_code_with_any_of_the_four_templates_is_valid(batch):
    """No (code, template) pair: 0005 + HD24T (BU's screenshot) is an HD24T contract with
    PR4, 12 months, HĐ12TH and Loai_HD "… 12 tháng"; 0005 + HD24T_PLBN, 0006 + HD24T_PLBN are
    valid too, each in the file of its template and in PPX. 1.9.0 (AD-40): 0004 + HD12T is
    refused only because the V3 HD12T form prints Loai_HD and the mapping has no name for a
    trial code — named, never a pair rule. Red when a pair check comes back (the rows are
    refused) or Loai_HD loses 0005."""
    out = _outputs(batch)
    reasons, hd24t, plbn = _reasons(out), _filed(out, "hd24t"), _filed(out, "hd24t_plbn")
    assert reasons["NV-MOCK-0720"] == NO_LOAI_HD.format("0004")
    for code in ("NV-MOCK-0717", BU_CASE, "NV-MOCK-0723"):
        assert code not in reasons and code in _filed(out, "ppx"), code
    bu = hd24t[BU_CASE]
    assert (bu["so_tai_lieu"], bu["loai_hd"], bu["hieu_luc_hd"]) == (
        "NV-MOCK-0719/15112026/PR4/FLC", "Hợp đồng lao động xác định thời hạn 12 tháng",
        "15-11-2026 đến ngày 14-11-2027")
    assert bu["ten_tai_lieu"].endswith(" - HĐ12TH")
    assert (plbn["NV-MOCK-0717"]["so_tai_lieu"], plbn["NV-MOCK-0717"]["loai_hd"]) == (
        "NV-MOCK-0717/15112026/PR4/FLC", TYPE_NAME["0005"])
    row = plbn["NV-MOCK-0723"]  # 0006 + appendix: PR6, 24 months, phụ lục capped at the end
    assert (row["so_tai_lieu"], row["loai_hd"], row["hieu_luc_hd"]) == (
        "NV-MOCK-0723/15112026/PR6/FLC", TYPE_NAME["0006"], "15-11-2026 đến ngày 14-11-2028")
    assert row["hieu_luc_pl"] == "từ ngày 15-12-2026 đến ngày 14-11-2028"  # KT 30/06/2029


def test_no_reason_says_a_code_is_outside_the_seven(batch):
    """The rule "Mã loại HĐ không thuộc 7 mã" is gone (AD-34) in every golden case: 0012 is
    refused only for the values the workflow cannot look up, naming the code."""
    for case, record in batch[2].items():
        if record["run"]["status"] != "succeeded":
            continue
        assert not [t for t in _reasons(record["run"]["outputs"]).values()
                    if "không thuộc 7 mã" in t or t.startswith("Dòng file sai: Mã loại HĐ")], case


def test_a_code_the_workflow_cannot_look_up_is_refused_naming_what_is_missing(batch):
    """0012 (khoán dịch vụ: sheet "Phân loại HĐ" gives it HDDV, no type name) + HD12T: no
    Loai_HD, no thời hạn, no ký hiệu tên tài liệu ⇒ refused naming all three (B: "loại
    luôn"). Red when the checks are removed: the row is filled into HD12T with a blank term
    and document name."""
    out = _outputs(batch)
    assert _reasons(out)["NV-MOCK-0724"].split("; ") == [
        NO_LOAI_HD.format("0012"), NO_TERM.format("0012"), NO_DOC_NAME.format("0012")]
    pack = _without_check("e_template_ky_hieu_ten_tl", _without_check(
        "e_template_thoi_han", _without_check("e_template_ten_loai")))
    got = _run_steps(out, AFTER_JOIN, pack)
    assert _verdicts(got)["NV-MOCK-0724"] == "" and _is_valid(got, "NV-MOCK-0724")
    assert _derived(got, "NV-MOCK-0724")["thoi_han"] == ""


@pytest.mark.parametrize(("column", "check", "reason", "code"), [
    ("thoi_han", "e_template_thoi_han", NO_TERM.format("0005"), ROW),
    ("ky_hieu_ten_tl", "e_template_ky_hieu_ten_tl", NO_DOC_NAME.format("0005"), ROW),
])
def test_a_code_with_no_table_value_is_e_template(batch, column, check, reason, code):
    """A code the table has no value for must not be filled with a blank term / document
    name (Loai_HD is data since 1.9.0: see the "Phân loại HĐ" tests below). Red when the check
    is removed: the row is valid."""
    pack = _edited_step("s06a_dates", column, lambda e: re.sub(r"'0005': '[^']*', ", "", e))
    got = _chain(_outputs(batch), "s06a_dates", "s08_split", pack)
    assert _derived(got, code)[column] == ""
    assert _verdicts(got)[code] == reason and not _is_valid(got, code)
    reverted = _chain(_outputs(batch), "s06a_dates", "s08_split", _without_check(check, pack))
    assert _verdicts(reverted)[code] == "" and _is_valid(reverted, code)


def test_the_four_templates_are_the_fill_branches():
    """The one rule on Mã mẫu (``mau_dung_duoc`` / ``chua_co_nhanh`` / its reason) names
    exactly the templates s09 has a fill branch for — no template accepted without a file,
    no branch unreachable."""
    steps = _steps()
    branches = [c["conditions"][0]["value"] for b in BRANCHES if b != "ppx"
                for c in steps[f"s09_{b}"]["params"]["checks"]]
    exprs = {d["as"]: d["expr"] for sid in ("s06a_dates", "s06b_texts")
             for d in steps[sid]["params"]["derivations"]}
    for name in ("mau_dung_duoc", "chua_co_nhanh"):
        [listed] = re.findall(r"in \[([^\]]*)\]", exprs[name].replace("not in", "in"))
        assert re.findall(r"'([^']*)'", listed) == TEMPLATE_CODES == branches, name
    assert UNKNOWN_TEMPLATE.endswith(f"({', '.join(TEMPLATE_CODES)})")
    [check] = [c for c in steps["s07_errors"]["params"]["checks"] if c["id"] == "e_template_nhanh"]
    assert check["reason"] == UNKNOWN_TEMPLATE.format("§ma_mau§")


# ── sheet HĐ: the symbol of each code (R-2 / R-4, AD-32) ─────────────────────


def test_a_sheet_without_code_0005_refuses_every_0005_row(batch):
    """R-4: the no-code-0005 mapping (the row 0005 dropped from sheet HĐ) — every 0005 row
    with one of the 4 templates is refused naming the code (no symbol is guessed), whatever
    its template; 0024 + HD12T stays valid; no workflow change. Red when
    ``e_template_ky_hieu`` is removed: r02 is filled with a blank symbol."""
    out = _case(batch, "h07a_sheet_without_code_0005_rejects_its_rows")
    reasons = _reasons(out)
    wrote = {r["ma_nv"]: (r["ma_loai_hd"], r["ma_mau"])
             for r in rows(out["s02_rename"]["rows_templated"])}
    of_0005 = [c for c, (code, tpl) in wrote.items() if code == "0005" and tpl in TEMPLATE_CODES]
    assert len(of_0005) == 12  # incl. 0717 (PLBN), 0719 (HD24T), 0725 (no end date, AD-35)
    for code in of_0005:
        assert reasons[code].split("; ")[0] == NO_SYMBOL.format("0005"), code
    assert reasons["NV-MOCK-0715"] == UNKNOWN_TEMPLATE.format("HD12T ")
    assert list(_filed(out, "hd12t")) == ["NV-MOCK-0721"]
    # 1.9.0: the missing row has no type name either (e_template_ten_loai, tested below)
    reverted = _run_steps(out, AFTER_JOIN, _without_check(
        "e_template_ky_hieu", _without_check("e_template_ten_loai")))
    assert _verdicts(reverted)[ROW] == "" and _is_valid(reverted, ROW)
    assert _derived(reverted, ROW)["ky_hieu_hd"] == ""


def test_one_code_with_two_symbols_is_e_file_naming_the_code(batch):
    """Sheet HĐ gives 0007 the symbols PR5 and PR7 (conflicting-symbol mapping): its row is
    E-FILE naming the code, never the first symbol picked silently (§0 fail-loud)."""
    out = _case(batch, "h07a_conflicting_symbol_rejects_the_rows_of_that_code")
    assert _reasons(out)["NV-MOCK-0718"] == TWO_SYMBOLS.format("0007")
    assert "NV-MOCK-0718" not in _filed(out, "hd24t")


def test_two_symbols_for_one_code_are_red_when_the_check_is_removed(batch):
    """The same rule on the batch frames: a second symbol for 0005 refuses r02; without
    ``e_file_trung_ky_hieu`` the row is valid with the first symbol."""
    edited = copy.deepcopy(_outputs(batch))
    [group] = [r for r in rows(edited["s04k_contract_symbol"]["summary"]) if r[A] == "0005"]
    group["so_ky_hieu_theo_ma"] = 2
    ids = [JOINED, *AFTER_JOIN]
    got = _run_steps(edited, ids)
    assert _verdicts(got)[ROW] == TWO_SYMBOLS.format("0005")
    reverted = _run_steps(edited, ids, _without_check("e_file_trung_ky_hieu"))
    assert _verdicts(reverted)[ROW] == "" and _is_valid(reverted, ROW)


# ── s04j: the group key is the join's trimmed key ────────────────────────────

KEY_IDS = ["s04j_contract_key", "s04k_contract_symbol", JOINED, *AFTER_JOIN]


def test_the_bu_cell_with_a_trailing_space_is_the_same_code(batch):
    """The synthetic sheet HĐ has '0024 ' as BU might type it: it is code 0024 (PR3), the HR
    row signing 0024 is valid."""
    out = _outputs(batch)
    assert "0024 " in [r[A_RAW] for r in rows(out["s04h_contract_type_table"]["rows"])]
    assert "0024" in [r[A] for r in rows(out["s04k_contract_symbol"]["summary"])]
    assert _is_valid(out, "NV-MOCK-0721")


def test_a_spaced_copy_of_a_code_never_doubles_hr_rows(batch):
    """s05c trims the join key on both sides (table_lookup ``key_normalize: trim``), so s04k
    must group on the SAME key: a second 0005 row BU typed as '0005\\u00a0' is the 0005 group
    (one symbol). Red when s04j keeps the raw cell: two symbol rows match after the trim and
    r02 is filled twice (two identical contracts)."""
    edited = copy.deepcopy(_outputs(batch))
    sheet = rows(edited["s04h_contract_type_table"]["rows"])
    [src] = [r for r in sheet if r[A_RAW] == "0005"]
    sheet.append(dict(src, **{A_RAW: "0005\u00a0"}))  # non-breaking space, as pasted
    sent = [r["ma_nv"] for r in rows(edited["s02_rename"]["rows_templated"])]
    got = _run_steps(edited, KEY_IDS)
    assert [r["ma_nv"] for r in rows(got[JOINED]["rows_mapped"])] == sent
    [group] = [r for r in rows(got["s04k_contract_symbol"]["summary"]) if r[A].strip() == "0005"]
    assert (group[A], group["so_ky_hieu_theo_ma"]) == ("0005", 1)
    assert _is_valid(got, ROW) and _verdicts(got)[ROW] == ""
    pack = copy.deepcopy(_pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"]
                if s["id"] == "s04j_contract_key")
    for der in step["params"]["derivations"]:
        der["expr"] = f"cell_text(col['{A_RAW}'])"
    reverted = _run_steps(edited, KEY_IDS, pack)
    joined = [r["ma_nv"] for r in rows(reverted[JOINED]["rows_mapped"])]
    assert len(joined) > len(sent) and joined.count(ROW) == 2


def test_one_code_on_two_sheet_rows_is_one_symbol_row(batch):
    """0006 / 0007 / 0008 have two rows in sheet "Phân loại HĐ" (ko PLBN, kèm Phụ lục bổ
    nhiệm): one symbol row each, one type name; the HR rows are each joined once (r04 HD24T,
    r05 / r24 HD24T_PLBN)."""
    out = _outputs(batch)
    for code in ("0006", "0007", "0008"):
        assert [r[A_RAW] for r in rows(out["s04h_contract_type_table"]["rows"])].count(code) == 2
        [group] = [r for r in rows(out["s04k_contract_symbol"]["summary"]) if r[A] == code]
        assert (group["so_ky_hieu_theo_ma"], group["so_ten_loai_theo_ma"]) == (1, 1)
        assert group["ten_loai_theo_ma"] == TYPE_NAME[code]
    joined = [r["ma_nv"] for r in rows(out[JOINED]["rows_mapped"])]
    assert len(joined) == len(set(joined)) == len(rows(out["s02_rename"]["rows_templated"]))


# ── 1.9.0 (AD-39): Loai_HD is data of sheet "Phân loại HĐ" column E ──────────


def _named(out: dict, code: str, **cells) -> dict:
    """A COPY of the batch frames with the s04k group of ``code`` given ``cells``."""
    edited = copy.deepcopy(out)
    [group] = [r for r in rows(edited["s04k_contract_symbol"]["summary"]) if r[A] == code]
    group.update(cells)
    return edited


def test_loai_hd_is_the_name_the_mapping_gives_never_a_fixed_table(batch):
    """The name printed on the contract follows column E: a new name HR saves in the mapping
    file reaches the file with no workflow change. Red when s06a falls back to a table keyed
    by the code (the edited name is ignored) — and no derivation keeps such a table."""
    edited = _named(_outputs(batch), "0005", ten_loai_theo_ma="Tên loại HĐ mới của HR")
    got = _run_steps(edited, [JOINED, *AFTER_JOIN])
    assert _derived(got, ROW)["loai_hd_ten"] == "Tên loại HĐ mới của HR"
    assert _is_valid(got, ROW)
    [der] = [d for d in _steps()["s06a_dates"]["params"]["derivations"]
             if d["as"] == "loai_hd_ten"]
    assert "map_value" not in der["expr"] and "ten_loai_theo_ma" in der["expr"]


def test_a_code_with_no_name_in_the_mapping_is_refused_naming_it(batch):
    """Column E empty for 0005 ⇒ the 0005 rows of HD12T / HD24T / HD24T_PLBN are refused
    naming the code (never a blank Loai_HD on the contract). Red when ``e_template_ten_loai``
    is removed: the row is valid with an empty name."""
    edited = _named(_outputs(batch), "0005", ten_loai_theo_ma=None)
    ids = [JOINED, *AFTER_JOIN]
    got = _run_steps(edited, ids)
    for code in (ROW, BU_CASE, "NV-MOCK-0717"):  # HD12T, HD24T, HD24T_PLBN
        assert _verdicts(got)[code] == NO_LOAI_HD.format("0005"), code
    reverted = _run_steps(edited, ids, _without_check("e_template_ten_loai"))
    assert _verdicts(reverted)[ROW] == "" and _is_valid(reverted, ROW)
    assert _derived(reverted, ROW)["loai_hd_ten"] == ""


def test_one_code_with_two_names_is_e_file_naming_the_code(batch):
    """Two different names in column E for 0005 ⇒ its rows are E-FILE naming the code, never
    the first name picked silently. Red when ``e_file_trung_ten_loai`` is removed."""
    edited = _named(_outputs(batch), "0005", so_ten_loai_theo_ma=2)
    ids = [JOINED, *AFTER_JOIN]
    got = _run_steps(edited, ids)
    assert _verdicts(got)[ROW] == TWO_NAMES.format("0005")
    reverted = _run_steps(edited, ids, _without_check("e_file_trung_ten_loai"))
    assert _verdicts(reverted)[ROW] == "" and _is_valid(reverted, ROW)


# ── the contract to sign must fit the current one (AD-36, BU table 23/11) ──────────

#: BU's "Rule chặn loại HĐLD hr07a.xlsx": current contract (Inside) → codes it may be followed
#: by; ``()`` = may not be followed, ``None`` = any code.
NEXT = {**dict.fromkeys(("0018", "0004"), ("0024", "0005", "0006", "0007")),
        **dict.fromkeys(("0024", "0005", "0006", "0007"), ("0024", "0005", "0006", "0007", "0008")),
        "0008": (), **dict.fromkeys(("0012", "0014", "0017"), None)}
NEXT_CHECKS = {"0018": "v6_ky_tiep_thu_viec", "0004": "v6_ky_tiep_thu_viec",
               "0008": "v6_ky_tiep_khong_thoi_han", "outside": "v6_ky_tiep_ma_la",
               **dict.fromkeys(("0024", "0005", "0006", "0007"), "v6_ky_tiep_co_thoi_han")}
NEXT_REASONS = {
    "v6_ky_tiep_thu_viec": "HĐ hiện tại trên Inside là {cur} (thử việc): HĐ ký tiếp phải là "
                           "0024, 0005, 0006 hoặc 0007, file ghi {code}",
    "v6_ky_tiep_co_thoi_han": "HĐ hiện tại trên Inside là {cur} (có thời hạn): HĐ ký tiếp phải "
                              "là 0024, 0005, 0006, 0007 hoặc 0008, file ghi {code}",
    "v6_ky_tiep_khong_thoi_han": "HĐ hiện tại trên Inside là 0008 (không xác định thời hạn): "
                                 "không được ký tiếp",
    "v6_ky_tiep_ma_la": "Mã HĐ hiện tại trên Inside {cur} chưa có trong luật chặn loại HĐ ký tiếp",
}


def _next_run(out: dict, current, code: str, pack: dict | None = None) -> dict:
    """s06a … s08_split with ROW's Inside ``currentContract`` and HR code edited."""
    edited = _with_inside(_with_inside(out, ROW, "currentContract", current), ROW, "ma_loai_hd",
                          code)
    return _chain(edited, "s06a_dates", "s08_split", pack)


def _next_reasons(got: dict) -> list[str]:
    marks = ("HĐ ký tiếp", "không được ký tiếp", "luật chặn loại HĐ")
    return [r for r in _verdicts(got)[ROW].split("; ") if any(m in r for m in marks)]


def test_every_pair_of_the_bu_table(batch):
    """10 current codes × the 7 codes to sign: refused exactly when the table says so, with
    the reason naming both codes; an allowed pair adds no reason."""
    out = _outputs(batch)
    for current, allowed in NEXT.items():
        for code in SPEC_TABLE:
            got = _next_reasons(_next_run(out, current, code))
            if allowed is None or code in allowed:
                assert got == [], (current, code)
            else:
                check = NEXT_CHECKS[current]
                assert got == [NEXT_REASONS[check].format(cur=current, code=code)], (current, code)


def test_the_golden_row_passes_and_each_check_is_load_bearing(batch):
    """ROW (Inside 0018, signs 0005) is valid; each v6 check removed ⇒ its case passes."""
    out = _outputs(batch)
    assert _verdicts(_next_run(out, "0018", "0005"))[ROW] == ""
    for current, code in (("0018", "0008"), ("0006", "0004"), ("0008", "0008"), ("0099", "0005")):
        check = NEXT_CHECKS.get(current, NEXT_CHECKS["outside"])
        assert _next_reasons(_next_run(out, current, code)), (current, code)
        got = _next_run(out, current, code, _without_check(check))
        assert _next_reasons(got) == [] and _is_valid(got, ROW), check


@pytest.mark.parametrize("current", [None, "", "   "])
def test_no_current_contract_means_no_rule(batch, current):
    """A new hire has no contract on Inside: the table does not apply (HR signs 0018)."""
    got = _next_run(_outputs(batch), current, "0018")
    assert _next_reasons(got) == []


def test_a_current_code_outside_the_table_is_refused_naming_it(batch):
    got = _next_run(_outputs(batch), " 0099 ", "0005")
    assert _next_reasons(got) == [NEXT_REASONS["v6_ky_tiep_ma_la"].format(cur="0099")]
    assert not _is_valid(got, ROW) and "§" not in _verdicts(got)[ROW]


def test_the_current_code_is_trimmed(batch):
    got = _next_run(_outputs(batch), " 0008 ", "0006")
    assert _next_reasons(got) == [NEXT_REASONS["v6_ky_tiep_khong_thoi_han"]]


def test_a_code_that_cannot_be_looked_up_keeps_its_own_reason_only(batch):
    """'5' / 0012 to sign after 0018: refused for the missing lookups, not twice."""
    for code in ("5", "0012"):
        got = _next_run(_outputs(batch), "0018", code)
        assert _next_reasons(got) == [] and NO_TERM.format(code) in _verdicts(got)[ROW], code


# ── 500 accepted, 501 refused (AD-30) ────────────────────────────────────────


def test_s01_caps_a_batch_at_500_rows_and_the_501_file_stops(batch):
    assert _steps()["s01_contract_list"]["params"]["max_rows"] == 500
    run = batch[2]["h07a_501_rows_stops"]["run"]
    assert run["status"] == "failed" and "501 dòng, quá 500" in run["error"]


def _profiles(codes: list[str]) -> dict:
    """A synthetic Inside answer for ``codes`` (18 fields, the mock's shape)."""
    from tools.mcp_mock import load_fixture

    tool = next(t for t in load_fixture("lc-hr-profile")["tools"]
                if t["name"] == "getEmployeeProfilesByCodes")
    base = next(r for r in tool["fixtures"]["default"]["items"]
                if r["employeeCode"] == ROW)
    return {"items": [dict(base, employeeCode=c, employeeName=f"Nhân Viên Mock {c[-4:]}",
                           idCardNumber=f"CCCD-MOCK-{c[-4:]}", ppxCode=f"PPX-MOCK-{c[-4:]}")
                      for c in codes]}


def test_a_batch_of_500_rows_runs(tmp_path, monkeypatch, capsys):
    """R-1 / AD-30: 500 people (HR: ~350 a batch) run end to end on the fake engine with the
    real ops, one Inside call; the time and the largest step output are printed (``-s``)."""
    import shutil

    from openpyxl import load_workbook

    import tools.mcp_mock as mock

    files = tmp_path / "golden" / "files"
    files.mkdir(parents=True)
    for path in FILES.glob("hr07a-*.xlsx"):
        shutil.copy(path, files / path.name)
    book = load_workbook(files / "hr07a-contract-list-501-rows.xlsx")
    ws = book.active
    ws.delete_rows(ws.max_row)
    assert ws.max_row == 501  # header + 500
    book.save(files / "hr07a-contract-list-500-rows.xlsx")
    codes = [ws.cell(r, 1).value for r in range(2, 502)]
    real, sent = mock.run_call, []

    def answer(state, server, tool, arguments, **kw):
        if f"{server}.{tool}" == QUALIFIED:
            sent.append(arguments["employeeCodes"])
            state.record_call(server, tool, kw.get("run_id"))
            return mock.CallOutcome(_profiles(arguments["employeeCodes"].split(",")), False, None)
        return real(state, server, tool, arguments, **kw)

    monkeypatch.setattr(mock, "run_call", answer)
    lines = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()
    case = next(json.loads(line) for line in lines if '"h07a_batch_rules_and_rejections"' in line)
    case["id"] = "h07a_500_rows"
    case["trigger"]["inputs"]["contract_list"]["fixture_file"] = "hr07a-contract-list-500-rows.xlsx"
    case["expect"] = {"decisions": {"run.status": "succeeded", f"calls.{QUALIFIED}": 1,
                                    "outputs.s11_hd12t.report.row_count": 500,
                                    "outputs.s11_ppx.report.row_count": 500},
                      "evidence": [{"conclusion": "outputs.s10_hd12t.rows_templated",
                                    "tools": [QUALIFIED]}]}
    golden = tmp_path / "golden" / f"{WF}.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(case, ensure_ascii=False)]) + "\n", "utf-8")
    start = time.perf_counter()
    code, scores, _ = _run(tmp_path / "run", golden, "long_chau", _pack(), intakes=INTAKES,
                           templates=TEMPLATES)
    seconds = time.perf_counter() - start
    run = _records(tmp_path / "run")["h07a_500_rows"]["run"]
    assert code == 0 and run["status"] == "succeeded", scores
    assert len(sent) == 1 and sent[0].split(",") == codes  # one call, 500 codes
    assert rows(run["outputs"]["s08_split"]["matched"]) == []
    sizes = {sid: len(json.dumps(v, ensure_ascii=False, default=str).encode())
             for sid, v in run["outputs"].items()}
    largest = max(sizes, key=sizes.get)
    with capsys.disabled():
        print(f"\n[500 rows] {seconds:.1f} s on the fake engine; largest step output "
              f"{largest} = {sizes[largest] / 1024:.0f} KiB; Inside answer "
              f"{sizes['s03_inside'] / 1024:.0f} KiB")


# ── AD-31: Inside datetimes are MM/dd/yyyy HH:mm:ss (measured on CI 2026-11-13) ──

RENEWAL_24 = "NV-MOCK-0703"  # r03: 0006 + HD24T (24 months), valid


@pytest.mark.parametrize(("end", "start", "doc_date"), [
    ("09/30/2026 00:00:00", "01-10-2026", "01102026"),  # 30 is no month: only MM/dd reads it
    ("05/06/2027 00:00:00", "07-05-2027", "07052027"),  # ambiguous: MM/dd ⇒ 6 May, not 5 June
])
def test_the_end_date_inside_sends_month_first_gives_the_next_start(batch, end, start, doc_date):
    """currentContractEndDate as Inside CI sends it (AD-31: 52 of 58 real rows have the
    second part > 12) ⇒ the HD24T contract starts the next day; red when s06a reads it
    day-first again ('09/30/…' no longer parses, '05/06/…' becomes 06-06-2027)."""
    got = _chain(_with_inside(_outputs(batch), RENEWAL_24, "currentContractEndDate", end),
                 "s06a_dates", "s07r_reason_values")
    row = _derived(got, RENEWAL_24)
    assert (row["ngay_bat_dau_ec"], row["so_tai_lieu"].split("/")[1]) == (start, doc_date)
    reasons = {r["ma_nv"]: r["ly_do_loi"] for r in rows(got["s07r_reason_values"]["rows_derived"])}
    assert reasons[RENEWAL_24] == ""  # valid: no E-INSIDE date error


def test_the_id_card_issue_date_inside_sends_with_the_time_is_read_month_first(batch):
    """idCardIssueDate '10/21/2024 00:00:00' (AD-31: every non-null value on CI carries the
    time; a real run failed at s03 on it) ⇒ ngày cấp '21-10-2024' in the eContract file."""
    got = _chain(_with_inside(_outputs(batch), RENEWAL_24, "idCardIssueDate",
                              "10/21/2024 00:00:00"), "s06a_dates", "s07r_reason_values")
    assert _derived(got, RENEWAL_24)["ngay_cap_ec"] == "21-10-2024"
    reasons = {r["ma_nv"]: r["ly_do_loi"] for r in rows(got["s07r_reason_values"]["rows_derived"])}
    assert reasons[RENEWAL_24] == ""
