"""#3007: tenant-local Inside title exemptions and Monitor notes."""
from __future__ import annotations

import copy
import json

import pytest

from services.runtime.workforce_seed.pack_tables import table_problems
from services.tests.test_ams_2613_w7_flow import PACKS, WFS, _pack, _steps, outcome, run

REPORTER = "NV-MOCK-2603"
CODE = "00656"
TITLE = "Trưởng nhóm đào tạo"


def _answers(company: str, title: str | None = TITLE) -> tuple[dict, dict]:
    response = {REPORTER: {"items": [{"jobTitleCode": CODE, "jobTitleName": title}]}}
    return (response, {}) if company == "ICT" else ({}, response)


def _policy(ict: bool | None, lc: bool | None) -> dict:
    return {
        f"ams_title_policy_{company}": [] if enabled is None else [
            {"code": CODE, "name": "Tên trong bảng", "is_shop": False,
             "no_approval_needed": enabled},
        ]
        for company, enabled in (("ict", ict), ("lc", lc))
    }


def _result(v: dict) -> tuple[dict, dict]:
    return v["ib_titles"]["rows_derived"][0]["ranked"][0], v["ib_decide"]["rows_derived"][0]


def test_catalogs_have_the_expected_columns_roles_and_default_rows():
    pack = _pack()
    overlay = json.loads((PACKS / "authoring" / "ams-w7-data-export.json").read_text("utf-8"))
    tables = [t for t in pack["tables"] if t["name"].startswith("ams_title_policy_")]
    authored = {t["name"]: t for t in overlay["pack"]["tables"]}
    assert {t["name"]: len(t["rows"]) for t in tables} == {
        "ams_title_policy_ict": 366,
        "ams_title_policy_lc": 498,
    }
    assert table_problems({"tables": tables}) == []
    assert set(t["name"] for t in pack["tables"]) == {
        "ams_title_policy_ict", "ams_title_policy_lc", "ams_bod_members",
        "ams_data_export_chains", "ams_pii_column_aliases", "ams_data_export_words",
        "ams_data_export_asks",
    }
    for t in tables:
        assert t == authored[t["name"]]
        assert t["version"] == "1.0.0"
        assert t["edit_roles"] == ["ams.lead"]
        assert [(c["name"], c["type"]) for c in t["columns"]] == [
            ("code", "string"), ("name", "string"), ("is_shop", "boolean"),
            ("no_approval_needed", "boolean"),
        ]
        assert len({r["code"] for r in t["rows"]}) == len(t["rows"])
        assert all(r["no_approval_needed"] is False for r in t["rows"])


@pytest.mark.parametrize(("company", "wf_id", "policy", "expected"), [
    ("ICT", "wf_ams_sr_06_1", _policy(False, True), "confirm-missing"),
    ("LC", "wf_ams_sr_07_1", _policy(False, True), "card"),
    ("ICT", "wf_ams_sr_06_1", _policy(True, False), "card"),
    ("ICT", "wf_ams_sr_07_1", _policy(False, True), "confirm-missing"),
])
def test_source_and_tenant_copy_choose_the_title_policy(company, wf_id, policy, expected):
    v = run(wf_id, reporter=REPORTER, title_policy=policy, title_answers=_answers(company))

    title, decision = _result(v)
    assert (title["source"], title["title_code"], title["title"]) == (company, CODE, TITLE)
    assert title["verdict"] == ("yes" if expected == "card" else "no")
    assert title["code_not_in_table"] is False
    assert decision["monitor_note"] == ""
    assert outcome(v) == expected


@pytest.mark.parametrize("company", ["ICT", "LC"])
def test_unknown_code_asks_for_confirm_and_shows_the_note_only_in_w7(company):
    v = run(reporter=REPORTER, title_policy=_policy(None, None), title_answers=_answers(company))

    title, decision = _result(v)
    assert title["verdict"] == "no" and title["code_not_in_table"] is True
    assert outcome(v) == "confirm-missing"
    assert decision["monitor_note"] == (
        f"Chức danh «{TITLE}» ({company}, mã {CODE}) chưa có trong danh sách — "
        "AMS lead thêm nếu được phép"
    )
    assert "confirm của Trưởng bộ phận cho yêu cầu này" in decision["reply_text"]
    assert TITLE not in decision["reply_text"]
    assert v["ib_w104"] == {"handed": True}


@pytest.mark.parametrize(("failed", "verdict"), [(False, "missing"), (True, "read-failed")])
def test_empty_title_keeps_the_existing_verdict(failed, verdict):
    v = run(reporter=REPORTER, title_policy=_policy(True, True),
            title_answers=_answers("ICT", None), ict_fail=failed)

    title, decision = _result(v)
    assert title["verdict"] == verdict and title["code_not_in_table"] is False
    assert decision["monitor_note"] == ""
    assert outcome(v) == f"title-{verdict}"


def test_seed_binding_reads_both_company_tables_in_the_current_tenant(monkeypatch):
    from services.runtime.workforce_seed import pack_tables
    from services.runtime.workforce_seed.skill_library import _bind_step_tables

    installed = {"fptshop": _policy(False, False), "long_chau": _policy(True, True)}
    reads = []

    def read(_store, _conn, tenant, name, _version):
        reads.append((tenant, name))
        return {"name": name, "rows": installed[tenant][name], "version": "1.0.0",
                "content_hash": "mock"}

    monkeypatch.setattr(pack_tables, "read_table", read)
    pack = _pack()
    for wf_id in WFS:
        (tenant,) = pack["deployment"]["workflow_tenants"][wf_id]
        step = copy.deepcopy(_steps(wf_id)["ib_titles"])
        reads.clear()
        _bind_step_tables(None, None, step, tenant, wf_id)

        assert set(reads) == {(tenant, t) for t in installed[tenant]}
        row = step["inputs"]["rows"][0]
        for company in ("ict", "lc"):
            assert row[f"{company}_policy"] == installed[tenant][f"ams_title_policy_{company}"]
