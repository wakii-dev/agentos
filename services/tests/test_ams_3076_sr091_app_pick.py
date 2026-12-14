"""#3076 — SR-09.1 3.1.0: the IAM application of a ticket, and the card that picks it (spec ams-sr-09-1 RW-10, RW-11).

E2E dev EKS 11/12: FADS-53605 («Hệ thống: [ICT] AR») matched 7 applications — ``IAM`` of FHO, FLC and ICT, ``AR``,
``AR Nhập Thuốc``, ``[DHV] AR`` (FLC) and ``[ICT] AR`` — so a card asked AMS to choose, and the card then failed to load
(«lựa chọn «… (ICT)» bị trùng»: two applications of one name in ICT, «ICT Service-Order» below). ``listIamApplications`` has no
argument and answers every IAM tenant (138 rows on CI: FHO 4, FLC 89, ICT 45), so the use case itself:

* keeps only the applications of the tenant's IAM tenant (``iam_tenant`` ← ``tenant_params.ams_iam_tenant``);
* never matches an application named like the use case's own word («IAM», ``uc_name``) from ticket text;
* takes full names first, the longest when one name lies inside another, and the owner table's ``match`` only when no
  full name is found;
* on the card (as SR-05.1): ``suggested`` = what the run found, the full list searched as AMS types, labels
  «name (applicationTenantId)» so two applications of one name are two choices; a pick of another tenant is not taken.

The rows below copy the names / tenants / the trailing space of the CI answer (ids synthetic). Red when reverted: the
tenant filter, the IAM rule, the full-name-first rule, the longest-name rule or the unique label.
"""
from __future__ import annotations

import pytest

from services.runtime.specs.expr_text import _fold_text
from services.runtime.tools.mcp_options import parse_source, pick
from services.tests.test_ams_2757_sr091_pack import WF, _derive, _pack, _steps, _wf

#: FADS has an AR row (KTHO) in ams_system_owners; TADS has AR and mRSA rows: their ``match`` patterns
AR_MATCH = "(?:^|[^a-z0-9])ar(?:[^a-z0-9]|$)"
RSA_MATCH = "(?:^|[^a-z0-9])m?rsa(?:[^a-z0-9]|$)"
APPS = [(n, t) for t in ("FHO", "FLC", "ICT") for n in ("IAM",)] + [
    ("AR", "FLC"), ("AR Nhập Thuốc", "FLC"), ("[DHV] AR", "FLC"), ("IAM-V2", "FLC"), ("[DHV] RSA ", "FLC"),
    ("RSA ECOM CTV", "FLC"), ("[VAC] Portal", "FLC"), ("[VAC] Portal Regimen", "FLC"),
    ("[ICT] AR", "ICT"), ("F.Delivery", "ICT"), ("IAM-V2", "ICT"),
    ("ICT Service-Order", "ICT"), ("ICT Service-Order ", "ICT")]


def _apps() -> list[dict]:
    return [{"applicationTenantId": f"att-{i:03d}", "applicationId": f"app-{i:03d}", "application": name,
             "description": name, "deleted": False, "tenantId": f"ten-{tenant}", "tenant": tenant}
            for i, (name, tenant) in enumerate(APPS)]


def _row(text, tenant: str, owner_match="", picked: str = "", step: str = "s01b_app_pick") -> dict:
    """``text`` / ``owner_match``: one source, or lists of sources (newest comment, description, title) and their owner matches."""
    texts = [text] if isinstance(text, str) else text
    matches = [owner_match] if isinstance(owner_match, str) else owner_match
    const = _steps()[step]["inputs"]["rows"][0]
    return {"apps": _apps(), "count": 1, "failed": 0, "status": "succeeded", "tool_error": "",
            "srcs": [_fold_text(x) for x in texts], "owner_matches": matches, "picked": picked,
            "monitor_email": "monitor.mau@mock.example", "code": "90001", "can_read": 1,
            "iam_tenant": tenant, "uc_name": const["uc_name"]}


def _names(rec: dict) -> list[tuple[str, str]]:
    return [(a["application"], a["tenant"]) for a in rec["hits"]]


FADS_53605 = ("[AI TEST] Phân quyền IAM hệ thống [ICT] AR\nĐây là ticket AI TEST để kiểm thử AgentOS (UC SR-09.1 Phân quyền "
              "IAM).\nEm cần được phân quyền trên hệ thống [ICT] AR.\nHệ thống: [ICT] AR (ảnh chụp màn hình đính kèm)\n"
              "Mã Inside: 90001\nMục đích: cần quyền trên [ICT] AR để tra cứu công nợ tại shop")


@pytest.mark.parametrize("text, tenant, owner, expected", [
    (FADS_53605, "ICT", AR_MATCH, [("[ICT] AR", "ICT")]),                                       # the E2E ticket: one, no card
    ("Phân quyền IAM hệ thống F.Delivery, mã Inside 90001", "ICT", "", [("F.Delivery", "ICT")]),  # FADS-53606
    ("Phân quyền IAM. Hệ thống: AR, mã Inside 90001", "FLC", AR_MATCH, [("AR", "FLC")]),          # full name beats the owner rule
    ("Phân quyền [VAC] Portal Regimen cho mã Inside 90001", "FLC", "", [("[VAC] Portal Regimen", "FLC")]),  # the longest name
    ("Phân quyền mRSA cho mã Inside 90001", "FLC", RSA_MATCH, [("[DHV] RSA ", "FLC"), ("RSA ECOM CTV", "FLC")]),  # owner rule
    ("Phân quyền hệ thống IAM cho mã Inside 90001", "FLC", "", []),                              # IAM never from text
    ("Phân quyền IAM-V2 cho mã Inside 90001", "FLC", "", [("IAM-V2", "FLC")]),                    # but IAM-V2 is a name
])
def test_the_application_is_found_in_the_ticket_tenant_only(text, tenant, owner, expected):
    rec = _derive("s01b_app_pick", _row(text, tenant, owner))
    assert _names(rec) == expected
    assert rec["need_pick"] == (0 if len(expected) == 1 else 1)
    assert rec["pick_ids"] == ([] if len(expected) == 1 else [a["applicationTenantId"] for a in rec["hits"]])


def test_two_applications_of_one_name_are_two_suggestions():
    rec = _derive("s01b_app_pick", _row("Phân quyền ICT Service-Order, mã Inside 90001", "ICT"))
    assert _names(rec) == [("ICT Service-Order", "ICT"), ("ICT Service-Order ", "ICT")]
    assert rec["need_pick"] == 1 and len(set(rec["pick_ids"])) == 2
    assert rec["pick_note"].startswith("Ticket chưa nêu đúng một ứng dụng IAM (2 ứng dụng của tenant IAM ICT khớp")


def test_the_final_step_takes_a_pick_of_the_tenant_and_refuses_another_tenant():
    ict = next(a for a in _apps() if a["application"] == "ICT Service-Order ")
    flc = next(a for a in _apps() if a["tenant"] == "FLC" and a["application"] == "AR")
    text = "Phân quyền ICT Service-Order, mã Inside 90001"
    ok = _derive("s01d_app_final", _row(text, "ICT", picked=ict["applicationTenantId"], step="s01d_app_final"))
    assert ok["app_ok"] == 1 and ok["att_id"] == ict["applicationTenantId"]
    other = _derive("s01d_app_final", _row(text, "ICT", picked=flc["applicationTenantId"], step="s01d_app_final"))
    assert other["app_ok"] == 0 and other["lookup"] == []
    blank = _derive("s01d_app_final", _row(FADS_53605, "", step="s01d_app_final"))
    assert blank["app_ok"] == 0  # no IAM tenant configured ⇒ nothing is taken, never every tenant


def test_s01b_and_s01d_find_the_same_applications():
    pick_ders = {d["as"]: d["expr"] for d in _steps()["s01b_app_pick"]["params"]["derivations"]}
    final_ders = {d["as"]: d["expr"] for d in _steps()["s01d_app_final"]["params"]["derivations"]}
    for name in ("live", "named", "named_rx", "name_by_src", "long_by_src", "owner_by_src", "hits_by_src", "hits", "picked_rows", "app_rows", "pick_ids"):
        assert pick_ders[name] == final_ders[name], name
    assert _steps()["s01b_app_pick"]["inputs"]["rows"][0]["uc_name"] == _steps()["s01d_app_final"]["inputs"]["rows"][0]["uc_name"]


def test_the_card_suggests_the_run_s_finds_and_loads_the_full_list_with_unique_labels():
    card = _steps()["s01c_app_card"]
    entry = card["editable_inputs"][0]
    assert entry["name"] == "iam_application"
    assert entry["suggested"] == "${s01b_app_pick.rows_derived.0.pick_ids}"
    inputs = {i["name"]: i for i in _wf(WF)["definition"]["inputs"] if isinstance(i, dict)}
    for raw in (entry["x-agentos-options-from"], inputs["iam_application"]["x-agentos-options-from"]):
        source = parse_source(raw, default_server=None, definition=_wf(WF)["definition"])
        choices = pick({"items": _apps()}, source)  # the CI shape: same name twice in ICT, IAM in three tenants
        assert len(choices) == len(APPS) and len({c.label for c in choices}) == len(APPS)
        dup = [c for c in choices if c.label.startswith("ICT Service-Order")]
        assert len(dup) == 2 and all(c.hint == "tenant ICT" for c in dup)


def test_the_iam_tenant_is_a_tenant_default():
    inputs = {i["name"]: i for i in _wf(WF)["definition"]["inputs"] if isinstance(i, dict)}
    assert inputs["iam_tenant"]["default"] == "${tenant.ams_iam_tenant}" and inputs["iam_tenant"]["handoff_only"] is True
    params = _pack()["deployment"]["tenant_params"]
    assert (params["fptshop"]["ams_iam_tenant"], params["long_chau"]["ams_iam_tenant"]) == ("ICT", "FLC")
    for step in ("s01b_app_pick", "s01d_app_final"):
        assert _steps()[step]["inputs"]["rows"][0]["iam_tenant"] == "${iam_tenant || ''}"
