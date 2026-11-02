"""Factory Stage 3 W2 "Điều tra đơn hàng & thanh toán" — the finished pack (13 workflows).

Pinned (red when the property is broken):
  * the finished pack is the generator draft + the authoring overlay, merged by the ONE
    finish path, lints with 0 findings and differs from the draft ONLY in author data;
  * read-only investigation: every MCP tool is a READ except the templated Jira comment
    (L2); INC-14.1's payment check is the dry-run read and runs after AMS's approval;
  * no comment carries the customer's phone; PL comes from the template (INC-07.1) or the
    AMS run input ``pl`` — never invented — and an absent PL skips the hand-back loudly;
  * INC-10.1 / INC-15.x stay ``tested`` (Promotion lookup by SĐT has no definition yet);
  * INC-08.1 (spec ams-inc-08-1-aegis) is FPTShop only and reads ONE aegis server,
    ict-order-read, with the requester's token; payments[] is folded by rule_check_summary
    and concluded by rule_table_decision; no order / no payment skips every later step and
    degrades the run with the reason;
  * PG: installs per workflow tenant as ``tested``; publish refuses until bound, then
    publishes.
"""
from __future__ import annotations

import json
import sys

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compiled_definition, install_libraries, publish,
    realm_roles, seed_cli, set_header_names, workflow_row,
)
from services.tests._dwf_finish_support import without_notice_gates

PACK_ID = "ams-w2-order-payment-investigation"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
OVERLAY = PACKS / "authoring" / PACK_FILE
TEMPLATES = ROOT.parents[1] / "tmp"  # the use-case workbooks live outside the repo (B's files)
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each"}
#: S3i-gen: the phone lookup (mcp_promotion_find_vouchers_by_phone) closed the last gap.
TESTED: set[str] = set()
COMMENT = ("jira-confluence", "jira_add_comment")
LIBRARIES = ("library-rsa", "library-ict-sales", "library-promotion", "library-ptt-notify",
             "library-outbound-fsell",
             "library-jira-confluence", "library-rules", "library-table", "library-reconcile",
             "library-workflow")

#: spec ams-inc-08-1-aegis: the aegis server INC-08.1 reads with the REQUESTER's token
INC08 = "wf_ams_inc_08_1"
INC08_SERVER, INC08_TOOL = "ict-order-read", "getOrderByOrderCode"
INC08_ORDER, INC08_SUMMARY = "s01a_get_order_by_order_code", "s01b_payment_summary"
USER_TOKEN_ONLY = {INC08}  # no owner credential gates publish (aegis user token, R-4)

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(_pack(), wf_id)["definition"]["steps"]}


def _optional_params(step: dict) -> set[str]:
    """Optional parameters of the step's library definition (the generator emits only the
    required ones as TODO_AUTHOR; an author may set an optional one, e.g. a phone filter)."""
    ref = step.get("skill_ref") or {}
    for path in PACKS.glob("library-*.json"):
        for e in json.loads(path.read_text(encoding="utf-8")).get("skills") or []:
            if (e["skill_id"], e["version"]) == (ref.get("skill_id"), ref.get("version")):
                return {p["name"] for p in e.get("parameters") or [] if not p.get("required")}
    return set()


# ── offline ──────────────────────────────────────────────────────────────────


def test_the_finished_pack_is_the_draft_plus_the_overlay():
    """The ONE finish path (``_pack_from_template_finish.finish``) on the shipped draft."""
    from _pack_from_template_build import _level, dump, load_library
    from _pack_from_template_finish import check_markers, finish, widen_contracts
    from _pack_from_template_source import CATALOG

    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    overlay = json.loads(OVERLAY.read_text(encoding="utf-8"))
    done = {PACK_ID: finish(draft, overlay, load_library(PACKS),
                            lambda s, t: _level(CATALOG.TOOL_LEVEL[(s, t)]), PACK_ID)}
    widen_contracts(done)
    check_markers(done)
    # S3i-gen: the cross-pack finish (derived dispatcher targets + widened contracts)
    from services.tests._dwf_finish_support import finished_text

    assert finished_text(PACK_ID) == (PACKS / PACK_FILE).read_text(encoding="utf-8")


@pytest.mark.skipif(not (TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx").exists(),
                    reason="use-case workbooks are B's files outside the repo")
def test_the_draft_is_reproducible_from_the_template():
    from _pack_from_template_build import build_all, dump, load_library
    from _pack_from_template_source import CONFIG, load_config, read_templates

    cfg = load_config(CONFIG)
    data = read_templates({
        "ams": TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx",
        "hr": TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"}, cfg)
    packs, _ = build_all(data, load_library(PACKS), cfg)
    assert dump(packs[PACK_ID]) == DRAFT.read_text(encoding="utf-8")


def test_the_pack_lints_with_no_finding():
    import pack_lint
    from _pack_lint_context import build_context

    assert pack_lint.main([str(PACKS / PACK_FILE)]) == 0
    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert [(f.check, f.where) for f in found] == []


def test_only_author_data_differs_from_the_generator_draft():
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    pack = _pack()
    assert [w["id"] for w in pack["workflows"]] == [w["id"] for w in draft["workflows"]]
    for wf in pack["workflows"]:
        src = _wf(draft, wf["id"])
        # ``version`` is authored since S3i-gen (a changed published definition is bumped)
        for key in ("name", "source_ref", "triggers", "description"):
            assert wf[key] == src[key], (wf["id"], key)
        got = without_notice_gates(wf["definition"]["steps"])
        gen = src["definition"]["steps"]
        assert [s["id"] for s in got] == [s["id"] for s in gen]
        for a, b in zip(got, gen, strict=True):
            assert {k: v for k, v in a.items() if k not in AUTHOR_KEYS} == \
                {k: v for k, v in b.items() if k not in AUTHOR_KEYS}, (wf["id"], a["id"])
            extra = set(a.get("params") or {}) - set(b.get("params") or {})
            assert set(b.get("params") or {}) <= set(a.get("params") or {}), a["id"]
            assert extra <= _optional_params(a), a["id"]  # an OPTIONAL param may be authored
        names = [i["name"] for i in wf["definition"]["inputs"]]
        assert names[:len(src["definition"]["inputs"])] == \
            [i["name"] for i in src["definition"]["inputs"]]  # generated ones kept, in order
    assert "TODO_" not in json.dumps(pack, ensure_ascii=False)
    assert pack["deployment"] == draft["deployment"]  # HO-shared, per-workflow scope (G-c)


def test_status_published_except_the_promotion_phone_lookup_gap():
    pack = _pack()
    assert {w["id"] for w in pack["workflows"] if w["status"] == "tested"} == TESTED
    assert {w["status"] for w in pack["workflows"]} == {"published"}
    # S3i-gen: the phone lookups use the reviewed by-phone definition (binding `definitions`)
    for wid in ("wf_ams_inc_10_1", "wf_ams_inc_15_1", "wf_ams_inc_15_2"):
        refs = [s["skill_ref"]["skill_id"] for s in _wf(pack, wid)["definition"]["steps"]
                if "voucher" in s["id"]]
        assert refs and set(refs) == {"mcp_promotion_find_vouchers_by_phone"}, wid


def test_read_only_but_the_templated_comment():
    from tools.mcp_mock import load_fixture

    for server in _pack()["mcp_servers"]:
        effects = {t["name"]: t["effects"] for t in load_fixture(server["server_key"])["tools"]}
        reads = [t for t in server["allow_tools"] if effects[t] == "read"]
        writes = [t for t in server["allow_tools"] if effects[t] != "read"]
        if server["server_key"] == COMMENT[0]:
            assert writes == [COMMENT[1]] and server["delegation_level"] == "L2"
        else:
            assert reads == server["allow_tools"] and server["delegation_level"] == "L0"
    for wf in _pack()["workflows"]:
        calls = [s for s in compiled_definition(_pack(), wf["id"])["steps"]
                 if s.get("activity") == "mcp_call"]
        assert calls, wf["id"]
        assert all((s["inputs"]["server"], s["inputs"]["tool"]) == COMMENT
                   for s in calls if s["inputs"]["compiled_effects"] != "read"), wf["id"]


def test_inc14_dry_run_payment_check_only_after_ams_approval():
    steps = _steps("wf_ams_inc_14_1")
    assert steps["s02_approval"]["type"] == "approval"
    assert steps["s02_approval"]["approver_role"] == "platform.admin"
    assert "platform.admin" in set().union(*realm_roles().values())
    assert steps["s03_check_order_payment"]["depends_on"] == ["s02_approval"]
    lib = json.loads((PACKS / "library-rsa.json").read_text(encoding="utf-8"))
    check = next(d for d in lib["skills"] if d["skill_id"] == "mcp_rsa_check_order_payment")
    assert check["delegation_level"] == "L0" and check["tools"] == ["check_order_payment"]


def test_no_comment_carries_the_customer_phone():
    for wf in _pack()["workflows"]:
        phone = {i["name"] for i in wf["definition"]["inputs"] if "SĐT" in i.get("label", "")}
        for step in wf["definition"]["steps"]:
            body = (step.get("params") or {}).get("comment_body")
            if body is None:
                continue
            assert not any(f"${{{p}" in body for p in phone), (wf["id"], step["id"])
            assert "customer_phone" not in body and "customer_code" not in body


def test_pl_is_the_template_s_or_the_ams_input_and_its_absence_is_said():
    pack = _pack()
    for wf in pack["workflows"]:
        hand = next(s for s in wf["definition"]["steps"] if s["id"].endswith("_handoff"))
        pl = hand["params"]["handoff_inputs"]["pl"]
        if wf["id"] == "wf_ams_inc_07_1":  # PL1 / PL2.2 from the template (ams_w2_conclusions)
            assert pl == "${s03b_conclusion.rows_mapped.0.pl}"
            assert hand["guard"] == "s03b_conclusion.rows_mapped.0._join_status == 'both'"
        else:
            assert pl == "${pl}" and hand["guard"].startswith("pl"), wf["id"]
            decl = next(i for i in wf["definition"]["inputs"] if i["name"] == "pl")
            assert decl["required"] is False
        assert hand["degrade_when_skipped"]["reason"], wf["id"]
    table = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
    assert {r["pl"] for r in table["rows"]} == {"PL1", "PL2.2"}


# ── INC-08.1 on aegis (spec ams-inc-08-1-aegis R-1, R-3, R-4) ─────────────────


def test_inc08_reads_the_ict_aegis_server_with_the_requester_token():
    """R-1/R-4: FPTShop only; ONE read on ict-order-read at the in-cluster mock, with the
    requester's token; then the generic fold (rule_check_summary over payments[]) and the
    decision (rule_table_decision). rsa-by-project stays, other W2 use cases read it."""
    from services.runtime.workforce_seed import pack_v2
    from tools.mcp_mock import load_fixture

    pack = _pack()
    assert pack_v2.workflow_scope(pack, INC08) == ["fptshop"]
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    s = servers[INC08_SERVER]
    assert (s["transport"], s["token_strategy"], s["delegation_level"]) == ("aegis", "user", "L0")
    assert s["base_url"] == (f"http://mcp-mock-{INC08_SERVER}.agentos.svc.cluster.local:8000"
                             f"/mcp/{INC08_SERVER}")
    assert s["allow_tools"] == [INC08_TOOL]
    assert {t["name"]: t["effects"] for t in load_fixture(INC08_SERVER)["tools"]} == \
        {INC08_TOOL: "read"}
    assert "rsa-by-project" in servers
    steps = compiled_definition(pack, INC08)["steps"]
    calls = [st["inputs"] for st in steps if st.get("activity") == "mcp_call"]
    assert [(c["server"], c["tool"], c["compiled_effects"], c["arguments"]) for c in calls] == \
        [(INC08_SERVER, INC08_TOOL, "read", {"orderCode": "${order_code}"})]
    assert [st["id"] for st in steps] == [INC08_ORDER, INC08_SUMMARY, "s03a_detect",
                                         "s03b_handoff"]
    by_id = _steps(INC08)
    assert by_id[INC08_SUMMARY]["skill_ref"] == {"skill_id": "rule_check_summary",
                                                 "version": "1.1.0"}
    assert by_id[INC08_SUMMARY]["inputs"] == {"facts": f"${{{INC08_ORDER}.payments}}"}
    assert by_id["s03a_detect"]["skill_ref"] == {"skill_id": "rule_table_decision",
                                                 "version": "1.1.0"}
    assert _wf(pack, INC08)["version"] == "1.2.0"


def test_inc08_without_the_requester_token_fails_loud_before_any_call():
    """R-4: the hub's ``user`` strategy refuses a run with no person's token (reason auth, a
    sentence naming the tool) — never a mock or a platform identity; aegis + user also asks
    for a company (SSO) sign-in."""
    import asyncio

    from services.runtime.tools import mcp_client_hub
    from services.runtime.tools.mcp_policy import McpToolPolicy
    from services.runtime.tools.mcp_requester_identity import requires_company_identity

    s = {x["server_key"]: x for x in _pack()["mcp_servers"]}[INC08_SERVER]
    assert requires_company_identity(token_strategy=s["token_strategy"], transport=s["transport"])
    policy = McpToolPolicy(
        tenant_id="fptshop", server_key=INC08_SERVER, tool_name=INC08_TOOL,
        base_url=s["base_url"], token_strategy=s["token_strategy"], timeout_s=30,
        input_schema={}, output_schema={}, effects="read", delegation_level="L0",
        tool_delegation_level="L0", idempotency="none", policy_revision="t",
        transport=s["transport"])
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        asyncio.run(mcp_client_hub._resolve_token(policy, principal_token=None, vault=None,
                                                  worker_id=None))
    assert err.value.reason == "auth" and f"{INC08_SERVER}.{INC08_TOOL}" in str(err.value)


#: the tool answer → (does the fold run, the ONE degrade reason's opening words)
_NO_ORDER, _NO_PAYMENT = "Không tìm thấy đơn", "chưa có giao dịch thanh toán"


@pytest.mark.parametrize(("order", "runs", "reason"), [
    ({}, False, _NO_ORDER),                                            # aegis: no order
    ({"orderCode": None}, False, _NO_ORDER),
    ({"orderCode": ""}, False, _NO_ORDER),                             # empty code
    ({"orderCode": None, "payments": [{"isPayment": True}]}, False, _NO_ORDER),
    ({"orderCode": "ICT-1"}, False, _NO_PAYMENT),                      # payments key absent
    ({"orderCode": "ICT-1", "payments": None}, False, _NO_PAYMENT),
    ({"orderCode": "ICT-1", "payments": []}, False, _NO_PAYMENT),
    ({"orderCode": "ICT-1", "payments": [{"isPayment": False}]}, True, None),
])
def test_inc08_no_step_reads_an_empty_order_or_no_payment(order, runs, reason):
    """R-3: the fold is guarded on BOTH the order and its first payment — an absent / empty
    order or payments[] skips it (red when the guard is removed or weakened to
    ``orderCode``), and exactly ONE degrade case says why; the decision and the hand-off
    then read a missing verdict and stay skipped (no conclusion invented)."""
    from services.runtime.specs.guard import eval_guard_strict

    by_id = {s["id"]: s for s in compiled_definition(_pack(), INC08)["steps"]}
    fold = by_id[INC08_SUMMARY]
    vars_ = {"order_code": "ICT-1", "pl": "ICT1", INC08_ORDER: order}
    assert eval_guard_strict(fold["guard"], vars_, raise_with=RuntimeError) is runs
    said = [c["reason"] for c in fold["degrade_when_skipped"]["cases"]
            if eval_guard_strict(c["when"], vars_, raise_with=RuntimeError)]
    if runs:
        assert said == []
        return
    assert len(said) == 1 and reason in said[0], said
    vars_[INC08_SUMMARY] = {"skipped": True}
    assert not eval_guard_strict(by_id["s03a_detect"]["guard"], vars_, raise_with=RuntimeError)
    vars_["s03a_detect"] = {"skipped": True}
    assert not eval_guard_strict(by_id["s03b_handoff"]["guard"], vars_, raise_with=RuntimeError)
    assert eval_guard_strict(by_id["s03b_handoff"]["degrade_when_skipped"]["unless"], vars_,
                             raise_with=RuntimeError)  # the PL sentence is NOT said too


# ── PG: install → publish refused → bind → published ─────────────────────────


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    # facebook is an external-zone server (dwf_catalog.ZONE + its contract): a new row
    # gets the EXTERNAL gateway endpoint, never the internal one (mcp-external-gateway R-8).
    monkeypatch.setenv("AGENTOS_MCP_EXTERNAL_GATEWAY_URL",
                       "http://ext-gw.agentos-external.svc.cluster.local/mcp")
    return pg_store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


@pytest.mark.usefixtures("self_hosted_llm")
def test_installs_per_workflow_tenant_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.workflow_versions import PublishRefused
    from services.runtime.workforce_seed import pack_v2

    install_libraries(LIBRARIES)
    pack = _pack()
    owner = pack["worker"]["owner_sub"]
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path
    servers = [s["server_key"] for s in pack["mcp_servers"]]
    for tenant in pack["deployment"]["tenants"]:
        set_header_names(pg_conn, tenant, servers)
    published = 0
    for wf in pack["workflows"]:
        for tenant in pack_v2.workflow_scope(pack, wf["id"]):
            wf_id = pack_v2.instance_id(wf["id"], tenant, True)
            assert workflow_row(pg_conn, wf_id)["status"] == "tested", wf_id
            if wf["status"] != "published":
                continue
            if wf["id"] in USER_TOKEN_ONLY:  # the requester's token: nothing to bind (R-4)
                publish(pg_conn, wf_id, tenant, owner)
                assert workflow_row(pg_conn, wf_id)["status"] == "published", wf_id
                published += 1
                continue
            with pytest.raises(PublishRefused) as exc:
                publish(pg_conn, wf_id, tenant, owner)
            pg_conn.rollback()
            assert exc.value.reason == "mcp_credential", wf_id
            assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                          owner=owner) > 0
            publish(pg_conn, wf_id, tenant, owner)
            assert workflow_row(pg_conn, wf_id)["status"] == "published", wf_id
            published += 1
    assert published == 15  # 13 published workflows; SR-02.1 + SR-13.1 in both tenants


@pytest.mark.usefixtures("self_hosted_llm")
def test_w2_w3_w4_install_side_by_side_in_the_same_tenants(db, pg_conn):
    """E2E-4 on kind: with W3 installed, W2 and W4 were REFUSED (`table ams_conclusions:
    already installed … by pack 'ams-w3-…'`). Each worker pack now ships its own table."""
    install_libraries(tuple(sorted(p.stem for p in PACKS.glob("library-*.json"))))
    for pack_id in ("ams-w3-finance-reconciliation", PACK_ID, "ams-w4-channel-integration-check"):
        assert seed_cli(["--pack", pack_id]) == 0, pack_id
    rows = pg_conn.execute("SELECT DISTINCT name, pack_id FROM pack_tables "
                           "WHERE name LIKE %s ORDER BY name", ("%conclusions",)).fetchall()
    assert [(r["name"], r["pack_id"]) for r in rows] == [("ams_w2_conclusions", PACK_ID),
            ("ams_w3_conclusions", "ams-w3-finance-reconciliation"),
            ("ams_w4_conclusions", "ams-w4-channel-integration-check")]
