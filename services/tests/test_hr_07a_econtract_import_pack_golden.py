"""WF-HR-07a ``wf_hr_07a`` — the row rules on the golden batch (R-2 … R-11, Review Focus 1–5).

Shape, templates and the gate run are in ``test_hr_07a_econtract_import_pack.py``. Here:
  * every row HR sent is either valid (in exactly one eContract file) or Bị loại; a fully
    blank row is neither (Review Focus 3); 15 hợp lệ / 11 Bị loại / 2 Cảnh báo / 5 files;
  * R-7 dates per contract type; salaries are numbers (float when the column has blanks);
  * a code / template / salary HR typed oddly is refused with the RAW value quoted, never
    matched silently (Review Focus 1–2); ``s07r`` puts the value into the reason;
  * a row with every error keeps its reason under the chat cell cap (Review Focus 4);
  * PPX needs ppxCode + employeeRecordNumber, HSNS "0" is valid (R-9);
  * a bad Inside date rejects the row quoting the value — red when its check is reverted
    (Stage 2 ruling); s03 sends the codes as ONE string "a,b,c" (AD-21); a code Inside
    leaves out is E-INSIDE; "no code found" (404 EMPLOYEE_NOT_FOUND) is an Inside error: the
    run stops at s03 with Inside's sentence (AD-22, B 12/11);
  * OQ-T16 (Inside returns a code twice) is pinned as a SKIPPED fail-loud test until B rules.
The code rules (no conversion, no rule on column C — AD-34, fixed table, sheet HĐ symbol,
500) are in ``…_pack_pairs.py``.
The per-row tests re-run the REAL compiled steps (s05a … s07r) on the frames the golden run
bound, the engine's own way (``_resolve_value`` + ``_interpret``): the mock answers its one
default for every code (AD-3), so a per-code Inside variant is made on the frame.
"""
from __future__ import annotations

import copy
import json
import re

import pytest

from services.tests._golden_fake_engine import _interpret, compiled_definition
from services.tests.test_hr_07a_econtract_import_pack import (  # noqa: F401 - fixture
    AEGIS, BRANCHES, FILES, TOOL, WF, _pack, batch, golden_run, rows,
)

BATCH = "h07a_batch_rules_and_rejections"
VALID = ["NV-MOCK-0701", "NV-MOCK-0702", "NV-MOCK-0703", "NV-MOCK-0704", "NV-MOCK-0705",
         "NV-MOCK-0706", "NV-MOCK-0711", "NV-MOCK-0712", "NV-MOCK-0717", "NV-MOCK-0718",
         "NV-MOCK-0719", "NV-MOCK-0721", "NV-MOCK-0722",
         "NV-MOCK-0723"]  # r01–r06, r14, r15, r19, r21–r25 (AD-34: any code + template)
#: 1.9.0 (AD-40): r20 0004 + HD12T is refused — the V3 form HD12T writes Loai_HD and sheet
#: "Phân loại HĐ" gives a trial code no contract type name (named, never filled blank)
REJECTED = ["NV-MOCK-0707", "NV-MOCK-0708", "NV-MOCK-0716", "NV-MOCK-0799", "NV-MOCK-0709",
            "NV-MOCK-0710", "NV-MOCK-0714", "NV-MOCK-0713", "NV-MOCK-0715", "NV-MOCK-0720",
            "NV-MOCK-0724", "NV-MOCK-0725"]  # r07–r13, r16, r17, r20, r26, r27 (AD-35)
WARNED = ["NV-MOCK-0703", "NV-MOCK-0706", "NV-MOCK-0711", "NV-MOCK-0712"]  # r4, r7, r14, r15
#: the frame s06a reads (the last join); a per-row edit of a joined cell goes here
JOINED = "s05c_join_contract_type"
#: the reason of a Mã mẫu that is none of the 4 templates (e_template_nhanh, quoting it as typed)
UNKNOWN_TEMPLATE = "Mẫu '{}' không có trong 4 mẫu của quy trình (HDTV, HD12T, HD24T, HD24T_PLBN)"


def _outputs(batch, case: str = BATCH) -> dict:
    return batch[2][case]["run"]["outputs"]


def _table(outputs: dict, sid: str) -> list[dict]:
    return rows(outputs[sid]["rows_templated"])


def _by_contract(outputs: dict, branch: str) -> dict[str, dict]:
    """The rows of one filled file keyed by Mã NV (the document number starts with it)."""
    key = "contractnumber" if branch == "ppx" else "so_tai_lieu"
    return {r[key].split("/")[0]: r for r in _table(outputs, f"s10_{branch}")}


def _reasons(outputs: dict, sid: str = "s08e_rejected", column: str = "ly_do_loi") -> dict:
    return {r["ma_nv"]: r[column] for r in _table(outputs, sid)}


def _run_steps(outputs: dict, ids: list[str], pack: dict | None = None) -> dict:
    """The named steps of the compiled workflow, in order, on the bound step outputs, as the
    engine runs them (``GoldenEngine._execute``): inputs resolved fail-loud, REAL ops."""
    from services.runtime.executor import _resolve_value

    steps = {s["id"]: s for s in compiled_definition(pack or _pack(), WF)["steps"]}
    vars_ = copy.deepcopy(outputs)
    for sid in ids:
        data = _resolve_value(steps[sid]["inputs"], vars_, fail_loud=True)
        vars_[sid] = _interpret(steps[sid]["config"]["skill_spec"], data, "r", sid,
                                {"tenant_id": "long_chau"})
    return vars_


def _chain(outputs: dict, start: str, stop: str, pack: dict | None = None) -> dict:
    """Steps ``start`` … ``stop`` (contiguous in the compiled workflow), see ``_run_steps``."""
    ids = [s["id"] for s in compiled_definition(pack or _pack(), WF)["steps"]]
    return _run_steps(outputs, ids[ids.index(start): ids.index(stop) + 1], pack)


# ── counts (Review Focus 3) ──────────────────────────────────────────────────


def test_valid_plus_rejected_rows_equal_the_rows_hr_sent(batch):
    """26 data rows = 15 hợp lệ + 11 Bị loại; the fully blank r18 (mid-sheet) is neither
    counted nor listed (1.4.0 put the new-hire row r28 where the trailing blank row was);
    each valid row is in exactly ONE eContract file; 5 files are filled; 4 Cảnh báo (1.8.0
    AD-37: 0703 Inside has no position salary, 0706 differs from Mức lương HĐ); the 11 Bị loại
    and 4 Cảnh báo rows are also in their two Excel list files (1.8.0)."""
    from openpyxl import load_workbook

    ws = load_workbook(FILES / "hr07a-contract-list-synthetic.xlsx").active
    sent = [r[0] for r in ws.iter_rows(min_row=2, values_only=True)
            if any(c not in (None, "") for c in r)]
    assert ws.max_row == 28 and len(sent) == 26  # + r18
    out = _outputs(batch)
    assert [r["Mã NV"] for r in rows(out["s01_contract_list"]["rows"])] == sent
    split = out["s08_split"]
    assert [r["ma_nv"] for r in rows(split["unmatched"])] == VALID
    assert [r["ma_nv"] for r in rows(split["matched"])] == REJECTED
    assert list(_reasons(out)) == REJECTED
    assert list(_reasons(out, "s08w2_warnings", "canh_bao")) == WARNED
    econtract = [code for b in BRANCHES if b != "ppx" for code in _by_contract(out, b)]
    assert sorted(econtract) == VALID  # each valid row in exactly one eContract file
    assert {b: len(_table(out, f"s10_{b}")) for b in BRANCHES} == {
        "hdtv": 1, "hd12t": 5, "hd24t": 4, "hd24t_plbn": 4, "ppx": 13}
    for branch, (_, _, filename) in BRANCHES.items():
        report = out[f"s11_{branch}"]["report"]
        assert [d["filename"] for d in report["deliverables"]] == [filename]
        assert report["row_count"] == len(_table(out, f"s10_{branch}"))
    # 1.8.0: the two lists as Excel files, every listed row, the run page's headers
    lists = {"s12": ("hr07a-rejected-list.xlsx", "s08e_rejected",
                     {"Mã NV": "ma_nv", "Tên NV": "ten_nv", "Mã mẫu": "ma_mau", "Lý do": "ly_do_loi"}),
             "s13": ("hr07a-warning-list.xlsx", "s08w2_warnings",
                     {"Mã NV": "ma_nv", "Tên NV": "ten_nv", "Cảnh báo": "canh_bao"})}
    for (prefix, (filename, source, headers)), sheet in zip(
            lists.items(), ("rejected_sheet", "warning_sheet")):
        report = out[f"{prefix}b_{sheet.split('_')[0]}_file"]["report"]
        assert [d["filename"] for d in report["deliverables"]] == [filename]
        assert report["row_count"] == len(_table(out, source))
        assert report["columns"] == list(headers)  # 1.8.1: declared order, not the key order
        assert _table(out, f"{prefix}a_{sheet}") == [
            {vi: r[col] for vi, col in headers.items()} for r in _table(out, source)]


# ── R-7 dates, salary as a number ────────────────────────────────────────────


def test_dates_follow_r7(batch):
    """HDTV: Long Châu start + probation days − 1; renewals: day after the current end, +N
    months − 1 day (leap year kept); KTH: start only; PLBN: max(QĐ, start) … min(KT, end)."""
    out = _outputs(batch)
    hdtv = _by_contract(out, "hdtv")["NV-MOCK-0701"]
    assert (hdtv["ngay_bat_dau_hd"], hdtv["ngay_ket_thuc_hd"], hdtv["thoi_han_hd"]) == (
        "03-11-2026", "01-01-2027", "60 ngày")
    assert hdtv["so_tai_lieu"] == "NV-MOCK-0701/03112026/THV/FLC"
    hd12t = _by_contract(out, "hd12t")
    assert hd12t["NV-MOCK-0702"]["hieu_luc_hd"] == "14-11-2026 đến ngày 13-11-2027"
    assert hd12t["NV-MOCK-0706"]["hieu_luc_hd"] == "01-03-2027 đến ngày 29-02-2028"
    # 1.9.0 (AD-41): 0024 "HĐLĐ xác định thời hạn" = 06 months on the V3 form
    assert (hd12t["NV-MOCK-0721"]["hieu_luc_hd"], hd12t["NV-MOCK-0721"]["thoi_han_hd"]) == (
        "15-11-2026 đến ngày 14-05-2027", "06 tháng")
    assert hd12t["NV-MOCK-0702"]["thoi_han_hd"] == "."  # 12 months: "." (form V3)
    hd24t = _by_contract(out, "hd24t")
    assert hd24t["NV-MOCK-0703"]["hieu_luc_hd"] == "15-11-2026 đến ngày 14-11-2028"
    assert hd24t["NV-MOCK-0704"]["hieu_luc_hd"] == "15-11-2026"  # không thời hạn
    assert {r["thoi_han_hd"] for r in hd24t.values()} == {"."}  # "Mặc định" on the form
    plbn = _by_contract(out, "hd24t_plbn")["NV-MOCK-0705"]
    assert (plbn["ngay_ky"], plbn["ngay_bat_dau_bn"], plbn["ngay_bat_dau_pl"],
            plbn["hieu_luc_pl"]) == ("01-12-2026", "15-12-2026", "15-12-2026",
                                     "từ ngày 15-12-2026 đến ngày 30-06-2027")
    assert (plbn["level_hd"], plbn["level_pl"], plbn["muc_luong_pl"], plbn["thoi_han_hd"]) == (
        "2.1N", "3.2M", 5812000.0, ".")
    ppx = _by_contract(out, "ppx")
    assert [(ppx[c]["startdate"], ppx[c]["expecteddateto"]) for c in (
        "NV-MOCK-0701", "NV-MOCK-0702", "NV-MOCK-0704", "NV-MOCK-0706")] == [
        ("03/11/2026", "01/01/2027"), ("14/11/2026", "13/11/2027"), ("15/11/2026", ""),
        ("01/03/2027", "29/02/2028")]
    # AD-10: number cell, "4.812.000" text — the same number in the file (float: blanks)
    assert (hdtv["muc_luong_hd"], hd12t["NV-MOCK-0702"]["muc_luong_hd"]) == (4812000.0,) * 2
    assert all(isinstance(r[col], float) for b, col in (("hd12t", "muc_luong_hd"),
                                                         ("hd24t", "muc_luong_hd"))
               for r in _table(out, f"s10_{b}"))


# ── Review Focus 1–2, 4 ──────────────────────────────────────────────────────


def test_codes_and_salary_variants_fail_loud_with_the_value_quoted(batch):
    """r16 Mã loại HĐ typed as the NUMBER 5, r17 Mã mẫu "HD12T " (trailing space), r09 salary
    "4.812.000,50": each row is refused with exactly its own reason quoting the raw value;
    "HD12T " is not matched to HD12T; "4,812,000" (r10) is a valid salary — r10 fails on
    Inside only. The number 5 is no code the workflow can look up: every missing value is
    named with the code as read (AD-34, no "outside the 7 codes" rule)."""
    out = _outputs(batch)
    reasons = _reasons(out)
    assert reasons["NV-MOCK-0713"].split("; ") == [
        "Sheet Phân loại HĐ không có ký hiệu Hợp đồng của mã loại HĐ '5'",
        "Sheet Phân loại HĐ không có Tên loại Hợp đồng (Loai_HD) của mã loại HĐ '5'",
        "Chưa có thời hạn của mã loại HĐ '5' trong quy trình",
        "Chưa có ký hiệu tên tài liệu của mã loại HĐ '5' trong quy trình"]
    assert reasons["NV-MOCK-0715"] == UNKNOWN_TEMPLATE.format("HD12T ")
    assert reasons["NV-MOCK-0716"] == ("Dòng file sai: Mức lương HĐ '4.812.000,50' không phải "
                                       "số tiền dương (ví dụ 4812000 hoặc 4.812.000)")
    assert reasons["NV-MOCK-0799"] == "Không tìm thấy nhân viên trên Inside"
    assert {r["ma_nv"]: r["ma_mau"] for r in _table(out, "s08e_rejected")}["NV-MOCK-0715"] \
        == "HD12T "  # what HR typed, shown as is
    assert "NV-MOCK-0715" not in _by_contract(out, "hd12t")


def test_reasons_quote_the_raw_value(batch):
    """``s07r_reason_values`` turns the static reason's ``§column§`` token into the row's own
    cell: without it the reason would read "Mã loại HĐ '§ma_loai_hd§' …"."""
    out = _outputs(batch)
    static = {r["ma_nv"]: r["ly_do_loi"] for r in rows(out["s07_errors"]["checked"])}
    final = {r["ma_nv"]: r["ly_do_loi"] for r in rows(out["s07r_reason_values"]["rows_derived"])}
    for code, token, value in (("NV-MOCK-0713", "§ma_hd_ky§", "'5'"),
                               ("NV-MOCK-0715", "§ma_mau§", "'HD12T '"),
                               ("NV-MOCK-0716", "§muc_luong§", "'4.812.000,50'")):
        assert f"'{token}'" in static[code] and value not in static[code], code
        assert value in final[code] and "§" not in final[code], code
    shown = [*_reasons(out).values(), *_reasons(out, "s08w2_warnings", "canh_bao").values()]
    assert not any("§" in text for text in shown)
    assert _reasons(out, "s08w2_warnings", "canh_bao")["NV-MOCK-0711"] == (
        'HR nhập "Nhân Viên Mock 11", Inside là "Nhân Viên Mock Khác Tên"')


def test_a_row_with_every_error_keeps_its_reason_under_500_chars(batch):
    """Review Focus 4: r13 (NV-MOCK-0714) hits every check it can; the reasons stay apart
    and under ``CHAT_CELL_MAX_CHARS`` so the Cowork card still shows the Bị loại table."""
    from services.runtime.ai.chat_card_run_result import CHAT_CELL_MAX_CHARS

    reason = _reasons(_outputs(batch))["NV-MOCK-0714"]
    assert reason.split("; ") == [
        "Dòng file sai: thiếu Mức lương HĐ",
        "Thiếu Ngày quyết định của phụ lục bổ nhiệm",
        "Thiếu Ngày kết thúc của phụ lục bổ nhiệm",
        "Thiếu Mức lương phụ lục của phụ lục bổ nhiệm",
        "Thiếu số CCCD (idCardNumber) trên Inside",
        "Thiếu ngày hết hạn HĐ hiện tại (currentContractEndDate) trên Inside",
        'Level FPT "x" không chuẩn hoá được']
    assert CHAT_CELL_MAX_CHARS == 500 and len(reason) < CHAT_CELL_MAX_CHARS


def test_a_contract_needing_the_end_date_is_rejected_when_inside_has_none(batch):
    """AD-35 (B 2026-11-15 "loại"; replaces AD-33): NV-MOCK-0725 (0005 + HD12T) has no
    ``currentContractEndDate`` on Inside, so the start date cannot be computed: the row is
    Bị loại with one clear reason, in no file, and no Cảnh báo. Red when the check is removed
    (the row then slips through with a blank start date)."""
    out = _outputs(batch)
    assert _reasons(out)["NV-MOCK-0725"] == (
        "Thiếu ngày hết hạn HĐ hiện tại (currentContractEndDate) trên Inside")
    assert all("NV-MOCK-0725" not in _by_contract(out, b) for b in BRANCHES)
    assert "NV-MOCK-0725" not in _reasons(out, "s08w2_warnings", "canh_bao")
    reverted = _chain(out, "s06a_dates", "s07r_reason_values",
                      _without_check("v1_currentContractEndDate"))
    assert _verdicts(reverted)["NV-MOCK-0725"] == ""  # passes clean without the check


@pytest.mark.parametrize("template", ["HDTV", "HD12T", "HD24T"])
def test_a_probation_contract_never_needs_the_end_date_whatever_the_template(batch, template):
    """BU 14/11: "bắt lỗi này với HĐ thử việc thì không đúng". The check follows the contract
    to SIGN (thời hạn of column C), not the template HR chose: 0018 with no end date on Inside
    is never refused for it, even on a fixed-term template (AD-34 allows any pair)."""
    out = _with_inside(_outputs(batch), "NV-MOCK-0701", "currentContractEndDate", None)
    [joined] = [r for r in rows(out[JOINED]["rows_mapped"]) if r["ma_nv"] == "NV-MOCK-0701"]
    joined["ma_mau"] = template
    got = _chain(out, "s06a_dates", "s07r_reason_values")
    assert "currentContractEndDate" not in _verdicts(got)["NV-MOCK-0701"]


def test_ppx_rows_need_ppx_code_and_record_number_and_zero_is_valid(batch):
    """R-9: r01's HSNS "0" is a value (kept as text "0"); r15 (no ppxCode) is in its HD12T
    file but not in PPX, with its Cảnh báo; every PPX row has both values."""
    out = _outputs(batch)
    ppx = _by_contract(out, "ppx")
    assert sorted(ppx) == sorted(set(VALID) - {"NV-MOCK-0712"})
    assert (ppx["NV-MOCK-0701"]["employeerecordnumber"], ppx["NV-MOCK-0701"]["employeeid"]) == (
        "0", "PPX-MOCK-0701")
    assert all(r["employeeid"] and r["employeerecordnumber"] not in (None, "")
               for r in ppx.values())
    assert {r["action"] for r in ppx.values()} == {"CREATE"}
    assert {r["includingprobationperiod"] for r in ppx.values()} == {"N"}
    assert "NV-MOCK-0712" in _by_contract(out, "hd12t")
    assert _reasons(out, "s08w2_warnings", "canh_bao")["NV-MOCK-0712"] == (
        "Thiếu mã PeopleX (ppxCode), không vào file PPX")


# ── Inside dates (Stage 2 ruling: red when the check is reverted) ────────────

#: A well-shaped date that is no day: it passes the tool's output pattern
#: (``^([0-9]{2}/[0-9]{2}/[0-9]{4})?$``; currentContractEndDate and idCardIssueDate also take
#: `` HH:mm:ss``, AD-23 / AD-31 — an ISO text would be refused at the hub gate) and still must
#: not reach a contract. Those two are MM/dd/yyyy HH:mm:ss (month first, as Inside CI sends
#: them, AD-31): 02/30 and 02/31 are no day. A datetime WITHOUT the time the real API always
#: sends is refused too (s06a reads ONE declared format, no fallback).
#: (code, template, field, value, label)
BAD_DATES = [
    ("NV-MOCK-0701", "HDTV", "dateOfBirth", "31/02/1998", "Ngày sinh"),
    ("NV-MOCK-0702", "HD12T", "dateOfBirth", "31/02/1998", "Ngày sinh"),
    ("NV-MOCK-0703", "HD24T", "dateOfBirth", "31/02/1998", "Ngày sinh"),
    ("NV-MOCK-0705", "HD24T_PLBN", "dateOfBirth", "31/02/1998", "Ngày sinh"),
    ("NV-MOCK-0702", "HD12T", "idCardIssueDate", "02/31/2021 00:00:00", "Ngày cấp CCCD"),
    ("NV-MOCK-0702", "HD12T", "idCardIssueDate", "01/01/2021", "Ngày cấp CCCD"),
    ("NV-MOCK-0701", "HDTV", "longChauStartDate", "31/11/2026", "Ngày vào Long Châu"),
    ("NV-MOCK-0702", "HD12T", "currentContractEndDate", "02/30/2027 00:00:00",
     "Ngày hết hạn HĐ hiện tại"),
    ("NV-MOCK-0703", "HD24T", "currentContractEndDate", "02/30/2027 00:00:00",
     "Ngày hết hạn HĐ hiện tại"),
    ("NV-MOCK-0705", "HD24T_PLBN", "currentContractEndDate", "02/30/2027 00:00:00",
     "Ngày hết hạn HĐ hiện tại"),
    ("NV-MOCK-0702", "HD12T", "currentContractEndDate", "11/13/2026",
     "Ngày hết hạn HĐ hiện tại"),
    # the day-first order the design first assumed (13 is no month): refused, not swapped
    ("NV-MOCK-0702", "HD12T", "currentContractEndDate", "13/11/2026 00:00:00",
     "Ngày hết hạn HĐ hiện tại"),
]
#: The format each Inside date is read with (s06a ``column_formats``), as its reason says.
DATE_HINT = {"currentContractEndDate": "ngày giờ MM/dd/yyyy HH:mm:ss",
             "idCardIssueDate": "ngày giờ MM/dd/yyyy HH:mm:ss"}


def _with_inside(outputs: dict, code: str, field: str, value) -> dict:
    """The bound outputs with one Inside field of one employee changed (the joined frame
    s06a reads), every other row as the golden run bound it."""
    edited = copy.deepcopy(outputs)
    [row] = [r for r in rows(edited[JOINED]["rows_mapped"])
             if r["ma_nv"] == code]
    row[field] = value
    return edited


def _without_check(check_id: str, pack: dict | None = None) -> dict:
    """A COPY of the finished pack with one s07 check removed (the repo file is untouched)."""
    pack = copy.deepcopy(pack or _pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"]
                if s["id"] == "s07_errors")
    before = len(step["params"]["checks"])
    step["params"]["checks"] = [c for c in step["params"]["checks"] if c["id"] != check_id]
    assert len(step["params"]["checks"]) == before - 1, check_id
    return pack


@pytest.mark.parametrize(("code", "template", "field", "value", "label"), BAD_DATES,
                         ids=[f"{f}-{t}-{v}" for _, t, f, v, _ in BAD_DATES])
def test_a_bad_inside_date_rejects_the_row_quoting_the_value(batch, code, template, field,
                                                             value, label):
    from tools.mcp_mock import load_fixture

    tool = next(t for t in load_fixture(AEGIS)["tools"] if t["name"] == TOOL)
    pattern = tool["output_schema"]["properties"]["items"]["items"]["properties"][field]
    assert re.fullmatch(pattern["pattern"], value)  # reachable through the hub's gate
    out = _outputs(batch)
    assert {r["ma_nv"]: r["ma_mau"] for r in rows(out["s02_rename"]["rows_templated"])}[
        code] == template
    edited = _with_inside(out, code, field, value)
    got = _chain(edited, "s06a_dates", "s07r_reason_values")
    reasons = {r["ma_nv"]: r["ly_do_loi"] for r in rows(got["s07r_reason_values"]["rows_derived"])}
    hint = DATE_HINT.get(field, "ngày dd/MM/yyyy")
    assert reasons[code] == f"{label} ({field}) trên Inside '{value}' không đọc được (cần {hint})"
    before = {r["ma_nv"]: r["ly_do_loi"] for r in rows(out["s07r_reason_values"]["rows_derived"])}
    assert before[code] == ""  # the good row of the golden is valid
    assert {k: v for k, v in reasons.items() if k != code} == \
        {k: v for k, v in before.items() if k != code}  # every other row unchanged
    # red when reverted: without its check the row passes CLEAN (a blank date / broken
    # document number would be filled into the file)
    reverted = _chain(edited, "s06a_dates", "s07r_reason_values",
                      _without_check(f"v1_ngay_sai_{field}"))
    [row] = [r for r in rows(reverted["s07r_reason_values"]["rows_derived"])
             if r["ma_nv"] == code]
    assert row["ly_do_loi"] == "", row["ly_do_loi"]


# ── V5 level FPT: the Inside form "2.1N" and the short form "21N" (AD-25) ─────

LEVEL_ROW = "NV-MOCK-0702"  # r02: a valid HD12T row (a template that shows the level)


def _level_row(got: dict, code: str = LEVEL_ROW) -> dict:
    [row] = [r for r in rows(got["s06b_texts"]["rows_derived"]) if r["ma_nv"] == code]
    return row


def test_the_golden_reads_both_level_forms_inside_sends(batch):
    """The mock answers "2.1N" (Inside CI, 12/11) for most rows and "21N" for 0703: both
    come out "2.1N" (red when s06b reverts to the 21N-only rule: 0702 would be V5)."""
    from tools.mcp_mock import load_fixture

    tool = next(t for t in load_fixture(AEGIS)["tools"] if t["name"] == TOOL)
    sent = {r["employeeCode"]: r["fptLevel"] for r in tool["fixtures"]["default"]["items"]}
    assert (sent[LEVEL_ROW], sent["NV-MOCK-0703"]) == ("2.1N", "21N")
    out = _outputs(batch)
    for code in (LEVEL_ROW, "NV-MOCK-0703"):
        assert _level_row(out, code)["level_fpt_chuan"] == "2.1N"
        assert code not in _reasons(out)  # valid, not Bị loại


@pytest.mark.parametrize(("value", "level"), [("2.1N", "2.1N"), ("21N", "2.1N"),
                                              ("3.4M", "3.4M"), ("34M", "3.4M")])
def test_level_fpt_takes_the_inside_form_and_the_short_form(batch, value, level):
    got = _chain(_with_inside(_outputs(batch), LEVEL_ROW, "fptLevel", value),
                 "s06a_dates", "s08_split")
    row = _level_row(got)
    assert (row["level_fpt_chuan"], row["level_pl"]) == (level, level)
    assert _verdicts(got)[LEVEL_ROW] == "" and _is_valid(got, LEVEL_ROW)


@pytest.mark.parametrize("value", ["ABC", "2.1", "21", "2..1N", "2,1N", "2.1NN", "12.1N"])
def test_a_level_fpt_in_neither_form_is_v5_quoting_it(batch, value):
    got = _chain(_with_inside(_outputs(batch), LEVEL_ROW, "fptLevel", value),
                 "s06a_dates", "s08_split")
    assert _level_row(got)["level_fpt_chuan"] == ""
    assert _verdicts(got)[LEVEL_ROW] == f'Level FPT "{value}" không chuẩn hoá được'
    assert not _is_valid(got, LEVEL_ROW)


# ── V2 reads "chặn 2 HĐ" of the contract to SIGN, from the fixed table (AD-32) ──

BLOCK_ROW = "NV-MOCK-0707"  # r07: 0005 + HD12T (chặn Có); Inside flag true ⇒ V2
KTH_ROW = "NV-MOCK-0704"  # r04: 0008 + HD24T (chặn Không)
V2 = "Đã có 2 HĐ có thời hạn liên tiếp, loại khỏi danh sách ký"
FLAG = "hasTwoConsecutiveFixedTermContracts"
FLAG_MISSING = f"Thiếu cờ đã có 2 HĐ có thời hạn liên tiếp ({FLAG}) trên Inside"


def _verdicts(got: dict) -> dict[str, str]:
    return {r["ma_nv"]: r["ly_do_loi"] for r in rows(got["s07r_reason_values"]["rows_derived"])}


def _is_valid(got: dict, code: str) -> bool:
    return code in [r["ma_nv"] for r in rows(got["s08_split"]["unmatched"])]


def test_the_block_follows_the_contract_to_sign(batch):
    """r07 signs 0005 (Có): V2 in the golden. r04 signs 0008 (Không): the same "already 2
    contracts" flag lets it through (the fixed table, keyed by the code HR wrote)."""
    out = _outputs(batch)
    assert _reasons(out)[BLOCK_ROW] == V2
    signs = {r["ma_nv"]: (r["ma_hd_ky"], r["chan_2hd"])
             for r in rows(out["s06a_dates"]["rows_derived"])}
    assert (signs[BLOCK_ROW], signs[KTH_ROW]) == (("0005", "Có"), ("0008", "Không"))
    got = _chain(_with_inside(out, KTH_ROW, FLAG, True), "s06a_dates", "s08_split")
    assert _verdicts(got)[KTH_ROW] == "" and _is_valid(got, KTH_ROW)


@pytest.mark.parametrize("flag", [None, float("nan"), ""], ids=["null", "nan", "blank"])
def test_a_missing_inside_flag_on_a_blocking_type_rejects_the_row(batch, flag):
    """r07 signs a "Có" contract: Inside not saying whether the employee already has 2
    fixed-term contracts must not give a 3rd one silently (AD-19). Red when ``v2_co_thieu``
    is reverted: the row is valid."""
    out = _outputs(batch)
    edited = _with_inside(out, BLOCK_ROW, FLAG, flag)
    got = _chain(edited, "s06a_dates", "s08_split")
    assert _verdicts(got)[BLOCK_ROW] == FLAG_MISSING and not _is_valid(got, BLOCK_ROW)
    reverted = _chain(edited, "s06a_dates", "s08_split", _without_check("v2_co_thieu"))
    assert _verdicts(reverted)[BLOCK_ROW] == "" and _is_valid(reverted, BLOCK_ROW)


@pytest.mark.parametrize(("code", "flag"), [(KTH_ROW, None), (BLOCK_ROW, False)],
                         ids=["null-khong", "false-co"])
def test_the_inside_flag_is_not_needed_when_the_type_does_not_block(batch, code, flag):
    """A "Không" contract does not read the flag (null passes); false on "Có" passes."""
    got = _chain(_with_inside(_outputs(batch), code, FLAG, flag), "s06a_dates", "s08_split")
    assert _verdicts(got)[code] == "" and _is_valid(got, code)


# ── blank Khối in the mapping (AD-20) ───────────────────────────────────────


def _with_mapping(outputs: dict, code: str, column: str, value) -> dict:
    """The bound outputs with one mapping cell (sheet Chức danh / HĐ) of one row changed."""
    edited = copy.deepcopy(outputs)
    [row] = [r for r in rows(edited[JOINED]["rows_mapped"])
             if r["ma_nv"] == code]
    assert column in row, column
    row[column] = value
    return edited


def test_the_khoi_check_covers_exactly_the_templates_that_show_the_level():
    """The scope comes from the marker map: the templates whose select fills ``level_hd``."""
    steps = {s["id"]: s for s in _pack()["workflows"][0]["definition"]["steps"]}
    [check] = [c for c in steps["s07_errors"]["params"]["checks"] if c["id"] == "v4_khoi"]
    [scope] = [c["value"] for c in check["conditions"] if c["column"] == "ma_mau"]
    names = {"hdtv": "HDTV", "hd12t": "HD12T", "hd24t": "HD24T", "hd24t_plbn": "HD24T_PLBN"}
    uses = [names[b] for b in names
            if any(c["field"] == "level_hd" for c in steps[f"s10_{b}"]["params"]["columns"])]
    assert scope == uses == ["HD12T", "HD24T", "HD24T_PLBN"]


@pytest.mark.parametrize(("code", "template"), [("NV-MOCK-0702", "HD12T"),
                                                ("NV-MOCK-0703", "HD24T"),
                                                ("NV-MOCK-0705", "HD24T_PLBN")])
def test_a_blank_khoi_rejects_a_row_whose_file_shows_the_level(batch, code, template):
    """A blank Khối used to read as "not Khối Shop", so the level was computed for non-Shop
    with no warning. Red when ``v4_khoi`` is reverted: the row is valid."""
    out = _outputs(batch)
    assert {r["ma_nv"]: r["ma_mau"] for r in rows(out["s02_rename"]["rows_templated"])}[
        code] == template
    edited = _with_mapping(out, code, "Khối", None)
    got = _chain(edited, "s06a_dates", "s08_split")
    assert _verdicts(got)[code] == "Thiếu Khối ở sheet Chức danh" and not _is_valid(got, code)
    reverted = _chain(edited, "s06a_dates", "s08_split", _without_check("v4_khoi"))
    assert _verdicts(reverted)[code] == "" and _is_valid(reverted, code)


def test_a_blank_khoi_does_not_reject_a_probation_contract(batch):
    """HDTV shows no level, so its Khối is not needed."""
    got = _chain(_with_mapping(_outputs(batch), "NV-MOCK-0701", "Khối", ""), "s06a_dates",
                 "s08_split")
    assert _verdicts(got)["NV-MOCK-0701"] == "" and _is_valid(got, "NV-MOCK-0701")


# ── a code / template typed with a space (Review Focus 1, AD-T5-2, AD-34) ────

#: AD-T5-2: s02 copies the HR code into ``khoa_loai_hd``; s05c joins on the copy
#: (``table_lookup`` trims its keys). 1.5.0 (AD-34): s06a trims the code it signs
#: (``ma_hd_ky``), so a code typed with a space IS that code; the template is compared as
#: typed, so "HD12T " is none of the 4 templates. Pinned on r02 (NV-MOCK-0702 = 0005 + HD12T,
#: valid).
SPACED_ROW = "NV-MOCK-0702"
SPACED_IDS = ["s02_rename", "s05a_join_inside", "s05b_join_job_title",
              "s05c_join_contract_type", "s06a_dates", "s06b_texts", "s07_errors",
              "s07w_warnings", "s07r_reason_values", "s08_split",
              *(f"s09_{b}" for b in BRANCHES)]


def _typed(outputs: dict, column: str, value: str) -> dict:
    """The bound outputs with one cell of r02 as HR typed it (s02 onward re-run)."""
    edited = copy.deepcopy(outputs)
    [row] = [r for r in rows(edited["s01_contract_list"]["rows"]) if r["Mã NV"] == SPACED_ROW]
    row[column] = value
    return edited


def _verdict(got: dict) -> tuple[str, bool, list[str]]:
    """r02's reason, whether it is a valid row, and the files (s09 partitions) it reaches."""
    [row] = [r for r in rows(got["s07r_reason_values"]["rows_derived"])
             if r["ma_nv"] == SPACED_ROW]
    valid = SPACED_ROW in [r["ma_nv"] for r in rows(got["s08_split"]["unmatched"])]
    files = [b for b in BRANCHES
             if SPACED_ROW in [r["ma_nv"] for r in rows(got[f"s09_{b}"]["matched"])]]
    return row["ly_do_loi"], valid, files


def _others_unchanged(before: dict, got: dict) -> None:
    old = {r["ma_nv"]: r["ly_do_loi"] for r in rows(before["s07r_reason_values"]["rows_derived"])}
    new = {r["ma_nv"]: r["ly_do_loi"] for r in rows(got["s07r_reason_values"]["rows_derived"])}
    assert {k: v for k, v in new.items() if k != SPACED_ROW} == \
        {k: v for k, v in old.items() if k != SPACED_ROW}


def test_the_clean_row_is_a_valid_hd12t_row(batch):
    """The control of the two tests below: r02 as sent, re-run the same way."""
    out = _outputs(batch)
    sent = {r["Mã NV"]: r for r in rows(out["s01_contract_list"]["rows"])}[SPACED_ROW]
    assert (sent["Mã loại HĐ mới"], sent["Mã mẫu"]) == ("0005", "HD12T")
    assert _verdict(_run_steps(out, SPACED_IDS)) == ("", True, ["hd12t", "ppx"])


@pytest.mark.parametrize("value", ["HD12T ", " HD12T", "hd12t", "HD12", "HD36T"])
def test_a_template_none_of_the_four_is_refused_quoting_it(batch, value):
    """AD-34: the only rule on Mã mẫu — one of the 4 templates, as typed ("HD12T " is not
    HD12T). Refused by ``e_template_nhanh`` quoting the raw value, no file. Red when the rule
    is removed: the row is VALID and reaches PPX only (silently missing from eContract)."""
    out = _outputs(batch)
    got = _run_steps(_typed(out, "Mã mẫu", value), SPACED_IDS)
    assert _verdict(got) == (UNKNOWN_TEMPLATE.format(value), False, [])
    _others_unchanged(out, got)
    reverted = _run_steps(_typed(out, "Mã mẫu", value), SPACED_IDS,
                          _without_check("e_template_nhanh"))
    assert _verdict(reverted) == ("", True, ["ppx"])


@pytest.mark.parametrize("value", [" 0005", "0005 ", "  0005  "])
def test_a_code_typed_with_a_space_is_the_same_code(batch, value):
    """AD-34: column C carries no rule; s06a trims it, so " 0005" signs 0005 — PR4 (sheet HĐ),
    12 months, HĐ12TH, the same contract as the clean row. Red when ``ma_hd_ky`` reads the raw
    cell again: the row is refused (no thời hạn / ký hiệu tên tài liệu for ' 0005')."""
    out = _outputs(batch)
    got = _run_steps(_typed(out, "Mã loại HĐ mới", value), SPACED_IDS)
    assert _verdict(got) == ("", True, ["hd12t", "ppx"])
    [row] = [r for r in rows(got["s06a_dates"]["rows_derived"]) if r["ma_nv"] == SPACED_ROW]
    clean = {r["ma_nv"]: r for r in rows(out["s06a_dates"]["rows_derived"])}[SPACED_ROW]
    keys = ("ma_hd_ky", "ky_hieu_hd", "thoi_han", "ky_hieu_ten_tl", "so_tai_lieu")
    assert {k: row[k] for k in keys} == {k: clean[k] for k in keys}
    assert (row["ma_hd_ky"], row["ky_hieu_hd"], row["ky_hieu_ten_tl"]) == ("0005", "PR4",
                                                                          "HĐ12TH")
    _others_unchanged(out, got)
    pack = copy.deepcopy(_pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"] if s["id"] == "s06a_dates")
    [der] = [d for d in step["params"]["derivations"] if d["as"] == "ma_hd_ky"]
    der["expr"] = "cell_text(ma_loai_hd)"
    reverted = _verdict(_run_steps(_typed(out, "Mã loại HĐ mới", value), SPACED_IDS, pack))
    assert reverted[0].startswith(f"Chưa có thời hạn của mã loại HĐ '{value}'") and not \
        reverted[1]


# ── a Mã NV the join had to clean (final review) ─────────────────────────────


def test_an_employee_code_typed_with_a_space_is_refused_not_joined_twice(batch):
    """s01 compares codes as typed, the Inside join (s05a) trims its key: "NV-MOCK-0702 "
    next to "NV-MOCK-0702" passes the unique check, then both rows join the same employee —
    two contracts in the HD12T and PPX files, silently. The spaced row is refused quoting
    what HR typed; the clean row stays valid — red when ``e_file_ma_nv`` is reverted."""
    out = _outputs(batch)
    edited = copy.deepcopy(out)
    sent = rows(edited["s01_contract_list"]["rows"])
    twin = dict(next(r for r in sent if r["Mã NV"] == SPACED_ROW), **{"Mã NV": f"{SPACED_ROW} "})
    sent.append(twin)
    got = _run_steps(edited, SPACED_IDS)
    reasons = [r["ly_do_loi"] for r in rows(got["s07r_reason_values"]["rows_derived"])
               if r["ma_nv"] == SPACED_ROW]
    assert reasons == ["", f"Dòng file sai: Mã NV '{SPACED_ROW} ' có khoảng trắng thừa ở "
                           "đầu hoặc cuối (cần đúng mã như trên Inside)"]
    for step in ("s09_hd12t", "s09_ppx"):  # one contract row per employee
        assert [r["ma_nv"] for r in rows(got[step]["matched"])].count(SPACED_ROW) == 1, step
    reverted = _run_steps(edited, SPACED_IDS, _without_check("e_file_ma_nv"))
    assert [r["ma_nv"] for r in rows(reverted["s09_hd12t"]["matched"])].count(SPACED_ROW) == 2


# ── Inside answers (C-4, v10 AD-21 / AD-22, OQ-T16) ──────────────────────────


def test_the_s03_call_sends_the_codes_joined_by_a_comma(batch, tmp_path, monkeypatch):
    """AD-21: s03 binds a LIST of codes; the engine renders it the hub's way
    (``mcp_arg_format.render_arguments`` + the contract's ``x-agentos-list-separator``) ⇒
    aegis gets ONE string "a,b,c" with no space ("a, b" is one bad code on Inside). The mock
    refuses a list (its schema is a string), so a path that forgot to render fails loud."""
    import tools.mcp_mock as mock

    sent, real = [], mock.run_call

    def spy(state, server, tool, arguments, **kw):
        if (server, tool) == (AEGIS, TOOL):
            sent.append(arguments)
        return real(state, server, tool, arguments, **kw)

    monkeypatch.setattr(mock, "run_call", spy)
    code, _, _ = golden_run(tmp_path)
    assert code == 0 and len(sent) == 5  # batch, conflict, no sheet HĐ, no code 0005, 403
    assert all(set(a) == {"employeeCodes"} and isinstance(a["employeeCodes"], str)
               for a in sent)
    codes = [r["ma_nv"] for r in rows(_outputs(batch)["s02f_with_code"]["unmatched"])]
    batch_call = sent[0]["employeeCodes"]
    assert batch_call == ",".join(codes) and " " not in batch_call
    assert batch_call.startswith("NV-MOCK-0701,NV-MOCK-0702,")


def test_a_code_inside_leaves_out_is_e_inside_and_the_run_goes_on(batch):
    """Inside leaves out a code it does not know (probe 12/11) and answers the others: the
    unknown code is sent with the batch, finds no row, and only its row is E-INSIDE."""
    out = _outputs(batch)
    assert batch[2][BATCH]["run"]["status"] == "succeeded"
    sent = [r["ma_nv"] for r in rows(out["s02f_with_code"]["unmatched"])]
    answered = {r["employeeCode"] for r in out["s03_inside"]["items"]}
    assert "NV-MOCK-0799" in sent and "NV-MOCK-0799" not in answered
    assert _reasons(out)["NV-MOCK-0799"] == "Không tìm thấy nhân viên trên Inside"
    assert [c for c in sent if c not in answered] == ["NV-MOCK-0799"]
    assert len(rows(out["s08_split"]["unmatched"])) == len(VALID)


def test_no_code_found_stops_the_run_at_s03_with_insides_sentence(tmp_path):
    """AD-22 (B 12/11): Inside answers 404 EMPLOYEE_NOT_FOUND when NO code is found. That is
    an Inside ERROR, not an empty answer: the run stops AT s03 and the reason HR sees is the
    hub's own error text, Inside's sentence "Không tìm thấy nhân viên." in it; no file. The
    403 case of the golden, mock in ``__none_found__``, run on the fake engine; the expected
    text is what the REAL hub path (``mcp_wire.tool_output`` + ``tool_error_hook``) raises on
    the mock's own tool-error text — not a written copy of it."""
    import tools.mcp_mock as mock
    from services.runtime.tools.mcp_aegis_result import tool_error_hook
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_wire import tool_output
    from services.tests.test_hr_07a_econtract_import_pack import (
        GOLDEN, INTAKES, QUALIFIED, TEMPLATES, _records, _run,
    )

    entry = next(t for t in mock.load_fixture(AEGIS)["tools"] if t["name"] == TOOL)
    text = mock.tool_error_text(mock.resolve_output(AEGIS, TOOL, {"employeeCodes": "x"},
                                                    mode="__none_found__"))
    hook = tool_error_hook(qualified=QUALIFIED, output_schema=entry["output_schema"],
                           is_write=False)
    with pytest.raises(McpCallError) as hub:
        tool_output({"isError": True, "content": [{"type": "text", "text": text}]},
                    qualified=QUALIFIED, tool_error=hook)
    lines = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()
    case = next(json.loads(line) for line in lines if '"h07a_inside_403_stops"' in line)
    case["id"] = "h07a_inside_none_found_stops"
    case["mock"]["fixtures"][AEGIS][QUALIFIED] = "__none_found__"
    (tmp_path / "golden").mkdir()
    (tmp_path / "golden" / "files").symlink_to(FILES, target_is_directory=True)
    golden = tmp_path / "golden" / f"{WF}.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(case, ensure_ascii=False)]) + "\n", "utf-8")
    code, scores, _ = _run(tmp_path / "run", golden, "long_chau", _pack(), intakes=INTAKES,
                           templates=TEMPLATES)
    record = _records(tmp_path / "run")["h07a_inside_none_found_stops"]
    run = record["run"]
    steps = {s["step_id"]: s["status"] for s in run["steps"]}
    assert code == 0 and run["status"] == "failed" and steps["s03_inside"] == "failed", scores
    assert run["error"] == f"s03_inside: McpCallError: {hub.value}"
    assert "Không tìm thấy nhân viên." in run["error"] and "status: 404" in run["error"]
    assert not {f"s11_{b}" for b in BRANCHES} & set(steps)  # no file reaches HR
    order = [s["id"] for s in compiled_definition(_pack(), WF)["steps"]]
    assert set(steps) <= set(order[: order.index("s03_inside") + 1])  # nothing after s03 ran
    assert record["mock"]["final"][AEGIS]["calls"][QUALIFIED] == 1


@pytest.mark.skip(reason="OQ-T16: chờ B quyết")
def test_inside_returning_a_code_twice_fails_loud(batch):
    """Review Focus 5: Inside answering one employeeCode twice must stop the run at s05a
    naming the code — today ``table_lookup`` doubles the HR row (two contracts, silent)."""
    out = copy.deepcopy(_outputs(batch))
    data = out["s03_inside"]["items"]
    data.append(dict(next(r for r in data if r["employeeCode"] == "NV-MOCK-0702")))
    with pytest.raises(Exception) as err:  # noqa: PT011 - the error type is B's call
        _chain(out, "s05a_join_inside", "s05a_join_inside")
    assert "NV-MOCK-0702" in str(err.value)


# ── 1.8.0 (AD-37): Mức lương HĐ HR nhập vs lương chức danh Inside (positionSalary) ──
SALARY_ROW = "NV-MOCK-0702"  # HR typed "4.812.000"; Inside 4812000 in the golden ⇒ no warning
NO_SALARY = ("Inside chưa có lương chức danh (positionSalary): chưa so được với Mức lương HĐ "
             "HR nhập 4.812.000")


def _warnings(got: dict) -> dict[str, str]:
    return {r["ma_nv"]: r["canh_bao"] for r in rows(got["s07r_reason_values"]["rows_derived"])}


@pytest.mark.parametrize(("value", "warning"), [
    (4812000, ""), (4812000.0, ""),
    (4812001, "Mức lương HĐ HR nhập 4.812.000 khác lương chức danh trên Inside "
              "(positionSalary) 4812001"),
    (4812000.5, "Mức lương HĐ HR nhập 4.812.000 khác lương chức danh trên Inside "
                "(positionSalary) 4812000.5"),
    (None, NO_SALARY), (float("nan"), NO_SALARY), ("", NO_SALARY),
], ids=["equal", "equal-float", "differs", "differs-by-half", "null", "nan", "blank"])
def test_the_salary_is_compared_exactly_and_a_missing_one_is_warned(batch, value, warning):
    """B 25/11: exact comparison of Inside's positionSalary with the HR salary (read as the
    e_file_luong check reads it, dots allowed); differs or missing ⇒ a Cảnh báo quoting both
    values, the row stays valid (a warning never rejects). Red when w_luong_* goes."""
    got = _chain(_with_inside(_outputs(batch), SALARY_ROW, "positionSalary", value),
                 "s06a_dates", "s08_split")
    assert _warnings(got)[SALARY_ROW] == warning
    assert _is_valid(got, SALARY_ROW)


def test_until_aegis_passes_the_salary_every_valid_row_is_warned_and_the_run_goes_on(batch):
    """aegis's select does not pass positionSalary yet: the hub reads it as null (the
    contract's default, mcp_output_defaults), so every valid row gets the 'chưa có' warning
    and the same rows stay valid — degrade-to-resolvable, never a failed run."""
    out = copy.deepcopy(_outputs(batch))
    for row in rows(out[JOINED]["rows_mapped"]):
        row["positionSalary"] = None
    got = _chain(out, "s06a_dates", "s08_split")
    valid = [r["ma_nv"] for r in rows(got["s08_split"]["unmatched"])]
    assert valid == VALID
    warned = _warnings(got)
    assert all("Inside chưa có lương chức danh (positionSalary)" in warned[c] for c in valid)
