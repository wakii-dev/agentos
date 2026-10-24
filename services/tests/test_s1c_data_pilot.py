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

import pytest

from services.runtime.workforce_seed import PackValidationError, seed_worker_pack
from services.tests.test_s1c_data_support import MockMcp, ModelDouble, bound_pilot

TENANT = "long_chau"  # W1 runs in both tenants; the W3 pilots only here (G-c)
MAINTAINER = "maint.sub-s1c-data"
LIBRARIES = ("library-jira-confluence", "library-text", "library-rules", "library-table",
             "library-workflow", "library-rsa", "library-fund-report", "library-mail",
             "library-reconcile")
W1 = "ams-w1-ticket-coordination"
W3 = "ams-w3-finance-reconciliation"
#: the ticket envelope every ticket-started use-case workflow takes (generator G-b)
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
    monkeypatch.setattr(llm_generate, "_is_trial_or_mock", lambda ctx: None)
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
    run_id = asyncio.run(Executor(db, tmp_path).run_sync(wf, {"chain": TENANT, **inputs}))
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


def test_w1_02_lookup_derive_lookup_draft_get_real_rows_and_a_pack_table(db, engine, tmp_path):
    seed_worker_pack(db, bound_pilot(W1), tenant_id=TENANT)
    run, steps, definition = _run(db, tmp_path, f"wf_ams_w1_02.{TENANT}", {
        "issue_key": "TADS-9101", "project_key": "TADS", "issue_type": "Incident",
        "pl": "PL1.2", "labels": [], "transition_name": "Chuyển team dự án",
        "duedate": "2026-10-30"})
    assert run["status"] == "succeeded", run.get("error")
    assert engine["approvals"]  # s05_approval asked; the draft got the data BEFORE it
    # (the in-process executor ends a run at an approval with no on_approve — handoff
    # finding F-1, pre-existing; the Temporal engine continues to the Jira writes)
    mapped = _out(steps["s01_mapping"])["rows_mapped"]
    assert mapped == [{"project_key": "TADS", "pl": "PL1.2", "issue_key": "TADS-9101",
                       "duedate": "2026-10-30", "project": "TADS",
                       "assignee_role": "Dev phụ trách RSA Ecom, CTV – TADS",
                       "_join_status": "both"}]
    assert _out(steps["s02_transform"])["rows_derived"][0]["due_date_proposed"] == "2026-10-30"
    assert _out(steps["s03_mapping"])["rows_mapped"][0]["tenant"] == "long_chau"
    prompt = engine["model"].prompts[-1]
    assert "TADS-9101" in prompt and "Dev phụ trách RSA Ecom, CTV" in prompt
    # the table was read BY NAME from pack_tables at install; provenance in the definition
    s01 = next(s for s in definition["steps"] if s["id"] == "s01_mapping")
    assert s01["config"]["tables"][0]["name"] == "ams_assignee_by_pl"
    with db._conn() as conn:
        rows = db._fetchall(conn, "SELECT name, version FROM pack_tables WHERE tenant_id=%s "
                                  "ORDER BY name", (TENANT,))
    assert [(r["name"], r["version"]) for r in rows] == [("ams_assignee_by_pl", "1.0.0"),
                                                         ("ams_pl_tenant", "1.0.0"),
                                                         ("ams_use_case_routes", "1.0.0")]


def test_w1_02_an_unknown_pl_is_flagged_not_dropped(db, engine, tmp_path):
    seed_worker_pack(db, bound_pilot(W1), tenant_id=TENANT)
    _run_, steps, _ = _run(db, tmp_path, f"wf_ams_w1_02.{TENANT}", {
        "issue_key": "TADS-9102", "project_key": "TADS", "issue_type": "Incident",
        "pl": "PL9.9", "labels": [], "transition_name": "x"})
    row = _out(steps["s01_mapping"])["rows_mapped"][0]
    assert row["_join_status"] == "left_only" and row["assignee_role"] is None


def test_w1_01_attachments_per_item_then_extract_then_rule(db, engine, tmp_path):
    engine["decision"] = "rejected"  # stop at the AMS confirmation, before any write
    seed_worker_pack(db, bound_pilot(W1), tenant_id=TENANT)
    run, steps, _ = _run(db, tmp_path, f"wf_ams_w1_01.{TENANT}", {
        "ticket": {"key": "AMS-101", "reporter": "nv.mau02"}})
    assert run["status"] == "succeeded", run.get("error")
    assert not [c for c in engine["mcp"].calls if c["key"]]  # rejected ⇒ no write
    attach = _out(steps["s01b_jira_get_attachment"])
    assert attach["count"] == 1 and attach["items"][0]["attachment_id"] == "9001"
    assert steps["s01b_jira_get_attachment[0]"]["status"] == "succeeded"
    data = _out(steps["s02_detect"])["extraction"]["data"]
    assert data["order_code"] == "DH-MAU-0001"  # grounded in the real issue text
    verdict = _out(steps["s03_evaluator"])["verdict"]
    assert verdict["total"] == 1  # the rule table ran on the extracted row


def test_w1_03_reminds_every_due_ticket_once_with_its_own_key(db, engine, tmp_path):
    issues = [{"key": f"VADS-{n}", "summary": "Ticket mẫu", "status": "Open",
               "duedate": "2026-10-25"} for n in (11, 12, 13)]
    mcp = engine["use"](MockMcp(outputs={"jira-confluence.jira_search":
                                         {"issues": issues, "total": 3}}))
    seed_worker_pack(db, bound_pilot(W1), tenant_id=TENANT)
    run, steps, _ = _run(db, tmp_path, f"wf_ams_w1_03.{TENANT}", {})
    assert run["status"] == "succeeded", run.get("error")
    comments = [c for c in mcp.calls if c["tool"] == "jira_add_comment"]
    assert [c["arguments"]["issue_key"] for c in comments] == ["VADS-11", "VADS-12", "VADS-13"]
    assert all("Due date (2026-10-25)" in c["arguments"]["comment_body"] for c in comments)
    assert len({c["key"] for c in comments}) == 3  # one idempotency key per item
    assert {c["usage_id"] for c in comments} == {"s02a_jira_add_comment"}  # credential usage
    assert _out(steps["s02a_jira_add_comment"])["succeeded"] == 3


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


def test_w3_inc_13_1_rule_reads_the_real_mismatch_list(db, engine, tmp_path):
    engine["use"](MockMcp(modes={"fund-report.get_daily_fund_compare": "__mismatch__"}))
    seed_worker_pack(db, _w3(("wf_ams_inc_13_1",)), tenant_id=TENANT)
    run, steps, _ = _run(db, tmp_path, f"wf_ams_inc_13_1.{TENANT}", {
        "report_date": "2026-10-24", "monitor_mailbox": "monitor-bcq@example.test"})
    assert run["status"] == "succeeded", run.get("error")
    decisions = _out(steps["s04a_detect"])["decisions"]
    assert [(d["order_code"], d["check_id"]) for d in decisions] == [("ORD-MOCK-0001",
                                                                      "label_payment")]


# ── install refuses what would fail at run time ──────────────────────────────


def _w1_02(pack):
    return next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")


def _step(wf, sid):
    return next(s for s in wf["definition"]["steps"] if s["id"] == sid)


@pytest.mark.parametrize(("inputs", "match"), [
    ({"rows": "${s01_mapping.rows_mapped}", "bogus": 1}, "input 'bogus' is not declared"),
    ({"rows": "${issue_key}"}, "table expected"),
    ({"derivations": []}, "is a parameter"),
    ({}, "required input(s) ['rows']"),
])
def test_install_refuses_a_wrong_binding(db, inputs, match):
    pack = bound_pilot(W1)
    _step(_w1_02(pack), "s02_transform")["inputs"] = inputs
    with pytest.raises(PackValidationError) as exc:
        seed_worker_pack(db, pack, tenant_id=TENANT)
    assert match in str(exc.value)


def test_install_refuses_an_unknown_table_and_a_person_in_a_table(db):
    pack = bound_pilot(W1)
    _step(_w1_02(pack), "s01_mapping")["inputs"]["reference"] = "${table.nope}"
    with pytest.raises(PackValidationError, match="table 'nope' is not installed"):
        seed_worker_pack(db, pack, tenant_id=TENANT)
    pack = bound_pilot(W1)
    _table(pack, "ams_assignee_by_pl")["rows"][0]["assignee_role"] = "Trần Thị Bình"
    with pytest.raises(PackValidationError, match="looks like a person"):
        seed_worker_pack(db, pack, tenant_id=TENANT)


def test_a_changed_table_needs_a_new_version(db):
    seed_worker_pack(db, bound_pilot(W1), tenant_id=TENANT)
    pack = bound_pilot(W1)
    pack["pack_version"] = "0.1.1"
    _table(pack, "ams_pl_tenant")["rows"][0]["tenant"] = "fptshop"
    with pytest.raises(PackValidationError, match="DIFFERENT rows"):
        seed_worker_pack(db, copy.deepcopy(pack), tenant_id=TENANT)
    _table(pack, "ams_pl_tenant")["version"] = "1.1.0"
    for wf in pack["workflows"]:  # the bound rows change the definition → new version
        wf["version"] = "1.0.1"
    seed_worker_pack(db, copy.deepcopy(pack), tenant_id=TENANT)  # new version installs
    _table(pack, "ams_pl_tenant")["version"] = "1.0.1"
    pack["pack_version"] = "0.1.2"
    with pytest.raises(PackValidationError, match="only moves forward"):
        seed_worker_pack(db, pack, tenant_id=TENANT)


def test_the_shipped_pilots_still_install(db):
    """Steps that declare no ``inputs`` stay installable (lint reports them)."""
    from services.runtime.workforce_seed import load_pack

    summary = seed_worker_pack(db, load_pack(W1), tenant_id=TENANT)
    assert len(summary["instances"][0]["workflow_ids"]) == 4


# ── optional library parameters (S1c I-1): INC-13.1 sets the "Payment" label ───


def _inc13_with_create(params_patch: dict) -> dict:
    pack = _w3(("wf_ams_inc_13_1",))
    step = _step(pack["workflows"][0], "s03_jira_create_issue")
    step["skill_ref"]["version"] = "1.1.0"
    step["params"].pop("labels", None)  # the shipped pack sets "Payment" (template)
    step["params"].update(params_patch)
    return pack


@pytest.mark.parametrize(("patch", "want"), [({"labels": ["Payment"]}, ["Payment"]),
                                             ({}, None)])
def test_inc_13_1_optional_labels_are_sent_only_when_given(db, engine, tmp_path, patch, want):
    mcp = engine["use"](MockMcp(modes={"fund-report.get_daily_fund_compare": "__mismatch__"}))
    seed_worker_pack(db, _inc13_with_create(patch), tenant_id=TENANT)
    run, _s, definition = _run(db, tmp_path, f"wf_ams_inc_13_1.{TENANT}", {
        "report_date": "2026-10-24", "monitor_mailbox": "monitor-bcq@example.test"})
    assert run["status"] == "succeeded", run.get("error")
    create = next(c for c in mcp.calls if c["tool"] == "jira_create_issue")
    assert create["arguments"].get("labels") == want
    assert ("labels" in create["arguments"]) is (want is not None)  # never "" / "${labels}"


def test_a_wrongly_typed_optional_parameter_is_refused_at_install(db):
    with pytest.raises(PackValidationError, match="param 'labels' must be a array"):
        seed_worker_pack(db, _inc13_with_create({"labels": "Payment"}), tenant_id=TENANT)
