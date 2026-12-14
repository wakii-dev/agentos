"""W6 SR-10.1 2.1.0 (dispatcher) + wf_ams_access_grant 2.1.0 (one system per run), offline.

#2551 (owner 2026-11-28): the Tailieu (doc-library) branch is gone from both workflows.

Spec ams-sr10-access-split (#2167) R-1/R-2/R-3/R-4/R-6/R-7/R-8, D-8, D-9; the chat recipe of
access-request-chat-self-service T-8 kept on the entry. Split out of test_s3_w6_pack.py
(size budget). Red when reverted: each test below.
"""
from __future__ import annotations

import json
import re

import pytest

from services.tests._golden_fake_engine import PACKS, compiled_definition
from services.runtime.intent.slots import spec_from_input
from services.runtime.workforce_seed.loader import _tool_index
from services.tests.test_s3_w6_pack import HOSTS

PACK_FILE = "ams-w6-access-config-admin.json"
S10, GRANT = "wf_ams_sr_10_1", "wf_ams_access_grant"
TADS_LINK = "https://reqs.frt.vn/browse/TADS-65703"
ALLOWLIST = ["space.read", "page.create", "blogpost.create", "comment.create",
             "attachment.create"]  # D-8 (owner 2026-11-17), the expected value


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(_pack(), wf_id)["definition"]["steps"]}


def _inputs(wf_id: str) -> dict[str, dict]:
    return {i["name"]: i for i in _wf(_pack(), wf_id)["definition"]["inputs"]}


def _mcp_steps(wf_id: str) -> dict[str, tuple[str, str]]:
    return {s["id"]: (s["inputs"]["server"], s["inputs"]["tool"])
            for s in compiled_definition(_pack(), wf_id)["steps"]
            if s.get("activity") == "mcp_call"}


def _derive(step: dict, row: dict) -> dict:
    """The step's derivations in order on one row, like ``column_derive`` does."""
    from services.runtime.specs.expr_engine import evaluate

    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _tri(expr: str, vars_: dict):
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(expr, vars_)


# ── shapes ───────────────────────────────────────────────────────────────────


def test_sr10_is_the_dispatcher_and_the_grant_child_holds_the_grant_body():
    """R-6: SR-10.1 keeps its entry id and required inputs, now only splits the request;
    the 1.25.0 grant body (Jira unchanged, Confluence replaced) is the child's. #2551: no
    Tailieu step in either workflow."""
    # #2611 (SR-10.1 2.1.0), #2615 (grant 2.2.0), #3103 (SR-10.1 2.2.0: ib_conf_page),
    # #3114 (SR-10.1 2.3.0: ib_conf_page searches the space, no page body),
    # ams-sr-12-1-aegis (SR-10.1 2.3.2: shop_value handoff input at the widen_contracts position)
    assert (_wf(_pack(), S10)["version"], _wf(_pack(), GRANT)["version"]) == ("2.3.2", "2.2.0")
    assert list(_steps(S10)) == [
        "ib_conf_page", "s00_requested_systems", "s01_select_systems", "s02_dispatch_systems",
        "s10_dispatch_jira", "s10_dispatch_confluence", "s11_split_result"]
    child = _steps(GRANT)
    assert list(child) == [
        "s00_jira_username", "s01_jira_get_issue", "s02a_jira_get_user_access",
        "s02b_jira_list_project_roles", "s02c_role_id", "s02d_role_ids", "s02e_role_groups",
        "s02f_confluence_get_user", "s02g_confluence_list_spaces", "s02h_confluence_find_user",
        "s02j_conf_space_permissions", "s02k_conf_page_restrictions",
        "s02l_conf_page_view_restrictions", "s02m_conf_plan", "s03_approval",
        "s04a0_role_before", "s04a1_role_member_before", "s04a_jira_add_user_to_project_role",
        "s04b_jira_add_user_to_group", "s04c_confluence_grant_space",
        "s04e_jira_get_project_role", "s04f_role_actor", "s04g_jira_get_user_access",
        "s04i_conf_permissions_after", "s04j_conf_verify", "s05a0_comment_text",
        "s05a_jira_add_comment", "s05b_notify", "s05c_handoff",
        "s05d_jira_comment_not_granted"]
    assert child["s02d_role_ids"]["skill_ref"]["skill_id"] == "entry_link_ids"
    assert "Administrators" in child["s02d_role_ids"]["params"]["exclude"]
    assert child["s02e_role_groups"]["params"]["exclude_groups"] == ["jira-administrators"]
    assert child["s05b_notify"]["config"] == {
        "channel": "fptchat", "recipients": ["initiator", "input:monitor"],
        "on_failure": "report"}
    assert "next_steps" not in _wf(_pack(), S10)["definition"]
    required = {n for n, i in _inputs(S10).items() if i.get("required")}
    assert required == {"username", "access_request", "request_reason"}
    assert _inputs(GRANT)["system"]["values"] == ["jira", "confluence"]
    assert _inputs(GRANT)["system"]["required"] is True


def test_the_requested_system_expression_is_one_and_marks_confluence_for_a_group():
    """R-1: Jira iff jira_group|jira_project, Confluence iff space_key|group — in ONE
    derivation; a group alone requests Confluence (the 'no system selected' bug), and the
    selection card asks only when nothing is named. #2551: a Tailieu group requests nothing."""
    s00 = _steps(S10)["s00_requested_systems"]
    # #3103: `space` (typed space, else the one read from the link's page) comes first
    space, expr = s00["params"]["derivations"]
    assert space["as"] == "space" and expr["as"] == "systems"
    blank = dict.fromkeys(("jira_group", "jira_project", "space_key", "page_space", "group"))
    cases = [({"group": "tads-space-readers"}, ["confluence"]),
             ({"space_key": "MAUSPACE"}, ["confluence"]),
             ({"jira_project": "TADS", "space_key": "MAUSPACE"}, ["jira", "confluence"]),
             ({"jira_group": "dx", "doc_group": "d"}, ["jira"]), ({}, [])]
    for given, systems in cases:
        assert _derive(s00, {**blank, **given})[expr["as"]] == systems, given
    s01 = _steps(S10)["s01_select_systems"]
    assert _tri(s01["guard"], {"s00_requested_systems": {"rows_derived": [
        {"systems": []}]}}) is True
    assert _tri(s01["guard"], {"s00_requested_systems": {"rows_derived": [
        {"systems": ["confluence"]}]}}) is False
    # #2611: the card also takes the target (the four existing inputs, plain text); it only asks,
    # so after the answer it does not re-check its own guard (amend_recheck_guard)
    assert s01["editable_inputs"] == [{"name": "requested_systems", "multiple": True},
                                      "jira_project", "jira_group", "space_key", "group"]
    assert s01["amend_recheck_guard"] is False
    # the set is not recomputed anywhere else: no other guard or derivation of the
    # dispatcher reads a raw system field (the hand-offs only carry them to the child)
    raw = re.compile(r"\b(jira_group|jira_project|space_key|group|doc_group)\b")
    for sid, step in _steps(S10).items():
        if sid in ("s00_requested_systems", "ib_conf_page"):  # #3103: its guard is the read
            continue
        exprs = [step.get("guard") or ""] + [d["expr"] for d in (step.get("params") or {})
                                             .get("derivations") or []]
        assert not any(raw.search(e) for e in exprs), sid


def test_each_system_is_dispatched_once_with_its_own_item_key():
    """R-6 / D-9 (a): item key ``<issue_key or run_id>:<system>``; ``run_id`` is the engine
    key every run's blackboard carries (workflow.py RunWorkflow.run ``vars_.setdefault(
    "run_id", run_id)``; executor_vars.start_vars ``vars_["run_id"] = run_id``)."""
    from services.runtime.executor import _resolve_value
    from services.runtime.executor_vars import start_vars

    assert start_vars({}, "run_mau", "ams", [])[0]["run_id"] == "run_mau"
    steps = _steps(S10)
    keys = {}
    assert "s10_dispatch_tailieu" not in steps  # #2551
    for system in ("jira", "confluence"):
        step = steps[f"s10_dispatch_{system}"]
        assert step["skill_ref"] == {"skill_id": "workflow_handoff", "version": "1.1.0"}
        assert step["depends_on"] == ["s02_dispatch_systems"]  # siblings never wait on one
        assert step["params"]["target_workflow"] == GRANT
        assert step["params"]["handoff_inputs"]["system"] == system
        for issue, run in (("AMS-401", "run_mau"), (None, "run_mau")):
            keys[(system, issue)] = _resolve_value(step["params"]["item_key"],
                                                   {"issue_key": issue, "run_id": run})
    assert keys[("jira", "AMS-401")] == "AMS-401:jira"
    assert keys[("confluence", None)] == "run_mau:confluence"
    assert len(set(keys.values())) == 4
    # a child only receives its own system's fields (blank unrelated ones, R-6)
    hand = {s: steps[f"s10_dispatch_{s}"]["params"]["handoff_inputs"]
            for s in ("jira", "confluence")}
    assert {"space_key", "group", "doc_group"}.isdisjoint(hand["jira"])
    assert {"jira_group", "jira_project", "doc_group"}.isdisjoint(hand["confluence"])


def test_tailieu_is_gone_from_both_workflows_and_the_pack_2551():
    """#2551 (owner 2026-11-28): the Tailieu (doc-library) branch is removed, not switched
    off — no step, input, guard, card text or comment of the two workflows names it, the
    pack declares no doc-library server and no W6 step calls one. (The workflow name and
    the generated step titles keep the AMS template wording.) Red when reverted."""
    pack = _pack()
    assert "doc-library" not in {s["server_key"] for s in pack["mcp_servers"]}
    assert not [(w["id"], sid) for w in pack["workflows"]
                for sid, call in _mcp_steps(w["id"]).items() if call[0] == "doc-library"]
    word = re.compile(r"tailieu|doc_group|doc_audit|doc_line|doc[-_]library", re.I)
    for wf_id in (S10, GRANT):
        wf = _wf(pack, wf_id)
        assert "doc_group" not in _inputs(wf_id)
        authored = [wf["data_purpose"], wf["intent"], wf["definition"]["inputs"]] + [
            {k: v for k, v in s.items() if k != "title"} for s in wf["definition"]["steps"]]
        assert not word.search(json.dumps(authored, ensure_ascii=False)), wf_id
    assert _inputs(S10)["requested_systems"]["values"] == ["jira", "confluence"]
    # a ticket that only names a Tailieu group requests no system: the card asks AMS
    s00 = _steps(S10)["s00_requested_systems"]
    assert _derive(s00, dict.fromkeys(("jira_group", "jira_project", "space_key", "page_space",
                                       "group")))["systems"] == []


# ── D-8 plan, read-back and the one writer ───────────────────────────────────


def _perm(target, op, kind, who):
    key = "userKey" if kind == "user" else "name"
    return {"operation": {"targetType": target, "operationKey": op},
            "subject": {"type": kind, key: who}}


PERMS = [_perm("space", "read", "group", "g-doc"), _perm("page", "create", "group", "g-doc"),
         _perm("page", "delete", "group", "g-doc"), _perm("space", "administer", "group", "g-doc"),
         _perm("space", "read", "group", "Access Control Assistance Operators"),
         _perm("space", "read", "user", "UK1"), _perm("comment", "create", "anonymous", None)]


def _plan(**row) -> dict:
    step = _steps(GRANT)["s02m_conf_plan"]
    base = {"perms": PERMS, "user_key": "UK9", "user_name": "90009", "asked_name": "90009",
            "group": None, "requested": None, "allow": step["inputs"]["rows"][0]["allow"],
            "page_id": None, "direct_read": None, "direct_user_size": None,
            "direct_group_size": None, "inherited_read": None, "inherited_size": None}
    return _derive(step, {**base, **row})


def test_the_d8_allowlist_is_written_once_as_the_plan_input():
    pack_text = json.dumps(_pack(), ensure_ascii=False)
    assert _steps(GRANT)["s02m_conf_plan"]["inputs"]["rows"][0]["allow"] == ALLOWLIST
    assert pack_text.count(json.dumps(ALLOWLIST, ensure_ascii=False)) == 1


@pytest.mark.parametrize(("row", "grant", "dropped", "valid"), [
    ({}, ["space.read"], [], True),                                   # default = view only
    ({"group": "g-doc"}, ["page.create", "space.read"],
     ["page.delete", "space.administer"], True),                      # like group X ∩ D-8
    ({"requested": "page.create\nspace.administer"}, ["page.create"],
     ["space.administer"], True),                                     # typed pair outside D-8
    ({"group": "g-none"}, ["space.read"], [], False),                 # group holds nothing
    ({"user_key": "UK1", "user_name": "90001", "asked_name": "90001"}, [], [], True),
    ({"user_name": "90001"}, ["space.read"], [], False),              # other identity
])
def test_the_plan_grants_only_the_allowlisted_missing_pairs(row, grant, dropped, valid):
    """D-8: (requested or the group's pairs on THIS space) ∩ allowlist, default space.read;
    dropped pairs are named for the card; only pairs the user lacks are written; a group
    with no pair on the space, or a userKey of another username, is not a valid plan."""
    plan = _plan(**row)
    assert sorted(f"{o['targetType']}.{o['operationKey']}" for o in plan["grant_ops"]) == \
        (grant if plan["valid"] else sorted(plan["missing"]))
    assert plan["dropped"] == dropped and plan["valid"] is valid
    if row.get("group") == "g-doc":
        assert "Bỏ (ngoài danh sách cho phép): page.delete, space.administer." in \
            plan["card_text"]


def test_the_space_holders_are_group_readers_of_this_space():
    """R-7: suggestions = groups holding space.read on the linked space (no user, no
    anonymous); the system-group filter is the ONE policy at the card (not a copy here)."""
    assert _plan()["holders"] == ["Access Control Assistance Operators", "g-doc"]
    group = next(e for e in _steps(GRANT)["s03_approval"]["editable_inputs"]
                 if isinstance(e, dict) and e["name"] == "group")
    assert group["suggested"] == "${s02m_conf_plan.rows_derived.0.holders}"
    assert group["x-agentos-options-from"]["exclude_policy"] == "system_groups"


@pytest.mark.parametrize(("after", "verified"), [
    ([_perm("space", "read", "user", "UK9")], True),
    ([], False),                                             # 204 + unchanged read-back
    ([_perm("space", "read", "user", "UK1")], False),        # another userKey
])
def test_the_read_back_is_filtered_by_the_users_key(after, verified):
    step = _steps(GRANT)["s04j_conf_verify"]
    got = _derive(step, {"perms": after, "user_key": "UK9", "allowed": ["space.read"]})
    assert got["verified"] is verified


def test_one_confluence_writer_shares_the_approval_and_no_group_add_remains():
    """R-2/R-8 + D-9: the ONE writer is the user space grant after the approval; no step,
    usage or server tool of the W6 pack adds anyone to a Confluence group."""
    from services.runtime.specs.guard_algebra import implied_by

    child = _steps(GRANT)
    writer = child["s04c_confluence_grant_space"]
    assert writer["skill_ref"]["skill_id"] == \
        "mcp_confluence_admin_confluence_grant_user_space_permissions"
    assert writer["params"] == {"space_key": "${space_key}",
                                "user_key": "${s02f_confluence_get_user.userKey}",
                                "operations": "${s02m_conf_plan.rows_derived.0.grant_ops}"}
    approval = child["s03_approval"]["guard"]
    for sid in ("s04a_jira_add_user_to_project_role", "s04b_jira_add_user_to_group",
                "s04c_confluence_grant_space"):
        assert implied_by(approval, child[sid]["guard"]), sid
    pack = _pack()
    writers = [(w["id"], sid) for w in pack["workflows"] for sid, call in
               _mcp_steps(w["id"]).items() if call[0] == "confluence-admin"]
    assert writers == [(GRANT, "s04c_confluence_grant_space")]
    assert "add_user_to_group\"" not in json.dumps(
        [s for s in pack["mcp_servers"] if s["server_key"] == "confluence-admin"])
    assert "mcp_confluence_admin_confluence_add_user_to_group" not in json.dumps(pack)


# ── R-4: one system-group policy ─────────────────────────────────────────────


def test_the_system_group_policy_is_one_copy_in_the_child():
    """R-4: definition.option_exclusions.system_groups exists ONCE (the child); the Jira and
    Confluence group pickers reference it; no literal exclude array and no dispatcher
    picker remain; the two incident groups are in it."""
    from services.runtime.tools.option_exclusions import matches, resolve_policy

    pack = _pack()
    owners = [w["id"] for w in pack["workflows"] if "option_exclusions" in w["definition"]]
    assert owners == [GRANT]
    policy = resolve_policy(_wf(pack, GRANT)["definition"], "system_groups")
    for name in ("Access Control Assistance Operators", "account  operators",
                 "confluence-administrators", "Domain Admins"):
        assert matches(policy, name), name
    assert not matches(policy, "tads-space-readers")
    entries = {e["name"]: e for e in _steps(GRANT)["s03_approval"]["editable_inputs"]
               if isinstance(e, dict)}
    for name in ("jira_group", "group"):
        src = entries[name]["x-agentos-options-from"]
        assert src["exclude_policy"] == "system_groups" and "exclude" not in src
    assert "editable_inputs" not in json.dumps(
        {k: v for k, v in _steps(S10).items() if k != "s01_select_systems"})


# ── R-3: link derive at hand-off; tiny links ─────────────────────────────────


@pytest.mark.parametrize("wf_id", [S10, GRANT])
def test_the_link_inputs_opt_in_to_handoff_derive(wf_id):
    space, project = _inputs(wf_id)["space_key"], _inputs(wf_id)["jira_project"]
    assert space["x-agentos-derive"]["on_handoff"] is True
    assert space["x-agentos-derive"]["from_url"]["decoder"] == "confluence_tiny"
    assert project["x-agentos-derive"]["on_handoff"] is True
    assert "on_handoff" not in json.dumps(_inputs(wf_id)["username"])


def _derive_link(name: str, link: str, wf_id: str = S10):
    from services.runtime.intent import slot_derive as sd
    from services.tests._golden_fake_engine import GoldenMocks

    mocks = GoldenMocks({})
    derive = sd.parse(_inputs(wf_id)[name][sd.DERIVE_KEY])
    return sd.derive_from_link(link, derive, HOSTS[derive.hosts_config],
                               lambda step, args: mocks.run(step.server, step.tool, args,
                                                            key=None))


@pytest.mark.parametrize(("name", "link", "value"), [
    ("jira_project", TADS_LINK, "TADS"),
    ("jira_project", "https://reqs.frt.vn/projects/MAUONE/issues", "MAUONE"),
    ("access_request", TADS_LINK, "TADS-65703"),
    ("space_key", "https://confluence.frt.vn/display/MAUSPACE/Trang+mau", "MAUSPACE"),
    ("space_key", "https://confluence.frt.vn/spaces/MAUSPACE/overview", "MAUSPACE"),
    ("space_key", "https://confluence.frt.vn/pages/viewpage.action?pageId=900102"
                  "&spaceKey=MAUSPACE&title=Huong+dan", "MAUSPACE"),
    ("space_key", "https://confluence.frt.vn/pages/viewpage.action?pageId=900102", "MAUSPACE"),
    ("space_key", "https://confluence.frt.vn/x/TBhZF", "TADS"),  # tiny → page → its space
    ("access_request", "https://confluence.frt.vn/pages/viewpage.action?pageId=900102",
     "Hướng dẫn không gian mẫu"),
    ("jira_project", "https://confluence.frt.vn/display/MAUSPACE/x", None),  # other host
])
def test_sr10_a_pasted_link_gives_the_inputs_it_declares(name, link, value):
    assert _derive_link(name, link) == (value, None)


def test_sr10_a_space_from_a_link_is_not_read_in_the_chat_but_checked_in_the_run():
    assert _derive_link("space_key", "https://confluence.frt.vn/display/NOSPACE/Trang") == (
        "NOSPACE", None)
    derive = _inputs(S10)["space_key"]["x-agentos-derive"]
    assert [s["tool"] for s in derive["from_tool"]] == ["confluence_get_page"]
    check = _steps(GRANT)["s02g_confluence_list_spaces"]
    assert (check["guard"], check["params"]) == ("system == 'confluence' and space_key",
                                                 {"space_key": "${space_key}"})
    assert "s02g_confluence_list_spaces.spaces.0" in _steps(GRANT)["s03_approval"]["guard"]


# ── the entry's chat recipe (unchanged contract) ─────────────────────────────


def test_sr10_a_pasted_ticket_never_fills_the_request_ticket_and_the_form_asks_two_fields():
    from datetime import date

    from services.runtime.ai.chat_card_form import form_from_definition
    from services.runtime.intent.slots import fill_deterministic, spec_from_input

    definition = _wf(_pack(), S10)["definition"]
    specs = [s for s in map(spec_from_input, definition["inputs"]) if s is not None]
    given = {"jira_project": _derive_link("jira_project", TADS_LINK)[0],
             "access_request": _derive_link("access_request", TADS_LINK)[0]}
    text = (f"em cần quyền xem {TADS_LINK}, anh A đã đồng ý miệng, tham chiếu "
            "https://reqs.frt.vn/browse/MAUREF-7")
    filled = fill_deterministic(specs, text, today=date(2026, 10, 28), given=given)
    assert "issue_key" not in filled.params and "project_key" not in filled.params
    assert not {"request_reason", "reference"} & set(filled.params)
    missing = [s.name for s in specs if s.required and s.name not in filled.params]
    assert missing == ["username", "request_reason"]
    card = form_from_definition(definition, form_id=f"workflow:{S10}", turn_id="t1",
                                plan_hash="h", title="x", params=filled.params,
                                today=date(2026, 10, 28), only=missing)
    assert [f["name"] for f in card["fields"]] == ["username", "request_reason"]
    assert "x-agentos-derive" not in _inputs(S10)["username"]


def test_sr10_the_reason_is_required_and_the_reference_is_optional_display_only():
    for wf_id in (S10, GRANT):
        inputs = _inputs(wf_id)
        reason, ref = inputs["request_reason"], inputs["reference"]
        assert (reason["required"], ref["required"]) == (True, False)
        assert "x-agentos-derive" not in reason and "x-agentos-derive" not in ref
        readers = [sid for sid, s in _steps(wf_id).items() if s["type"] != "approval"
                   and sid not in ("s10_dispatch_jira", "s10_dispatch_confluence")
                   and re.search(r"\breference\b", json.dumps(
                       {k: s.get(k) for k in ("guard", "params", "inputs", "for_each")}))]
        assert readers == [], wf_id  # no tool step ever gets the reference
    card = _steps(GRANT)["s03_approval"]
    names = {e if isinstance(e, str) else e["name"] for e in card["editable_inputs"]}
    assert not {"request_reason", "reference", "username", "system"} & names
    assert "Lý do / căn cứ: ${request_reason}" in card["payload"]["summary"]


@pytest.mark.parametrize(("typed", "refused"), [
    ("31184", False), ("DatNM11", False), ("datnm11@fpt.com", True), ("Nguyễn Văn A", True)])
def test_sr10_the_account_field_refuses_an_email_with_the_inputs_own_reason(typed, refused):
    from services.runtime.ai.chat_card_form import value_problems

    problems = value_problems(_wf(_pack(), S10)["definition"], {"username": typed})
    assert ("username" in problems) is refused


def test_sr10_the_w1_hand_off_carries_the_required_inputs_and_the_group():
    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    wf = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_01")
    step = next(s for s in wf["definition"]["steps"]
                if S10 in ((s.get("params") or {}).get("allowed_targets") or []))
    required = {n for n, i in _inputs(S10).items() if i.get("required")}
    assert required <= set(step["params"]["handoff_inputs"])
    group = _inputs(S10)["group"]
    assert group["required_with"] == [] and group["handoff_carried"] is True
    assert _steps(S10)["s10_dispatch_confluence"]["params"]["handoff_inputs"]["group"] == \
        "${group?}"


# ── who acts, and the card ───────────────────────────────────────────────────

GRANT_STRATEGIES = {
    "s01_jira_get_issue": "skill_owner_secret", "s02a_jira_get_user_access": "skill_owner_secret",
    "s02b_jira_list_project_roles": "skill_owner_secret",
    "s02e_role_groups": "skill_owner_secret", "s02f_confluence_get_user": "skill_owner_secret",
    "s02g_confluence_list_spaces": "skill_owner_secret",
    "s02h_confluence_find_user": "skill_owner_secret",
    "s02j_conf_space_permissions": "skill_owner_secret",
    "s02k_conf_page_restrictions": "skill_owner_secret",
    "s02l_conf_page_view_restrictions": "skill_owner_secret",
    "s04a0_role_before": "skill_owner_secret",
    "s04a_jira_add_user_to_project_role": "skill_owner_secret",
    "s04b_jira_add_user_to_group": "skill_owner_secret",
    "s04c_confluence_grant_space": "skill_owner_secret",
    "s04e_jira_get_project_role": "skill_owner_secret",
    "s04g_jira_get_user_access": "skill_owner_secret",
    "s04i_conf_permissions_after": "skill_owner_secret",
    "s05a_jira_add_comment": "approver_pat", "s05d_jira_comment_not_granted": "approver_pat"}


def test_sr10_reads_use_the_owners_connection_and_writes_the_approvers_pat():
    """T-20 (ADR-0099) + approver-executor-split R-1/R-6, kept in the child: reads and grants
    on the owner's connection, the ticket comments with the approver's PAT."""
    pack = _pack()
    strategy = {s["server_key"]: s["token_strategy"] for s in pack["mcp_servers"]}
    usages = _mcp_steps(GRANT)
    assert {sid: strategy[server] for sid, (server, _tool) in usages.items()} == \
        GRANT_STRATEGIES
    tools = _tool_index(pack)
    for sid, ref in usages.items():
        if tools[ref].get("effects") == "read":
            assert GRANT_STRATEGIES[sid] == "skill_owner_secret", sid
    # the dispatcher calls no tool but the one soft page search (#3114: ib_conf_page, owner PAT)
    assert _mcp_steps(S10) == {"ib_conf_page": ("confluence", "confluence_search")}


def test_sr10_the_approver_edits_only_this_systems_inputs_with_choices_from_the_system():
    """R-10 / OQ-8 + R-5: the space picker pages the space list and searches by name/key."""
    from services.runtime.approval_amendments import editable_entries

    entries = editable_entries(_steps(GRANT)["s03_approval"])
    assert list(entries) == ["jira_group", "jira_project", "jira_role", "space_key", "group",
                             "conf_operations"]
    space = entries["space_key"]["x-agentos-options-from"]
    assert space["paging"] == {"start": "start", "limit": "limit", "results": "/spaces",
                               "size": "/size"}
    assert space["label_fields"] == ["name", "key"] and space["value"] == "key"
    assert entries["conf_operations"] == {"name": "conf_operations", "multiple": True}


#: D-9 (b): the tools only the 1.25.0 SR-10.1 used, dropped from allow_tools by the splice.
REMOVED = {("confluence-admin", "confluence_add_user_to_group"),
           ("confluence", "confluence_get_user_groups")}


def test_allow_tools_are_exactly_the_tools_the_workflows_use_and_no_removed_tool_is_used():
    """D-9 (b): each server's allow_tools equals the tools its deployed steps call plus the
    authored reads (pickers, link derive) — so a tool dropped with the old SR-10.1 is used
    by NO other W6 workflow, and nothing stale stays allowed."""
    import sys

    from services.tests._golden_fake_engine import ROOT

    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_from_template_build import load_library
    from _pack_from_template_finish import authored_reads, step_tools

    pack = _pack()
    used = {k: set(v) for k, v in step_tools(pack["workflows"], load_library(PACKS)).items()}
    for key, tools in authored_reads(pack).items():
        used.setdefault(key, set()).update(tools)
    allowed = {s["server_key"]: set(s["allow_tools"]) for s in pack["mcp_servers"]}
    assert allowed == {k: used.get(k, set()) for k in allowed}
    assert not REMOVED & {(k, t) for k, tools in used.items() for t in tools}


# ── #2167 A-5: the grant writes carry the ONE system_groups policy to the hub guard ──

AC_OPS = "Access Control Assistance Operators"
S04B, S04C = "s04b_jira_add_user_to_group", "s04c_confluence_grant_space"


def _hub_call(monkeypatch, step_id: str, values: dict, *, provenance: dict | None = None):
    """Run the hub on the COMPILED child (the pinned definition) with ``step_id``'s
    arguments rendered from ``values`` by the engine's resolver; ``(result|error, auth,
    dial)``. Auth and dial are mocks: a refusal must happen before either."""
    import asyncio
    from contextlib import nullcontext

    from services.runtime import approval_amendments
    from services.runtime.ai import chat_run_followup
    from services.runtime.tools import mcp_client_hub as hub
    from services.runtime.workflow_resolve import _resolve
    from services.tests.test_option_constraints import Connection, setup_hub

    definition = compiled_definition(_pack(), GRANT)
    step = next(s for s in definition["steps"] if s["id"] == step_id)
    arguments = _resolve(step["inputs"]["arguments"], values)
    auth, dial = setup_hub(monkeypatch, definition)

    class Cursor:
        def execute(self, *args):
            pass

        def fetchone(self):
            return {}

        def fetchall(self):
            return []

    monkeypatch.setattr(Connection, "cursor", lambda self: nullcontext(Cursor()))
    monkeypatch.setattr(chat_run_followup, "blackboard",
                        lambda *a: ({**values, **(provenance or {})}, set()))
    monkeypatch.setattr(approval_amendments, "rows_for", lambda *a, **kw: [])
    try:
        out = asyncio.run(hub.call_tool(
            Connection(), tenant_id="t", server_key=step["inputs"]["server"],
            tool_name=step["inputs"]["tool"], arguments=arguments, run_id="r",
            workflow_id=GRANT, usage_id=step_id, step_config=step.get("config")))
    except hub.McpCallError as exc:
        out = exc
    return arguments, out, auth, dial


def _jira_values(jira_group, role_groups):
    return {"system": "jira", "jira_group": jira_group,
            "s02e_role_groups": {"groups": role_groups},
            "s00_jira_username": {"rows_derived": [{"jira_username": "42113"}]}}


@pytest.mark.parametrize("jira_group,role_groups,group", [
    (None, [AC_OPS], AC_OPS),                         # role fallback (run_dbf09f278b2543a8)
    ("account operators", ["DX all team"], "account operators"),  # carried, un-amended
    (" ACCOUNT   Operators ", [], " ACCOUNT   Operators ")])
def test_a_system_group_reaching_the_jira_group_write_is_refused_before_auth_and_dial(
        monkeypatch, jira_group, role_groups, group):
    arguments, out, auth, dial = _hub_call(monkeypatch, S04B,
                                           _jira_values(jira_group, role_groups))
    assert arguments["group"] == group  # the step's own expression picked it
    assert "Excluded system group" in str(out) and out.reason == "not_permitted"
    auth.assert_not_called()
    dial.assert_not_called()


@pytest.mark.parametrize("jira_group,role_groups", [
    ("DX all team", []), (None, ["BO_User group"])])
def test_a_business_jira_group_is_written(monkeypatch, jira_group, role_groups):
    _, out, _, dial = _hub_call(monkeypatch, S04B, _jira_values(jira_group, role_groups))
    assert out.output == {"ok": True}
    dial.assert_awaited_once()


def _conf_plan(group: str) -> dict:
    """``s02m_conf_plan`` as the plan step derives it for ``group`` (the provenance)."""
    perms = [{"subject": {"type": "group", "name": group},
              "operation": {"targetType": "space", "operationKey": "read"}}]
    row = _derive(_steps(GRANT)["s02m_conf_plan"], {
        "perms": perms, "user_key": "uk1", "group": group, "user_name": "42113",
        "asked_name": "42113", "requested": "", "allow": ALLOWLIST, "page_id": "",
        "direct_read": None, "direct_user_size": None, "direct_group_size": None,
        "inherited_read": None, "inherited_size": None})
    return {"s02m_conf_plan": {"rows_derived": [row]}}


@pytest.mark.parametrize("group,refused", [
    ("account operators", True), (AC_OPS, True), ("dx-team", False), ("", False)])
def test_the_like_group_provenance_of_the_confluence_grant_is_checked(monkeypatch, group,
                                                                      refused):
    plan = _conf_plan(group)
    values = {"system": "confluence", "space_key": "AIX", "group": group,
              "s02f_confluence_get_user": {"userKey": "uk1"}, **plan}
    _, out, auth, dial = _hub_call(monkeypatch, S04C, values, provenance=plan)
    if refused:
        assert "Excluded system group" in str(out)
        auth.assert_not_called()
        dial.assert_not_called()
    else:  # "" = direct space.read: the provenance says so and nothing is excluded
        assert out.output == {"ok": True}
        dial.assert_awaited_once()


def test_only_declaring_mcp_steps_carry_config_and_the_rest_compile_as_before():
    """A-5 parity over EVERY finished pack: a compiled MCP step carries ``config`` iff
    its usage declares ``config.input_constraints`` (then exactly that), and dropping the
    declaration compiles the step to the same bytes minus ``config``."""
    from services.runtime.ai.mcp_step import compile_mcp_step
    from services.runtime.workforce_seed import pack_v2
    from services.tests._golden_fake_engine import _resolve_usages

    resolve_usages, ctx = _resolve_usages()
    declared, checked = [], 0
    for path in sorted(PACKS.glob("*.json")):
        pack = json.loads(path.read_text(encoding="utf-8"))
        if "workflows" not in pack or str(pack.get("pack_id", "")).startswith("library-"):
            continue
        for wf in pack_v2.pack_workflows(pack):
            steps, _ = resolve_usages(wf, ctx, wf["id"])
            for step in steps:
                compiled = compile_mcp_step(step)
                if compiled is step:
                    continue
                checked += 1
                rule = (step.get("config") or {}).get("input_constraints")
                bare = {**step, "config": {k: v for k, v in step["config"].items()
                                           if k != "input_constraints"}}
                assert {k: v for k, v in compiled.items() if k != "config"} == \
                    compile_mcp_step(bare), (path.name, step["id"])
                assert compiled.get("config") == (
                    {"input_constraints": rule} if rule is not None else None), step["id"]
                if rule is not None:
                    declared.append((wf["id"], step["id"]))
    assert checked > 100
    assert declared == [(GRANT, S04B), (GRANT, S04C)]


def test_the_jira_card_names_role_groups_through_the_one_policy():
    """Review P1-2: the grant card's «group gợi ý» (raw s02e role groups) reads the
    jira_group picker's system_groups policy, like the chips and the picker."""
    from services.runtime.tools.option_exclusions import card_text
    from services.runtime.workflow_resolve import _resolve

    definition = compiled_definition(_pack(), GRANT)
    step = next(s for s in definition["steps"] if s["id"] == "s03_approval")
    vars_ = {"system": "jira", "s02e_role_groups": {
        "groups": [AC_OPS, "account operators", "DX all team"],
        "candidates": [{"role": "Developers"}]}}
    why = card_text(step, vars_, definition, _resolve)["why"]
    assert "«DX all team»" in why and AC_OPS not in why and "account operators" not in why

# ── #3103: a tiny Confluence link gives the space through the owner's PAT ────────────────

TINY = "https://confluence.frt.vn/x/TBhZF"  # page 341383244, space TADS on the mock
# #3114: the search output (aegis confluence_search select): NO page body
_OWNER_READ_OK = {"size": 1, "results": [{"id": "341383244", "title": "Trang", "type": "page",
                                          "space": "TADS", "url": "/pages/viewpage.action"}]}
_OWNER_READ_DEGRADED = {"tool_error": "auth", "degraded": True}  # mcp_soft_read output

def _s00_row(read: dict, **given) -> dict:
    """s00's ``rows[0]`` as the engine resolves it, then its derivations (``_derive``)."""
    from services.runtime.executor import _resolve_value

    step = _steps(S10)["s00_requested_systems"]
    vars_ = {"ib_conf_page": read, **given}
    row = {k: _resolve_value(v, vars_) for k, v in step["inputs"]["rows"][0].items()}
    return _derive(step, {k: ("" if v is None else v) for k, v in row.items()})

def test_sr10_a_tiny_link_gives_the_page_id_without_a_person_session_read():
    """The handoff reads `page_id` from the link with NO from_tool (the person-session read is
    what failed: aegis reason=auth); `/x/TBhZF` decodes to the page id, which needs
    link_bindings to bind `value` AFTER decode_url."""
    derive = _inputs(S10)["page_id"]["x-agentos-derive"]
    assert "from_tool" not in derive and derive["on_handoff"] is True
    assert derive["from_url"] == {"decoder": "confluence_tiny", "hosts_config": "confluence",
                                  "query": "pageId"}
    assert _derive_link("page_id", TINY) == ("341383244", None)
    assert _derive_link("page_id", "https://confluence.frt.vn/x/TBhZFA") == (None, None)
    assert _derive_link("page_id", "https://confluence.frt.vn/pages/viewpage.action"
                        "?pageId=900102") == ("900102", None)

def test_sr10_the_owner_reads_the_page_only_when_a_page_has_no_space():
    step = _steps(S10)["ib_conf_page"]
    # #3114: a search for the page id, never get_page (its output carries the page body)
    assert step["skill_ref"] == {"skill_id": "mcp_confluence_confluence_search",
                                 "version": "1.0.0"}
    assert step["params"] == {"cql": "id = ${page_id}", "limit": 1}
    assert step["depends_on"] == []
    assert _steps(S10)["s00_requested_systems"]["depends_on"] == ["ib_conf_page"]
    assert _mcp_steps(S10)["ib_conf_page"] == ("confluence", "confluence_search")
    # the owner's saved PAT (the read the person session could not do)
    strategy = {s["server_key"]: s["token_strategy"] for s in _pack()["mcp_servers"]}
    assert strategy["confluence"] == "skill_owner_secret"
    assert _tri(step["guard"], {"page_id": "341383244", "space_key": ""}) is True
    # a `?spaceKey=` link (space typed or derived) and a request without a page skip the read
    assert _tri(step["guard"], {"page_id": "900102", "space_key": "MAUSPACE"}) is False
    assert _tri(step["guard"], {"page_id": "", "space_key": ""}) is False

def test_sr10_a_page_id_that_is_not_digits_never_reaches_the_cql():
    """#3114: `id = ${page_id}` is CQL, so a value such as `1 OR space = X` must not run. The
    input carries `pattern` (SlotSpec.effective_pattern), which slot_derive._checked applies to
    every value the link derive gives. A step guard cannot do it: guard.py rewrites every name
    to its value, so `regex_match(...)` is not callable there (evaluates to None)."""
    spec = spec_from_input(_inputs(S10)["page_id"])
    assert spec.effective_pattern == "^[0-9]{1,20}$"
    assert re.fullmatch(spec.effective_pattern, "341383244")
    for bad in ("1 OR space = X", "12 34", "12a", "", "123456789012345678901"):
        assert not re.fullmatch(spec.effective_pattern, bad), bad
    from services.runtime.intent.slot_derive import _checked

    link = "https://confluence.frt.vn/pages/viewpage.action?pageId="
    value, _why = _derive_link("page_id", link + "1%20OR%20space%20%3D%20X")
    assert value is not None  # the link derive hands the raw text over ...
    assert _checked(spec, value) is None  # ... and the slot contract refuses it (as prepare does)
    assert _checked(spec, "900102") == "900102"
    assert "regex_match" not in _steps(S10)["ib_conf_page"]["guard"]

def test_sr10_the_page_space_makes_the_system_and_the_dispatch_carries_it():
    from services.runtime.executor import _resolve_value

    row = _s00_row(_OWNER_READ_OK, space_key="", page_id="341383244")
    assert (row["space"], row["systems"]) == ("TADS", ["confluence"])
    s01 = _steps(S10)["s01_select_systems"]
    assert _tri(s01["guard"], {"s00_requested_systems": {"rows_derived": [row]}}) is False
    hand = _steps(S10)["s10_dispatch_confluence"]["params"]["handoff_inputs"]
    sent = {k: _resolve_value(v, {"s00_requested_systems": {"rows_derived": [row]},
                                  "page_id": "341383244", "username": "u",
                                  "access_request": "a", "request_reason": "r"})
            for k, v in hand.items() if k in ("space_key", "page_id")}
    assert sent == {"space_key": "TADS", "page_id": "341383244"}
    # a typed space wins over the page's
    typed = _s00_row(_OWNER_READ_OK, space_key="MAUSPACE", page_id="341383244")
    assert typed["space"] == "MAUSPACE"

def test_sr10_a_failed_page_read_degrades_to_the_selection_card():
    """The owner read degrades (on_tool_error, output {tool_error, degraded}, no space): the
    run does not fail, space stays blank and today's s01 card opens."""
    row = _s00_row(_OWNER_READ_DEGRADED, space_key="", page_id="341383244")
    assert (row["space"], row["systems"]) == ("", [])
    s01 = _steps(S10)["s01_select_systems"]
    assert _tri(s01["guard"], {"s00_requested_systems": {"rows_derived": [row]}}) is True
    lib = json.loads((PACKS / "library-atlassian-aegis.json").read_text("utf-8"))
    skill = next(e for e in lib["skills"] if e["skill_id"] == "mcp_confluence_confluence_search")
    assert skill["spec"]["operations"][0]["params"]["on_tool_error"] == "degrade"
    assert compiled_definition(_pack(), S10)["steps"][0]["inputs"]["on_tool_error"] == "degrade"


def test_sr10_the_search_output_has_no_page_body_and_gives_the_space():
    """#3114: nothing stored for the step (its output goes to outputs_json) carries the body."""
    row = _s00_row(_OWNER_READ_OK, space_key="", page_id="341383244")
    assert (row["page_space"], row["space"], row["systems"]) == ("TADS", "TADS", ["confluence"])
    assert "body" not in json.dumps(_OWNER_READ_OK)
    assert _steps(S10)["s00_requested_systems"]["inputs"]["rows"][0]["page_space"] == \
        "${ib_conf_page.results.0.space?}"
    lib = json.loads((PACKS / "library-atlassian-aegis.json").read_text("utf-8"))
    skills = {(e["skill_id"], e["version"]): e for e in lib["skills"]}
    search = skills[("mcp_confluence_confluence_search", "1.0.0")]
    assert search["tools"] == ["confluence_search"] and search["delegation_level"] == "L0"
    assert [o["name"] for o in search["spec"]["outputs"]] == ["size", "results"]
    assert search["spec"]["operations"][0]["params"]["arguments"] == {
        "cql": "${cql}", "limit": "${limit}"}
    # get_page@1.0.0 stays published (never deleted) but the block no longer uses it
    assert ("mcp_confluence_confluence_get_page", "1.0.0") in skills
    block = json.loads((PACKS / "authoring/blocks/confluence_page_space.json").read_text("utf-8"))
    assert block["steps"][0]["skill_ref"]["skill_id"] == "mcp_confluence_confluence_search"
    assert "confluence_search" in {t for s in _pack()["mcp_servers"]
                                   if s["server_key"] == "confluence" for t in s["allow_tools"]}
