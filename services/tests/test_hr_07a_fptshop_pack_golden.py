"""WF-HR-07a FPT Shop ``wf_hr_07a_fptshop`` — the row rules on the golden batch (spec
``docs/specs/hr-07-fptshop.html`` R-5, R-10 … R-14, T-16).

Shape, templates and the gate run are in ``test_hr_07a_fptshop_pack.py``. Here:
  * one case per row of the spec table "Bảng điểm lệch FPT Shop" (next contract after 0005 /
    0006 / 0007, 0006 / 0024 without a standard template, the appointment appendix as its own
    document, no reviewer, a missing Mã PX rejects);
  * both legal entities (document number / name style, suffix, organisation, any spelling of
    the entity), both appendices, the level from Inside (AD-21), the 2-contract block as data;
  * the rules are DATA: an edited mapping file changes the result with no workflow change,
    and a value the workflow cannot read rejects the row naming it (unknown entity, unknown
    document-name style, unreadable next-contract rule, a key written twice).
Per-row variants re-run the REAL compiled steps (s06a …) on the frames the golden run bound
(``_run_steps``, as ``test_hr_07a_econtract_import_pack_golden``); mapping variants re-run
the whole batch on an edited copy of the synthetic mapping file (built here, no new fixture).
"""
from __future__ import annotations

import copy
import json
import re
import shutil
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import _interpret, compiled_definition
from services.tests.test_hr_07a_fptshop_pack import (  # noqa: F401 - fixture
    BRANCHES, FILES, INTAKES, TEMPLATES, TENANT, WF, _pack, _steps, batch, rows,
)
from services.tests.test_hr_bhxh_decrease_pack import GOLDEN, _records, _run

BATCH = "h07af_batch_two_entities"
VALID = ["NV-MOCK-0701", "NV-MOCK-0721", "NV-MOCK-0715", "NV-MOCK-0716", "NV-MOCK-0704",
         "NV-MOCK-0717", "NV-MOCK-0722", "NV-MOCK-0718", "NV-MOCK-0719", "NV-MOCK-0725"]
REJECTED = ["NV-MOCK-0703", "NV-MOCK-0705", "NV-MOCK-0720", "NV-MOCK-0712", "NV-MOCK-0702",
            "NV-MOCK-0706", "NV-MOCK-0713", "NV-MOCK-0723", "NV-MOCK-0799", "NV-MOCK-0724"]
WARNED = ["NV-MOCK-0716", "NV-MOCK-0704"]
#: the last join: the frame s06a reads (a per-row edit of a joined cell goes here)
JOINED = "s05f_join_run_inputs"
FPT, VH = "Công ty Cổ phần Bán lẻ KTS FPT", "Công ty Cổ phần Hữu nghị Việt Hàn"
MAPPING = "hr07a-fptshop-mapping-synthetic.xlsx"


def _outputs(batch, case: str = BATCH) -> dict:
    return batch[2][case]["run"]["outputs"]


def _table(outputs: dict, sid: str) -> list[dict]:
    return rows(outputs[sid]["rows_templated"])


def _filled(outputs: dict, branch: str) -> dict[str, dict]:
    """The rows of one template keyed by Mã NV (its Mã PX is ``PPX-MOCK-<n>``)."""
    return {r["so_tai_lieu"].replace("PPX-", "NV-"): r for r in _table(outputs, f"s10_{branch}")}


def _reasons(outputs: dict, sid: str = "s08e_rejected", column: str = "ly_do_loi") -> dict:
    return {r["ma_nv"]: r[column] for r in _table(outputs, sid)}


def _run_steps(outputs: dict, ids: list[str]) -> dict:
    """The named compiled steps, in order, on the bound outputs, as the engine runs them."""
    from services.runtime.executor import _resolve_value

    steps = {s["id"]: s for s in compiled_definition(_pack(), WF)["steps"]}
    vars_ = copy.deepcopy(outputs)
    for sid in ids:
        data = _resolve_value(steps[sid]["inputs"], vars_, fail_loud=True)
        vars_[sid] = _interpret(steps[sid]["config"]["skill_spec"], data, "r", sid,
                                {"tenant_id": TENANT})
    return vars_


def _rerun(outputs: dict, code: str, **cells) -> dict:
    """s06a … s10 (no fill) again with ``cells`` of employee ``code`` changed on the joined frame."""
    out = copy.deepcopy(outputs)
    frame = out[JOINED]["rows_mapped"]
    [row] = [r for r in rows(frame) if r["ma_nv"] == code]
    row.update(cells)
    for name in cells:
        if isinstance(frame, dict) and name not in frame["columns"]:
            frame["columns"].append(name)
            for other in rows(frame):
                other.setdefault(name, None)
    ids = [s["id"] for s in compiled_definition(_pack(), WF)["steps"]]
    last = ids.index("s10_pl_bo_nhiem")
    # no fill (s11): the files need the run's template bytes; the rows are what is pinned
    return _run_steps(out, [i for i in ids[ids.index("s06a_dates"): last + 1]
                            if not i.startswith("s11_")])


def _verdict(out: dict, code: str) -> str:
    """The final reason of ``code`` ('' = valid) after ``_rerun``."""
    return {r["ma_nv"]: r["ly_do_loi"] or "" for r in
            rows(out["s07r_reason_values"]["rows_derived"])}[code]


# ── counts, files, both legal entities ───────────────────────────────────────


def test_every_row_is_valid_in_one_file_or_rejected(batch):
    out = _outputs(batch)
    split = out["s08_split"]
    assert [r["ma_nv"] for r in rows(split["unmatched"])] == VALID
    assert [r["ma_nv"] for r in rows(split["matched"])] == REJECTED
    assert list(_reasons(out, "s08w2_warnings", "canh_bao")) == WARNED
    filled = [code for b in BRANCHES for code in _filled(out, b)]
    assert sorted(filled) == sorted(VALID)  # each valid row in exactly one template
    files = {b: [d["filename"] for d in out[f"s11_{b}"]["report"]["deliverables"]]
             for b in BRANCHES}
    # one file per eContract FORM (AD-15, OQ-16): FPT SHOP's 36-month and KXĐ contracts are two
    # forms, Việt Hàn's are one (VH_36T&KXĐ); red if the split goes back to the legal entity
    assert files == {
        # AD-28: 0701 (FPT SHOP, job title Khối FO) → the FO form; Việt Hàn (no Khối row) → BO
        "hdtv": ["hr07a-fptshop-hdtv-FRTVH-HĐTV.xlsx"],
        "hdtv_fo": ["hr07a-fptshop-hdtv-fo-FO-HDTV-MOCK.xlsx"],
        "hdld12t": ["hr07a-fptshop-hdld12t-VH_12T.xlsx"],
        "hdld36t": ["hr07a-fptshop-hdld36t-HD_THOI-HAN-36-THANG.xlsx",
                    "hr07a-fptshop-hdld36t-VH_36T_KXĐ.xlsx"],
        "hdkxd": ["hr07a-fptshop-hdkxd-HD_KHONG_XAC_DINH_THOI_HAN.xlsx"],
        "pl_chuc_danh": ["hr07a-fptshop-pl-chuc-danh-PLHD_CHUCDANH_VER2.xlsx"],
        "pl_bo_nhiem": ["hr07a-fptshop-pl-bo-nhiem-PHU_LUC_BO_NHIEM_VER2.xlsx"]}
    forms = {b: {r["so_tai_lieu"].replace("PPX-", "NV-"): r["form_ec"]
                 for r in _table(out, f"s10_{b}")} for b in ("hdld36t", "hdkxd")}
    assert forms == {
        "hdld36t": {"NV-MOCK-0715": "HD_THOI-HAN-36-THANG", "NV-MOCK-0704": "VH_36T&KXĐ",
                    "NV-MOCK-0717": "HD_THOI-HAN-36-THANG", "NV-MOCK-0722": "VH_36T&KXĐ"},
        "hdkxd": {"NV-MOCK-0716": "HD_KHONG_XAC_DINH_THOI_HAN"}}
    for prefix, name in (("s12b_rejected_file", "rejected"), ("s13b_warning_file", "warning")):
        assert [d["filename"] for d in out[prefix]["report"]["deliverables"]] == [
            f"hr07a-fptshop-{name}-list.xlsx"]


def test_each_legal_entity_gets_its_own_names_numbers_and_organisation(batch):
    """K-1 / K-5 / R-5 / R-10 / R-12: FPT SHOP ``<INS>_<So_tai_lieu>`` with FRT, VIỆT HÀN
    ``<INS>_<Họ tên>_<So_tai_lieu>`` with FRTVH; Số tài liệu = Mã PX; 'FPTSHOP' / 'VIETHAN'
    as HR spelled them are the same entities (one key, T-12)."""
    out = _outputs(batch)
    fpt = _filled(out, "hdtv_fo")["NV-MOCK-0701"]  # 'FPT SHOP', Khối FO (AD-28)
    vh = _filled(out, "hdtv")["NV-MOCK-0725"]  # 'VIETHAN', form BO
    assert (fpt["so_tai_lieu"], fpt["sohdld"], fpt["ten_tai_lieu"], fpt["ten_to_chuc"]) == (
        "PPX-MOCK-0701", "PPX-MOCK-0701/03112026/THV/FRT",
        "INS-MOCK-01_PPX-MOCK-0701/03112026/THV/FRT", FPT)
    assert (vh["so_hdld"], vh["ten_tai_lieu"], vh["ten_to_chuc"]) == (
        "PPX-MOCK-0725/01102026/THV/FRTVH",
        "INS-MOCK-01_Nhân Viên Mock 25_PPX-MOCK-0725/01102026/THV/FRTVH", VH)
    d12 = _filled(out, "hdld12t")["NV-MOCK-0721"]  # R-12's example shape
    assert d12["ten_tai_lieu"] == "INS-MOCK-01_Nhân Viên Mock 21_PPX-MOCK-0721/15112026/PR4/FRTVH"
    spelled = _filled(out, "hdld36t")["NV-MOCK-0717"]  # 'FPTSHOP'
    assert (spelled["ten_to_chuc"], spelled["so_hdld"][-4:]) == (FPT, "/FRT")
    # the signer and the stamp come from sheet Chức danh BY ENTITY (same job code in both)
    assert (fpt["to_chuc_ten_nguoi_ky_1"], vh["to_chuc_ten_nguoi_ky_1"]) == (
        "Người Ký Mock A", "Người Ký Mock C")
    # AD-16: no FPT Shop form carries the signer's birth date (the HDTV form has no signer
    # block); the signer of the contract forms comes from sheet Chức danh by entity too
    assert "ngay_sinh_ndd" not in fpt and d12["nguoi_dai_dien"] == "Người Ký Mock C"
    # 1.7.0 (AD-26): CC 1 from sheet Chức danh; CC 2 = the run's creator, read from Inside by the
    # SSO employee code — name without diacritics, capitalised (BU: 'Nguyen Van A'), FPT email
    assert (d12["to_chuc_ten_nguoi_duoc_cc"], d12["to_chuc_email_nguoi_duoc_cc"],
            d12["to_chuc_ten_nguoi_duoc_cc_2"], d12["to_chuc_email_nguoi_duoc_cc_2"]) == (
        "Người CC Mẫu 1", "cc1.mau@example.com", "Nguoi Tao Mau", "nguoi.tao.mau@example.com")
    # AD-28: both HĐTV forms carry CC 1 only (BU: no CC 2 on HĐTV); BO's signer / stamp 2 = 1
    for row in (fpt, vh):
        assert (row["to_chuc_ten_nguoi_duoc_cc"], row["to_chuc_email_nguoi_duoc_cc"]) == (
            "Người CC Mẫu 1", "cc1.mau@example.com")
        assert "to_chuc_ten_nguoi_duoc_cc_2" not in row
    assert (vh["to_chuc_ten_nguoi_ky_2"], vh["to_chuc_email_nguoi_ky_2"],
            vh["to_chuc_ten_nguoi_dong_dau_2"], vh["to_chuc_email_nguoi_dong_dau_2"]) == (
        vh["to_chuc_ten_nguoi_ky_1"], vh["to_chuc_email_nguoi_ky_1"],
        vh["to_chuc_ten_nguoi_dong_dau_1"], vh["to_chuc_email_nguoi_dong_dau_1"])
    assert vh["to_chuc_ten_nguoi_ky_1"] == "Người Ký Mock C"
    assert not {"to_chuc_ten_nguoi_ky_2", "to_chuc_ten_nguoi_dong_dau_2"} & set(fpt)


def test_dates_follow_k11(batch):
    """HĐTV: start = companyStartDate, + 60 days − 1; fixed term: day after the
    current end, + N months − 1 day; KXĐ: no end — the FPT SHOP KXĐ form has no end / term
    column, Việt Hàn's shared 36T&KXĐ form leaves them blank; Loai_HDLD / THOI_HAN from sheet
    Hợp đồng."""
    out = _outputs(batch)
    hdtv = _filled(out, "hdtv_fo")["NV-MOCK-0701"]
    assert (hdtv["ngay_bat_dau"], hdtv["ngay_bat_dau_2"], hdtv["ngay_ket_thuc"]) == (
        "03/11/2026", "03/11/2026", "01/01/2027")
    bo = _filled(out, "hdtv")["NV-MOCK-0725"]
    assert (bo["ngaybatdau"], bo["ngayhieuluc2"], bo["ngayketthuc"]) == (
        "01/10/2026", "01/10/2026", "29/11/2026")
    assert _filled(out, "hdld12t")["NV-MOCK-0721"]["ngayketthuc"] == "14/11/2027"
    fixed, vh_open = (_filled(out, "hdld36t")[c] for c in ("NV-MOCK-0715", "NV-MOCK-0722"))
    assert (fixed["ngayhieuluc"], fixed["ngayketthuc"], fixed["loai_hdld"], fixed["thoi_han"]) == (
        "15/11/2026", "14/11/2029", "Hợp đồng xác định thời hạn", "36 Tháng")
    assert (vh_open["ngayhieuluc"], vh_open["ngayketthuc"], vh_open["loai_hdld"],
            vh_open["thoi_han"]) == ("15/11/2026", "", "Hợp đồng không xác định thời hạn", "")
    open_ended = _filled(out, "hdkxd")["NV-MOCK-0716"]
    assert (open_ended["ngayhieuluc"], open_ended["loai_hdld"]) == (
        "15/11/2026", "Hợp đồng không xác định thời hạn")
    assert not {"ngayketthuc", "thoi_han"} & set(open_ended)
    assert fixed["luong_bhxh"] == "5.000.000" and _filled(out, "hdld36t")[
        "NV-MOCK-0717"]["luong_bhxh"] == "5.560.000"  # '5.560.000' read, compared, re-dotted


# ── the spec table "Bảng điểm lệch FPT Shop" — one case per row ──────────────


def test_after_0005_no_0005(batch):
    """Row 1: Long Châu allows 0005 → 0005, FPT Shop's sheet Rule warning HĐ does not."""
    assert _reasons(_outputs(batch))["NV-MOCK-0703"] == (
        "HĐ hiện tại trên Inside là 0005: HĐ ký tiếp phải thuộc nhóm '0024,0006,0007, 0008' "
        "(sheet Rule warning HĐ), file ghi 0005")


def test_after_0006_and_0007_follow_the_sheet(batch):
    """Row 2: 0006 → {0024, 0007, 0008} (0704 signs 0007: valid); 0007 → {0024, 0008}: 0705
    signing 0024 passes the rule (its only reason is the template); signing 0005 is refused."""
    out = _outputs(batch)
    assert "NV-MOCK-0704" in _filled(out, "hdld36t")
    assert "Rule warning" not in _reasons(out)["NV-MOCK-0705"]
    got = _rerun(out, "NV-MOCK-0705", ma_hd_ky="0005", khoa_loai="0005")
    assert "HĐ hiện tại trên Inside là 0007: HĐ ký tiếp phải thuộc nhóm '0024, 0008' " \
           "(sheet Rule warning HĐ), file ghi 0005" in _verdict(got, "NV-MOCK-0705")


def test_0006_and_0024_have_no_standard_template(batch):
    """Row 3 (OQ-11): sheet Hợp đồng has no 0006 / 0024 for FPT SHOP ⇒ Bị loại naming code and
    entity; 0720 (current 0012 = any next code) is refused for that only (R-11)."""
    reasons = _reasons(_outputs(batch))
    assert reasons["NV-MOCK-0720"] == "Sheet Hợp đồng không có mã loại HĐ '0006' của pháp nhân 'FPT SHOP'"
    assert reasons["NV-MOCK-0705"] == "Sheet Hợp đồng không có mã loại HĐ '0024' của pháp nhân 'FPT SHOP'"


def test_the_appointment_appendix_is_its_own_document(batch):
    """Row 4 (K-7, R-13): PL BO NHIEM is a document of its own: Ngày ký = Tu_ngay = the
    appointment date (Ngày hiệu lực QĐ — one date for the decision and the appendix, AD-20),
    symbol PLHD of sheet Hợp đồng, no next-contract rule
    (0719's current 0005 is not checked), Thoi_gian_dam_nhiem 30/11/2026 → 29/05/2027 =
    '6 tháng'; PL CHUC DANH likewise with its own date."""
    out = _outputs(batch)
    bn = _filled(out, "pl_bo_nhiem")["NV-MOCK-0719"]
    assert (bn["ngay_ky"], bn["ngayhieuluc_qd_2"], bn["ngayhieuluc_qd_4"],
            bn["ngayketthuc_qd"]) == ("30/11/2026", "30/11/2026", "30/11/2026", "29/05/2027")
    assert (bn["so_phuluc_bn"], bn["thoi_han"], bn["so_quyetdinhbn"],
            bn["ngayhieuluc_qd"], bn["luong_bhxh"], bn["level"]) == (
        "PPX-MOCK-0719/30112026/PLHD/FRT", "6 tháng", "QĐ-MOCK-0719", "30/11/2026", "7.000.000",
        "2.1N")
    cd = _filled(out, "pl_chuc_danh")["NV-MOCK-0718"]
    assert (cd["ngay_ky"], cd["ngayhieuluc_pl"], cd["ngayhieuluc_hd"], cd["so_phuluc_hdld"],
            cd["chuc_danh"]) == ("01/12/2026", "01/12/2026", "15/11/2025",
                                            "PPX-MOCK-0718/01122026/PLHD/FRT", "Chức Danh Mock Mới")


def test_no_reviewer_on_any_fpt_shop_template():
    """Row 5 (OQ-19): no 'Người xem xét' column is required, read or filled."""
    from openpyxl import load_workbook

    text = json.dumps(_pack()["workflows"][-1]["definition"], ensure_ascii=False)
    assert "xem xét" not in text and "xem_xet" not in text
    for path in TEMPLATES.values():
        header = [c.value for c in load_workbook(path)["Import"][1]]
        assert not any("xem xét" in str(h) for h in header), path.name


def test_a_missing_ppx_code_rejects_the_row(batch):
    """Row 6 (K-5): Số tài liệu IS Mã PX, so a row without ppxCode is Bị loại (Long Châu only
    warned); the reason stands alone on an otherwise valid row."""
    out = _outputs(batch)
    assert "Thiếu Mã PX (ppxCode) trên Inside: Số tài liệu là Mã PX" in _reasons(out)["NV-MOCK-0712"]
    got = _rerun(out, "NV-MOCK-0701", ppxCode=None)
    assert _verdict(got, "NV-MOCK-0701") == "Thiếu Mã PX (ppxCode) trên Inside: Số tài liệu là Mã PX"


# ── level from Inside (AD-21), the 2-contract block, appendices, Inside fields ──────────────


def test_level_is_the_fpt_level_on_inside(batch):
    """AD-21 (wf 1.5.0, replaces R-14): the contract level is Inside's fptLevel as it is,
    whatever the Khối — no 2.1N for FO, none for BO ≥ 3.2M; '32M' is only normalised to '3.2M'.
    The BU cases of 02/12 (FO 4.1M, FO 2.4N, BO 4.1M) keep their own level."""
    out = _outputs(batch)
    f36 = _filled(out, "hdld36t")
    assert (f36["NV-MOCK-0715"]["level"], f36["NV-MOCK-0717"]["level"]) == ("2.1N", "3.2M")
    for level, expected in (("4.1M", "4.1M"), ("2.4N", "2.4N"), ("3.3M", "3.3M"),
                            ("3.1M", "3.1M"), ("41M", "4.1M")):
        for code in ("NV-MOCK-0715", "NV-MOCK-0717"):  # 0715 Khối FO, 0717 Khối BO
            got = _rerun(out, code, fptLevel=level)
            [row] = [r for r in rows(got["s10_hdld36t"]["rows_templated"])
                     if r["so_tai_lieu"] == code.replace("NV-", "PPX-")]
            assert row["level"] == expected, (code, level)


def test_document_name_starts_with_the_runner_employee_code(batch):
    """AD-22 (replaces AD-18): Tên tài liệu = <creator code>_… where the code is the run's
    server-owned ``_initiator_employee_code`` (the SSO login's employee_code); a run with no
    code (not an SSO login) rejects every row naming the fix — never a name without it."""
    out = _outputs(batch)
    assert _filled(out, "hdld36t")["NV-MOCK-0717"]["ten_tai_lieu"] == (
        "INS-MOCK-01_PPX-MOCK-0717/15112026/PR5/FRT")
    got = _rerun(out, "NV-MOCK-0717", nguoi_tao="")
    assert _verdict(got, "NV-MOCK-0717").startswith(
        "Không có mã nhân viên của người chạy lượt này")
    steps = {s["id"]: s for s in compiled_definition(_pack(), WF)["steps"]}
    assert steps["s00_run_inputs"]["inputs"]["rows"][0]["ma_nguoi_tao"] == (
        "${_initiator_employee_code?}")


def test_cc2_is_the_runner_read_from_inside_and_a_miss_rejects_the_contract_rows(batch):
    """AD-26 (BU 03/12): the second CC of every contract / appendix form is the person who ran
    the batch — Inside name without diacritics, capitalised ('Nguyen Van A'), FPT email —
    read by the SSO employee code; Inside without that person rejects the forms that carry a CC
    naming the fix, the HDTV form (no CC column) is not touched."""
    from services.runtime.specs.expr_engine import evaluate

    out = _outputs(batch)
    [creator] = rows(out["s03e_creator_cols"]["rows_templated"])
    assert (creator["nguoi_tao"], creator["cc2_ten"], creator["cc2_email"]) == (
        "INS-MOCK-01", "Nguoi Tao Mau", "nguoi.tao.mau@example.com")
    expr = next(d["expr"] for d in _steps()["s03d_creator_cc"]["params"]["derivations"]
                if d["as"] == "cc2_ten")
    assert evaluate(expr, {"employeeName": "  Đỗ  thị KIM  "}) == "Do Thi Kim"
    got = _rerun(out, "NV-MOCK-0717", cc2_ten=None, cc2_email=None)
    assert _verdict(got, "NV-MOCK-0717").startswith(
        "Không đọc được họ tên / email FPT của người chạy lượt này trên Inside")
    got = _rerun(out, "NV-MOCK-0701", cc2_ten=None, cc2_email=None)  # HDTV: no CC column
    assert _verdict(got, "NV-MOCK-0701") == ""


def test_the_two_contract_block_is_data_of_sheet_hop_dong(batch):
    """D-9 / OQ-18: 'Chặn 2 HĐ' = Có (0007) rejects an employee Inside flags; Không (0008) not."""
    out = _outputs(batch)
    blocked = _rerun(out, "NV-MOCK-0715", hasTwoConsecutiveFixedTermContracts=True)
    assert _verdict(blocked, "NV-MOCK-0715") == "Đã có 2 HĐ có thời hạn liên tiếp, loại khỏi danh sách ký"
    free = _rerun(out, "NV-MOCK-0716", hasTwoConsecutiveFixedTermContracts=True)
    assert _verdict(free, "NV-MOCK-0716") == ""


def test_appendix_rows_name_every_missing_field(batch):
    """R-13: a PL BO NHIEM row without its decision and salary names each field; Việt Hàn has
    no appendix in sheet Hợp đồng (OQ-20); a row with both code and template is refused."""
    reasons = _reasons(_outputs(batch))
    assert reasons["NV-MOCK-0706"].split("; ") == [
        "Thiếu Số QĐ bổ nhiệm của phụ lục 'PL BO NHIEM'",
        "Thiếu Mức lương PL của phụ lục 'PL BO NHIEM'"]
    assert reasons["NV-MOCK-0713"] == (
        "Sheet Hợp đồng không có phụ lục 'PL CHUC DANH' của pháp nhân 'VIỆT HÀN'")
    assert reasons["NV-MOCK-0724"].startswith(
        "Dòng file sai: ghi cả Mã loại HĐ mới '0005' và Mã mẫu PL 'PL CHUC DANH'")


def test_the_appointment_length_counts_months_then_days(batch):
    """D-7: whole months from the appointment date to the end + 1 day, the rest in days; an
    end before the start is refused naming both dates."""
    out = _outputs(batch)
    got = _rerun(out, "NV-MOCK-0719", ngay_het_bn="15/05/2027")
    [row] = rows(got["s10_pl_bo_nhiem"]["rows_templated"])
    assert row["thoi_han"] == "5 tháng 16 ngày"
    back = _rerun(out, "NV-MOCK-0719", ngay_het_bn="01/11/2026")
    assert _verdict(back, "NV-MOCK-0719") == (
        "Ngày hết hạn bổ nhiệm '01/11/2026' trước Ngày hiệu lực QĐ '30/11/2026'")


def test_place_of_birth_is_written_and_a_blank_one_rejects_the_row(batch):
    """AD-27 (BU 2026-12-11, ends AD-9): Nơi sinh is filled from Inside's placeOfBirth; blank
    or absent on Inside, the row is Bị loại naming the field, like the other Inside fields."""
    out = _outputs(batch)
    assert _filled(out, "hdtv_fo")["NV-MOCK-0701"]["noi_sinh"] == "Tỉnh Mock"
    assert _verdict(_rerun(out, "NV-MOCK-0701"), "NV-MOCK-0701") == ""
    for blank in ("", None):
        got = _rerun(out, "NV-MOCK-0701", placeOfBirth=blank)
        assert _verdict(got, "NV-MOCK-0701") == "Thiếu nơi sinh (placeOfBirth) trên Inside"
        filled = {r["so_tai_lieu"] for r in rows(got["s10_hdtv_fo"]["rows_templated"])}
        assert "PPX-MOCK-0701" not in filled


def test_an_employee_not_on_inside_or_of_an_unknown_entity_is_rejected(batch):
    reasons = _reasons(_outputs(batch))
    assert reasons["NV-MOCK-0799"] == "Không tìm thấy nhân viên trên Inside"
    assert reasons["NV-MOCK-0723"] == "Pháp nhân 'FPT RETAIL MOCK' không có trong sheet Pháp nhân"
    assert reasons["NV-MOCK-0702"] == (
        "Mã HĐ hiện tại trên Inside '0018' không có trong sheet Rule warning HĐ")


# ── the rules are data: an edited mapping file, no workflow change ───────────


def _mapping_run(tmp_path: Path, edit, case_id: str, *, templates: dict | None = None,
                 succeeded: bool = True) -> dict:
    """The batch case on an edited copy of the synthetic mapping file; its run record.
    ``templates`` = run input → marked template replacing the fixture one; ``succeeded=False``
    = a run expected to stop (its record is returned, the stop is the caller's to pin)."""
    from openpyxl import load_workbook

    files = tmp_path / "golden" / "files"
    files.mkdir(parents=True)
    for path in FILES.glob("hr07a-fptshop-*.xlsx"):
        shutil.copy(path, files / path.name)
    book = load_workbook(files / MAPPING)
    edit(book)
    book.save(files / "hr07a-fptshop-mapping-edited.xlsx")
    lines = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()
    case = next(json.loads(line) for line in lines if f'"{BATCH}"' in line)
    case["id"] = case_id
    case["trigger"]["inputs"]["hdld_mapping"]["fixture_file"] = "hr07a-fptshop-mapping-edited.xlsx"
    case["expect"] = ({"decisions": {"run.status": "succeeded"},
                       "evidence": [{"conclusion": "outputs.s08e_rejected.rows_templated",
                                     "tools": ["ict-hr-profile.getEmployeeProfilesByCodes"]}]}
                      if succeeded else {"decisions": {"run.status": "failed"}, "evidence": [
                          {"conclusion": "run.error",
                           "tools": ["ict-hr-profile.getEmployeeProfilesByCodes"]}]})
    golden = tmp_path / "golden" / f"{WF}.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(case, ensure_ascii=False)]) + "\n", "utf-8")
    code, scores, _ = _run(tmp_path / "run", golden, TENANT, _pack(), intakes=INTAKES,
                           templates={**TEMPLATES, **(templates or {})})
    assert code == 0, scores
    return _records(tmp_path / "run")[case_id]["run"]


def _cell(book, sheet: str, key: tuple, column: str, value) -> None:
    """Set ``column`` of the row whose first cells are ``key`` in ``sheet``."""
    ws = book[sheet]
    header = [c.value for c in ws[1]]
    for row in ws.iter_rows(min_row=2):
        if tuple(c.value for c in row[: len(key)]) == key:
            row[header.index(column)].value = value
            return
    raise AssertionError((sheet, key))


def test_editing_the_next_contract_rule_changes_the_result(tmp_path, batch):
    """R-11 'sửa sheet ⇒ luật đổi': with 0005 added to 0005's group, 0703 (0005 → 0005)
    becomes valid; nothing else of the batch changes."""
    run = _mapping_run(tmp_path, lambda b: _cell(b, "Rule warning HĐ", ("0005",),
                                                 "HĐ ký tiếp phải thuộc nhóm", "0005, 0024, 0006, 0007, 0008"),
                       "h07af_rule_edited")
    assert "NV-MOCK-0703" not in _reasons(run["outputs"])
    assert set(_reasons(_outputs(batch))) - set(_reasons(run["outputs"])) == {"NV-MOCK-0703"}


def test_an_unreadable_next_contract_rule_rejects_naming_it(tmp_path):
    """D-3: a group that is no code list and neither special value ⇒ Bị loại quoting it; an
    employee with no current contract is not concerned."""
    run = _mapping_run(tmp_path, lambda b: _cell(b, "Rule warning HĐ", ("0005",),
                                                 "HĐ ký tiếp phải thuộc nhóm", "theo HĐ trước"),
                       "h07af_rule_unreadable")
    reasons = _reasons(run["outputs"])
    for code in ("NV-MOCK-0715", "NV-MOCK-0716", "NV-MOCK-0717"):
        assert reasons[code] == ("Luật ký tiếp của mã 0005 (sheet Rule warning HĐ) không đọc được: "
                                 "'theo HĐ trước'"), code
    assert "NV-MOCK-0721" not in reasons and "NV-MOCK-0719" not in reasons


def test_an_unknown_document_name_style_rejects_the_entity_naming_it(tmp_path):
    """D-1: 'Kiểu tên tài liệu' outside ins_sohd | ins_hoten_sohd ⇒ every row of that entity
    Bị loại quoting the value (AD-10); the other entity's rows are untouched."""
    run = _mapping_run(tmp_path, lambda b: _cell(b, "Pháp nhân", ("VIỆT HÀN",),
                                                 "Kiểu tên tài liệu", "ins_ten"),
                       "h07af_style_unknown")
    reasons = _reasons(run["outputs"])
    reason = ("Kiểu tên tài liệu 'ins_ten' của pháp nhân '{}' (sheet Pháp nhân) không phải "
              "ins_sohd hoặc ins_hoten_sohd")
    for code, spelled in (("NV-MOCK-0721", "VIỆT HÀN"), ("NV-MOCK-0704", "VIỆT HÀN"),
                          ("NV-MOCK-0722", "VIỆT HÀN"), ("NV-MOCK-0725", "VIETHAN")):
        assert reasons[code] == reason.format(spelled), code
    assert not {"NV-MOCK-0701", "NV-MOCK-0715"} & set(reasons)


def test_a_key_written_twice_rejects_instead_of_doubling_rows(tmp_path):
    """D-2: (FPT SHOP, 0007) written twice in sheet Hợp đồng ⇒ its rows are Bị loại naming the
    count, and no row is duplicated (the sheet is grouped before the join)."""
    def twice(book):
        ws = book["Hợp đồng"]
        row = next(r for r in ws.iter_rows(min_row=2, values_only=True) if r[:2] == ("FPT SHOP", "0007"))
        ws.append(list(row))

    run = _mapping_run(tmp_path, twice, "h07af_key_twice")
    reasons = _reasons(run["outputs"])
    for code, spelled in (("NV-MOCK-0715", "FPT SHOP"), ("NV-MOCK-0717", "FPTSHOP")):
        assert reasons[code] == f"Sheet Hợp đồng ghi 2 dòng cho '0007' của pháp nhân '{spelled}'", code
    assert len(rows(run["outputs"]["s08_split"]["matched"])) + len(
        rows(run["outputs"]["s08_split"]["unmatched"])) == len(VALID) + len(REJECTED)


def test_unknown_contract_codes_in_the_steps_need_no_change(tmp_path):
    """A new code in sheet Hợp đồng (0006 for FPT SHOP, 24 months, slot HDLD36T, its own form)
    makes 0720's row valid with no workflow change (R-11), in a file of its own form."""
    def add(book):
        book["Hợp đồng"].append(["FPT SHOP", "0006", None, "PR6", "HĐLĐ 24 tháng", "HDLD36T",
                                 "HD-MOCK-24", "24", "Hợp đồng xác định thời hạn", "24 Tháng", "Có"])

    run = _mapping_run(tmp_path, add, "h07af_code_added")
    assert "NV-MOCK-0720" not in _reasons(run["outputs"])
    [row] = [r for r in rows(run["outputs"]["s10_hdld36t"]["rows_templated"])
             if r["so_tai_lieu"] == "PPX-MOCK-0720"]
    assert (row["ngayhieuluc"], row["ngayketthuc"], row["thoi_han"], row["form_ec"]) == (
        "15/11/2026", "14/11/2028", "24 Tháng", "HD-MOCK-24")
    assert "hr07a-fptshop-hdld36t-HD-MOCK-24.xlsx" in [
        d["filename"] for d in run["outputs"]["s11_hdld36t"]["report"]["deliverables"]]


# ── one file per eContract form (AD-15, OQ-16) ───────────────────────────────


def test_each_file_holds_its_form_rows_and_no_form_column(batch):
    """The fill step's split on the bound rows of HDLD36T: one workbook per form, each with the
    template's header row and only its own rows; the form column is no cell of any file."""
    import asyncio
    import io

    import pandas as pd
    from openpyxl import load_workbook

    from services.runtime.operations import report
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = _outputs(batch)
    s11 = next(s for s in _pack()["workflows"][-1]["definition"]["steps"]
               if s["id"] == "s11_hdld36t")["params"]
    frame = pd.DataFrame(_table(out, "s10_hdld36t"))
    params = {"deliverables": [{"channel": "download", "format": "xlsx",
                                "filename": s11["filename"], "split_by": s11["split_by"],
                                "template": {"input": "tpl", "sheet": s11["sheet"],
                                             "mode": s11["mode"]}}]}
    ctx = OpContext(expr=ExprEngine(), extra={"template_files": {
        "tpl": TEMPLATES[s11["template_input"]].read_bytes()}})
    art = asyncio.run(report.execute(params, frame, ctx))
    header = [c.value for c in load_workbook(TEMPLATES["tpl_hdld36t"])["Import"][1]]
    got = {}
    for delivery in art.deliveries:
        ws = load_workbook(io.BytesIO(delivery.content))["Import"]
        values = list(ws.values)
        assert list(values[0]) == header and "form_ec" not in str(values)
        got[delivery.filename] = [r[1] for r in values[1:]]  # column B = Số tài liệu (Mã PX)
    assert got == {
        "hr07a-fptshop-hdld36t-HD_THOI-HAN-36-THANG.xlsx": ["PPX-MOCK-0715", "PPX-MOCK-0717"],
        "hr07a-fptshop-hdld36t-VH_36T_KXĐ.xlsx": ["PPX-MOCK-0704", "PPX-MOCK-0722"]}


def test_a_slot_that_is_no_form_layout_rejects_naming_it(tmp_path):
    """The BU file's old combined slot 'HDLD36T&KXD' is none of the six layouts: its rows are
    Bị loại naming it (HR splits it into HDLD36T / HDKXD), no file mixes two forms."""
    run = _mapping_run(tmp_path, lambda b: _cell(
        b, "Hợp đồng", ("FPT SHOP", "0008"), "Template chuẩn sẽ tạo trên Agent (flow 0)",
        "HDLD36T&KXD"), "h07af_slot_combined")
    assert _reasons(run["outputs"])["NV-MOCK-0716"] == (
        "Template chuẩn 'HDLD36T&KXD' (sheet Hợp đồng) không có trong 7 mẫu của quy trình "
        "(HDTV-BO, HDTV-FO, HDLD12T, HDLD36T, HDKXD, PL CHUC DANH, PL BO NHIEM)")
    assert "s11_hdkxd" not in run["outputs"] or not rows(
        run["outputs"]["s10_hdkxd"]["rows_templated"])


def test_a_contract_with_no_form_rejects_naming_it(tmp_path):
    """No eContract form for (VIỆT HÀN, 0005) ⇒ its row is Bị loại naming code and entity —
    a file needs a form to be named and imported."""
    run = _mapping_run(tmp_path, lambda b: _cell(
        b, "Hợp đồng", ("VIỆT HÀN", "0005"),
        "Template hợp đồng Econtract (Tên form trên Econtract)", None), "h07af_form_empty")
    assert _reasons(run["outputs"])["NV-MOCK-0721"] == (
        "Sheet Hợp đồng không có form eContract cho '0005' của pháp nhân 'VIỆT HÀN'")


# ── AD-19 / AD-20: the contract list of 11 columns (BU chat 01/12) ───────────


def test_one_decision_date_fills_the_appendix_and_decision_cells(batch):
    """AD-20: 'Ngày hiệu lực QĐ' is the ONE date of an appendix — PL BO NHIEM writes it in the
    decision cell and every appendix-date cell, PL CHUC DANH in its PL date (red if the PL date
    still came from a column of its own)."""
    out = _outputs(batch)
    bn = _rerun(out, "NV-MOCK-0719", ngay_hl_qd="10/12/2026")
    [row] = rows(bn["s10_pl_bo_nhiem"]["rows_templated"])
    assert (row["ngayhieuluc_qd"], row["ngayhieuluc_qd_2"], row["ngay_ky"]) == (
        "10/12/2026", "10/12/2026", "10/12/2026")
    assert row["so_phuluc_bn"] == "PPX-MOCK-0719/10122026/PLHD/FRT"
    cd = _rerun(out, "NV-MOCK-0718", ngay_hl_qd="05/12/2026")
    [row] = [r for r in rows(cd["s10_pl_chuc_danh"]["rows_templated"])
             if r["so_tai_lieu"] == "PPX-MOCK-0718"]
    assert (row["ngayhieuluc_pl"], row["ngay_ky"]) == ("05/12/2026", "05/12/2026")
    gone = _rerun(out, "NV-MOCK-0718", ngay_hl_qd=None)
    assert _verdict(gone, "NV-MOCK-0718") == "Thiếu Ngày hiệu lực QĐ của phụ lục 'PL CHUC DANH'"


def test_the_current_contract_of_an_appendix_comes_from_inside(batch):
    """AD-19: Số HĐLĐ hiện tại / Ngày hiệu lực HĐLĐ are Inside's contractNumber /
    currentContractStartDate; missing on an appendix row ⇒ Bị loại naming the Inside field;
    an unreadable date rejects appendix rows only; ISO and dd/MM/yyyy are read too."""
    out = _outputs(batch)
    cd = _filled(out, "pl_chuc_danh")["NV-MOCK-0718"]
    assert (cd["so_hdld"], cd["ngayhieuluc_hd"]) == ("HĐLĐ-MOCK-0718", "15/11/2025")
    no_number = _rerun(out, "NV-MOCK-0718", contractNumber=None)
    assert _verdict(no_number, "NV-MOCK-0718") == (
        "Inside không có Số HĐLĐ hiện tại (contractNumber) cho phụ lục 'PL CHUC DANH'")
    no_date = _rerun(out, "NV-MOCK-0719", currentContractStartDate=None)
    assert _verdict(no_date, "NV-MOCK-0719") == ("Inside không có Ngày hiệu lực HĐLĐ hiện tại "
                                                 "(currentContractStartDate) cho phụ lục 'PL BO NHIEM'")
    bad = _rerun(out, "NV-MOCK-0718", currentContractStartDate="không rõ")
    assert _verdict(bad, "NV-MOCK-0718") == ("Ngày hiệu lực HĐLĐ hiện tại trên Inside "
                                             "(currentContractStartDate) 'không rõ' không đọc được")
    assert _verdict(_rerun(out, "NV-MOCK-0701", currentContractStartDate="không rõ"),
                    "NV-MOCK-0701") == ""
    for raw in ("2025-11-15T00:00:00", "15/11/2025"):
        got = _rerun(out, "NV-MOCK-0718", currentContractStartDate=raw)
        [row] = [r for r in rows(got["s10_pl_chuc_danh"]["rows_templated"])
                 if r["so_tai_lieu"] == "PPX-MOCK-0718"]
        assert row["ngayhieuluc_hd"] == "15/11/2025", raw


def test_import_cells_use_slash_dates_and_dotted_salaries(batch):
    """BU FPT Shop 2026-12-03 (spec hr-07-fptshop AD-23): every date cell of the eContract
    import files is dd/MM/yyyy and every salary cell is text with '.' thousands (5.560.000);
    red when a form goes back to dd-MM-yyyy or to a bare number."""
    out = _outputs(batch)
    seen_dates = seen_money = 0
    for branch in BRANCHES:
        for row in _filled(out, branch).values():
            for key, value in row.items():
                if isinstance(value, str) and re.fullmatch(r"\d\d[-/]\d\d[-/]\d{4}", value):
                    assert re.fullmatch(r"\d\d/\d\d/\d{4}", value), (branch, key, value)
                    seen_dates += 1
                if key in ("luong_bhxh", "mucluong"):
                    assert isinstance(value, str) and re.fullmatch(r"\d{1,3}(\.\d{3})+", value), (
                        branch, key, value)
                    seen_money += 1
    assert seen_dates > 20 and seen_money >= 5


def test_salaries_in_the_messages_are_dotted_too(batch):
    """BU 03/12 (1.6.1): the salary mismatch warning reads 5.000.000 / 5.560.000, like the
    import cells — red when a message goes back to the bare number."""
    text = json.dumps(_outputs(batch), ensure_ascii=False)
    assert "HR nhập 5.000.000 khác lương chức danh trên Inside (positionSalary) 5.560.000" in text
    assert "HR nhập 5000000" not in text


# ── AD-28: HĐTV - BO / HĐTV - FO, chosen by Khối (BU 15-16/12/2026) ─────────────────


def _khoi(book, key: tuple, value) -> None:
    """Set 'Khối' of the sheet Chức danh row (PHAPNHAN, Mã chức danh) = ``key``."""
    ws = book["Chức danh"]
    header = [c.value for c in ws[1]]
    pn, code, khoi = (header.index(h) for h in ("PHAPNHAN", "Mã chức danh", "Khối"))
    for row in ws.iter_rows(min_row=2):
        if (row[pn].value, row[code].value) == key:
            row[khoi].value = value
            return
    raise AssertionError(key)


def _hdtv_rows(run: dict, branch: str) -> dict[str, dict]:
    return {r["so_tai_lieu"].replace("PPX-", "NV-"): r
            for r in rows(run["outputs"][f"s10_{branch}"]["rows_templated"])}


def test_a_bo_job_title_signs_on_the_bo_form_and_an_old_template_name_rejects(tmp_path):
    """The same FPT SHOP 0004 row goes to the BO form when its job title is Khối BO — no
    workflow change, the Khối is data of sheet Chức danh; the BO form repeats signer and stamp
    (BU câu 1). A row of sheet Hợp đồng still written 'HDTV' (the 1.8.0 name) is refused naming
    the seven templates, never filled into a form."""
    def edit(book):
        _khoi(book, ("FPTSHOP", "JD-MOCK-01"), "khoi bo")  # any spelling of 'Khối BO'
        _cell(book, "Hợp đồng", ("VIỆT HÀN", "0004"), "Template chuẩn sẽ tạo trên Agent (flow 0)",
              "HDTV")

    run = _mapping_run(tmp_path, edit, "h07af_khoi_bo")
    bo = _hdtv_rows(run, "hdtv")["NV-MOCK-0701"]
    assert "NV-MOCK-0701" not in _hdtv_rows(run, "hdtv_fo")
    assert (bo["form_ec"], bo["so_hdld"], bo["to_chuc_ten_nguoi_ky_2"],
            bo["to_chuc_ten_nguoi_dong_dau_2"], bo["to_chuc_ten_nguoi_duoc_cc"]) == (
        "BO-HDTV-2025", "PPX-MOCK-0701/03112026/THV/FRT", "Người Ký Mock A",
        "Người Đóng Dấu Mock A", "Người CC Mẫu 1")
    assert "hr07a-fptshop-hdtv-BO-HDTV-2025.xlsx" in [
        d["filename"] for d in run["outputs"]["s11_hdtv"]["report"]["deliverables"]]
    assert _reasons(run["outputs"])["NV-MOCK-0725"] == (
        "Template chuẩn 'HDTV' (sheet Hợp đồng) không có trong 7 mẫu của quy trình "
        "(HDTV-BO, HDTV-FO, HDLD12T, HDLD36T, HDKXD, PL CHUC DANH, PL BO NHIEM)")


def test_a_job_title_without_khoi_rejects_naming_it(tmp_path):
    """FPT SHOP splits 0004 by Khối: a job title with a blank Khối cannot pick a form ⇒ Bị
    loại naming the job title; the same job title signing a code not split by Khối (0007,
    0715) is untouched."""
    run = _mapping_run(tmp_path, lambda b: _khoi(b, ("FPTSHOP", "JD-MOCK-01"), None),
                       "h07af_khoi_blank")
    reasons = _reasons(run["outputs"])
    assert reasons["NV-MOCK-0701"] == (
        "Thiếu Khối của chức danh 'JD-MOCK-01' ở sheet Chức danh: sheet Hợp đồng chia '0004' "
        "của pháp nhân 'FPT SHOP' theo Khối")
    assert "NV-MOCK-0715" not in reasons and "NV-MOCK-0715" in _hdtv_rows(run, "hdld36t")


def test_a_khoi_with_no_row_rejects_and_a_blank_khoi_row_takes_it(tmp_path):
    """A Khối sheet Hợp đồng has no 0004 row for ⇒ Bị loại quoting the Khối as HR wrote it;
    with a row of blank Khối for the same code, that row is used (spec AD-28 'không có thì
    dòng trống Khối')."""
    run = _mapping_run(tmp_path, lambda b: _khoi(b, ("FPTSHOP", "JD-MOCK-01"), "Khối Shop"),
                       "h07af_khoi_unknown")
    assert _reasons(run["outputs"])["NV-MOCK-0701"] == (
        "Sheet Hợp đồng không có dòng cho '0004' Khối 'Khối Shop' của pháp nhân 'FPT SHOP'")

    def fallback(book):
        _khoi(book, ("FPTSHOP", "JD-MOCK-01"), "Khối Shop")
        book["Hợp đồng"].append(["FPT SHOP", "0004", None, "THV", "HĐ thử việc", "HDTV-BO",
                                 "HDTV-MOCK-CHUNG", "TV", None, None, "Không"])

    run = _mapping_run(tmp_path / "fallback", fallback, "h07af_khoi_fallback")
    assert "NV-MOCK-0701" not in _reasons(run["outputs"])
    assert _hdtv_rows(run, "hdtv")["NV-MOCK-0701"]["form_ec"] == "HDTV-MOCK-CHUNG"


def test_a_khoi_row_written_twice_rejects_naming_the_count(tmp_path):
    """(FPT SHOP, 0004, Khối FO) twice ⇒ the FO rows are Bị loại naming the count, no row is
    doubled; the key now holds the Khối, so the BO and FO rows of 0004 are no duplicate."""
    def twice(book):
        ws = book["Hợp đồng"]
        row = next(r for r in ws.iter_rows(min_row=2, values_only=True)
                   if r[:3] == ("FPT SHOP", "0004", "Khối FO"))
        ws.append(list(row))

    run = _mapping_run(tmp_path, twice, "h07af_khoi_twice")
    assert _reasons(run["outputs"])["NV-MOCK-0701"] == (
        "Sheet Hợp đồng ghi 2 dòng cho '0004' của pháp nhân 'FPT SHOP'")
    assert "NV-MOCK-0725" not in _reasons(run["outputs"])


def test_a_blank_job_code_on_a_khoi_split_code_rejects_never_drops(batch):
    """Senior review AD-28: Inside has no jobCode for 0701 (FPT SHOP 0004, split by Khối) ⇒
    no Khối, no contract row, no template — the row must be Bị loại naming jobCode (as
    v1_jobCode does for a code not split by Khối), never valid in no file."""
    out = copy.deepcopy(_outputs(batch))
    [row] = [r for r in rows(out["s05b_join_entity"]["rows_mapped"]) if r["ma_nv"] == "NV-MOCK-0701"]
    row["jobCode"] = None
    ids = [s["id"] for s in compiled_definition(_pack(), WF)["steps"]]
    got = _run_steps(out, [i for i in ids[ids.index("s05e_join_job_title"):
                                           ids.index("s10_pl_bo_nhiem") + 1]
                           if not i.startswith("s11_")])
    assert _verdict(got, "NV-MOCK-0701") == (
        "Thiếu mã chức danh (jobCode) trên Inside: sheet Hợp đồng chia '0004' của pháp nhân "
        "'FPT SHOP' theo Khối")
    filled = {r["so_tai_lieu"] for b in BRANCHES for r in rows(got[f"s10_{b}"]["rows_templated"])}
    assert "PPX-MOCK-0701" not in filled


def _drop_column(book, sheet: str, name: str) -> None:
    ws = book[sheet]
    ws.delete_cols([c.value for c in ws[1]].index(name) + 1)


@pytest.mark.parametrize("sheet", ["Hợp đồng", "Chức danh"])
def test_a_mapping_file_without_khoi_stops_naming_the_column(tmp_path, sheet):
    """AD-28 'Chuyển tiếp': the 1.8.0 mapping file (no Khối column) stops the run at the
    sheet's read naming the column — never a run that guesses BO / FO; no file is filled."""
    run = _mapping_run(tmp_path, lambda b: _drop_column(b, sheet, "Khối"), "h07af_no_khoi",
                       succeeded=False)
    step = {"Hợp đồng": "s04e_contract_table", "Chức danh": "s04k_job_title_table"}[sheet]
    assert run["status"] == "failed" and run["error"].startswith(f"{step}:"), run["error"]
    assert "thiếu cột bắt buộc: Khối" in run["error"], run["error"]
    assert not {f"s11_{b}" for b in BRANCHES} & {s["step_id"] for s in run["steps"]}


def test_the_old_bo_template_stops_its_fill_naming_the_marker(tmp_path):
    """AD-28 'Chuyển tiếp': the 1.8.0 HĐTV template still stored (a 'mapx' marker the 1.9.0
    BO select has no column for) stops s11_hdtv naming the marker, never a file with a cell
    left out."""
    from openpyxl import load_workbook

    book = load_workbook(TEMPLATES["tpl_hdtv"])
    ws = book["Import"]
    ws.cell(row=2, column=ws.max_column + 1, value="{{mapx}}")
    old = tmp_path / "hr07a-fptshop-hdtv-v1-template.xlsx"
    book.save(old)
    run = _mapping_run(tmp_path / "m", lambda b: None, "h07af_old_bo_template",
                       templates={"tpl_hdtv": old}, succeeded=False)
    assert run["status"] == "failed" and run["error"].startswith("s11_hdtv:"), run["error"]
    assert "mapx" in run["error"], run["error"]
