"""WF-HR-07a ``wf_hr_07a`` v12 — no conversion: the HR code is the contract to sign, the usable
(code, template) pairs are read from sheet HĐ of BU's file 13/11, a fixed table keyed by the
code, the 500 cap (spec ``hr-07a-econtract-import-prep`` AD-32 / AD-30 / AD-31, R-1 / R-2 / R-4 /
R-7; OQ-B20, OQ-B22 … B25, OQ-T25, OQ-T26).

Pinned (each check red when it is removed from a COPY of the pack — the row then passes
silently, which is what the check prevents):
  * the contract to sign is the code HR wrote, for every template; the fixed table keyed by it
    (thời hạn, chặn 2 HĐ, ký hiệu tên tài liệu, Loai_HD) is exactly the spec's table, cell by
    cell; a pair-valid row whose code has no value there ⇒ E-TEMPLATE, never a blank guess;
  * a pair missing from sheet HĐ ⇒ E-TEMPLATE naming template and code; adding the pair
    0006 + HD24T_PLBN to the mapping file makes that row valid, removing 0005 + HD12T refuses
    those rows — no workflow change (R-4); sheet HĐ giving one code two symbols ⇒ E-FILE;
  * s04j trims code and template, so the group keys are the joins' trimmed keys: a spaced copy
    of a pair is the same pair and never doubles an HR row;
  * Inside ``currentContract`` is still answered (OQ-T26) but no step reads it;
  * 500 rows run (time and largest step payload printed), 501 stop at s01.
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
    JOINED, SPACED_IDS, _chain, _is_valid, _outputs, _reasons, _run_steps, _verdicts,
    _with_inside, _without_check,
)
from services.tests.test_hr_bhxh_decrease_pack import _records, _run

#: spec §Design "v12" table: contract to sign → (thời hạn, chặn, ký hiệu tên TL, Loai_HD)
SPEC_TABLE = {
    "0018": ("Theo chức danh", "Không", "HĐTV", ""),
    "0004": ("Theo chức danh", "Không", "HĐTV", ""),
    "0024": ("12", "Có", "HĐ12TH", ""),
    "0005": ("12", "Có", "HĐ12TH", ""),
    "0006": ("24", "Có", "HĐ24TH", "Hợp đồng lao động xác định thời hạn 24 tháng"),
    "0007": ("36", "Có", "HĐ36TH", "Hợp đồng lao động xác định thời hạn 36 tháng"),
    "0008": ("Không thời hạn", "Không", "HĐKXĐTH", "Hợp đồng lao động không xác định thời hạn"),
}
#: the 8 pairs of sheet HĐ of BU's file 13/11 (the synthetic mapping copies them)
BU_PAIRS = {("0018", "HDTV"), ("0004", "HDTV"), ("0024", "HD12T"), ("0005", "HD12T"),
            ("0006", "HD24T"), ("0007", "HD24T"), ("0008", "HD24T"), ("0008", "HD24T_PLBN")}
ROW = "NV-MOCK-0702"  # r02: 0005 + HD12T, valid
A, D = "Mã loại Hợp đồng", "Template chuẩn sẽ tạo trên Agent (flow 0)"
NO_PAIR = "Mẫu '{}' không dùng được cho HĐ {} (sheet HĐ không có cặp này)"


def _derived(got: dict, code: str, step: str = "s06a_dates") -> dict:
    [row] = [r for r in rows(got[step]["rows_derived"]) if r["ma_nv"] == code]
    return row


def _case(batch, case: str) -> dict:
    return batch[2][case]["run"]["outputs"]


def _filed(outputs: dict, branch: str) -> dict[str, dict]:
    key = "contractnumber" if branch == "ppx" else "so_tai_lieu"
    return {r[key].split("/")[0]: r for r in rows(outputs[f"s10_{branch}"]["rows_templated"])}


# ── the fixed table keyed by the code HR wrote (OQ-B20, OQ-B22, OQ-B23) ──────


@pytest.mark.parametrize("sign", [*SPEC_TABLE, "0012", "0014", ""])
def test_the_fixed_table_is_the_spec_table(batch, sign):
    """Every cell of the table, read the way s06a reads it: the contract to sign IS the code
    HR wrote; a code outside the 7 gives no value (its row is E-FILE)."""
    edited = copy.deepcopy(_outputs(batch))
    [row] = [r for r in rows(edited[JOINED]["rows_mapped"]) if r["ma_nv"] == ROW]
    row["ma_loai_hd"] = sign
    got = _derived(_run_steps(edited, ["s06a_dates"]), ROW)
    assert got["ma_hd_ky"] == sign
    assert (got["thoi_han"], got["chan_2hd"], got["ky_hieu_ten_tl"], got["loai_hd_ten"]) == \
        SPEC_TABLE.get(sign, ("", "", "", ""))


def test_the_contract_to_sign_is_the_code_hr_wrote_for_every_template(batch):
    """No conversion (BU 13/11): every row signs its own code, and its symbol is the one sheet
    HĐ gives that code (0007 ⇒ PR5, 36 months; 0024 ⇒ PR3, 12 months)."""
    out = _outputs(batch)
    signs = {r["ma_nv"]: (r["ma_loai_hd"], r["ma_hd_ky"], r["ky_hieu_hd"])
             for r in rows(out["s06a_dates"]["rows_derived"])}
    assert all(wrote == sign for wrote, sign, _ in signs.values())
    assert {c: signs[c][2] for c in ("NV-MOCK-0701", ROW, "NV-MOCK-0703", "NV-MOCK-0704",
                                     "NV-MOCK-0705", "NV-MOCK-0718", "NV-MOCK-0721")} == {
        "NV-MOCK-0701": "THV", ROW: "PR4", "NV-MOCK-0703": "PR6", "NV-MOCK-0704": "PR2",
        "NV-MOCK-0705": "PR2", "NV-MOCK-0718": "PR5", "NV-MOCK-0721": "PR3"}
    hd24t, hd12t = _filed(out, "hd24t"), _filed(out, "hd12t")
    assert (hd24t["NV-MOCK-0718"]["tungay_denngay"], hd24t["NV-MOCK-0718"]["loai_hd"]) == (
        "15-11-2026 đến ngày 14-11-2029", SPEC_TABLE["0007"][3])
    assert hd24t["NV-MOCK-0718"]["ten_tai_lieu"].endswith(" - HĐ36TH")
    assert hd12t["NV-MOCK-0721"]["tu_ngay_den_ngay"] == "15-11-2026 đến ngày 14-11-2027"
    assert hd12t["NV-MOCK-0721"]["so_tai_lieu"] == "NV-MOCK-0721/15112026/PR3/FLC"


@pytest.mark.parametrize(("column", "check", "reason"), [
    ("thoi_han", "e_template_thoi_han", "Chưa có thời hạn của HĐ 0005 trong quy trình"),
    ("ky_hieu_ten_tl", "e_template_ky_hieu_ten_tl",
     "Chưa có ký hiệu tên tài liệu của HĐ 0005 trong quy trình"),
])
def test_a_pair_whose_code_has_no_table_value_is_e_template(batch, column, check, reason):
    """A pair BU adds to sheet HĐ for a code the table has no value for must not be filled
    with a blank term / document name. Red when the check is removed: the row is valid."""
    pack = copy.deepcopy(_pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"] if s["id"] == "s06a_dates")
    [der] = [d for d in step["params"]["derivations"] if d["as"] == column]
    der["expr"] = re.sub(r"'0005': '[^']*', ", "", der["expr"])
    got = _chain(_outputs(batch), "s06a_dates", "s08_split", pack)
    assert _derived(got, ROW)[column] == ""
    assert _verdicts(got)[ROW] == reason and not _is_valid(got, ROW)
    reverted = _chain(_outputs(batch), "s06a_dates", "s08_split", _without_check(check, pack))
    assert _verdicts(reverted)[ROW] == "" and _is_valid(reverted, ROW)


def test_every_template_of_sheet_hd_has_a_fill_branch(batch):
    """``e_template_nhanh`` (chưa có nhánh điền) is the backstop for a pair naming a template
    with no s09/s10/s11 branch; every template of BU's sheet HĐ has one."""
    steps = _steps()
    branches = {c["conditions"][0]["value"] for b in BRANCHES if b != "ppx"
                for c in steps[f"s09_{b}"]["params"]["checks"]}
    pairs = {(r[A], r[D]) for r in rows(_outputs(batch)["s04m_contract_pair"]["summary"])
             if r[D] not in (None, "")}
    assert pairs == BU_PAIRS and {t for _, t in pairs} == branches


# ── pairs read from sheet HĐ (R-2 / R-4, AD-32) ──────────────────────────────

#: the batch rows refused because their pair is not in sheet HĐ (r17, r19, r21, r22, r25)
NOT_PAIRED = {"NV-MOCK-0715": ("HD12T ", "0005"), "NV-MOCK-0717": ("HD24T_PLBN", "0005"),
              "NV-MOCK-0719": ("HD24T", "0005"), "NV-MOCK-0720": ("HD12T", "0004"),
              "NV-MOCK-0723": ("HD24T_PLBN", "0006")}


def test_a_pair_missing_from_sheet_hd_is_e_template_and_red_when_removed(batch):
    """"0005 + HD24T", "0006 + HD24T_PLBN", "0004 + HD12T"… ⇒ E-TEMPLATE naming the template
    (as typed: 'HD12T ' is not HD12T) and the code. Without the check every one of them
    passes silently (and is filled into the file of its template)."""
    out = _outputs(batch)
    reasons = _reasons(out)
    for code, (template, sign) in NOT_PAIRED.items():
        assert reasons[code] == NO_PAIR.format(template, sign), code
    before = _verdicts(_chain(out, "s06a_dates", "s08_split"))
    reverted = _verdicts(_chain(out, "s06a_dates", "s08_split", _without_check("e_template_mau")))
    assert sorted(k for k in before if before[k] != reverted[k]) == sorted(NOT_PAIRED)
    assert all(reverted[k] == "" for k in NOT_PAIRED)


def test_a_code_outside_the_seven_is_e_file_not_e_template(batch):
    """0012 (khoán dịch vụ: a row of sheet HĐ without a template) and the number 5 are E-FILE
    only — the pair rule does not add a second reason."""
    reasons = _reasons(_outputs(batch))
    codes = "(0018, 0004, 0024, 0005, 0006, 0007, 0008)"
    assert reasons["NV-MOCK-0724"] == f"Dòng file sai: Mã loại HĐ '0012' không thuộc 7 mã {codes}"
    assert reasons["NV-MOCK-0713"] == f"Dòng file sai: Mã loại HĐ '5' không thuộc 7 mã {codes}"


def test_adding_the_pair_0006_plbn_to_the_mapping_makes_that_row_valid(batch):
    """OQ-B25 / R-4: the plbn-0006 mapping (one row added to sheet HĐ) — same workflow, same
    list: r25 signs 0006 with the appendix (PR6, 24 months, phụ lục capped at the contract
    end); every other row as in the batch."""
    base, plbn = _outputs(batch), _case(batch, "h07a_plbn_pair_for_0006_needs_no_workflow_change")
    code = "NV-MOCK-0723"
    assert code in _reasons(base) and code not in _reasons(plbn)
    assert {k: v for k, v in _reasons(base).items() if k != code} == _reasons(plbn)
    row = _filed(plbn, "hd24t_plbn")[code]
    assert (row["so_tai_lieu"], row["loai_hd"], row["tungay_denngay"]) == (
        "NV-MOCK-0723/15112026/PR6/FLC", SPEC_TABLE["0006"][3], "15-11-2026 đến ngày 14-11-2028")
    assert row["thoigian_damnhiem"] == "từ ngày 15-12-2026 đến ngày 14-11-2028"  # KT 30/06/2029
    assert row["ten_tai_lieu"].endswith(" - HĐ24TH")
    assert code in _filed(plbn, "ppx")


def test_removing_the_pair_0005_hd12t_refuses_those_rows(batch):
    """R-4: the no-pair-0005 mapping — every 0005 + HD12T row is E-TEMPLATE, the 0024 + HD12T
    row stays valid (same template, other code), no workflow change."""
    out = _case(batch, "h07a_no_pair_0005_hd12t_needs_no_workflow_change")
    reasons = _reasons(out)
    wrote = {r["ma_nv"]: (r["ma_loai_hd"], r["ma_mau"])
             for r in rows(out["s02_rename"]["rows_templated"])}
    hd12t_0005 = [c for c, pair in wrote.items() if pair == ("0005", "HD12T")]
    assert len(hd12t_0005) == 10  # incl. the new hire NV-MOCK-0725 (AD-33)
    for code in hd12t_0005:
        assert reasons[code].startswith(NO_PAIR.format("HD12T", "0005")), code
    assert list(_filed(out, "hd12t")) == ["NV-MOCK-0721"]


def test_one_code_with_two_symbols_is_e_file_naming_the_code(batch):
    """Sheet HĐ gives 0007 the symbols PR5 and PR7 (conflicting-symbol mapping): its row is
    E-FILE naming the code, never the first symbol picked silently (§0 fail-loud)."""
    out = _case(batch, "h07a_conflicting_symbol_rejects_the_rows_of_that_code")
    assert _reasons(out)["NV-MOCK-0718"] == (
        "Sheet HĐ ghi nhiều Ký hiệu Hợp đồng khác nhau cho loại HĐ 0007")
    assert "NV-MOCK-0718" not in _filed(out, "hd24t")


def test_two_symbols_for_one_code_are_red_when_the_check_is_removed(batch):
    """The same rule on the batch frames: a second symbol for 0005 refuses r02; without
    ``e_file_trung_ky_hieu`` the row is valid with the first symbol."""
    edited = copy.deepcopy(_outputs(batch))
    [group] = [r for r in rows(edited["s04k_contract_symbol"]["summary"]) if r[A] == "0005"]
    group["so_ky_hieu_theo_ma"] = 2
    ids = ["s05c_join_contract_type", "s05d_join_contract_pair", *SPACED_IDS[5:]]
    got = _run_steps(edited, ids)
    assert _verdicts(got)[ROW] == "Sheet HĐ ghi nhiều Ký hiệu Hợp đồng khác nhau cho loại HĐ 0005"
    reverted = _run_steps(edited, ids, _without_check("e_file_trung_ky_hieu"))
    assert _verdicts(reverted)[ROW] == "" and _is_valid(reverted, ROW)


# ── s04j: the group keys are the joins' trimmed keys ─────────────────────────

PAIR_IDS = ["s04j_contract_key", "s04k_contract_symbol", "s04m_contract_pair",
            "s05c_join_contract_type", "s05d_join_contract_pair", *SPACED_IDS[5:]]


def test_the_bu_cells_with_a_trailing_space_are_the_same_pair(batch):
    """The synthetic sheet HĐ has '0024 ' and 'HD24T ' (0007) as BU might type them: their
    pairs are 0024 + HD12T and 0007 + HD24T, the HR rows of those pairs are valid."""
    out = _outputs(batch)
    sheet = rows(out["s04h_contract_type_table"]["rows"])
    assert {(r[A], r[D]) for r in sheet} >= {("0024 ", "HD12T"), ("0007", "HD24T ")}
    assert _is_valid(out, "NV-MOCK-0721") and _is_valid(out, "NV-MOCK-0718")


def test_a_spaced_copy_of_a_pair_never_doubles_hr_rows(batch):
    """s05c / s05d trim the join keys on both sides (table_lookup ``key_normalize: trim``), so
    s04k / s04m must group on the SAME keys: a second 0005 + HD12T row BU typed as
    '0005\\u00a0' + 'HD12T ' is the 0005 group and the 0005 + HD12T pair. Red when s04j keeps
    the raw cells: two symbol rows and two pair rows match after the trim and r02 is filled
    4 times (4 identical contracts)."""
    edited = copy.deepcopy(_outputs(batch))
    sheet = rows(edited["s04h_contract_type_table"]["rows"])
    [src] = [r for r in sheet if r[A] == "0005"]
    sheet.append(dict(src, **{A: "0005\u00a0", D: "HD12T "}))  # non-breaking space, as pasted
    sent = [r["ma_nv"] for r in rows(edited["s02_rename"]["rows_templated"])]
    got = _run_steps(edited, PAIR_IDS)
    assert [r["ma_nv"] for r in rows(got[JOINED]["rows_mapped"])] == sent
    pairs = [(r[A], r[D]) for r in rows(got["s04m_contract_pair"]["summary"])]
    assert pairs.count(("0005", "HD12T")) == 1
    assert [r for r in rows(got["s04m_contract_pair"]["summary"])
            if (r[A], r[D]) == ("0005", "HD12T")][0]["so_dong_cap"] == 2
    assert _is_valid(got, ROW) and _verdicts(got)[ROW] == ""
    pack = copy.deepcopy(_pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"]
                if s["id"] == "s04j_contract_key")
    for der in step["params"]["derivations"]:
        der["expr"] = f"cell_text(col['{der['as']}'])"
    reverted = _run_steps(edited, PAIR_IDS, pack)
    joined = [r["ma_nv"] for r in rows(reverted[JOINED]["rows_mapped"])]
    assert len(joined) > len(sent) and joined.count(ROW) == 4


def test_one_code_with_two_templates_is_one_symbol_row_and_two_pairs(batch):
    """0008 has two rows (HD24T, HD24T_PLBN): one symbol row, two pairs; the 0008 HR rows are
    each joined once (r04 HD24T, r05 / r24 HD24T_PLBN)."""
    out = _outputs(batch)
    assert [r[A] for r in rows(out["s04k_contract_symbol"]["summary"])].count("0008") == 1
    assert sorted(r[D] for r in rows(out["s04m_contract_pair"]["summary"]) if r[A] == "0008") \
        == ["HD24T", "HD24T_PLBN"]
    joined = [r["ma_nv"] for r in rows(out[JOINED]["rows_mapped"])]
    assert len(joined) == len(set(joined)) == len(rows(out["s02_rename"]["rows_templated"]))


# ── currentContract: still answered, never read (OQ-T26) ─────────────────────


def test_no_step_reads_the_current_contract(batch):
    """v12 drops the comparison with Inside's current contract (the HR code is the contract to
    sign); aegis still answers the field. Red when a step reads it again."""
    steps = json.loads(FRAGMENT.read_text("utf-8"))["workflow"]["definition"]["steps"]
    assert not re.search(r"currentContract(?!EndDate)", json.dumps(steps, ensure_ascii=False))
    assert all("currentContract" in r for r in _outputs(batch)["s03_inside"]["items"])
    got = _chain(_with_inside(_outputs(batch), ROW, "currentContract", "0008"),
                 "s06a_dates", "s08_split")
    assert _verdicts(got)[ROW] == "" and _is_valid(got, ROW)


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
