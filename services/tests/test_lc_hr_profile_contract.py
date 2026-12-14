"""lc-hr-profile.getEmployeeProfilesByCodes: mock contract + library fetch skill (hr-07a R-3).

Spec v10 (AD-21 … AD-23) + AD-27 (aegis MR !165 review: the tool lives on its own aegis
server ``lc-hr-profile``, not ``lc-inside-hr``; a ``response.select`` allowlist of the
fields WF-HR-07a reads) + v11 (OQ-T23: ``currentContract`` is back, 18 fields; AD-30: 500
codes a call), checked against the real Inside API on CI 2026-11-12, dates re-measured on CI
2026-11-13 (``verified_against``, AD-31):
  * ONE argument ``employeeCodes``, a STRING "a,b,c" (aegis query ``EmployeeCode``); the
    workflow binds a list and ``x-agentos-list-separator`` makes the hub join it (AD-21);
    the pattern keeps 1 … 500 non-empty codes on the tool, for every caller (AD-30: Inside
    CI answered 500 codes in one call, 1000 ⇒ HTTP 414);
  * aegis answers the OBJECT ``{"items": [...]}`` (its select), which the hub keeps as it is
    (``mcp_wire.hub_view``); ``currentContract`` (the current contract's 4-digit type code,
    string | null) is in it, ``placeOfBirth`` is not (AD-27, OQ-T23);
  * no code found ⇒ 404 EMPLOYEE_NOT_FOUND, NOT declared absent: a tool error carrying
    Inside's sentence "Không tìm thấy nhân viên." (B 12/11, AD-22) — the run stops at s03;
  * currentContractEndDate and idCardIssueDate are ``MM/dd/yyyy HH:mm:ss`` (month first, the
    time always sent — AD-31, 58 real profiles on CI 2026-11-13); the other dates are
    ``dd/MM/yyyy`` without time.
The mock answers ``fixtures.default`` only (AD-3); a code missing from it finds no row.
"""

import json
import re

import pytest

SERVER, TOOL = "lc-hr-profile", "getEmployeeProfilesByCodes"
SKILL = ("mcp_lc_hr_profile_get_employee_profiles_by_codes", "1.1.0")
#: The 19 fields of one row: the UC-03 fields WF-HR-07a reads (spec §Design "Hợp đồng
#: nguồn", AD-27, OQ-T23) — the aegis select allowlist, in Inside's order; companyStartDate
#: = longChauStartDate under the name both chains give (spec hr-07-fptshop R-3, aegis MR !441).
UC03_FIELDS = (
    "employeeCode", "employeeName", "longChauStartDate", "companyStartDate", "currentContract",
    "currentContractEndDate",
    "dateOfBirth", "gender", "idCardAddress", "idCardNumber", "idCardIssueDate",
    "idCardIssuePlace", "phoneNumber1", "fptEmail", "jobCode", "fptLevel",
    "hasTwoConsecutiveFixedTermContracts", "ppxCode", "employeeRecordNumber")
#: AD-37 (B 25/11): the position salary Inside adds to this endpoint — OPTIONAL, default null
#: (aegis's select does not pass it yet: an answer without it reads as null, never fails).
OPTIONAL = ("positionSalary",)
#: #2855 (prod 08/12): aegis Long Châu does not send companyStartDate yet (MR !441 not live);
#: WF-HR-07a reads longChauStartDate, so companyStartDate is declared but NOT required,
#: default null — an answer without it reads as null and never stops the run.
NOT_REQUIRED = ("companyStartDate",)
#: The synthetic position salary of each row: the HR list's Mức lương HĐ, except 0703 (null:
#: Inside has none) and 0706 (5200000 against 5000000: the mismatch warning).
SALARY = {1: 4812000, 2: 4812000, 3: None, 4: 5560000, 5: 5560000, 6: 5200000, 16: 4812000,
          17: 5560000, 18: 5560000, 20: 5560000, 22: 5560000, 23: 5560000, 25: 4812000}
#: The Inside field aegis does not pass on (AD-27: no template of WF-HR-07a uses it).
DROPPED = ("placeOfBirth",)
#: The batch bound on the tool (AD-30).
MAX_CODES = 500
DATE_FIELDS = ("longChauStartDate", "companyStartDate", "dateOfBirth")
#: Inside sends these two as MM/dd/yyyy HH:mm:ss (AD-31, CI 2026-11-13).
DATE_TIME_FIELDS = ("currentContractEndDate", "idCardIssueDate")
DATE = "^([0-9]{2}/[0-9]{2}/[0-9]{4})?$"
DATE_TIME = "^([0-9]{2}/[0-9]{2}/[0-9]{4}( [0-9]{2}:[0-9]{2}:[0-9]{2})?)?$"
NOT_FOUND = ('call failed, status: 404, response: {"error":"EMPLOYEE_NOT_FOUND",'
             '"message":"Không tìm thấy nhân viên."}')
#: What each synthetic employee changes from the shared defaults (one golden case each).
#: currentContract (default "0018") = the type code of the CURRENT contract, a synthetic value
#: per row; hr-07a 1.7.0 (AD-36) reads it again: the contract to SIGN must fit it (BU table),
#: so every golden row's value fits its row (18: 0005 → signs 0007; 20: 0012 → any). v12 adds 23 (0006 + HD24T_PLBN, JD-MOCK-02
#: level 3.2M, like 22) and 24 (0012: a code outside the 7); 1.4.0 (AD-33) adds 25 (a new hire
#: signing 0005 + HD12T with no contract yet: Inside has no current contract / end date).
CHANGES = {
    1: {"longChauStartDate": "03/11/2026", "currentContractEndDate": None,
        "employeeRecordNumber": "0", "currentContract": None},
    2: {"currentContractEndDate": "11/13/2026 00:00:00"},
    3: {"currentContractEndDate": "11/14/2026 00:00:00", "fptLevel": "21N",  # short form (AD-25)
        "currentContract": "0005"},
    4: {"currentContractEndDate": "11/14/2026 00:00:00", "currentContract": "0006"},
    5: {"currentContractEndDate": "11/30/2026 00:00:00", "jobCode": "JD-MOCK-02",
        "fptLevel": "3.2M", "currentContract": "0007"},
    6: {"currentContractEndDate": "02/28/2027 00:00:00"},
    7: {"hasTwoConsecutiveFixedTermContracts": True},
    8: {"idCardNumber": ""},
    9: {"jobCode": "JD-MOCK-99"},
    10: {"fptLevel": "ABC"},
    11: {"employeeName": "Nhân Viên Mock Khác Tên"},
    12: {"ppxCode": None},
    13: {"currentContractEndDate": "11/14/2026 00:00:00"},
    14: {"longChauStartDate": "", "currentContractEndDate": "", "idCardNumber": "",
         "fptLevel": "x", "currentContract": "0006"},
    15: {"currentContractEndDate": "11/14/2026 00:00:00", "currentContract": "0005"},
    16: {"currentContractEndDate": "11/14/2026 00:00:00", "currentContract": "0005"},
    17: {"currentContractEndDate": "11/14/2026 00:00:00", "jobCode": "JD-MOCK-02",
         "fptLevel": "32M", "currentContract": "0005"},
    18: {"currentContractEndDate": "11/14/2026 00:00:00", "currentContract": "0005"},
    19: {"currentContractEndDate": "11/14/2026 00:00:00", "currentContract": "0005"},
    20: {"currentContractEndDate": "11/14/2026 00:00:00", "currentContract": "0012"},
    21: {"currentContractEndDate": "11/14/2026 00:00:00", "currentContract": None},
    22: {"currentContractEndDate": "11/14/2026 00:00:00", "jobCode": "JD-MOCK-02",
         "fptLevel": "3.2M", "currentContract": "0006"},
    23: {"currentContractEndDate": "11/14/2026 00:00:00", "jobCode": "JD-MOCK-02",
         "fptLevel": "3.2M", "currentContract": "0006"},
    24: {"currentContractEndDate": "11/14/2026 00:00:00"},
    25: {"longChauStartDate": "01/10/2026", "currentContractEndDate": None, "currentContract": None},
}


def _codes(count: int) -> list[str]:
    return [f"NV-MOCK-{n:04d}" for n in range(1, count + 1)]


def _expected_row(n: int) -> dict:
    nn = f"{n:02d}"
    row = {
        "employeeCode": f"NV-MOCK-07{nn}", "employeeName": f"Nhân Viên Mock {nn}",
        "longChauStartDate": "01/06/2026", "currentContract": "0018",
        "currentContractEndDate": "07/31/2026 00:00:00", "dateOfBirth": "15/03/1998",
        "gender": "Nữ",
        "idCardAddress": f"Số {nn} Đường Mock, Phường Mock, Tỉnh Mock",
        "idCardNumber": f"CCCD-MOCK-07{nn}", "idCardIssueDate": "01/01/2021 00:00:00",
        "idCardIssuePlace": "Cục CS QLHC về TTXH", "phoneNumber1": f"090****7{nn}",
        "fptEmail": f"nv.mock07{nn}@example.com", "jobCode": "JD-MOCK-01", "fptLevel": "2.1N",
        "hasTwoConsecutiveFixedTermContracts": False, "ppxCode": f"PPX-MOCK-07{nn}",
        "employeeRecordNumber": "1"}
    return {**_with_company({**row, **CHANGES[n]}), "positionSalary": SALARY.get(n, 5000000)}


def _with_company(row: dict) -> dict:
    """``row`` with companyStartDate (= longChauStartDate) right after it, Inside's order."""
    out: dict = {}
    for k, v in row.items():
        out[k] = v
        if k == "longChauStartDate":
            out["companyStartDate"] = v
    return out


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


@pytest.fixture(scope="module")
def tool(mock):
    return next(t for t in mock.load_fixture(SERVER)["tools"] if t["name"] == TOOL)


def _hub_view(tool: dict, answer):
    """The answer as the hub reads it (``mcp_wire.hub_view`` + ``contract_view``), checked
    against the stored output contract (the hub's gate)."""
    import jsonschema

    from services.runtime.tools.mcp_wire import contract_view, hub_view

    view = contract_view(hub_view(answer), tool["output_schema"])
    jsonschema.validate(view, tool["output_schema"])
    return view


def test_the_tool_is_read_l0_and_takes_one_comma_joined_string(tool):
    from services.runtime.tools.mcp_arg_format import LIST_SEPARATOR_KEY

    assert (tool["effects"], tool["delegation_level"], tool["idempotency"]) == (
        "read", "L0", "none")
    assert tool["verified_against"] == "2026-11-13"
    codes = tool["input_schema"]["properties"]["employeeCodes"]
    assert tool["input_schema"] == {
        "type": "object", "required": ["employeeCodes"], "additionalProperties": False,
        "properties": {"employeeCodes": codes}}
    assert {k: v for k, v in codes.items() if k != "description"} == {
        "type": "string", "minLength": 1, "pattern": "^[^,]+(,[^,]+){0,499}$",
        LIST_SEPARATOR_KEY: ","}
    assert "dấu phẩy" in codes["description"] and "không khoảng trắng" in codes["description"]
    assert "fixture_by_argument" not in tool and "fixture_overrides" not in tool  # AD-3
    assert set(tool["fixtures"]) == {"default", "__forbidden__", "__none_found__"}


def test_the_answer_is_items_of_the_18_fields_and_declares_no_absent_status(tool):
    from services.runtime.tools.mcp_aegis_result import ABSENT_KEY

    out = tool["output_schema"]
    assert (out["required"], out["additionalProperties"]) == (["items"], False)
    assert set(out["properties"]) == {"items"}
    assert ABSENT_KEY not in json.dumps(tool)  # 404 is an error, nowhere an absent answer
    assert "totalEmployee" not in json.dumps(out)
    row = out["properties"]["items"]["items"]
    assert (row["required"], row["additionalProperties"]) == (
        [f for f in UC03_FIELDS if f not in NOT_REQUIRED], False)
    assert set(row["properties"]) == set(UC03_FIELDS + OPTIONAL) and len(UC03_FIELDS) == 19
    assert list(row["properties"]) == list(UC03_FIELDS + OPTIONAL)  # Inside's order
    assert row["properties"]["positionSalary"] == {"type": ["number", "null"], "default": None}
    assert not set(DROPPED) & set(row["properties"])  # AD-27: outside aegis's select
    # OQ-T23: the current contract's type code, required (Inside always sends the key) and
    # nullable; no pattern — a code the workflow cannot use is a row check, not a failed call
    assert row["properties"]["currentContract"] == {"type": ["string", "null"]}
    assert row["properties"]["employeeCode"] == {"type": "string", "minLength": 1}
    assert row["properties"]["employeeName"] == {"type": "string"}
    for name in DATE_FIELDS:
        default = {"default": None} if name in NOT_REQUIRED else {}
        assert row["properties"][name] == {
            "type": ["string", "null"], "pattern": DATE, **default}, name
    for name in DATE_TIME_FIELDS:
        assert row["properties"][name] == {"type": ["string", "null"], "pattern": DATE_TIME}, name
    assert row["properties"]["hasTwoConsecutiveFixedTermContracts"] == {
        "type": ["boolean", "null"]}
    others = set(UC03_FIELDS) - set(DATE_FIELDS) - set(DATE_TIME_FIELDS) - {
        "employeeCode", "employeeName",
        "hasTwoConsecutiveFixedTermContracts"}
    assert all(row["properties"][n] == {"type": ["string", "null"]} for n in others)


@pytest.mark.parametrize(("value", "ok"), [
    ("11/14/2026 00:00:00", True), ("11/14/2026", True), ("", True),
    ("2026-11-14", False), ("11/14/2026 00:00", False), ("11/14/2026T00:00:00", False),
])
def test_the_end_date_takes_the_time_the_real_api_sends(value, ok):
    assert bool(re.fullmatch(DATE_TIME, value)) is ok


@pytest.mark.parametrize(("field", "value"), [
    ("idCardIssueDate", "10/21/2024 00:00:00"), ("currentContractEndDate", "09/30/2026 00:00:00"),
    ("idCardIssueDate", None), ("currentContractEndDate", None),
])
def test_the_hub_gate_takes_the_datetimes_inside_ci_sends(mock, tool, field, value):
    """AD-31 (CI 2026-11-13, 58 real profiles): both fields come as MM/dd/yyyy HH:mm:ss or
    null. A real run failed at s03 when idCardIssueDate allowed no time ('10/21/2024
    00:00:00' does not match …) — red when its pattern loses the time again."""
    first = mock.resolve_output(SERVER, TOOL, {"employeeCodes": "NV-MOCK-0702"})["items"][1]
    view = _hub_view(tool, {"items": [{**first, field: value}]})
    assert view["items"][0][field] == value


def test_an_answer_without_company_start_date_reads_it_as_null(mock, tool):
    """#2855 (prod 08/12): aegis Long Châu does not send companyStartDate yet (aegis MR !441
    not live). WF-HR-07a reads longChauStartDate only, so a row without the key must pass
    the hub gate with companyStartDate = null (the declared default), never stop the run
    ('companyStartDate' is a required property). Red when the field is required again."""
    first = mock.resolve_output(SERVER, TOOL, {"employeeCodes": "NV-MOCK-0702"})["items"][1]
    without = {k: v for k, v in first.items() if k != "companyStartDate"}
    view = _hub_view(tool, {"items": [without]})
    assert view["items"][0]["companyStartDate"] is None
    assert view["items"][0]["longChauStartDate"] == first["longChauStartDate"]


def test_the_default_answer_is_the_items_object_aegis_selects(mock, tool):
    """AD-27: aegis's ``response.select`` answers an OBJECT ``{"items": [...]}``; the hub
    keeps an object as it is (``hub_view``), so the mock answers that object, not a bare
    array, and a row carrying a dropped field fails the hub's gate."""
    import jsonschema

    answer = mock.resolve_output(SERVER, TOOL, {"employeeCodes": "NV-MOCK-0701"})
    assert isinstance(answer, dict) and list(answer) == ["items"] and len(answer["items"]) == 25
    view = _hub_view(tool, answer)
    assert view == answer
    assert all(tuple(r) == UC03_FIELDS + OPTIONAL for r in view["items"])
    for name in DROPPED:
        with pytest.raises(jsonschema.ValidationError):
            _hub_view(tool, {"items": [{**answer["items"][0], name: None}]})


def test_the_default_rows_are_the_synthetic_golden_cases(mock):
    """One row per golden case of the plan (NV-MOCK-0701 … 0725): T-5/T-6 rely on them."""
    answer = mock.resolve_output(SERVER, TOOL, {"employeeCodes": "NV-MOCK-0717"})
    assert answer == {"items": [_expected_row(n) for n in range(1, 26)]}


def test_the_current_contract_is_a_four_digit_code_or_null_on_the_hub_gate(mock, tool):
    """OQ-T23: every synthetic row carries ``currentContract`` (a 4-digit code, or null for
    the HDTV new hire and the renewal 0721 Inside left blank); the hub's gate keeps a string or null and refuses another type or
    a row without the key (red when the field leaves the contract)."""
    import jsonschema

    answer = mock.resolve_output(SERVER, TOOL, {"employeeCodes": "NV-MOCK-0701"})
    values = [r["currentContract"] for r in answer["items"]]
    assert [i for i, v in enumerate(values) if v is None] == [0, 20, 24]
    assert all(re.fullmatch(r"[0-9]{4}", v) for v in values if v is not None)
    first = answer["items"][1]
    for value in ("0006", "", None):
        assert _hub_view(tool, {"items": [{**first, "currentContract": value}]})["items"][0][
            "currentContract"] == value
    without = {k: v for k, v in first.items() if k != "currentContract"}
    for bad in ({**first, "currentContract": 6}, without):
        with pytest.raises(jsonschema.ValidationError):
            _hub_view(tool, {"items": [bad]})


def test_the_texts_say_at_most_five_hundred(mock, tool):
    """AD-30: the tool, its argument and the library skill all say "tối đa 500"."""
    from services.runtime.workforce_seed import load_pack

    codes = tool["input_schema"]["properties"]["employeeCodes"]
    entry = next(e for e in load_pack("library-inside")["skills"]
                 if (e["skill_id"], e["version"]) == SKILL)
    texts = [tool["description"], codes["description"], entry["parameters"][0]["description"],
             entry["spec"]["mission"], entry["spec"]["inputs"][0]["description"],
             entry["spec"]["operations"][0]["description"]]
    assert all("tối đa 500" in t and "200" not in t for t in texts)
    assert "currentContract" in tool["description"]


def test_lc_inside_hr_no_longer_serves_the_profile_tool(mock):
    """AD-27 (K5: one aegis server per sensitivity level): the tool moved, it is not on
    both servers."""
    assert TOOL not in {t["name"] for t in mock.load_fixture("lc-inside-hr")["tools"]}
    assert mock.wire_config(SERVER)["mcp_path"] == f"/mcp/{SERVER}"


@pytest.mark.parametrize("arguments", [
    {"employeeCodes": ""},                              # minLength 1
    {"employeeCodes": ",".join(_codes(MAX_CODES + 1))}, # 501 codes (AD-30)
    {"employeeCodes": "NV-MOCK-0001,"},                 # an empty code
    {"employeeCodes": "NV-MOCK-0001,,NV-MOCK-0002"},
    {"employeeCodes": ["NV-MOCK-0001"]},                # a list nobody joined
    {"employee_codes": "NV-MOCK-0001"},                 # a misspelt argument name
    {},                                                 # the codes are required
])
def test_the_mock_refuses_an_empty_a_too_long_or_an_unjoined_list(mock, arguments):
    import jsonschema

    with pytest.raises(jsonschema.ValidationError):
        mock.validate_arguments(SERVER, TOOL, arguments)


def test_the_hub_rendering_joins_the_list_and_keeps_five_hundred(mock, tool):
    """The hub renders before its schema gate (``mcp_args_check``): a bound list becomes
    "a,b" (no space); 500 codes pass, 501 fail at the pattern (AD-30)."""
    import jsonschema

    from services.runtime.tools.mcp_arg_format import render_arguments

    schema = tool["input_schema"]
    assert render_arguments({"employeeCodes": ["NV-MOCK-0701", "NV-MOCK-0702"]}, schema) == {
        "employeeCodes": "NV-MOCK-0701,NV-MOCK-0702"}
    for count in (1, 200, MAX_CODES):
        mock.validate_arguments(SERVER, TOOL, render_arguments(
            {"employeeCodes": _codes(count)}, schema))
    with pytest.raises(jsonschema.ValidationError):
        mock.validate_arguments(SERVER, TOOL, render_arguments(
            {"employeeCodes": _codes(MAX_CODES + 1)}, schema))


def test_no_code_found_is_an_inside_error_carrying_its_sentence(mock, tool):
    """404 EMPLOYEE_NOT_FOUND (every code unknown, probe 12/11) is an Inside ERROR (B 12/11,
    AD-22): the hub's aegis reading does not answer it (no declared absent status), so the
    generic tool-error path raises with Inside's own text — the step fails, never an empty
    list. A 403 keeps its credential reason; a 200 ``[]`` still reads ``{"items": []}``."""
    from services.runtime.tools.mcp_aegis_result import tool_error_hook
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_wire import tool_output

    none = mock.resolve_output(SERVER, TOOL, {"employeeCodes": "NV-MOCK-0799"},
                               mode="__none_found__")
    assert mock.tool_error_text(none) == NOT_FOUND
    hook = tool_error_hook(qualified=f"{SERVER}.{TOOL}", output_schema=tool["output_schema"],
                           is_write=False)
    result = {"isError": True, "content": [{"type": "text", "text": NOT_FOUND}]}
    assert hook(result) is None  # not absent: the generic error path
    with pytest.raises(McpCallError) as err:
        tool_output(result, qualified=f"{SERVER}.{TOOL}", tool_error=hook)
    assert str(err.value) == f"{SERVER}.{TOOL} báo lỗi: {NOT_FOUND}"
    assert "Không tìm thấy nhân viên." in str(err.value)
    forbidden = {"isError": True, "content": [{"type": "text", "text": NOT_FOUND.replace(
        "status: 404", "status: 403")}]}
    with pytest.raises(McpCallError) as denied:
        hook(forbidden)
    assert denied.value.reason == "not_permitted"
    assert _hub_view(tool, []) == {"items": []}  # an empty 200 array is not the 404


def test_the_forbidden_mode_is_the_403_tool_error(mock):
    forbidden = mock.resolve_output(SERVER, TOOL, {"employeeCodes": "NV-MOCK-0701"},
                                    mode="__forbidden__")
    first = mock.resolve_output("lc-inside-hr", "getFirstContractEmployees",
                                {"fromDate": "2026-10-01", "toDate": "2026-10-31"},
                                mode="__forbidden__")
    assert forbidden == first
    assert "status: 403" in mock.tool_error_text(forbidden)


def test_the_fixture_passes_the_mock_contract(mock):
    from tools.mcp_mock.contract import tool_verified_against, validate_fixture

    data = mock.load_fixture(SERVER)
    validate_fixture(data, expected_key=SERVER)
    entry = next(t for t in data["tools"] if t["name"] == TOOL)
    assert tool_verified_against(entry) == "2026-11-13"


def test_the_library_skill_wraps_exactly_this_tool(mock):
    from services.runtime.skills.contract_trial import trial
    from services.runtime.skills.versioning import gate_signature
    from services.runtime.workforce_seed import load_pack

    entry = next(e for e in load_pack("library-inside")["skills"]
                 if (e["skill_id"], e["version"]) == SKILL)
    assert (entry["status"], entry["mcp_server"], entry["tools"], entry["credential"],
            entry["delegation_level"]) == ("published", SERVER, [TOOL], "required", "L0")
    assert [(p["name"], p["required"]) for p in entry["parameters"]] == [
        ("employee_codes", True)]
    spec = entry["spec"]
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [
        ("employee_codes", "array", True)]  # a list: the hub joins it (AD-21)
    assert [(o["name"], o["type"]) for o in spec["outputs"]] == [("items", "array")]
    [op] = spec["operations"]
    assert (op["id"], op["kind"], spec["skill_type"]) == (
        "call_get_employee_profiles_by_codes", "fetch", "fetch")
    assert {k: op["params"][k] for k in ("source", "server", "tool", "idempotency")} == {
        "source": "mcp", "server": SERVER, "tool": TOOL, "idempotency": "none"}
    assert op["params"]["arguments"] == {"employeeCodes": "${employee_codes}"}
    assert spec["provenance"]["library_key"] == f"mcp:{SERVER}.{TOOL}"
    assert trial(mock, entry) == gate_signature(spec)


def test_no_fixture_value_looks_like_personal_data(tool):
    """Synthetic only (R-17): no run of 9+ digits (a CCCD / phone shape) in the entry."""
    blob = json.dumps(tool, ensure_ascii=False)
    assert not re.search(r"\d{9,}", blob)
    assert not re.search(r"(?:\+?84|0)[35789]\d{8}", blob)


def test_an_answer_without_the_position_salary_reads_it_as_null(mock, tool):
    """AD-37: aegis's select does not pass positionSalary yet. The answer still passes the
    hub's gate and every row carries positionSalary = null (the declared default), so
    WF-HR-07a warns instead of failing on a missing column — red when the default goes."""
    answer = mock.resolve_output(SERVER, TOOL, {"employeeCodes": "NV-MOCK-0702"})
    rows = [{k: v for k, v in r.items() if k != "positionSalary"} for r in answer["items"]]
    view = _hub_view(tool, {"items": rows})
    assert [r["positionSalary"] for r in view["items"]] == [None] * len(rows)
    assert _hub_view(tool, answer) == answer  # a value Inside sends is kept as it is


def test_the_fpt_shop_twin_is_the_same_contract_without_the_long_chau_name(mock, tool):
    """Spec hr-07-fptshop R-2/R-3 (aegis MR !441): ict-hr-profile answers the same tool, the
    same argument, wire, errors and rows as lc-hr-profile, the start date under companyStartDate
    only (aegis selects it from fptShopStartDate). Red when the twin drifts from the LC contract."""
    twin_doc = mock.load_fixture("ict-hr-profile")
    lc_doc = mock.load_fixture(SERVER)
    [twin] = [t for t in twin_doc["tools"] if t["name"] == TOOL]
    assert twin_doc["wire"] == {**lc_doc["wire"], "mcp_path": "/mcp/ict-hr-profile"}
    assert (twin["input_schema"], twin["effects"], twin["delegation_level"]) == (
        tool["input_schema"], tool["effects"], tool["delegation_level"])
    row = twin["output_schema"]["properties"]["items"]["items"]
    lc_row = tool["output_schema"]["properties"]["items"]["items"]
    # FPT Shop reads companyStartDate (its only start date), so the twin REQUIRES it where the
    # LC contract requires longChauStartDate; LC declares companyStartDate optional (#2855).
    assert row["required"] == [
        "companyStartDate" if f == "longChauStartDate" else f for f in lc_row["required"]]
    assert "longChauStartDate" not in row["properties"]
    assert row["properties"]["companyStartDate"] == lc_row["properties"]["longChauStartDate"]
    drop = [{k: v for k, v in r.items() if k != "longChauStartDate"}
            for r in tool["fixtures"]["default"]["items"]]
    # ICT-only (spec hr-07-fptshop AD-19): the current contract of an appendix, optional fields
    ict_only = ("contractNumber", "currentContractStartDate")
    assert all(f in row["properties"] and f not in row["required"] for f in ict_only)
    assert not any(f in lc_row["properties"] for f in ict_only)
    # ICT-only (spec hr-07-fptshop AD-26): the run's creator INS-MOCK-01, the CC 2 of wf_hr_07a_fptshop
    twin_rows = twin["fixtures"]["default"]["items"]
    assert [r["employeeCode"] for r in twin_rows if r["employeeCode"].startswith("INS-")] == [
        "INS-MOCK-01"]
    # ICT-only (spec hr-07-fptshop AD-27): every twin row has a place of birth (blank = Bị loại)
    assert "placeOfBirth" in row["properties"] and "placeOfBirth" not in lc_row["properties"]
    assert all(r.get("placeOfBirth") for r in twin_rows if not r["employeeCode"].startswith("INS-"))
    assert [{k: v for k, v in r.items() if k not in (*ict_only, "placeOfBirth")}
            for r in twin_rows if not r["employeeCode"].startswith("INS-")] == drop
    assert {k: twin["fixtures"][k] for k in ("__forbidden__", "__none_found__")} == {
        k: tool["fixtures"][k] for k in ("__forbidden__", "__none_found__")}
