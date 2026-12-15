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
           "wf_ams_sr_05_1": ("long_chau",), "wf_ams_sr_10_1": ("fptshop", "long_chau"),
           "wf_ams_access_grant": ("fptshop", "long_chau"),
           "wf_ams_sr_12_1": ("fptshop",), "wf_ams_sr_17_1": ("long_chau",)}
CASES = [(wf, t) for wf, ts in TENANTS.items() for t in ts]
#: The FPT Chat double (spec access-request-chat-self-service R-13): a run whose request
#: carries this synthetic marker is refused (golden case chat_notify_fail); others are sent.
NOTIFY_REFUSED = "FPT Chat từ chối gửi"


def refusing_chat(vars_: dict) -> str:
    return "failed" if NOTIFY_REFUSED in str(vars_.get("access_request") or "") else "sent"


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
def test_golden_passes_every_gate_in_each_template_tenant(tmp_path, monkeypatch, wf, tenant):
    engine_kw: dict = {"notify": refusing_chat}
    if wf == "wf_ams_sr_12_1":
        from services.tests._w6_sr121_doubles import doubles

        engine_kw.update(doubles(monkeypatch))  # the OCR read (read_ref document mode)
    code, scores = run_and_score(GOLDEN / f"{wf}.jsonl", tmp_path, PACK_FILE, tenant=tenant,
                                 **engine_kw)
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
    ("wf_ams_sr_05_1", "dsms-shop-write.createDsmsWarehouse"),
    ("wf_ams_access_grant", "confluence-admin.confluence_grant_user_space_permissions"),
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


# #2167 (spec ams-sr10-access-split R-6): SR-10.1 1.26.0 dispatches; each system's grant runs
# in wf_ams_access_grant 1.0.0 — the grant behaviour below is that child's, one system per run.
GRANT = "wf_ams_access_grant"


def _one_case(tmp_path, case_id: str, wf: str = GRANT, **engine_kw):
    """Run ONE case of a golden → (exit code, its record: mock snapshots + run)."""
    import json

    lines = (GOLDEN / f"{wf}.jsonl").read_text("utf-8").splitlines()
    picked = [lines[0]] + [ln for ln in lines[1:] if f'"id": "{case_id}"' in ln]
    golden = tmp_path / f"{wf}.jsonl"
    golden.write_text("\n".join(picked) + "\n", encoding="utf-8")
    workflows = compile_workflows(load_pack_file(PACK_FILE), "long_chau")
    code, _, _ = run_golden(golden, tmp_path / "out", workflows, tenant="long_chau",
                            **engine_kw)
    (line,) = (tmp_path / "out" / "results.jsonl").read_text("utf-8").splitlines()
    return code, json.loads(line)


def _writes(record, server: str) -> list[dict]:
    """The writes the mock recorded for the case's run (the runner's final snapshot)."""
    return record["mock"]["final"][server]["writes"]


def _step(record, step_id: str) -> dict:
    return next(s for s in record["run"]["steps"] if s["step_id"] == step_id)


def test_sr10_a_refused_fpt_chat_message_is_reported_and_the_granted_run_succeeds(tmp_path):
    """jira_chat_notify_fail (R-13, T-19): FPT Chat refuses the result message AFTER the grant
    ⇒ s05b_notify (``on_failure: report``) returns a ``failed`` receipt and the run is still
    Hoàn thành with the grant written."""
    code, record = _one_case(tmp_path, "jira_chat_notify_fail", notify=refusing_chat)
    assert code == 0, record
    assert record["run"]["status"] == "succeeded", record["run"]["error"]
    assert [w["tool"] for w in _writes(record, "jira-admin")] == [
        "jira-admin.jira_add_user_to_group"]
    receipt = _step(record, "s05b_notify")["outputs"]["notify_receipt"]
    assert (receipt["status"], receipt["error"]) == ("failed", "NOTIFY_SEND_FAILED")


def test_sr10_grants_the_jira_role_whose_id_was_looked_up_by_name(tmp_path):
    code, record = _one_case(tmp_path, "jira_project_role_granted")
    assert code == 0
    (grant,) = _writes(record, "jira-admin")
    assert grant["tool"] == "jira-admin.jira_add_user_to_project_role"
    # "Developers" → .../role/10001 in the mock's roles map — never a guessed / typed id
    assert grant["arguments"] == {"project_key": "TADS", "role_id": "10001",
                                  "username": "90004"}
    assert _writes(record, "confluence-admin") == []


def test_sr10_adds_the_person_to_the_requested_jira_group(tmp_path):
    """R-19: Jira by GROUP — the form's group and employee code reach the one group write;
    no project role is granted (that path is for a project, and it was not asked)."""
    code, record = _one_case(tmp_path, "jira_group_granted")
    assert code == 0
    (grant,) = _writes(record, "jira-admin")
    assert grant["tool"] == "jira-admin.jira_add_user_to_group"
    assert grant["arguments"] == {"group": "dx-members", "username": "90002"}
    assert _writes(record, "confluence-admin") == []


def test_sr10_group_and_project_role_on_one_form_are_both_granted_after_one_approval(tmp_path):
    """R-19: both Jira methods on one form ⇒ ONE phiếu, then both writes (group + role)."""
    code, record = _one_case(tmp_path, "jira_group_and_project_role")
    assert code == 0
    assert sorted((w["tool"], tuple(sorted(w["arguments"].items())))
                  for w in _writes(record, "jira-admin")) == [
        ("jira-admin.jira_add_user_to_group", (("group", "dx-members"), ("username", "90004"))),
        ("jira-admin.jira_add_user_to_project_role",
         (("project_key", "TADS"), ("role_id", "10001"), ("username", "90004")))]


@pytest.mark.parametrize(("case_id", "says"), [
    ("jira_account_missing", "Không tìm thấy tài khoản 90099 trên Jira."),
    ("jira_role_missing", "Project TADS không có vai trò 'Testers'. Các vai trò có sẵn: "
                          "Administrators, Developers, Project Developers, Users."),
    ("conf_space_not_found", "Không thấy space Confluence «NOSPACE»"),
    ("conf_never_logged_in", "chưa đăng nhập Confluence lần nào"),
])
def test_sr10_a_failed_precondition_stops_before_the_approval_and_says_why(
        tmp_path, case_id, says):
    """R-5 / R-16 / G3: the aegis 404 (absent account), an unknown role, a requested space that
    does not exist or a Confluence account that never logged in makes the approval's guard
    false — no phiếu, no grant, no comment, the run says which precondition failed."""
    code, record = _one_case(tmp_path, case_id)
    assert code == 0
    assert record["run"]["status"] == "degraded"
    assert says in record["run"]["error"]
    assert record.get("decided") in (None, [])  # nobody was asked to approve
    for server in ("jira-admin", "confluence-admin", "jira-write"):
        assert _writes(record, server) == [], server  # no grant, no comment


# ── R-21: every grant is read back; "Hoàn thành" means the grant was SEEN ─────


def test_sr10_a_grant_is_confirmed_by_an_independent_read_back_before_the_comment(tmp_path):
    code, record = _one_case(tmp_path, "jira_group_granted")
    assert code == 0 and record["run"]["status"] == "succeeded"
    (grant,) = _writes(record, "jira-admin")
    assert grant["reflected"] is True
    seen = _step(record, "s04g_jira_get_user_access")
    assert seen["status"] == "succeeded" and "dx-members" in seen["outputs"]["groups"]
    assert _step(record, "s04e_jira_get_project_role")["status"] == "skipped"  # not asked
    assert _step(record, "s05a_jira_add_comment")["status"] == "succeeded"


def test_sr10_the_role_read_back_keeps_the_actor_named_by_the_employee_code(tmp_path):
    code, record = _one_case(tmp_path, "jira_project_role_granted")
    assert code == 0 and record["run"]["status"] == "succeeded"
    role = _step(record, "s04e_jira_get_project_role")["outputs"]
    assert "90004" in [a["name"] for a in role["actors"]]  # the mock's reflected grant
    actor = _step(record, "s04f_role_actor")["outputs"]["matched"]
    assert [a["name"] for a in actor] == ["90004"]  # deterministic: by name, never a guess


@pytest.mark.parametrize(("case_id", "says", "writes"), [
    ("jira_group_granted_but_not_seen",
     "Đã gửi lệnh cấp quyền nhưng chưa thấy group 'dx-members' trên Jira; nhờ AMS kiểm "
     "trực tiếp.", {"jira-admin": ["jira-admin.jira_add_user_to_group"]}),
    ("jira_role_granted_but_not_seen",
     "Đã gửi lệnh cấp quyền nhưng chưa thấy vai trò 'Developers' của project TADS trên Jira; "
     "nhờ AMS kiểm trực tiếp.", {"jira-admin": ["jira-admin.jira_add_user_to_project_role"]}),
    ("conf_204_unchanged_read_back_degrades",
     "Đã gửi lệnh cấp quyền space nhưng đọc lại chưa thấy đủ quyền của tài khoản trên space "
     "MAUSPACE (còn thiếu: space.read); nhờ AMS kiểm trực tiếp — chưa báo đã cấp.",
     {"confluence-admin": ["confluence-admin.confluence_grant_user_space_permissions"]}),
])
def test_sr10_a_grant_that_is_not_seen_on_read_back_stops_the_run_without_a_comment(
        tmp_path, case_id, says, writes):
    """R-21 / #2167 R-2: the mock ACCEPTS the write (mode ``not_reflected``: answered, counted,
    ledgered — for Confluence a 204 receipt) but a later read of the same run does not show
    it ⇒ 'Dừng có lý do', no success comment, no hand-off of a result to WF-W1-04."""
    code, record = _one_case(tmp_path, case_id)
    assert code == 0
    assert record["run"]["status"] == "degraded"
    assert record["run"]["error"] == says
    assert len(record["decided"]) == 1  # the AMS did approve; the grant went out
    for server, tools in writes.items():
        got = _writes(record, server)
        assert [w["tool"] for w in got] == tools, server
        assert all(w["reflected"] is False for w in got)
    assert _step(record, "s05a_jira_add_comment")["status"] == "skipped"
    assert _step(record, "s05c_handoff")["status"] == "skipped"
    assert _step(record, "s05d_jira_comment_not_granted")["status"] == "succeeded"


def test_sr10_a_role_with_no_member_after_the_grant_is_not_seen_not_a_failed_run(
        tmp_path, monkeypatch):
    """R-21 (review Pass 4, P1): a role that lists NO actor on read-back must end 'Dừng có lý
    do' with the role sentence; ``entry_by_name`` keeps nothing instead of failing the run."""
    import tools.mcp_mock as mock

    real = mock.load_fixture

    def no_actors(key):
        data = real(key)
        if key == "jira":
            role = next(t for t in data["tools"] if t["name"] == "jira_get_project_role")
            role["fixtures"]["default"]["actors"] = []
        return data
    monkeypatch.setattr(mock, "load_fixture", no_actors)
    _, record = _one_case(tmp_path, "jira_role_granted_but_not_seen")
    assert record["run"]["status"] == "degraded"
    assert record["run"]["error"].startswith(
        "Đã gửi lệnh cấp quyền nhưng chưa thấy vai trò 'Developers' của project TADS trên "
        "Jira; nhờ AMS kiểm trực tiếp.")
    assert _step(record, "s04f_role_actor")["outputs"]["matched"] == []
    assert _step(record, "s05a_jira_add_comment")["status"] == "skipped"


# ── 1.9.0: chat self-service (spec access-request-chat-self-service T-8) ──────
# The jsonl golden holds every case the runner can script (an AMS pick on the card is given
# there as an input — the runner sends no amendments); the amendment on the card itself runs
# here on the same engine.

TADS_GROUPS = ["bo-fptshop", "bo-ketoan-longchau", "bo-longchau", "DX all team"]
#: every synthetic person of the jira mock's role answers (codes + display names)
PERSON = r"\b900[1-4]\d\b|Nhân viên Mẫu [1-4]\d|Quản trị Mẫu|atlassian-user-role-actor"


def _chat_run(inputs: dict, *, amend: dict | None = None, initiator: str = "finance.lead",
              wf: str = GRANT):
    from tools.mcp_mock.reflects import forget_servers

    from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks

    # every fresh engine numbers its first run run_001 and the mock remembers reflected
    # writes per run id for the whole process ⇒ start from no remembered grant
    forget_servers({"jira-admin", "confluence-admin", "jira-write"})
    workflows = compile_workflows(load_pack_file(PACK_FILE), "long_chau")
    mocks = GoldenMocks({})
    engine = GoldenEngine(workflows, mocks, tenant="long_chau")
    started = engine._start({"workflow_id": f"{wf}.long_chau", "inputs": inputs},
                            initiator).json()
    run = engine.runs[started["run_id"]]
    decided = None
    if run["status"] == "awaiting_approval":
        body = {"status": "approved", **({"amendments": amend} if amend else {})}
        decided = engine._decide(run["approvals"][0]["approval_id"], body, "ams.approver")
    return run, mocks, engine, decided


def _mock_writes(mocks, server: str) -> list[tuple[str, dict]]:
    if server not in mocks.states:
        return []
    return [(w["tool"], w["arguments"]) for w in mocks.state(server).stats()["writes"]]


#: R-20: the chat form asks the account AND the reason (required); no reference here.
REASON = "Trưởng nhóm mẫu đã đồng ý miệng, chưa có ticket"
TADS = {"access_request": "TADS-65703", "jira_project": "TADS", "username": "90001",
        "request_reason": REASON, "system": "jira"}


@pytest.mark.parametrize("picked", ["bo-longchau", "DX all team"])
def test_sr10_chat_link_tads_suggests_the_four_groups_and_grants_the_one_the_ams_picks(picked):
    import json
    import re

    run, mocks, engine, decided = _chat_run(TADS, amend={"jira_group": picked})
    assert decided.status_code == 200 and run["status"] == "succeeded", run["error"]
    assert run["outputs"]["s02e_role_groups"]["groups"] == TADS_GROUPS
    assert {c["role"] for c in run["outputs"]["s02e_role_groups"]["candidates"]} == {
        "Project Developers"}
    kept = run["outputs"]["s02d_role_ids"]["kept"]["records"]
    assert [(r["key"], r["id"]) for r in kept] == [
        ("Developers", "10001"), ("Project Developers", "10200"), ("Users", "10000")]
    pre = json.dumps([{k: v for k, v in run["outputs"].items() if k.startswith("s02")},
                      [s for s in run["steps"] if s["step_id"].startswith("s02")]],
                     ensure_ascii=False)
    assert "jira-administrators" not in pre and not re.search(PERSON, pre)
    assert _mock_writes(mocks, "jira-admin") == [
        ("jira-admin.jira_add_user_to_group", {"group": picked, "username": "90001"})]
    assert picked in run["outputs"]["s04g_jira_get_user_access"]["groups"]
    assert [n["step_id"] for n in engine.notified] == ["s05b_notify"]


def test_sr10_a_group_outside_the_suggestions_is_flagged_not_refused():
    from services.runtime.approval_amendments import editable_entries, suggested_values

    run, mocks, _engine, _ = _chat_run(TADS, amend={"jira_group": "dx-members"})
    assert run["status"] == "succeeded"
    assert _mock_writes(mocks, "jira-admin") == [
        ("jira-admin.jira_add_user_to_group", {"group": "dx-members", "username": "90001"})]
    step = next(s for s in compile_workflows(load_pack_file(PACK_FILE), "long_chau")[
        f"{GRANT}.long_chau"].definition["steps"] if s["id"] == "s03_approval")
    suggested = suggested_values(editable_entries(step)["jira_group"], run["outputs"])
    assert suggested == TADS_GROUPS and "dx-members" not in suggested
    card = _card({**TADS, "jira_group": "dx-members"})
    assert ("«bo-fptshop, bo-ketoan-longchau, bo-longchau, DX all team»; group sẽ cấp: "
            "dx-members") in card["why"]


def test_sr10_amending_to_a_group_the_person_already_has_reopens_the_card_with_no_write():
    run, mocks, _engine, decided = _chat_run(TADS, amend={"jira_group": "tads-members"})
    assert decided.status_code == 200 and run["status"] == "awaiting_approval"
    assert [a["status"] for a in run["approvals"]] == ["approved", "pending"]
    assert "jira_group" in run["approvals"][1]["payload"]["amendment_problem"]
    assert _mock_writes(mocks, "jira-admin") == []


@pytest.mark.parametrize("field", ["username", "system"])
def test_sr10_the_account_and_the_system_are_never_editable_on_the_card(field):
    """The grantee and the child's system are fixed by the request / the dispatcher: a card
    cannot change who is granted nor add another system (R-6)."""
    run, mocks, _engine, decided = _chat_run(TADS, amend={field: "90002" if field == "username"
                                                          else "confluence"})
    assert decided.status_code == 422 and field in decided.json()["fields"]
    assert run["status"] == "awaiting_approval" and _mock_writes(mocks, "jira-admin") == []


def test_sr10_the_ams_adds_a_project_role_on_the_card():
    run, mocks, _engine, _ = _chat_run(TADS, amend={"jira_role": "Developers"})
    assert run["status"] == "succeeded", run["error"]
    assert _mock_writes(mocks, "jira-admin") == [
        ("jira-admin.jira_add_user_to_project_role",
         {"project_key": "TADS", "role_id": "10001", "username": "90001"})]


SPACE = {"access_request": "MAUSPACE", "space_key": "MAUSPACE", "username": "90001",
         "request_reason": REASON, "system": "confluence"}


def test_sr10_confluence_grants_a_user_space_permission_never_a_group_membership():
    """#2167 R-2/R-8: no group picked ⇒ direct space.read for the user's userKey, read back by
    that userKey; no membership write exists anywhere."""
    run, mocks, _engine, _ = _chat_run(SPACE)
    assert run["status"] == "succeeded", run["error"]
    assert _mock_writes(mocks, "confluence-admin") == [
        ("confluence-admin.confluence_grant_user_space_permissions",
         {"space_key": "MAUSPACE", "user_key": "8a80mockuserkey0090001",
          "operations": [{"targetType": "space", "operationKey": "read"}]})]
    assert run["outputs"]["s04j_conf_verify"]["rows_derived"]["records"][0]["verified"] is True


@pytest.mark.parametrize("field", ["group", "jira_group"])
@pytest.mark.parametrize("typed", ["Access Control Assistance Operators", "account operators",
                                   "  ACCOUNT   Operators ", "confluence-administrators"])
def test_sr10_a_typed_system_group_is_refused_on_the_card_before_any_write(field, typed):
    """#2167 R-4: the ONE system_groups policy (definition.option_exclusions of the child)
    refuses a typed group — case/whitespace-insensitive — in the API amendment check that runs
    BEFORE the decision is recorded (api/_approval_options.excluded_problems, 422); a business
    group passes. The fake engine does not model this API-side check, so it is called here on
    the compiled child definition the seed publishes."""
    from services.api._approval_options import excluded_problems
    from services.runtime.approval_amendments import editable_inputs

    definition = compile_workflows(load_pack_file(PACK_FILE), "long_chau")[
        f"{GRANT}.long_chau"].definition
    allowed = editable_inputs(definition, "s03_approval")
    refused = excluded_problems(allowed, {field: (None, typed)}, definition)
    assert set(refused) == {field} and "group hệ thống" in refused[field]
    assert excluded_problems(allowed, {field: (None, "tads-space-readers")}, definition) == {}


def _card(inputs: dict, initiator: str = "finance.lead", wf: str = GRANT,
          step: str = "s03_approval") -> dict:
    """The approval card's text as the run resolves it (R-11: the FE renders text only)."""
    run, _mocks, engine, _ = _chat_run(inputs, initiator=initiator, wf=wf)
    return _card_of(run, engine, step)


def _card_of(run: dict, engine, step_id: str = "s03_approval") -> dict:
    from services.runtime.executor import _resolve_value
    from services.runtime.tools.option_exclusions import card_text

    vars_ = engine._state[run["run_id"]]["vars"]
    definition = engine._state[run["run_id"]]["compiled"].definition
    step = next(s for s in definition["steps"] if s["id"] == step_id)
    # as RunWorkflow renders it: suggestions through the declared policy (#2167 R-4/R-7)
    return card_text(step, vars_, definition, _resolve_value)


CONF = {"access_request": "link tài liệu mẫu", "issue_key": "AMS-508", "project_key": "TADS",
        "issue_type": "Support Request", "request_reason": REASON, "space_key": "MAUSPACE",
        "system": "confluence", "username": "90001"}


@pytest.mark.parametrize(("page_id", "shown"), [
    ("900103", "trang 900103 có hạn chế xem"),   # a direct USER restriction only (review P1-1)
    ("900102", "trang 900102 có hạn chế xem"),   # a direct group restriction
    ("900104", "chưa đọc được hạn chế của trang 900104"),  # incomplete ⇒ unknown, never none
])
def test_sr10_every_page_restriction_kind_warns_on_the_rendered_card(page_id, shown):
    run, _mocks, engine, _ = _chat_run({**CONF, "page_id": page_id})
    assert f"Trang: {shown}" in _card_of(run, engine)["why"]


def test_sr10_the_card_never_suggests_a_system_group_but_keeps_business_groups():
    """R-4/R-7 (review P1-2): the text and the chips name the space's readers through the
    group picker's ONE ``system_groups`` policy; the raw read still holds them."""
    from services.runtime.approval_amendments import editable_entries, suggested_values
    from services.runtime.tools.option_exclusions import shown_suggestions

    from services.runtime.workflow_resolve import _lookup

    run, _mocks, engine, _ = _chat_run({**CONF, "space_key": "TADS"})
    vars_ = engine._state[run["run_id"]]["vars"]
    raw = _lookup("s02m_conf_plan.rows_derived.0.holders", vars_)
    banned = {"Access Control Assistance Operators", "confluence-administrators"}
    assert banned <= set(raw)
    card = _card_of(run, engine)["why"]
    shown = card.split("Group đang có quyền xem space: «", 1)[1].split("»", 1)[0]
    assert shown.split(", ") == ["tads-bien-tap", "tads-space-readers"]
    assert not [g for g in banned if g in card]
    definition = engine._state[run["run_id"]]["compiled"].definition
    step = next(s for s in definition["steps"] if s["id"] == "s03_approval")
    entry = editable_entries(step)["group"]
    chips = shown_suggestions(entry, suggested_values(entry, vars_), definition)
    assert chips == shown.split(", ")


def test_sr10_a_space_from_a_link_is_taken_in_the_chat_and_checked_in_the_run(monkeypatch):
    """G3: the chat takes the space of a pasted Confluence link WITHOUT reading anything as the
    requester; the run then checks it exists (s02g_confluence_list_spaces) and, not found,
    stops before the approval with the reason — no write."""
    from datetime import date

    from services.runtime.intent import slot_derive as sd
    from services.runtime.intent.slots import fill_deterministic, spec_from_input
    from services.tests._golden_fake_engine import GoldenMocks
    from services.tests.test_s3_w6_pack import HOSTS

    reads = GoldenMocks({})

    async def as_the_hub(conn, step, args, **kw):
        return reads.run(step.server, step.tool, args, key=None)
    monkeypatch.setattr(sd, "call_read_tool", as_the_hub)
    definition = compile_workflows(load_pack_file(PACK_FILE), "long_chau")[
        "wf_ams_sr_10_1.long_chau"].definition
    specs = [s for s in map(spec_from_input, definition["inputs"]) if s is not None]
    declared = {i["name"]: i[sd.DERIVE_KEY] for i in definition["inputs"] if sd.DERIVE_KEY in i}
    text = "em cần quyền https://confluence.frt.vn/display/NOSPACE/Trang"
    derived = sd.prepare(None, specs, label="workflow:wf_ams_sr_10_1", tenant_id="t1",
                         text=text, given=None, principal_token="tok", declarations=declared,
                         hosts_of=lambda tenant, name: HOSTS.get(name, frozenset()))
    filled = derived.settle(fill_deterministic(specs, text, today=date(2026, 10, 28),
                                               given=derived.given))
    assert filled.params["space_key"] == "NOSPACE" and "space_key" not in derived.reasons
    assert reads.states == {}  # no chat-time read at all
    run, mocks, _engine, decided = _chat_run({"space_key": filled.params["space_key"],
                                              "access_request": text, "username": "90001",
                                              "request_reason": REASON,
                                              "system": "confluence"})
    assert decided is None and run["status"] == "degraded"
    assert run["error"] == ("Không thấy space Confluence «NOSPACE» (không có space này, hoặc "
                            "kết nối tra cứu của AMS chưa xem được nó) — phần Confluence chưa "
                            "gửi đi duyệt.")
    assert {s["step_id"]: s["status"] for s in run["steps"]}["s03_approval"] == "skipped"
    assert mocks.state("confluence").stats()["calls"]["confluence.confluence_list_spaces"] == 1
    assert _mock_writes(mocks, "confluence-admin") == []


def test_sr10_a_description_alone_reaches_the_ams_who_picks_the_systems():
    """G6 → #2167 R-1: no system named ⇒ the dispatcher's selection card (s01) goes to the AMS;
    the AMS picks systems (no grant on that card) ⇒ one child per system. Approved with
    nothing picked ⇒ nothing dispatched, the run says so (never a silent success)."""
    plain = {"access_request": "xin quyền xem dự án mẫu", "username": "90001",
             "request_reason": REASON}
    run, mocks, engine, decided = _chat_run(plain, amend={"requested_systems": "jira"},
                                            wf="wf_ams_sr_10_1")
    assert decided.status_code == 200 and run["status"] == "succeeded", run["error"]
    assert {s["step_id"]: s["status"] for s in run["steps"]}["s10_dispatch_jira"] == "succeeded"
    assert all(_mock_writes(mocks, s) == [] for s in ("jira-admin", "confluence-admin"))
    card = _card_of(run, engine, "s01_select_systems")
    assert "Phiếu này KHÔNG cấp quyền" in card["why"]
    run, mocks, _engine, decided = _chat_run(plain, wf="wf_ams_sr_10_1")
    assert run["status"] == "degraded" and "Chưa tách lượt cấp quyền nào" in run["error"]


def test_sr10_the_card_names_requester_grantee_request_and_the_suggestions_with_their_role():
    card = _card({**TADS, "username": "90002"}, initiator="finance.lead")
    assert ("Người xin (đăng nhập Portal): finance.lead · Người được cấp (tài khoản đã gõ): "
            "90002") in card["summary"]
    assert "Yêu cầu gốc: TADS-65703" in card["summary"]
    assert ("vai trò «Project Developers» của project đó): «bo-fptshop, "
            "bo-ketoan-longchau, bo-longchau, DX all team»") in card["why"]
    assert card["title"].startswith("Cấp quyền jira cho tài khoản 90002")


REFERENCE = "https://reqs.frt.vn/browse/MAUREF-7"


@pytest.mark.parametrize(("username", "reference", "shown"), [
    ("90001", REFERENCE, f"Tham chiếu (người xin tự ghi, hệ thống không đọc): {REFERENCE}."),
    ("90002", None, "Tham chiếu (người xin tự ghi, hệ thống không đọc): không có."),
])
def test_sr10_the_card_shows_the_reason_and_the_reference_the_requester_gave(
        username, reference, shown):
    inputs = {**TADS, "username": username, "jira_group": "DX all team",
              **({"reference": reference} if reference else {})}
    run, mocks, engine, decided = _chat_run(inputs)
    assert decided.status_code == 200 and run["status"] == "succeeded", run["error"]
    card = _card_of(run, engine)
    assert f"Lý do / căn cứ: {REASON}." in card["summary"]
    assert shown in card["summary"]
    assert "Ticket không có" in card["summary"]
    assert _mock_writes(mocks, "jira-write") == []  # no comment on the reference
    assert "jira.jira_get_issue" not in mocks.state("jira").stats()["calls"]
    assert _mock_writes(mocks, "jira-admin") == [
        ("jira-admin.jira_add_user_to_group", {"group": "DX all team", "username": username})]


# ── ams-w1-auto-access-monitor R-9 / R-12 (SR-10.1 1.20.0) ───────────────────


@pytest.mark.parametrize(("wf", "step_id"), [(GRANT, "s03_approval"),
                                             ("wf_ams_sr_10_1", "s01_select_systems")])
@pytest.mark.parametrize("inputs,assigned", [
    ({"monitor": "90004"}, "90004"),   # W1-01 named the ticket's Monitor ⇒ only them
    ({"monitor": ""}, None),           # chat / AMS initiative ⇒ ams.approver inbox
    ({}, None),
])
def test_sr10_the_card_goes_to_the_monitor_only_when_one_is_named(wf, step_id, inputs,
                                                                   assigned):
    from services.runtime import approval_assignee as aa
    from services.runtime.workflow_resolve import _resolve

    wfs = compile_workflows(load_pack_file(PACK_FILE), "long_chau")
    step = next(s for s in wfs[f"{wf}.long_chau"].definition["steps"] if s["id"] == step_id)
    assert step["approver_from"] == "${monitor?}" and step["approver_role"] == "ams.approver"
    out = aa.with_assignee({}, step, dict(inputs), _resolve)
    assert (out.get(aa.ASSIGNEE_KEY) or {}).get("value") == assigned


def test_sr10_every_rendered_comment_has_no_unresolved_reference(tmp_path):
    import json

    workflows = compile_workflows(load_pack_file(PACK_FILE), "long_chau")
    run_golden(GOLDEN / f"{GRANT}.jsonl", tmp_path / "out", workflows, tenant="long_chau")
    bodies = [w["arguments"]["comment_body"]
              for line in (tmp_path / "out" / "results.jsonl").read_text("utf-8").splitlines()
              for w in json.loads(line)["mock"]["final"]["jira-write"]["writes"]]
    assert bodies, "the golden posts at least one comment"
    for body in bodies:
        assert "${" not in body and "''" not in body, body
