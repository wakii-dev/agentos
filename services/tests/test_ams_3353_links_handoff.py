"""#3353 (TADS-69133): «Jira: [https://reqs.frt.vn/browse/DF-6]» sat in the DESCRIPTION; the W1-01 → SR-10.1 hand-off
carried ``access_request`` = the model's extraction || the title, the model answered null, so only the title went on:
no link ⇒ ``jira_project ''`` ⇒ an empty «choose systems» card (run_2b87761966ce4d25). The 16/12 ticket that DID get
its space (TADS-69034) was a Confluence link the model happened to extract — not a regression: TADS-69033, the same
description as TADS-69133, failed the same way on 16/12.

Fix (generic tier): s07l_ticket_links (deterministic, ≤ 3 links of title + description) and s07c hand-off
``access_request = extraction || links || title`` — ONE link source; the derive engine (run_input_derive) stays as it is.
The text in the ticket says «Confluence» while the only link is Jira: the system follows the LINK (autonomous decision).

Offline: the REAL pack step + the REAL SR-10.1 input declarations through ``derive_blank_inputs`` (hosts as the CI
tenant config ``intent.derive_hosts.*`` holds them: reqs.frt.vn / confluence.frt.vn). Red when the fix is reverted:
s07l_ticket_links is gone (KeyError) and the old expression hands on only the title.
"""
from __future__ import annotations

import pytest

from services.runtime.executor import _resolve_value
from services.runtime.intent import run_input_derive as adapter
from services.runtime.intent import slot_derive
from services.tests.test_ams_2333_required_data import PACKS, _derive, _load, _steps

TITLE = "[Test AI] Xin cấp quyền cho member login Jira"
DESC_JIRA = ("Dear team AMS\r\n\r\nNhờ team hỗ trợ cấp quyền truy cập Confluence cho bạn member ạ:\r\n\r\n"
             "User: 70480\r\n\r\nQuyền cần cấp:\r\n\r\nJira: [https://reqs.frt.vn/browse/DF-6]\r\n\r\nEm cảm ơn nhiều")
DESC_CONF = ("Dear team AMS\r\n\r\nNhờ team hỗ trợ cấp quyền truy cập Confluence cho bạn member ạ:\r\n\r\n"
             "User: 70480\r\n\r\nQuyền cần cấp:\r\n\r\n*Confluence:* [https://confluence.frt.vn/x/-asHCg]\r\n\r\nEm cảm ơn nhiều")
HOSTS = {"jira": frozenset({"reqs.frt.vn"}), "confluence": frozenset({"confluence.frt.vn"}),
         "atlassian": frozenset({"reqs.frt.vn", "confluence.frt.vn"})}


def _s07l(summary: str, description, extracted=None) -> dict:
    v = {"s01a_jira_get_issue": {"summary": summary, "description": description},
         "s02_detect": {"extraction": {"data": {"access_request": extracted}}}}
    return _derive(_steps()["s07l_ticket_links"], v)


def _links(summary: str, description) -> str:
    return _s07l(summary, description)["links_text"]


def _handoff_access_request(extracted, summary: str, description) -> str:
    v = {"s01a_jira_get_issue": {"summary": summary, "description": description},
         "s07l_ticket_links": {"rows_derived": [_s07l(summary, description, extracted)]}}
    expr = _steps()["s07c_action"]["params"]["handoff_inputs"]["access_request"]
    return _resolve_value(expr, v)


def _sr101_inputs() -> list:
    pack = _load(PACKS / "ams-w6-access-config-admin.json")
    return next(w for w in pack["workflows"] if w["id"] == "wf_ams_sr_10_1")["definition"]["inputs"]


def _derive_target(access_request: str):
    return adapter.derive_blank_inputs(
        None, _sr101_inputs(), {"access_request": access_request}, wf_id="wf_ams_sr_10_1", tenant_id="long_chau",
        subject="actor", worker_id="wk", hosts_of=lambda _t, name: HOSTS[name])


@pytest.fixture(autouse=True)
def _space_read(monkeypatch):
    async def read(conn, step, args, **kw):
        assert step.tool == "confluence_get_page"
        return {"space": "AIN"}

    monkeypatch.setattr(slot_derive, "call_read_tool", read)
    monkeypatch.setattr(slot_derive, "workflow_worker", lambda *a, **kw: "wk")


def test_tads_69133_jira_link_in_the_description_gives_project_df():
    ask = _handoff_access_request(None, TITLE, DESC_JIRA)  # the model answered null (the recorded s02_detect)
    assert ask == "https://reqs.frt.vn/browse/DF-6"  # not the title, no brackets
    got = _derive_target(ask)
    assert got.inputs["jira_project"] == "DF"
    assert "jira_project" not in got.required_unresolved


def test_confluence_tiny_link_in_the_description_gives_page_and_space():
    got = _derive_target(_handoff_access_request(None, "[Test AI] Xin cấp quyền", DESC_CONF))
    assert got.inputs["page_id"] == "168274937" and got.inputs["space_key"] == "AIN"  # TADS-69034's page id


def test_confluence_full_link_gives_the_space():
    ask = _handoff_access_request(None, "x", "Link: https://confluence.frt.vn/display/AIN/Home.")
    assert ask == "https://confluence.frt.vn/display/AIN/Home"  # the full stop is not part of the link
    assert _derive_target(ask).inputs["space_key"] == "AIN"


def test_the_models_extraction_still_wins():
    assert _handoff_access_request("https://reqs.frt.vn/browse/TADS-1", TITLE, DESC_JIRA) \
        == "https://reqs.frt.vn/browse/TADS-1"


def test_no_link_keeps_the_title():
    assert _handoff_access_request(None, TITLE, "Nhờ cấp quyền Jira cho member") == TITLE
    assert _handoff_access_request(None, TITLE, None) == TITLE


def test_links_stay_within_the_input_limit_and_a_huge_description_does_not_fail():
    many = " ".join(f"https://reqs.frt.vn/browse/A{i}-1" for i in range(300)) + " x" * 20000
    out = _links("t", many)
    assert 1 < out.count("http") <= 8 and len(out) <= 512  # a character budget, not a count of 3
    assert _links("t", "https://reqs.frt.vn/browse/DF-6 " + "y" * 20000) == "https://reqs.frt.vn/browse/DF-6"


def test_two_different_links_are_both_carried_in_order():
    d = "Jira [https://reqs.frt.vn/browse/DF-6] và Confluence https://confluence.frt.vn/x/-asHCg."
    assert _links("t", d) == "https://reqs.frt.vn/browse/DF-6 https://confluence.frt.vn/x/-asHCg"


def test_the_same_link_twice_is_carried_once():
    d = "https://reqs.frt.vn/browse/DF-6 và lại https://reqs.frt.vn/browse/DF-6"
    assert _links("t", d) == "https://reqs.frt.vn/browse/DF-6"


def test_links_of_other_hosts_in_front_do_not_crowd_the_real_one_out():
    """Review P3: a cap of 3 BEFORE the host filter lost the link when 3 other links stood in front of it. The
    allowlist is runtime tenant config (the derive engine reads it); the pack hands on every link that fits the
    512-char input and lets the engine pick by host, so the 4th link still gives the project."""
    d = ("Ảnh https://i.imgur.com/a.png https://drive.google.com/file/d/1 https://example.com/x/y "
         "Jira: https://reqs.frt.vn/browse/DF-6")
    ask = _handoff_access_request(None, TITLE, d)
    assert ask.count("http") == 4 and _derive_target(ask).inputs["jira_project"] == "DF"


def test_a_non_url_extraction_keeps_the_hint_and_gains_the_ticket_links():
    """Delta review P2: the extraction «Cấp quyền Confluence» (system/role hint) must not be dropped for a link; an
    unrelated URL (screenshot) must not replace the hint either. Red when access_final prefers the links only."""
    ask = _handoff_access_request("Cấp quyền Confluence cho member", TITLE, "Ảnh: https://teams.microsoft.com/l/x")
    assert ask == "Cấp quyền Confluence cho member https://teams.microsoft.com/l/x"
    assert _handoff_access_request("Cấp quyền Jira", TITLE, DESC_JIRA) == "Cấp quyền Jira https://reqs.frt.vn/browse/DF-6"
    assert len(_handoff_access_request("x" * 500, TITLE, DESC_JIRA)) <= 512
    assert _handoff_access_request("Cấp quyền Jira cho member", TITLE, "không có link") == "Cấp quyền Jira cho member"


def test_tads_69133_shape_null_extraction_plus_the_jira_link_still_gives_df():
    got = _derive_target(_handoff_access_request(None, TITLE, DESC_JIRA))
    assert got.inputs["jira_project"] == "DF"
    assert _derive_target(_handoff_access_request("Cấp quyền Jira", TITLE, DESC_JIRA)).inputs["jira_project"] == "DF"
