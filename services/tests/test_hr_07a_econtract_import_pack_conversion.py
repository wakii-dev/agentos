"""WF-HR-07a ``wf_hr_07a`` v11.2 — sheet HĐ of BU's V2 file, the arrow conversion, the fixed
table and the 500 cap (spec ``hr-07a-econtract-import-prep`` AD-28 / AD-30, R-1 / R-2 / R-4 /
R-7; autonomous decisions OQ-B20 = A, OQ-B21, OQ-T23).

Pinned (each check red when it is removed from a COPY of the pack — the row then passes
silently, which is what the check prevents):
  * the fixed table keyed by the contract to SIGN: templates, thời hạn, chặn 2 HĐ, ký hiệu
    tên tài liệu — exactly the spec's table;
  * s04m groups the arrow rows: a row without an arrow adds no target (``first`` / ``nunique``
    skip blank cells), one row per code, so the joins never double an HR row; s04j trims the
    code first, so the group key is the join's trimmed key ('0018 ' is the 0018 group);
  * HDTV is not converted (0018 / 0004 is the probation contract to sign); HDTV with another
    code ⇒ E-TEMPLATE;
  * a renewal whose current code has no arrow ⇒ E-TEMPLATE; a template the converted code
    does not take ⇒ E-TEMPLATE quoting both codes; sheet HĐ giving one code two values ⇒
    E-FILE; HR's current code ≠ Inside ``currentContract`` ⇒ E-FILE; Inside blank ⇒ warning;
  * 500 rows run (time and largest step payload printed), 501 stop at s01.
The per-row tests re-run the REAL compiled steps on the frames the golden batch bound, as
``…_pack_golden.py`` does.
"""
from __future__ import annotations

import copy
import json
import time

import pytest

from services.tests.test_hr_07a_econtract_import_pack import (  # noqa: F401 - fixture
    BRANCHES, FILES, GOLDEN, INTAKES, QUALIFIED, TEMPLATES, WF, _pack, _steps, batch, rows,
)
from services.tests.test_hr_07a_econtract_import_pack_golden import (
    JOINED, SPACED_IDS, _chain, _is_valid, _outputs, _reasons, _run_steps, _verdicts,
    _with_inside, _without_check,
)
from services.tests.test_hr_bhxh_decrease_pack import _records, _run

#: spec §Design "v11.2" table: contract to sign → (templates, thời hạn, chặn, ký hiệu tên TL)
SPEC_TABLE = {
    "0018": (["HDTV"], "Theo chức danh", "Không", "HĐTV"),
    "0004": (["HDTV"], "Theo chức danh", "Không", "HĐTV"),
    "0005": (["HD12T"], "12", "Có", "HĐ12TH"),
    "0006": (["HD24T"], "24", "Có", "HĐ24TH"),
    "0008": (["HD24T", "HD24T_PLBN"], "Không thời hạn", "Không", "HĐKXĐTH"),
}
TEMPLATES_ALL = ["HDTV", "HD12T", "HD24T", "HD24T_PLBN"]
ROW = "NV-MOCK-0702"  # r02: 0018 + HD12T ⇒ signs 0005, valid
NEW_HIRE = "NV-MOCK-0701"  # r01: 0018 + HDTV, valid, Inside currentContract null
A = "Mã loại Hợp đồng hiện tại"


def _without(step_id: str, check_id: str) -> dict:
    """A COPY of the pack with one check of ``step_id`` removed (s07 or s07w)."""
    pack = copy.deepcopy(_pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"] if s["id"] == step_id)
    before = len(step["params"]["checks"])
    step["params"]["checks"] = [c for c in step["params"]["checks"] if c["id"] != check_id]
    assert len(step["params"]["checks"]) == before - 1, check_id
    return pack


def _typed(outputs: dict, code: str, **cells) -> dict:
    """The bound outputs with cells of one HR row as HR typed them (s02 onward re-run)."""
    edited = copy.deepcopy(outputs)
    [row] = [r for r in rows(edited["s01_contract_list"]["rows"]) if r["Mã NV"] == code]
    row.update(cells)
    return edited


def _derived(got: dict, code: str, step: str = "s06a_dates") -> dict:
    [row] = [r for r in rows(got[step]["rows_derived"]) if r["ma_nv"] == code]
    return row


# ── the fixed table (OQ-B20 = A) ─────────────────────────────────────────────


@pytest.mark.parametrize("sign", [*SPEC_TABLE, "0024", "0007", "0012", ""])
@pytest.mark.parametrize("template", TEMPLATES_ALL)
def test_the_fixed_table_is_the_spec_table(batch, sign, template):
    """Every cell of the table, read the way s06a reads it: HDTV takes the HR code as the
    contract to sign, a renewal takes the arrow's new code. A code the table does not list
    (0024 / 0007 are current codes only) takes no template and gives no value."""
    edited = copy.deepcopy(_outputs(batch))
    [row] = [r for r in rows(edited[JOINED]["rows_mapped"]) if r["ma_nv"] == ROW]
    row["ma_mau"] = template
    if template == "HDTV":
        row["ma_loai_hd"] = sign
    else:
        row["ma_hd_moi"] = sign
    got = _derived(_run_steps(edited, ["s06a_dates"]), ROW)
    allowed, term, block, doc = SPEC_TABLE.get(sign, ([], "", "", ""))
    assert got["ma_hd_ky"] == sign
    assert (got["mau_dung_duoc"], got["thoi_han"], got["chan_2hd"], got["ky_hieu_ten_tl"]) == (
        "1" if template in allowed else "", term, block, doc)


def test_the_table_only_names_templates_that_have_a_fill_branch():
    """``e_template_nhanh`` (chưa có nhánh điền) is the backstop for a table edit naming a
    template with no s09/s10/s11 branch; today every template of the table has one."""
    steps = _steps()
    branches = {c["conditions"][0]["value"] for b in BRANCHES if b != "ppx"
                for c in steps[f"s09_{b}"]["params"]["checks"]}
    assert {t for allowed, *_ in SPEC_TABLE.values() for t in allowed} == branches


# ── s04k / s04m: one row per current code, arrow rows only ───────────────────


def test_a_row_without_an_arrow_adds_no_target_and_codes_are_one_row_each(batch):
    """0008 has 2 rows and no arrow ⇒ no target, 0 values. A second 0006 row WITHOUT an arrow
    leaves 0006 → 0008 (one value): ``first`` / ``nunique`` skip blank cells. One summary row
    per code, so the left joins keep one row per HR row."""
    out = _outputs(batch)
    edited = copy.deepcopy(out)
    sheet = rows(edited["s04h_contract_type_table"]["rows"])
    [src] = [r for r in sheet if r[A] == "0006"]
    blank_arrow = {k: (v if k in (A, "Ký hiệu Hợp đồng hiện tại") else None) for k, v in src.items()}
    sheet.append(blank_arrow)
    got = _run_steps(edited, ["s04j_contract_key", "s04m_contract_next"])
    summary = {r[A]: r for r in rows(got["s04m_contract_next"]["summary"])}
    assert len(summary) == len({r[A] for r in sheet})
    assert (summary["0006"]["ma_hd_moi"], summary["0006"]["so_ma_hd_moi"]) == ("0008", 1)
    assert (summary["0006"]["ky_hieu_moi"], summary["0006"]["so_ten_hd_moi"]) == ("PR2", 1)
    assert (summary["0008"]["ma_hd_moi"], summary["0008"]["so_ma_hd_moi"]) == (None, 0)
    sent = len(rows(out["s02_rename"]["rows_templated"]))
    assert len(rows(out["s05c_join_contract_type"]["rows_mapped"])) == sent
    assert len(rows(out[JOINED]["rows_mapped"])) == sent


def test_a_spaced_code_in_sheet_hd_is_the_same_group_and_never_doubles_hr_rows(batch):
    """s05c / s05d trim the join key on both sides (table_lookup ``key_normalize: trim``), so
    s04k / s04m must group on the SAME key: a second '0018 ' row BU typed with a trailing
    space is the 0018 group. Red when s04j keeps the raw code: two summary rows match 0018
    after the trim and every 0018 row of HR is filled 4 times (4 identical contracts)."""
    edited = copy.deepcopy(_outputs(batch))
    sheet = rows(edited["s04h_contract_type_table"]["rows"])
    [src] = [r for r in sheet if r[A] == "0018"]
    sheet.append(dict(src, **{A: "0018\u00a0"}))  # a non-breaking space, as pasted
    ids = ["s04j_contract_key", "s04k_contract_symbol", "s04m_contract_next", *JOIN_IDS]
    sent = [r["ma_nv"] for r in rows(edited["s02_rename"]["rows_templated"])]
    got = _run_steps(edited, ids)
    assert [r["ma_nv"] for r in rows(got[JOINED]["rows_mapped"])] == sent
    assert [r[A] for r in rows(got["s04k_contract_symbol"]["summary"])].count("0018") == 1
    assert _is_valid(got, ROW) and _is_valid(got, NEW_HIRE)
    pack = copy.deepcopy(_pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"]
                if s["id"] == "s04j_contract_key")
    step["params"]["derivations"][0]["expr"] = f"cell_text(col['{A}'])"
    reverted = _run_steps(edited, ids, pack)
    joined = [r["ma_nv"] for r in rows(reverted[JOINED]["rows_mapped"])]
    assert len(joined) > len(sent) and joined.count(ROW) == 4


# ── HDTV is not converted ────────────────────────────────────────────────────


def test_hdtv_keeps_the_probation_code_it_signs(batch):
    """r01 0018 + HDTV signs 0018 (ký hiệu THV of that row), not the arrow's 0005; 0004 the
    same. Red when s06a converts every row: r01 would sign 0005 with 12 months."""
    out = _outputs(batch)
    assert (_derived(out, NEW_HIRE)["ma_hd_ky"], _derived(out, NEW_HIRE)["ky_hieu_hd"]) == (
        "0018", "THV")
    got = _run_steps(_typed(out, NEW_HIRE, **{"Mã loại HĐ": "0004"}), SPACED_IDS)
    assert (_derived(got, NEW_HIRE)["ma_hd_ky"], _derived(got, NEW_HIRE)["thoi_han"]) == (
        "0004", "Theo chức danh")
    assert _verdicts(got)[NEW_HIRE] == "" and _is_valid(got, NEW_HIRE)
    pack = copy.deepcopy(_pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"] if s["id"] == "s06a_dates")
    [first] = [d for d in step["params"]["derivations"] if d["as"] == "ma_hd_ky"]
    first["expr"] = first["expr"].split(" else ", 1)[1]  # the arrow for every row
    reverted = _derived(_chain(out, "s06a_dates", "s06a_dates", pack), NEW_HIRE)
    assert (reverted["ma_hd_ky"], reverted["thoi_han"]) == ("0005", "12")


def test_hdtv_with_another_code_is_e_template(batch):
    """"0005 + HDTV" (R-2) ⇒ E-TEMPLATE; red when removed: the row is valid, filled as HDTV."""
    edited = _typed(_outputs(batch), NEW_HIRE, **{"Mã loại HĐ": "0005"})
    got = _run_steps(edited, SPACED_IDS)
    assert _verdicts(got)[NEW_HIRE] == (
        "Mẫu HDTV chỉ dùng cho HĐ thử việc 0018 / 0004, không dùng được cho loại HĐ 0005")
    reverted = _run_steps(edited, SPACED_IDS, _without_check("e_template_hdtv_ma"))
    assert _verdicts(reverted)[NEW_HIRE] == "" and _is_valid(reverted, NEW_HIRE)


def test_hdtv_is_not_compared_with_inside(batch):
    """A new hire's code is the contract to sign, so Inside's current one is not compared."""
    got = _chain(_with_inside(_outputs(batch), NEW_HIRE, "currentContract", "0006"),
                 "s06a_dates", "s08_split")
    assert _verdicts(got)[NEW_HIRE] == "" and _is_valid(got, NEW_HIRE)


# ── renewal rules on the golden batch (red when the check is removed) ────────

#: (row, its golden reason, the s07 check, the other golden rows the same check refuses) —
#: r20 / r21 / r22 of the batch; r17 ("HD12T ") and r19 (HD24T_PLBN) are renewals from 0005
#: whose template 0006 does not take either
RENEWAL = [
    ("NV-MOCK-0718", "Loại HĐ hiện tại 0008 không có HĐ chuyển tiếp trong sheet HĐ",
     "e_template_khong_mui_ten", []),
    ("NV-MOCK-0719", "Mẫu 'HD12T' không dùng được cho HĐ 0006 (quy đổi từ 0005)",
     "e_template_mau", ["NV-MOCK-0715", "NV-MOCK-0717"]),
    ("NV-MOCK-0720", "Dòng file sai: Mã loại HĐ hiện tại HR ghi 0005 khác Inside 0006",
     "e_file_ma_hien_tai", []),
]


@pytest.mark.parametrize(("code", "reason", "check", "also"), RENEWAL,
                         ids=["no-arrow", "template-after-conversion", "inside-differs"])
def test_a_renewal_rule_refuses_its_row_and_only_it(batch, code, reason, check, also):
    out = _outputs(batch)
    assert _reasons(out)[code] == reason
    reverted = _verdicts(_chain(out, "s06a_dates", "s08_split", _without_check(check)))
    before = _verdicts(_chain(out, "s06a_dates", "s08_split"))
    assert [k for k in before if before[k] != reverted[k]] == sorted([code, *also])
    assert all(reverted[k] == "" for k in [code, *also])  # each would pass silently


def test_0006_and_0007_with_plbn_sign_0008_with_the_appendix(batch):
    """HR 12/11: "0006, 0007 dùng được mẫu HĐ24T_PLBN" ⇒ the employee signs 0008 + phụ lục."""
    out = _outputs(batch)
    for code, wrote in (("NV-MOCK-0705", "0007"), ("NV-MOCK-0722", "0006")):
        row = _derived(out, code)
        assert (row["ma_loai_hd"], row["ma_hd_ky"], row["ky_hieu_hd"]) == (wrote, "0008", "PR2")
        assert code in [r["ma_nv"] for r in rows(out["s08_split"]["unmatched"])]


def test_inside_without_a_current_code_is_a_warning_and_the_row_stays(batch):
    """OQ-T23: r23 (Inside currentContract null) is valid, with a Cảnh báo; red when the
    warning is removed: the row is filled with nothing telling HR it was not compared."""
    out = _outputs(batch)
    code = "NV-MOCK-0721"
    warned = {r["ma_nv"]: r["canh_bao"] for r in rows(out["s08w2_warnings"]["rows_templated"])}
    assert warned[code] == "Inside không có mã loại HĐ hiện tại, chưa đối chiếu được"
    assert code in [r["ma_nv"] for r in rows(out["s08_split"]["unmatched"])]
    reverted = _chain(out, "s07w_warnings", "s08w2_warnings",
                      _without("s07w_warnings", "w_ma_hien_tai"))
    assert code not in [r["ma_nv"] for r in rows(reverted["s08w2_warnings"]["rows_templated"])]


# ── sheet HĐ giving one code two values (nunique > 1) ⇒ E-FILE ───────────────

#: (summary step, count column, check, HR row whose code it is, its reason)
CONFLICTS = [
    ("s04k_contract_symbol", "so_ky_hieu_hien_tai", "e_file_trung_ky_hieu", NEW_HIRE,
     "Sheet HĐ ghi nhiều Ký hiệu Hợp đồng hiện tại khác nhau cho loại HĐ 0018"),
    ("s04m_contract_next", "so_ma_hd_moi", "e_file_trung_ma_moi", ROW,
     "Sheet HĐ ghi nhiều Mã loại Hợp đồng mới khác nhau cho loại HĐ 0018"),
    ("s04m_contract_next", "so_ky_hieu_moi", "e_file_trung_ky_hieu_moi", ROW,
     "Sheet HĐ ghi nhiều Ký hiệu Hợp đồng mới khác nhau cho loại HĐ 0018"),
    ("s04m_contract_next", "so_ten_hd_moi", "e_file_trung_ten_moi", ROW,
     "Sheet HĐ ghi nhiều Tên Hợp đồng mới (Econtract) khác nhau cho loại HĐ 0018"),
]
JOIN_IDS = ["s05c_join_contract_type", "s05d_join_contract_next", *SPACED_IDS[5:]]


@pytest.mark.parametrize(("step", "column", "check", "code", "reason"), CONFLICTS,
                         ids=[c[2] for c in CONFLICTS])
def test_two_values_for_one_code_reject_the_row_naming_the_code(batch, step, column, check,
                                                                code, reason):
    """Never the first value picked silently (§0 fail-loud). The arrow values are read only by
    renewals, so the new-hire row of the same code (r01, HDTV) is kept for those."""
    edited = copy.deepcopy(_outputs(batch))
    [group] = [r for r in rows(edited[step]["summary"]) if r[A] == "0018"]
    group[column] = 2
    got = _run_steps(edited, JOIN_IDS)
    assert _verdicts(got)[code] == reason and not _is_valid(got, code)
    if step == "s04m_contract_next":
        assert _verdicts(got)[NEW_HIRE] == "" and _is_valid(got, NEW_HIRE)
    reverted = _run_steps(edited, JOIN_IDS, _without_check(check))
    assert _verdicts(reverted)[code] == "" and _is_valid(reverted, code)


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

RENEWAL_24 = "NV-MOCK-0703"  # r03: 0005 + HD24T ⇒ signs 0006 (24 months), valid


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
