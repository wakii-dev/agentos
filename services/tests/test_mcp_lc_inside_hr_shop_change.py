"""lc-inside-hr.getCoreEmployeesByShopChange: mock contract + library fetch skill (hr-16 R-1)."""

import pytest

LC_INSIDE_HR_SHOP_CHANGE_FIELDS = {
    "shopCode", "shopName", "shopAddress", "provinceCode", "employeeCode", "employeeName",
    "jobTitleCode", "jobTitleName", "hasPracticeCertificate", "hasChange", "regionName"}


def test_lc_inside_hr_answers_the_shop_change_contract_field_for_field():
    """hr-16 R-1: ``{totalEmployee, data[]}`` with exactly the 11 fields, keyed by ``date``;
    a day without change is an empty list, a wrong argument name is refused, 403 is a tool error."""
    import jsonschema

    from tools import mcp_mock

    name = "getCoreEmployeesByShopChange"
    tool = next(t for t in mcp_mock.load_fixture("lc-inside-hr")["tools"] if t["name"] == name)
    assert (tool["effects"], tool["delegation_level"], tool["idempotency"]) == (
        "read", "L0", "none")
    assert set(tool["output_schema"]["properties"]["data"]["items"]["required"]) == (
        LC_INSIDE_HR_SHOP_CHANGE_FIELDS)
    # cfb4cfaf (#2343) added 2026-11-09: one person under several job-title codes
    assert (tool["fixture_by_argument"], set(tool["fixture_overrides"])) == (
        "date", {"2026-11-06", "2026-11-07", "2026-11-08", "2026-11-09"})
    for day in ("2026-10-01", *tool["fixture_overrides"]):
        answer = mcp_mock.resolve_output("lc-inside-hr", name, {"date": day})
        jsonschema.validate(answer, tool["output_schema"])
        assert answer["totalEmployee"] == len(answer["data"]), day
        assert all(set(r) == LC_INSIDE_HR_SHOP_CHANGE_FIELDS for r in answer["data"]), day
    empty = mcp_mock.resolve_output("lc-inside-hr", name, {"date": "2026-11-07"})
    assert empty == {"totalEmployee": 0, "data": []}
    rows = mcp_mock.resolve_output("lc-inside-hr", name, {"date": "2026-11-06"})["data"]
    by_shop: dict[str, list[dict]] = {}
    for r in rows:
        by_shop.setdefault(r["shopCode"], []).append(r)
    assert any(r["jobTitleCode"] == "01016" for r in by_shop["58008"])
    assert not any(r["jobTitleCode"] == "01016" for r in by_shop["58211"])
    doctors = [r for r in by_shop["58211"] if r["jobTitleCode"] in ("00992", "01025")]
    assert {r["provinceCode"] for r in doctors} == {"56"}
    assert {r["hasPracticeCertificate"] for r in doctors} == {True, False}
    assert not {r["jobTitleCode"] for r in by_shop["58220"]} & {"01016", "00992", "01025"}
    assert "59999" in by_shop
    # #1949: hasChange marks the employee, not the shop; a shop may list no changed employee
    assert sum(r["hasChange"] for r in by_shop["58008"]) == 1
    assert not any(r["hasChange"] for r in by_shop["58220"])
    assert {r["regionName"] for r in by_shop["58008"]} == {"Miền Đông"}
    assert {r["regionName"] for r in by_shop["59999"]} == {None}
    for bad in ({"Date": "2026-11-06"}, {}, {"date": "2026-11-06", "toDate": "2026-11-07"}):
        with pytest.raises(jsonschema.ValidationError):
            mcp_mock.validate_arguments("lc-inside-hr", name, bad)
    forbidden = mcp_mock.resolve_output("lc-inside-hr", name, {"date": "2026-11-06"},
                                        mode="__forbidden__")
    assert "403" in mcp_mock.tool_error_text(forbidden)


def test_shop_change_library_skill_is_a_data_only_fetch():
    """hr-16 R-1: one fetch op calling the tool with ``date`` = the run date, nothing else."""
    from services.runtime.workforce_seed.pack_files import load_pack

    entry = next(e for e in load_pack("library-inside")["skills"]
                 if e["skill_id"] == "mcp_lc_inside_hr_get_core_employees_by_shop_change")
    assert (entry["version"], entry["mcp_server"], entry["tools"], entry["delegation_level"]) == (
        "1.0.0", "lc-inside-hr", ["getCoreEmployeesByShopChange"], "L0")
    [op] = entry["spec"]["operations"]
    assert (op["kind"], entry["spec"]["skill_type"]) == ("fetch", "fetch")
    assert op["params"]["arguments"] == {"date": "${run_date}"}
    assert entry["spec"]["provenance"]["library_key"] == (
        "mcp:lc-inside-hr.getCoreEmployeesByShopChange")
