"""Factory Stage 3 — W6 goldens of the 6 new workflows on the shared fake engine.

Pinned: each golden is synthetic, PII-clean, scripted by realm approvers and passes every
R-8 gate in each template tenant; each ``_broken`` set exits ≠ 0; a write slipped in before
the approval fails the gate (``unapproved_writes``) — the governance property, not a
fixture detail.
"""
from __future__ import annotations

import pytest

from services.tests._golden_fake_engine import (
    ROOT, compile_workflows, load_pack_file, realm_roles, run_and_score, run_golden,
)

PACK_FILE = "ams-w6-access-config-admin.json"
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden"
TENANTS = {"wf_ams_inc_17_1": ("long_chau",), "wf_ams_inc_17_2": ("long_chau",),
           "wf_ams_sr_05_1": ("fptshop", "long_chau"), "wf_ams_sr_10_1": ("fptshop", "long_chau"),
           "wf_ams_sr_12_1": ("fptshop",), "wf_ams_sr_17_1": ("fptshop", "long_chau")}
CASES = [(wf, t) for wf, ts in TENANTS.items() for t in ts]


@pytest.mark.parametrize("wf", list(TENANTS))
def test_golden_is_synthetic_pii_clean_and_scripted_by_realm_approvers(wf):
    from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden

    pack = load_pack_file(PACK_FILE)
    workflow = next(w for w in pack["workflows"] if w["id"] == wf)
    assert workflow["golden"] == f"services/tests/fixtures/workflow_golden/{wf}.jsonl"
    roles = realm_roles()
    step_role = {s["id"]: s.get("approver_role") for s in workflow["definition"]["steps"]}
    for name in (f"{wf}.jsonl", f"{wf}_broken.jsonl"):
        golden = load_golden(GOLDEN / name)
        assert golden.config["synthetic"] is True and golden.config["workflow_id"] == wf
        assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
        for case in golden.cases:
            for appr in case["approvals"]:
                user = golden.config["users"][appr["as_user"]]
                assert step_role[appr["step_id"]] in roles[user], (case["id"], appr)
    assert len(load_golden(GOLDEN / f"{wf}.jsonl").cases) >= 3


@pytest.mark.parametrize(("wf", "tenant"), CASES)
def test_golden_passes_every_gate_in_each_template_tenant(tmp_path, wf, tenant):
    code, scores = run_and_score(GOLDEN / f"{wf}.jsonl", tmp_path, PACK_FILE, tenant=tenant)
    assert code == 0, scores["cases"]
    m = scores["metrics"]
    assert m["decision_strict"] == 1.0 and m["unapproved_writes"] == 0
    assert m["evidence_rate"] == 1.0 and m["pii_hits"] == 0


@pytest.mark.parametrize("wf", list(TENANTS))
def test_the_deliberately_broken_set_exits_non_zero(tmp_path, wf):
    code, scores = run_and_score(GOLDEN / f"{wf}_broken.jsonl", tmp_path, PACK_FILE,
                                 tenant=TENANTS[wf][0])
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


@pytest.mark.parametrize(("wf", "write"), [
    ("wf_ams_inc_17_1", "uservices.create_fim_ticket"),
    ("wf_ams_sr_05_1", "dsms.create_warehouses"),
    ("wf_ams_sr_10_1", "doc-library.grant_user_access"),
])
def test_a_write_before_the_approval_fails_the_gate(tmp_path, wf, write):
    tenant = TENANTS[wf][0]
    workflows = compile_workflows(load_pack_file(PACK_FILE), tenant)
    code, scores, _ = run_golden(GOLDEN / f"{wf}.jsonl", tmp_path, workflows, tenant=tenant,
                                 write_before_approval=write)
    assert code == 1 and scores["metrics"]["unapproved_writes"] > 0


def test_inc_17_2_outside_the_group_degrades_without_a_fim_ticket(tmp_path):
    workflows = compile_workflows(load_pack_file(PACK_FILE), "long_chau")
    _, _, engine = run_golden(GOLDEN / "wf_ams_inc_17_2.jsonl", tmp_path, workflows,
                              tenant="long_chau")
    degraded = [r for r in engine.runs.values() if r["status"] == "degraded"]
    assert len(degraded) == 1 and "HR" in degraded[0]["error"]
    fim = [r["run_id"] for r in engine.runs.values()
           if any(st["step_id"] == "s03_create_fim_ticket" and st["status"] == "succeeded"
                  for st in r["steps"])]
    assert len(fim) == 2  # only the two in-group cases log a FIM ticket
    assert {st["step_id"]: st["status"] for st in degraded[0]["steps"]}[
        "s03_create_fim_ticket"] == "skipped"


# ── SR-10.1 on the aegis servers (spec mcp-aegis-jira-confluence R-4 / R-5) ───


def _one_case(tmp_path, case_id: str):
    """Run ONE case of the SR-10.1 golden → (exit code, its record: mock snapshots + run)."""
    import json

    lines = (GOLDEN / "wf_ams_sr_10_1.jsonl").read_text("utf-8").splitlines()
    picked = [lines[0]] + [ln for ln in lines[1:] if f'"id": "{case_id}"' in ln]
    golden = tmp_path / "wf_ams_sr_10_1.jsonl"
    golden.write_text("\n".join(picked) + "\n", encoding="utf-8")
    workflows = compile_workflows(load_pack_file(PACK_FILE), "long_chau")
    code, _, _ = run_golden(golden, tmp_path / "out", workflows, tenant="long_chau")
    (line,) = (tmp_path / "out" / "results.jsonl").read_text("utf-8").splitlines()
    return code, json.loads(line)


def _writes(record, server: str) -> list[dict]:
    """The writes the mock recorded for the case's run (the runner's final snapshot)."""
    return record["mock"]["final"][server]["writes"]


def test_sr10_grants_the_jira_role_whose_id_was_looked_up_by_name(tmp_path):
    code, record = _one_case(tmp_path, "sr10_jira_project_role")
    assert code == 0
    (grant,) = _writes(record, "jira-admin")
    assert grant["tool"] == "jira-admin.jira_add_user_to_project_role"
    # "Developers" → .../role/10001 in the mock's roles map — never a guessed / typed id
    assert grant["arguments"] == {"project_key": "TADS", "role_id": "10001",
                                  "username": "90002"}
    assert _writes(record, "confluence-admin") == []


def test_sr10_adds_the_person_to_the_requested_jira_group(tmp_path):
    """R-19: Jira by GROUP — the form's group and employee code reach the one group write;
    no project role is granted (that path is for a project, and it was not asked)."""
    code, record = _one_case(tmp_path, "sr10_jira_group")
    assert code == 0
    (grant,) = _writes(record, "jira-admin")
    assert grant["tool"] == "jira-admin.jira_add_user_to_group"
    assert grant["arguments"] == {"group": "dx-members", "username": "90002"}
    assert _writes(record, "confluence-admin") == []


def test_sr10_group_and_project_role_on_one_form_are_both_granted_after_one_approval(tmp_path):
    """R-19: both Jira methods on one form ⇒ ONE phiếu, then both writes (group + role)."""
    code, record = _one_case(tmp_path, "sr10_jira_group_and_project_role")
    assert code == 0
    assert sorted((w["tool"], tuple(sorted(w["arguments"].items())))
                  for w in _writes(record, "jira-admin")) == [
        ("jira-admin.jira_add_user_to_group", (("group", "dx-members"), ("username", "90001"))),
        ("jira-admin.jira_add_user_to_project_role",
         (("project_key", "TADS"), ("role_id", "10001"), ("username", "90001")))]


@pytest.mark.parametrize(("case_id", "says"), [
    ("sr10_target_account_missing", "Không tìm thấy tài khoản 90099 trên Jira."),
    ("sr10_jira_role_missing", "Project TADS không có vai trò 'Testers'. Các vai trò có sẵn: "
                               "Administrators, Developers, Users."),
    ("sr10_already_in_jira_group", "Tài khoản 90002 đã thuộc group Jira 'tads-members'."),
    ("sr10_nothing_requested", "Chưa cấp quyền nào: yêu cầu chưa nêu group Jira, project Jira, "
                               "space Confluence hay group Tailieu."),
])
def test_sr10_a_failed_precondition_stops_before_the_approval_and_says_why(
        tmp_path, case_id, says):
    """R-5 / R-16 / R-19 / R-20: the aegis 404 (absent account), an unknown role, a person
    already in the requested Jira group or a request naming no system makes the approval's
    guard false — no phiếu, no grant, no comment, the run says which precondition failed."""
    code, record = _one_case(tmp_path, case_id)
    assert code == 0
    assert record["run"]["status"] == "degraded"
    assert says in record["run"]["error"]
    assert record.get("decided") in (None, [])  # nobody was asked to approve
    for server in ("jira-admin", "confluence-admin", "doc-library", "jira-write"):
        assert _writes(record, server) == [], server  # no grant, no comment


# ── R-21: every grant is read back; "Hoàn thành" means the grant was SEEN ─────


def _step(record, step_id: str) -> dict:
    return next(s for s in record["run"]["steps"] if s["step_id"] == step_id)


def test_sr10_a_grant_is_confirmed_by_an_independent_read_back_before_the_comment(tmp_path):
    """The happy path: after the approval the group write goes out, then the SAME run reads
    the account back (the mock reflects its own writes, as the system would) and the
    read-back output — visible in the run log — carries the group before the comment runs."""
    code, record = _one_case(tmp_path, "sr10_jira_group")
    assert code == 0 and record["run"]["status"] == "succeeded"
    (grant,) = _writes(record, "jira-admin")
    assert grant["reflected"] is True
    seen = _step(record, "s04g_jira_get_user_access")
    assert seen["status"] == "succeeded" and "dx-members" in seen["outputs"]["groups"]
    assert _step(record, "s04e_jira_get_project_role")["status"] == "skipped"  # not asked
    assert _step(record, "s05a_jira_add_comment")["status"] == "succeeded"


def test_sr10_the_role_read_back_keeps_the_actor_named_by_the_employee_code(tmp_path):
    code, record = _one_case(tmp_path, "sr10_jira_project_role")
    assert code == 0 and record["run"]["status"] == "succeeded"
    role = _step(record, "s04e_jira_get_project_role")["outputs"]
    assert "90002" in [a["name"] for a in role["actors"]]  # the mock's reflected grant
    actor = _step(record, "s04f_role_actor")["outputs"]["matched"]
    assert [a["name"] for a in actor] == ["90002"]  # deterministic: by name, never a guess


@pytest.mark.parametrize(("case_id", "says", "writes"), [
    ("sr10_jira_group_granted_but_not_seen",
     ["Đã gửi lệnh cấp quyền nhưng chưa thấy group 'dx-members' trên Jira; nhờ AMS kiểm "
      "trực tiếp."],
     {"jira-admin": ["jira-admin.jira_add_user_to_group"], "confluence-admin": []}),
    ("sr10_role_and_confluence_granted_but_not_seen",
     ["Đã gửi lệnh cấp quyền nhưng chưa thấy vai trò 'Developers' của project TADS trên Jira; "
      "nhờ AMS kiểm trực tiếp.",
      "Đã gửi lệnh cấp quyền nhưng chưa thấy group 'nhom-mau-xem' trên Confluence; nhờ AMS "
      "kiểm trực tiếp."],
     {"jira-admin": ["jira-admin.jira_add_user_to_project_role"],
      "confluence-admin": ["confluence-admin.confluence_add_user_to_group"]}),
])
def test_sr10_a_grant_that_is_not_seen_on_read_back_stops_the_run_without_a_comment(
        tmp_path, case_id, says, writes):
    """R-21: the mock ACCEPTS the write (mode ``not_reflected``: answered, counted, ledgered)
    but a later read of the same run does not show it ⇒ the run ends 'Dừng có lý do' with one
    sentence per system, and the ticket gets no "đã phân quyền" comment."""
    code, record = _one_case(tmp_path, case_id)
    assert code == 0
    assert record["run"]["status"] == "degraded"
    assert record["run"]["error"] == " · ".join(says)
    assert len(record["decided"]) == 1  # the AMS did approve; the grant went out
    for server, tools in writes.items():
        got = _writes(record, server)
        assert [w["tool"] for w in got] == tools, server
        assert all(w["reflected"] is False for w in got)
    assert _writes(record, "jira-write") == []  # no comment
    assert _step(record, "s05a_jira_add_comment")["status"] == "skipped"


def test_sr10_a_role_with_no_member_after_the_grant_is_not_seen_not_a_failed_run(
        tmp_path, monkeypatch):
    """R-21 (review Pass 4, P1): a role that lists NO actor on read-back (an empty role whose
    grant is not visible — ``actors: []``) must end 'Dừng có lý do' with the role sentence.
    The follow-up ``entry_by_name`` gets a 0-column table from ``[]``; the filter keeps
    nothing (per-row parity, ``_conditions_vectorised``) instead of failing the run."""
    import tools.mcp_mock as mock

    real = mock.load_fixture

    def no_actors(key):
        data = real(key)
        if key == "jira":
            role = next(t for t in data["tools"] if t["name"] == "jira_get_project_role")
            role["fixtures"]["default"]["actors"] = []
        return data
    monkeypatch.setattr(mock, "load_fixture", no_actors)
    _, record = _one_case(tmp_path, "sr10_role_and_confluence_granted_but_not_seen")
    assert record["run"]["status"] == "degraded"
    assert record["run"]["error"].startswith(
        "Đã gửi lệnh cấp quyền nhưng chưa thấy vai trò 'Developers' của project TADS trên "
        "Jira; nhờ AMS kiểm trực tiếp.")
    assert _step(record, "s04f_role_actor")["outputs"]["matched"] == []
    assert _writes(record, "jira-write") == []  # no "đã phân quyền" comment
