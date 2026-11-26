"""S1c-data exit gate — the pilot packs' rule / lookup / extract / draft steps get REAL
data on the in-process executor (handoffs W1 G-1/G-2, W3 P-1/G-2).

Real PG (:5434), the real loader (libraries installed the canonical way: seed as owner →
maintainer trial → publish), the PUBLISHED definition read back from
``workflow_versions`` and run by the real ``Executor``. ``mcp_call`` runs on the real
mock contract (``MockMcp``); the model is a quote-grounded double. The pilot packs are
the shipped files plus the S1c bindings (``bound_pilot``).
"""
from __future__ import annotations

import asyncio
import copy
import json
import re

import pytest

from services.runtime.run_param_check import PARAM_CLOCK_KEY
from services.runtime.workforce_seed import PackValidationError, seed_worker_pack
from services.tests.test_s1c_data_support import (
    MockMcp, ModelDouble, bound_pilot, step_id, step_of, workflow_steps,
)
from services.tests.test_s1c_route_support import PACKS, libraries_of

TENANT = "long_chau"  # W1 runs in both tenants; the W3 pilots only here (G-c)
MAINTAINER = "maint.sub-s1c-data"
W1 = "ams-w1-ticket-coordination"
W3 = "ams-w3-finance-reconciliation"
#: The library packs the pilots' steps reference, read from the pack files (#1604: a fixed
#: list went stale when W1 moved to the aegis Jira library and install refused it).
LIBRARIES = tuple(libraries_of((W1, W3)))
#: the ticket envelope every ticket-started use-case workflow takes (generator G-b)
#: the frozen run clock (``run_param_check.param_clock``) — after the synthetic tickets' dates
RUN_CLOCK = {"at": "2026-10-26T09:00:00+07:00", "tz": "Asia/Ho_Chi_Minh"}
ENVELOPE = {"issue_key": "VADS-9301", "payment_method": "COD", "project_key": "VADS",
            "issue_type": "Incident"}


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod
    from services.runtime.migrations.mcp_credentials import apply_postgres as apply_cred
    from services.runtime.migrations.pack_tables import apply_postgres as apply_tables
    from services.runtime.migrations.trigger_cursor import apply_postgres as apply_cursor
    from services.runtime.tools import mcp_policy
    from services.runtime.tools.mcp_schema_ddl import apply_to
    from services.tests._dwf_lib_support import GATEWAY_URL

    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GATEWAY_URL)
    # the executor persists run events through db_pool → it must reach THIS clone
    monkeypatch.setattr(config, "get_db_url", lambda: pg_store.dsn)
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    with pg_store._conn() as conn:
        apply_to(conn)
        apply_cred(conn)
        apply_cursor(conn)
        apply_tables(conn)  # idempotent (also in the migration registry)
    mcp_policy.invalidate_policy_cache()
    from services.runtime.skills.maintainer_cli import main as maintainer_cli

    for pack_id in LIBRARIES:
        seed_worker_pack(pg_store, pack_id, owner_sub=MAINTAINER)
        assert maintainer_cli(["trial", "--pack", pack_id, "--maintainer-sub",
                               MAINTAINER]) == 0
        seed_worker_pack(pg_store, pack_id, maintainer_sub=MAINTAINER)
    return pg_store


@pytest.fixture
def engine(monkeypatch):
    """Real executor; ``mcp_call`` → real mock contract; model → double."""
    from services.runtime import activities
    from services.runtime.ai import gateway
    from services.runtime.ai.llm_service import LLMService
    from services.runtime.operations import llm_generate

    model = ModelDouble({"order_code": "DH-MAU-0001", "use_case_keyword": "thanh toán"})
    monkeypatch.setattr(LLMService, "complete_with_tool",
                        lambda self, *a, **k: model.complete_with_tool(*a, **k))
    monkeypatch.setattr(gateway, "complete_text", model.complete_text)
    monkeypatch.setattr(llm_generate, "_is_trial_or_mock", lambda ctx, **_k: None)  # feature/tier kwargs
    notified = []

    async def notify(ctx, **inputs):
        notified.append(inputs)
        return {"sent": 1}

    monkeypatch.setitem(activities.REGISTRY, "notify_send", notify)
    state = {"model": model, "notified": notified, "mcp": MockMcp(), "decision": "approved",
             "approvals": []}

    async def decide(topic):  # the in-process engine waits on the bus for a person
        state["approvals"].append(topic)
        return {"status": state["decision"], "decided_by": "ams.lead.test"}

    from services.runtime import executor_governance

    monkeypatch.setattr(executor_governance.bus, "wait", decide)

    def use(mcp: MockMcp) -> MockMcp:
        state["mcp"] = mcp
        monkeypatch.setitem(activities.REGISTRY, "mcp_call", mcp)
        return mcp

    state["use"] = use
    use(state["mcp"])
    return state


def _run(db, tmp_path, wf_id: str, inputs: dict):
    from services.runtime.dsl import parse_workflow
    from services.runtime.executor import Executor

    with db._conn() as conn:
        row = db._fetchone(conn, "SELECT v.definition_json FROM workflows w JOIN "
                                 "workflow_versions v ON v.id = w.current_version_id "
                                 "WHERE w.id = %s", (wf_id,))
    definition = row["definition_json"]
    definition = json.loads(definition) if isinstance(definition, str) else definition
    wf = parse_workflow({"name": wf_id, **definition, "id": wf_id})
    # every door stamps the run's frozen clock (POST /runs, chat confirm, trigger); a test
    # that calls the executor directly stamps it too, or a clock-reading op fails loud
    run_inputs = {"chain": TENANT, PARAM_CLOCK_KEY: RUN_CLOCK, **inputs}
    run_id = asyncio.run(Executor(db, tmp_path).run_sync(wf, run_inputs))
    steps = {s["step_id"]: s for s in db.list_steps(run_id)}
    return db.get_run(run_id), steps, definition


def _table(pack: dict, name: str) -> dict:
    return next(t for t in pack["tables"] if t["name"] == name)


def _w3(workflows: tuple[str, ...]) -> dict:
    """A W3 pilot WITHOUT its hand-back to WF-W1-02 (G-f): this file proves the data flow
    on one worker; the cross-worker hand-off is test_s1d_handoff_contract's."""
    pack = bound_pilot(W3, workflows)
    for wf in pack["workflows"]:
        wf["definition"]["steps"] = [
            s for s in wf["definition"]["steps"]
            if (s.get("skill_ref") or {}).get("skill_id") != "workflow_handoff"]
    return pack


def _out(step: dict) -> dict:
    """A step's recorded outputs; a persisted frame envelope (records + lineage) reads
    as its records."""
    out = step.get("outputs") or step.get("outputs_json") or {}
    out = json.loads(out) if isinstance(out, str) else out
    return {k: (v["records"] if isinstance(v, dict) and "records" in v and "__kind__" in v
                else v) for k, v in out.items()}


def _w1(wf_id: str, role: str, table: str | None = None) -> str:
    """A shipped W1 step id by ROLE (#1604: never a positional id)."""
    return step_id(workflow_steps(bound_pilot(W1), wf_id), role, table=table)


def _tool_key(wf_id: str, role: str) -> str:
    """``<server>.<tool>`` the W1 step of ``role`` calls — from its library definition, so
    a server move (jira-confluence → aegis jira) needs no test edit. A role a workflow plays
    more than once (W1-02 re-reads the ticket after each card, 3b76af37 #2259) is fine as
    long as every such step calls the same definition — one mock answer serves them all."""
    refs = {(s["skill_ref"]["skill_id"], s["skill_ref"]["version"])
            for s in workflow_steps(bound_pilot(W1), wf_id)
            if re.fullmatch(rf"s\d+[a-z]*_{re.escape(role)}", s["id"]) and "skill_ref" in s}
    assert len(refs) == 1, (wf_id, role, refs)
    ((skill_id, version),) = refs
    ref = {"skill_id": skill_id, "version": version}
    for path in PACKS.glob("library-*.json"):
        for e in json.loads(path.read_text(encoding="utf-8")).get("skills") or []:
            if (e["skill_id"], e["version"]) == (ref["skill_id"], ref["version"]):
                return f"{e['mcp_server']}.{e['tools'][0]}"
    raise AssertionError(f"no library defines {ref}")


def test_w1_02_lookup_derive_lookup_draft_get_real_rows_and_a_pack_table(db, engine, tmp_path):
    seed_worker_pack(db, bound_pilot(W1), tenant_id=TENANT)
    run, steps, definition = _run(db, tmp_path, f"wf_ams_w1_02.{TENANT}", {
        "issue_key": "TADS-9101", "project_key": "TADS", "issue_type": "Incident",
        "pl": "PL1.2", "labels": [], "transition_name": "Chuyển team dự án",
        "duedate": "2026-10-30"})
    assert run["status"] == "succeeded", run.get("error")
    assert engine["approvals"]  # the AMS confirmation asked; the draft got the data BEFORE it
    assignees = _w1("wf_ams_w1_02", "mapping", "ams_assignee_by_pl")
    mapped = _out(steps[assignees])["rows_mapped"]
    assert mapped == [{"project_key": "TADS", "pl": "PL1.2", "issue_key": "TADS-9101",
                       "project": "TADS", "assignee": "TrungTM7",
                       "assignee_role": "Dev phụ trách RSA Ecom, CTV – TADS",
                       "_join_status": "both"}]
    derived = _out(steps[_w1("wf_ams_w1_02", "transform")])["rows_derived"][0]
    assert derived["due_date"] == "2026-10-30"  # the ticket's own due date wins over the rule
    tenants = _w1("wf_ams_w1_02", "mapping", "ams_pl_tenant")
    assert _out(steps[tenants])["rows_mapped"][0]["tenant"] == "long_chau"
    prompt = engine["model"].prompts[-1]
    # #2335 (5e22e2e7): the card narrative summarises the ticket's title + description only —
    # never the PL, the assignee or the due date the run derived (those stay in the card)
    assert "Tóm tắt vấn đề requester" in prompt and "Dev phụ trách RSA Ecom, CTV" not in prompt
    # the table was read BY NAME from pack_tables at install; provenance in the definition
    lookup = next(s for s in definition["steps"] if s["id"] == assignees)
    assert lookup["config"]["tables"][0]["name"] == "ams_assignee_by_pl"
    with db._conn() as conn:
        rows = db._fetchall(conn, "SELECT name, version FROM pack_tables WHERE tenant_id=%s "
                                  "ORDER BY name", (TENANT,))
    shipped = {t["name"]: t["version"] for t in bound_pilot(W1)["tables"]}
    assert [(r["name"], r["version"]) for r in rows] == sorted(shipped.items())


def test_w1_02_an_unknown_pl_is_flagged_not_dropped(db, engine, tmp_path):
    seed_worker_pack(db, bound_pilot(W1), tenant_id=TENANT)
    _run_, steps, _ = _run(db, tmp_path, f"wf_ams_w1_02.{TENANT}", {
        "issue_key": "TADS-9102", "project_key": "TADS", "issue_type": "Incident",
        "pl": "PL9.9", "labels": [], "transition_name": "x"})
    row = _out(steps[_w1("wf_ams_w1_02", "mapping", "ams_assignee_by_pl")])["rows_mapped"][0]
    assert row["_join_status"] == "left_only" and row["assignee_role"] is None


#: A synthetic ticket on the aegis read contract (validated against the tool's output
#: schema by ``MockMcp``): the order code in its text, a TEXT attachment W1-01 reads.
W1_01_ISSUE = {"key": "AMS-101", "summary": "Đơn hàng mẫu DH-MAU-0001 chưa hoàn tất",
               "issuetype": "Incident", "status": "Open", "priority": "High",
               "assignee": None, "reporter": "nv.mau02",
               "created": "2026-10-20T09:15:00.000+0700",
               "updated": "2026-10-20T09:15:00.000+0700", "duedate": None, "labels": [],
               "description": "Nhờ AMS kiểm tra đơn hàng mẫu (mẫu).", "comments": [],
               "attachments": [{"id": "9001", "filename": "mo-ta-mau.txt",
                                "mime_type": "text/plain", "size": 64}],
               "links": []}
#: The same ticket as W1-02 reads it: still OPEN, so the hand-over runs its transition.
W1_02_ISSUE = {**W1_01_ISSUE, "key": "TADS-9101", "status": "0. OPEN", "attachments": []}
W1_01_ATTACHMENT = {"attachment_id": "9001", "filename": "mo-ta-mau.txt",
                    "mime_type": "text/plain", "size_bytes": 64, "encoding": "text",
                    "text": "Khách báo lỗi thanh toán cho đơn mẫu (mẫu).", "truncated": False,
                    "base64": None}


def _publish_w1_02(db, pack: dict) -> None:
    """The hand-back target must be published: bind the owner's credentials, publish."""
    from services.tests._golden_fake_faults import bind_owner_credentials, publish
    from services.tests._session_vault_double import TestSessionVault

    wf_id, owner = f"wf_ams_w1_02.{TENANT}", pack["worker"]["owner_sub"]
    with db._conn() as conn:
        bind_owner_credentials(conn, TestSessionVault(), tenant=TENANT, workflow_id=wf_id,
                               owner=owner)
        conn.commit()
        publish(conn, wf_id, TENANT, owner)


@pytest.mark.usefixtures("self_hosted_llm")  # W1-02 is published here: the GOV2 PII guard
def test_w1_01_attachment_text_then_extract_then_rule(db, engine, tmp_path):
    engine["decision"] = "rejected"  # stop at the AMS confirmation, before any write
    wf = "wf_ams_w1_01"
    engine["use"](MockMcp(outputs={_tool_key(wf, "jira_get_issue"): W1_01_ISSUE,
                                   _tool_key(wf, "jira_get_attachment"): W1_01_ATTACHMENT}))
    pack = bound_pilot(W1)
    seed_worker_pack(db, pack, tenant_id=TENANT)
    _publish_w1_02(db, pack)  # #2062: missing fields hand the ticket back to W1-02 first
    from services.runtime.session_runner_gate import RUN_ACTOR_INPUT_KEY

    run, steps, _ = _run(db, tmp_path, f"{wf}.{TENANT}", {  # a ticket poll acts as the owner
        "ticket": {"key": "AMS-101", "reporter": "nv.mau02"},
        RUN_ACTOR_INPUT_KEY: pack["worker"]["owner_sub"]})
    assert run["status"] == "succeeded", run.get("error")
    assert not [c for c in engine["mcp"].calls if c["key"]]  # rejected ⇒ no write
    attach = steps[_w1(wf, "jira_get_attachment")]
    assert attach["status"] == "succeeded"  # a text attachment is read, not skipped
    assert _out(attach)["text"] == W1_01_ATTACHMENT["text"]
    data = _out(steps[_w1(wf, "detect")])["extraction"]["data"]
    assert data["order_code"] == "DH-MAU-0001"  # grounded in the real issue text
    assert data["use_case_keyword"] == "thanh toán"  # grounded in the ATTACHMENT text
    verdict = _out(steps[_w1(wf, "evaluator")])["verdict"]
    assert verdict["total"] == 1  # the rule table ran on the extracted row


def _w1_03_ticket(n: int) -> dict:
    """A seeded record (``MockMcp(records=…)``) of one silent VADS ticket: the search row and
    its own ``jira_get_issue`` answer, whose last comment (the reporter tagging the assignee)
    is three days older than :data:`RUN_CLOCK`."""
    row = {"key": f"VADS-{n}", "summary": "Ticket mẫu", "status": "2. In Progress",
           "assignee": "Nhân viên Mẫu", "assignee_name": f"nv.mau{n}",
           "reporter": "Trưởng nhóm Mẫu"}
    issue = {**row, "reporter_name": "truongnhom.mau", "monitor": "Giám sát Mẫu",
             "monitor_name": "giamsat.mau",
             "comments": [{"author": "Trưởng nhóm Mẫu", "author_name": "truongnhom.mau",
                           "created": "2026-10-23T09:00:00.000+0700",
                           "body": f"[~nv.mau{n}] nhờ anh kiểm tra và cập nhật tiến độ xử lý"}]}
    return {"key": row["key"], "project": "VADS",
            "outputs": {"jira_search": row, "jira_get_issue": issue}}


def test_w1_03_reminds_every_due_ticket_once_with_its_own_key(db, engine, tmp_path):
    """W1-03 1.10.x = the stale-comment reminder (#1751, golden ``test_s1_w1_03_golden``):
    every ticket silent > 24h on the run clock gets ONE reminder naming that ticket, with
    its own idempotency key, after the approval."""
    server = _tool_key("wf_ams_w1_03", "jira_search").split(".")[0]
    assert server == _tool_key("wf_ams_w1_03", "get_issue").split(".")[0]
    mcp = engine["use"](MockMcp(records={server: [_w1_03_ticket(n) for n in (11, 12, 13)]}))
    seed_worker_pack(db, bound_pilot(W1), tenant_id=TENANT)
    run, steps, _ = _run(db, tmp_path, f"wf_ams_w1_03.{TENANT}", {})
    assert run["status"] == "succeeded", run.get("error")
    assert engine["approvals"]  # the reminders went out after the approval
    reads = [c["arguments"]["issue_key"] for c in mcp.calls if c["tool"] == "jira_get_issue"]
    assert reads == ["VADS-11", "VADS-12", "VADS-13"]  # each ticket read on its own
    comments = [c for c in mcp.calls if c["tool"] == "jira_add_comment"]
    assert [c["arguments"]["issue_key"] for c in comments] == ["VADS-11", "VADS-12", "VADS-13"]
    for n, c in zip((11, 12, 13), comments):  # branch 1: the assignee is tagged, own key
        body = c["arguments"]["comment_body"]
        assert body.startswith(f"[~nv.mau{n}] Ticket VADS-{n} đã hơn"), body
        assert "chưa có trao đổi mới" in body
    assert len({c["key"] for c in comments}) == 3  # one idempotency key per item
    remind = _w1("wf_ams_w1_03", "jira_add_comment")
    assert {c["usage_id"] for c in comments} == {remind}  # credential usage
    assert _out(steps[remind])["succeeded"] == 3


def test_w3_inc_01_1_compare_rule_lookup_rule_on_real_mock_data(db, engine, tmp_path):
    seed_worker_pack(db, _w3(("wf_ams_inc_01_1",)), tenant_id=TENANT)
    run, steps, _ = _run(db, tmp_path, f"wf_ams_inc_01_1.{TENANT}", {"order_code": "ORD-1", **ENVELOPE})
    assert run["status"] == "succeeded", run.get("error")
    buckets = [r["_match"] for r in _out(steps["s02b_compare"])["reconciled"]]
    assert buckets == ["match", "match"]  # RSA cash+voucher = BCQ thu lines
    mapped = _out(steps["s04_mapping"])["rows_mapped"]
    assert {r["pl"] for r in mapped} == {"Data"}
    assert {r["check_id"] for r in _out(steps["s05a_detect"])["decisions"]} == {"pl_data"}


def test_w3_inc_01_1_a_missing_fund_line_turns_the_decision_to_pl1(db, engine, tmp_path):
    engine["use"](MockMcp(modes={"fund-report.list_fund_lines": "__mismatch__"}))
    seed_worker_pack(db, _w3(("wf_ams_inc_01_1",)), tenant_id=TENANT)
    _r, steps, _ = _run(db, tmp_path, f"wf_ams_inc_01_1.{TENANT}", {"order_code": "ORD-1", **ENVELOPE})
    reconciled = _out(steps["s02b_compare"])["reconciled"]
    assert sorted(r["_match"] for r in reconciled) == ["match", "missing_right"]
    assert "PL1" in {r["pl"] for r in _out(steps["s04_mapping"])["rows_mapped"]}


# ── install refuses what would fail at run time ──────────────────────────────


def _step(wf, sid):
    return next(s for s in wf["definition"]["steps"] if s["id"] == sid)


@pytest.mark.parametrize(("inputs", "match"), [
    ({"rows": "${@lookup.rows_mapped}", "bogus": 1}, "input 'bogus' is not declared"),
    ({"rows": "${issue_key}"}, "table expected"),
    ({"derivations": []}, "is a parameter"),
    ({}, "required input(s) ['rows']"),
])
def test_install_refuses_a_wrong_binding(db, inputs, match):
    pack = bound_pilot(W1)
    lookup = _w1("wf_ams_w1_02", "mapping", "ams_assignee_by_pl")
    step_of(pack, "wf_ams_w1_02", "transform")["inputs"] = json.loads(
        json.dumps(inputs).replace("@lookup", lookup))
    with pytest.raises(PackValidationError) as exc:
        seed_worker_pack(db, pack, tenant_id=TENANT)
    assert match in str(exc.value)


def test_install_refuses_an_unknown_table_and_a_person_in_a_table(db):
    pack = bound_pilot(W1)
    step_of(pack, "wf_ams_w1_02", "mapping", table="ams_assignee_by_pl")["inputs"][
        "reference"] = "${table.nope}"
    with pytest.raises(PackValidationError, match="table 'nope' is not installed"):
        seed_worker_pack(db, pack, tenant_id=TENANT)
    pack = bound_pilot(W1)
    _table(pack, "ams_assignee_by_pl")["rows"][0]["assignee_role"] = "Trần Thị Bình"
    with pytest.raises(PackValidationError, match="looks like a person"):
        seed_worker_pack(db, pack, tenant_id=TENANT)


def _bump(version: str, part: int) -> str:
    """``version`` with component ``part`` (0 major … 2 patch) +1 and the rest reset."""
    nums = [int(n) for n in version.split(".")]
    nums[part] += 1
    return ".".join(str(n) if i <= part else "0" for i, n in enumerate(nums))


def test_a_changed_table_needs_a_new_version(db):
    """Versions RELATIVE to the shipped ones (#1604: the pack moved on, fixed numbers went
    stale): same table version + other rows ⇒ refused; a newer one installs; an older
    one than installed ⇒ refused."""
    seed_worker_pack(db, bound_pilot(W1), tenant_id=TENANT)
    pack = bound_pilot(W1)
    shipped = _table(pack, "ams_pl_tenant")["version"]
    pack["pack_version"] = _bump(pack["pack_version"], 2)
    _table(pack, "ams_pl_tenant")["rows"][0]["tenant"] = "fptshop"
    with pytest.raises(PackValidationError, match="DIFFERENT rows"):
        seed_worker_pack(db, copy.deepcopy(pack), tenant_id=TENANT)
    _table(pack, "ams_pl_tenant")["version"] = _bump(shipped, 1)
    for wf in pack["workflows"]:  # the bound rows change the definition → new version
        wf["version"] = _bump(wf["version"], 2)
    seed_worker_pack(db, copy.deepcopy(pack), tenant_id=TENANT)  # new version installs
    _table(pack, "ams_pl_tenant")["version"] = _bump(shipped, 2)  # newer than shipped,
    pack["pack_version"] = _bump(pack["pack_version"], 2)       # older than installed
    with pytest.raises(PackValidationError, match="only moves forward"):
        seed_worker_pack(db, pack, tenant_id=TENANT)


def test_the_shipped_pilots_still_install(db):
    """Steps that declare no ``inputs`` stay installable (lint reports them)."""
    from services.runtime.workforce_seed import load_pack

    summary = seed_worker_pack(db, load_pack(W1), tenant_id=TENANT)
    assert len(summary["instances"][0]["workflow_ids"]) == 4


# ── optional library parameters (S1c I-1) ── #2293: the INC-13.1 W3 run that exercised them
# (jira_create_issue labels) left with INC-13.1 (now a W2 Jira-only fragment); the rules stay
# covered by test_s1c_data_params (absent optional left out, given one typed, wrong type refused).
