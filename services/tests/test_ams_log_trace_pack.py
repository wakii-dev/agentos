"""Pack ``ams-log-trace`` — digital worker "Truy vết thao tác" (spec ams-log-trace-worker T-1/T-3).

Pinned (red when the property is broken), all offline (no DB):
  * the hand-written pack lints clean except the signed RAI record (A signs it), and is
    registered once in the pack-sync manifest;
  * every ``skill_ref`` names a PUBLISHED library definition; every non-approval step has one;
  * the tables are data with the contract columns (R-4 / R-17 / AD-5); the tenant sees only
    its own chain's log sources;
  * shadow mode (R-16): the approval and the Jira write are guarded on the tenant's
    ``log_trace_mode`` and the shipped value is ``shadow`` ⇒ the bound guard is false;
  * the write step runs only after an approval step; the log tools receive only
    phrase / from / to / size (no body / header field, AD-10); no host but ``*.svc.cluster.local``;
  * the Action Catalog validator (R-4): source_ref file:line@sha, method, balanced template,
    known service, no duplicate key; an unreviewed row only while every tenant runs shadow;
  * behaviour of the generic steps on the pack's own params: scope + retention + optional /
    clipped window (R-3/R-6/R-15), source-aware path-template identification of every mock
    log line except the deliberately unknown one (R-8).
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import derive_column, path_template_lookup
from services.runtime.operations._detect_partition import partition
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.workforce_seed import pack_v2
from services.runtime.workforce_seed.pack_deploy import deploy_params, deploy_view

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
PACK_FILE = PACKS / "ams-log-trace.json"
FIXTURE = ROOT / "tools" / "mcp_mock" / "fixtures" / "ict-log-read.json"
WF = "wf_ams_log_trace"
TENANT = "fptshop"
#: ams-log-trace-multi-chain (wf 2.0.0): the ICT search tools, by registry row
LOG_TOOLS = ("searchRsaOrderLogs", "searchRsaEcomLogs", "searchEinvoiceLogs",
             "searchPaymentGatewayLogs")
ERROR_TOOLS = ("searchRsaOrderErrorLogs", "searchRsaEcomErrorLogs", "searchEinvoiceErrorLogs",
               "searchPaymentGatewayErrorLogs")  # #1879: no size, aegis fixes it; R-7: -errors
#: the arguments each bound role sends (library-log-center, AD-14): nothing else crosses
ROLE_ARGS = {"mcp_log_search": {"phrase", "from", "to", "size", "scope"},
             "mcp_log_profile": {"phrase", "from", "to", "interval"},
             "mcp_log_views": {"phrase", "from", "to", "after"},
             "mcp_log_errors": {"phrase", "from", "to"}}
CATALOG_COLUMNS = {"service", "http_method", "path_template", "action_vi", "screen_vi",
                   "process_step", "is_user_action", "importance", "source_ref", "confidence",
                   "reviewed_by"}
#: #1875 (B 06/11): what a catalog row means for the reply — change / key_read = main action,
#: view = never listed (one summary), system = recorded by a machine, not a person
IMPORTANCE = {"change", "key_read", "view", "system", "system_key"}
REGISTRY_COLUMNS = {"tenant_chain", "service", "env", "server", "tool", "profile_tool", "views_tool",
                    "err_server", "err_tool", "logger_family", "index_pattern", "retention_days",
                    "has_user_actions"}
CHAINS = {"fptshop", "long_chau", "vaccine"}  # log chains (OQ-1), not tenants
LIVE_GUARD = "'${tenant.log_trace_mode}' == 'live'"
SOURCE_REF = re.compile(r"^.+:\d+@[0-9a-f]{7,40}$")
HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
TOOL_SOURCE = dict(zip(LOG_TOOLS, ("rsa_order", "rsa_ecom", "einvoice", "payment_gateway")))
UNKNOWN_PATH = "/api/v1/order/00000TEST00000002/reprint-receipt"  # not in the catalog, on purpose
#: real-shape order (#1866): rsa-ecom's view endpoint is not in the catalog (rsa-v2 calls it)
REAL_ORDER = "00000TEST00000005"
REAL_ECOM_PATH = f"/api/v1/order-ecom/{REAL_ORDER}"
#: ``${deploy.env}`` tiers the registry carries (#1852; ``unknown`` deliberately absent)
DEPLOY_TIERS = {"development", "ci", "staging", "production"}


def _pack() -> dict:
    return json.loads(PACK_FILE.read_text(encoding="utf-8"))


def _steps(pack: dict) -> list[dict]:
    return next(w for w in pack["workflows"] if w["id"] == WF)["definition"]["steps"]


def _bound_steps(env: str = "ci") -> dict[str, dict]:
    """The steps as installed for TENANT in a deployment whose AGENTOS_ENVIRONMENT is ``env``
    (``${deploy.env}`` bound by the seed's own ``deploy_view``, then the tenant instance)."""
    view = pack_v2.instance_view(deploy_view(_pack(), deploy_params(env)), TENANT)
    wf = next(w for w in view["workflows"] if w["id"] == f"{WF}.{TENANT}")  # instance id
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _tables() -> dict[str, list[dict]]:
    return {t["name"]: t["rows"] for t in _pack()["tables"]}


def _library() -> dict[tuple[str, str], dict]:
    out = {}
    for path in PACKS.glob("library-*.json"):
        for skill in json.loads(path.read_text(encoding="utf-8")).get("skills") or []:
            out[(skill["skill_id"], skill["version"])] = skill
    return out


def _run(coro):
    return asyncio.run(coro)


#: #1878: s02t_* read the pack table log_record_kinds as their ``replacements`` input (bound by
#: the run from ``${table.log_record_kinds}``; here straight from the pack's own rows)
CTX = OpContext(expr=ExprEngine(),
                extra={"_blackboard": {"replacements": _tables()["log_record_kinds"]}})


# ── shape ────────────────────────────────────────────────────────────────────


def test_the_pack_lints_with_only_rai_left():
    sys.path.insert(0, str(ROOT / "scripts"))
    import pack_lint
    from _pack_lint_context import build_context

    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACK_FILE]))
    # rai = A signs the L3 record (jira-write); the golden is wf_ams_log_trace.jsonl
    assert {f.check for f in found} <= {"rai"}, [(f.check, f.message) for f in found]


def test_registered_once_in_the_sync_manifest():
    manifest = json.loads((PACKS / "sync" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["workers"].count("ams-log-trace") == 1
    assert "library-log-center" in manifest["libraries"]  # replaced library-ict-log (stage 2b)
    assert "library-ict-log" not in manifest["libraries"]
    assert "library-atlassian-aegis" in manifest["libraries"]


def test_identity_and_tenant_scope():
    pack = _pack()
    assert pack["pack_id"] == "ams-log-trace" and "built_by" not in pack
    assert pack["worker"]["worker_id"] == "wk_ams_log_trace"
    # ams-log-trace-multi-chain OQ-1: Long Châu (with its Vaccine chain) runs the same workflow
    assert pack["deployment"]["workflow_tenants"] == {WF: [TENANT, "long_chau"]}
    assert {t: p["log_chains"] for t, p in pack["deployment"]["tenant_params"].items()} == {
        TENANT: "fptshop", "long_chau": "long_chau,vaccine"}
    assert [w["id"] for w in pack["workflows"]] == [WF]


def test_every_skill_ref_resolves_to_a_published_library_definition():
    library = _library()
    for step in _steps(_pack()):
        if step["type"] == "approval":
            continue
        ref = step.get("skill_ref")
        assert ref, f"{step['id']}: a non-approval step needs a skill_ref"
        skill = library.get((ref["skill_id"], ref["version"]))
        assert skill is not None, f"{step['id']}: {ref} not in any library pack"
        assert skill["status"] == "published", step["id"]


def test_tables_are_data_with_the_contract_columns():
    tables = _tables()
    cols = {t["name"]: {c["name"] for c in t["columns"]} for t in _pack()["tables"]}
    assert cols["log_action_catalog"] == CATALOG_COLUMNS
    assert cols["log_index_registry"] == REGISTRY_COLUMNS
    for row in tables["log_action_catalog"]:
        assert row["action_vi"], row
        assert row["process_step"] is None or isinstance(row["process_step"], int), row
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    for row in tables["log_index_registry"]:
        assert row["env"] in DEPLOY_TIERS, row
        assert isinstance(row["retention_days"], int) and row["retention_days"] > 0, row
        # every role's pair is served by the chain's own servers (R-7: errors on -errors)
        for server, tool in ((row["server"], row["tool"]), (row["server"], row["profile_tool"]),
                             (row["server"], row["views_tool"]),
                             (row["err_server"], row["err_tool"])):
            assert tool in servers[server]["allow_tools"], row
        assert row["err_server"] == row["server"].replace("-log-read", "-log-errors"), row
    ict = [r for r in tables["log_index_registry"] if r["tenant_chain"] == TENANT]
    assert {r["tool"] for r in ict} == set(LOG_TOOLS) and {r["server"] for r in ict} == {
        "ict-log-read"}
    assert {r["tenant_chain"] for r in tables["log_index_registry"]} == CHAINS  # R-5
    limits = tables["log_trace_limits"]
    assert limits == [{"max_window_days": 7, "max_rounds": 2, "max_calls": 40, "page_size": 500,
                       "match_window_seconds": 600, "dedupe_seconds": 10,
                       "unknown_total_cut_rows": 100, "max_listed_actions": 100,
                       "max_error_message_chars": 200, "pre_buffer_minutes": 5,
                       "post_buffer_minutes": 30, "slice_target_hits": 300, "max_slices": 40,
                       "es_timeout_seconds": 10, "bisect_depth": 2, "max_detail_rows": 3000,
                       "max_view_groups": 300, "session_gap_minutes": 15,
                       "max_image_rows": 20, "max_image_cell_chars": 80}]  # 1.6.0 (#2083): PNG


def test_registry_env_is_the_deploy_tier_and_ci_rows_cover_development():
    """#1852 (orchestrator decision): the CI cluster does not set AGENTOS_ENVIRONMENT ⇒ it
    classifies ``development``; its rows must equal the ``ci`` rows (same indices, retention)."""
    rows = [r for r in _tables()["log_index_registry"] if r["tenant_chain"] == TENANT]
    by_env = {}
    for r in rows:
        by_env.setdefault(r["env"], {})[r["service"]] = {k: v for k, v in r.items() if k != "env"}
    assert set(by_env) == DEPLOY_TIERS
    assert by_env["development"] == by_env["ci"]
    assert {r["index_pattern"].split("-")[1] for r in rows if r["env"] == "staging"} == {"uat"}
    assert {r["index_pattern"].split("-")[1] for r in rows if r["env"] == "production"} == {"prod"}
    assert "log_env" not in json.dumps(_pack()["deployment"])
    # OQ-5: CI reads no LC / VAC index until a source is known to have a UAT one ⇒ production only
    other = [r for r in _tables()["log_index_registry"] if r["tenant_chain"] != TENANT]
    assert other and {r["env"] for r in other} == {"production"}
    assert {r["index_pattern"].split("-")[1] for r in other} == {"prod"}


def _balanced(template: str) -> bool:
    depth = 0
    for ch in template:
        depth += {"{": 1, "}": -1}.get(ch, 0)
        if depth not in (0, 1):
            return False
    return depth == 0


def _row_valid(row: dict) -> bool:
    tpl = row["path_template"]
    return bool(SOURCE_REF.match(row["source_ref"] or "") and row["http_method"] in HTTP_METHODS
                and tpl.startswith("/") and _balanced(tpl))


def test_catalog_validator_r4():
    """R-4: every row cites its source (file:line@sha), a real HTTP method, a balanced path
    template, a service of the index registry, and no two rows share the matching key."""
    tables = _tables()
    services = {r["service"] for r in tables["log_index_registry"]}
    seen = set()
    for row in tables["log_action_catalog"]:
        assert _row_valid(row), row
        assert row["service"] in services, row
        key = (row["service"], row["http_method"], row["path_template"])
        assert key not in seen, key
        seen.add(key)
    assert len(seen) == 83


def test_the_payment_paths_of_run_e7b7977d_are_identified_from_source():
    """#1923: read from source. payment-method only lists methods ⇒ view (rsa_ecom has no v2
    route); create-qr creates a wallet QR and missed-webhook-deposits records money ⇒ change.
    Red when a row is removed: the line goes back to unidentified."""
    keys = {(r["service"], r["path_template"]): r for r in _tables()["log_action_catalog"]}
    assert keys[("rsa_order", "/api/v1/payment/payment-method")]["importance"] == "view"
    assert keys[("rsa_order", "/api/v2/payment/payment-method")]["importance"] == "view"
    assert keys[("rsa_ecom", "/api/v1/payment/payment-method")]["importance"] == "view"
    assert ("rsa_ecom", "/api/v2/payment/payment-method") not in keys
    for path in ("/api/PaymentGateway/integration/ewallets/create-qr",
                 "/api/PaymentGateway/core/missed-webhook-deposits"):
        row = keys[("payment_gateway", path)]
        assert (row["importance"], row["is_user_action"]) == ("change", True), row
        assert row["source_ref"].endswith("@30ebfbbd"), row
    mapped = _identify([{"id": "log-1", "ts": "2026-11-03T03:00:00.000Z", "method": "POST",
                         "svc_path": "/rsa_order/api/v2/payment/payment-method",
                         "path": "/api/v2/payment/payment-method", "status": 200,
                         "direction": "inbound", "kind": "NestLogger"}])
    assert mapped["_join_status"].tolist() == ["both"]


def test_every_source_declares_the_identity_type_of_its_employee_field():
    """#1923: like is compared with like only, so each log source and the order side declare
    their type as data, with the source that proves it. The shipped order side differs from
    every log source, which is what keeps claim_contradicted off the real data."""
    rows = {r["log_source"]: r for r in _tables()["log_source_identity"]}
    services = {r["service"] for r in _tables()["log_index_registry"]}
    ict = {r["service"] for r in _tables()["log_index_registry"] if r["tenant_chain"] == TENANT}
    assert set(rows) == services | {"expected_events"}
    for name, row in rows.items():
        assert row["employee_id_type"] in {"token_inside_id", "order_employee_code", "login_name",
                                           "none"}, row
        assert row["employee_id_label"] and row["source_ref"], row
        if name in ict | {"expected_events"}:  # read from code; LC / VAC code not read yet (T-3)
            assert re.search(r":\d+@[0-9a-f]{7,}$", row["source_ref"]), row
        else:  # no evidence ⇒ never a type that could be compared with the order side
            assert row["employee_id_type"] in {"none", "login_name"}, row
    assert rows["rsa_order"]["employee_id_type"] == "token_inside_id"
    assert rows["rsa_order"]["employee_id_label"] == "ID Inside"
    assert rows["expected_events"]["employee_id_type"] == "order_employee_code"
    assert all(rows[s]["employee_id_type"] != "order_employee_code" for s in services)


def _like_ids(rows: list[dict]) -> pd.DataFrame:
    step = _bound_steps()["s05a_like_ids"]
    ctx = OpContext(expr=CTX.expr,
                    extra={"_blackboard": {"replacements": _tables()["log_source_identity"]}})
    return _run(derive_column.execute(step["params"], pd.DataFrame(rows), ctx))


def test_s05a_only_a_code_of_the_same_type_can_equal_the_order_code():
    """#1923: a code of another type keeps its label, so equal digits never match; a saved row
    of an older version has no type and is never comparable; a blank code stays blank. Red when
    s05a_like_ids compares the bare code."""
    got = _like_ids([
        {"employee_code": "111", "employee_id_type": "token_inside_id",
         "employee_id_label": "ID Inside"},
        {"employee_code": "222", "employee_id_type": "order_employee_code",
         "employee_id_label": "mã NV"},
        {"employee_code": "333"},
        {"employee_code": "", "employee_id_type": "none", "employee_id_label": "x"}])
    assert got["employee_code"].tolist() == ["ID Inside 111", "222", "mã chưa rõ loại 333", ""]
    assert got["log_employee_code"].tolist() == ["111", "222", "333", ""]
    assert _bound_steps()["s05_compare"]["inputs"]["right"] == "${s05a_like_ids.rows_derived}"


def test_every_catalog_row_has_one_importance_and_a_view_is_never_a_change():
    """#1875 (B 06/11 "chỉ log quan trọng"): importance is DATA on every row, from the fixed
    vocabulary; a GET is never a change (a read with audit meaning is an explicit key_read);
    change / key_read are user actions and system rows are not."""
    rows = _tables()["log_action_catalog"]
    for row in rows:
        assert row["importance"] in IMPORTANCE, row
        if row["http_method"] == "GET":
            assert row["importance"] in {"view", "key_read"}, row
        if row["importance"] in {"change", "key_read"}:
            assert row["is_user_action"] is True, row
        if row["importance"] in {"system", "system_key"}:
            assert row["is_user_action"] is False and row["http_method"] != "GET", row
    by_class = {}
    for row in rows:
        by_class[row["importance"]] = by_class.get(row["importance"], 0) + 1
    assert by_class == {"change": 41, "key_read": 1, "view": 26, "system": 7, "system_key": 8}
    keys = {(r["service"], r["http_method"], r["path_template"]): r["importance"] for r in rows}
    assert keys[("rsa_order", "GET", "/api/v1/order/{orderCode}")] == "view"
    assert keys[("rsa_order", "POST", "/api/v1/payment/check-bill")] == "view"  # read-only POST
    assert keys[("rsa_order", "GET", "/api/v1/order/continue-buying/{orderCode}")] == "key_read"


def test_the_failed_deposit_cancel_read_of_ci_is_a_failed_view_not_an_action():
    """#1886 (B's proposal, the CI row of #1883): GET deposit-cancel/get-for-ecom only reads
    (deposit-cancel.controller.ts:224@1377245d) ⇒ view, and a failed one is the "Lượt xem/tra
    cứu bị lỗi" sentence, no longer an unidentified action. Red when the row is removed."""
    row = next(r for r in _tables()["log_action_catalog"]
               if r["path_template"] == "/api/v1/deposit-cancel/get-for-ecom/{orderCode}")
    assert (row["service"], row["http_method"], row["importance"]) == ("rsa_order", "GET", "view")
    assert row["is_user_action"] is False
    assert row["source_ref"].endswith("deposit-cancel.controller.ts:224@1377245d")
    mapped = _identify([{"id": "log-9", "ts": "2026-11-03T03:00:00.000Z", "method": "GET",
                         "svc_path": "/rsa_order/api/v1/deposit-cancel/get-for-ecom/X1",
                         "path": "/api/v1/deposit-cancel/get-for-ecom/X1", "status": 400,
                         "direction": "inbound", "kind": "InternalException"}])
    frame = pd.DataFrame([{"actions": mapped.to_dict("records"), "limits": [{"dedupe_seconds": 10}]}])
    got = _run(derive_column.execute(_bound_steps()["s07a_derive"]["params"], frame, CTX)).iloc[0]
    assert (got["main_rows"], got["view_rows"], got["shown"]) == (0, 1, [])
    assert got["failed_views"] == ("GET /api/v1/deposit-cancel/get-for-ecom/X1 · HTTP 400 · "
                                   "log log-9 · ❌ chưa lấy được câu lỗi")


def test_s07a_shown_keeps_only_what_is_read_downstream():
    """#1886: the working columns of s07a_derive (a copy of the timeline each) pushed the table
    over the spill threshold. s07a_shown keeps exactly the columns s06 + s07_reply name; every
    one of them is computed by s07a_derive. Red when a reader names a dropped column."""
    steps = _bound_steps()
    kept = set(steps["s07a_shown"]["params"]["columns"])
    read = set()
    for step in steps.values():
        read |= set(re.findall(r"s07a_shown\.rows_templated\.0\.(\w+)", json.dumps(step)))
    assert read == kept
    derived = {d["as"] for d in steps["s07a_derive"]["params"]["derivations"]}
    assert kept <= derived
    assert not {"actions", "limits", "all_rows", "win", "inb", "cand", "views"} & kept
    assert not re.search(r"s07a_shown\.rows_derived", json.dumps(steps))


def test_versions_bumped_with_the_definition():
    """A published table / workflow whose definition changed needs a new version (CI pack
    sync refuses "already installed with a DIFFERENT definition")."""
    versions = {t["name"]: t["version"] for t in _pack()["tables"]}
    assert versions["log_action_catalog"] == "1.10.0"  # #2083: legend points at order_employee_steps
    assert versions["log_source_identity"] == "1.1.0"
    assert versions["log_record_kinds"] == "1.1.0"
    assert versions["log_trace_limits"] == "1.7.0"  # 1.6.0 (#2083) max_image_rows; 1.7.0 (#2102) it counts the remainder line
    assert versions["order_read_reasons"] == "1.0.0"  # #2102: hub reason → sentence, the one table
    assert versions["log_index_registry"] == "2.0.0"
    # 2.0.1: s07a last_ts exprs changed after 2.0.0 was already published on dev EKS
    # 2.1.0 (#2081): s06b_result + s07c_main_actions, the result shown in the chat
    # 2.2.0 (#2083, SR-23.1): OMS employee per order step, «Mô tả», evidence PNG + attachment
    assert versions["order_employee_steps"] == "1.1.0"  # #2123: + finish_substitute
    # 2.2.1: review fixes + soft OMS read (option C) on the same branch
    assert next(w for w in _pack()["workflows"] if w["id"] == WF)["version"] == "2.4.0"  # 2.2.2 review delta; 2.3.0 (#2102); 2.3.1 (#2102, real acceptance run); 2.3.2 (review-528); 2.4.0 (#2123, OMS first)


@pytest.mark.parametrize("bad", [
    {"source_ref": ""},
    {"source_ref": "src/a.controller.ts:12"},
    {"source_ref": "src/a.controller.ts:12@zzzzzzz"},
    {"http_method": "FETCH"},
    {"path_template": "/api/v1/order/{orderCode"},
    {"path_template": "/api/v1/order/{a{b}}"},
    {"path_template": "api/v1/order"},
])
def test_the_validator_refuses_a_bad_row(bad):
    good = {"source_ref": "src/a.controller.ts:12@1b1b5729", "http_method": "GET",
            "path_template": "/api/v1/order/{orderCode}"}
    assert _row_valid(good)
    assert not _row_valid({**good, **bad})


def test_unreviewed_catalog_rows_only_while_every_tenant_runs_shadow():
    """reviewed_by empty = no person checked the row ⇒ the worker may only run in shadow
    (R-4 + R-16): one unreviewed row forces log_trace_mode = shadow for EVERY tenant."""
    pack = _pack()
    params = pack["deployment"]["tenant_params"]
    assert set(params) == set(pack["deployment"]["tenants"])
    if any(not r["reviewed_by"] for r in _tables()["log_action_catalog"]):
        assert {p["log_trace_mode"] for p in params.values()} == {"shadow"}, params


def test_every_mock_log_line_resolves_to_exactly_one_catalog_row():
    """The mock is realistic against the catalog: each served path is an instance of ONE
    row of its own source (rsa_order and rsa_ecom share templates — the source decides),
    through the pack's own s02t / s02c / s04 params and the real op. The only exception is
    the deliberately unknown endpoint (exercises 'thao tác chưa định danh'); the real-shape
    GET /api/v1/order-ecom/{orderCode} is catalogued since #1872 (a view, not a main action)."""
    mapped = _identify(_all_mock_hits())
    # #1866: only INBOUND lines are user actions sent to the catalog; outbound / other never
    # match (svc_path empty) and are counted apart, not as "chưa định danh"
    assert (mapped.loc[mapped["direction"] != "inbound", "_join_status"] == "left_only").all()
    mapped = mapped[mapped["direction"] == "inbound"]
    unknown = mapped[mapped["_join_status"] != "both"]
    assert unknown["path"].tolist() == [UNKNOWN_PATH]
    assert unknown["_join_status"].tolist() == ["left_only"]
    known = mapped[mapped["_join_status"] == "both"]
    assert REAL_ECOM_PATH in known["path"].tolist()
    assert len(known) == len(mapped) - 1 >= 10
    assert (known["service"] == known["log_source"]).all()
    assert set(known["log_source"]) == set(TOOL_SOURCE.values())
    finish = known["path"].str.startswith("/api/v1/order/finish-order/")
    assert known.loc[finish, "process_step"].unique().tolist() == [2]


def test_mock_paths_are_synthetic():
    for hit in _all_mock_hits():
        assert not re.search(r"\d{16,}", json.dumps(hit)), hit  # no real-looking code
        assert hit["id"].startswith("mock-log-")
        # mock-log-2201: a real payment-gateway failure can have no trace (#1879)
        assert hit["trace_id"].startswith("trace-mock-") or hit["id"] == "mock-log-2201"


def test_unknown_endpoint_stays_unidentified():
    row = dict(_all_mock_hits()[0], svc_path="/rsa_order/api/v1/unknown/thing")
    assert list(_identify([row])["_join_status"]) == ["left_only"]


# ── governance: shadow mode + approval before the only write ─────────────────


def test_shadow_mode_guards_the_approval_and_the_write():
    pack = _pack()
    assert pack["deployment"]["tenant_params"][TENANT]["log_trace_mode"] == "shadow"
    steps = {s["id"]: s for s in _steps(pack)}
    for sid in ("s08a_comment_approval", "s08b_jira_add_comment", "s08c_jira_add_attachment"):
        assert steps[sid]["guard"].startswith(LIVE_GUARD + " and "), sid
    bound = _bound_steps()
    for sid in ("s08a_comment_approval", "s08b_jira_add_comment", "s08c_jira_add_attachment"):
        assert bound[sid]["guard"].startswith("'shadow' == 'live' and "), sid


def test_the_only_write_runs_after_an_approval():
    steps = {s["id"]: s for s in _steps(_pack())}
    library = _library()
    writes = [s for s in steps.values() if s.get("skill_ref") and library[(
        s["skill_ref"]["skill_id"], s["skill_ref"]["version"])]["spec"]["skill_type"] == "action"]
    # #2083: the evidence PNG is attached (s08c) before the comment (s08b), both after s08a
    assert sorted(s["id"] for s in writes) == ["s08b_jira_add_comment", "s08c_jira_add_attachment"]
    for write in writes:
        approval = steps[write["depends_on"][0]]
        assert approval["type"] == "approval" and approval["approver_role"]
        assert write["guard"] == approval["guard"] or write["guard"].startswith(
            approval["guard"] + " and ")


def test_log_tools_get_only_fixed_arguments():
    """AD-10 / AD-14: every Log Center call sends only the role's fixed arguments, plus the
    bound server + tool (R-6, checked against allowed_targets); one server pair per chain with
    its own credential_system (R-3, R-7)."""
    library = _library()
    seen = set()
    for step in _steps(_pack()):
        ref = step.get("skill_ref") or {}
        if ref.get("skill_id") not in ROLE_ARGS:
            continue
        seen.add(ref["skill_id"])
        skill = library[(ref["skill_id"], ref["version"])]
        params = skill["spec"]["operations"][0]["params"]
        fixed = ROLE_ARGS[ref["skill_id"]]
        assert set(params["arguments"]) == fixed, ref
        assert set(step["params"]) - {"server", "tool"} <= fixed, step["id"]
        assert (params["server"], params["tool"]) == ("${server}", "${tool}"), ref
        assert step["params"]["server"].startswith("${item.") and step.get("for_each"), step["id"]
    assert seen == set(ROLE_ARGS)
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    assert sorted(servers["ict-log-errors"]["allow_tools"]) == sorted(ERROR_TOOLS)
    assert not set(ERROR_TOOLS) & set(servers["ict-log-read"]["allow_tools"])  # R-7
    systems = {}
    for key, log in servers.items():
        if "-log-" not in key:
            continue
        assert log["token_strategy"] == "skill_owner_secret" and log["transport"] == "aegis"
        assert log["credential_headers"] == ["X-Log-Api-Key"] and log["delegation_level"] == "L0"
        systems.setdefault(key.split("-")[0], set()).add(log["credential_system"])
    assert systems == {"ict": {"log-center-ict"}, "lc": {"log-center-lc"},
                       "vac": {"log-center-vac"}}  # R-3: a chain's key never serves another


def test_no_host_but_in_cluster_service_names():
    text = PACK_FILE.read_text(encoding="utf-8")
    hosts = set(re.findall(r"://([^/:\"\s]+)", text))
    assert hosts and all(h.endswith(".svc.cluster.local") for h in hosts), hosts
    assert not re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text)
    assert not re.search(r"[a-z0-9-]+\.(?:frt|fpt)\.(?:vn|com)\b", text.replace("@fpt.com", ""))


# ── behaviour of the pack's own params on the generic ops ────────────────────


def _all_mock_hits() -> list[dict]:
    """Every hit the mock serves, tagged with its source by the pack's own s02t step."""
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    params = _bound_steps()["s02t_rows"]["params"]  # ONE step for every source (R-5)
    out = []
    for tool in fx["tools"]:
        if tool["name"] not in TOOL_SOURCE:  # profile / views / errors: never s02t
            continue
        # the whole answer of each phrase (scope all); a tool error (timeout) has no rows; the
        # '<phrase>|actions…' keys are subsets of these rows (stage 2b mock, AD-14 tier A)
        hits = [dict(h, source=TOOL_SOURCE[tool["name"]])
                for key, answer in tool["fixture_overrides"].items() if "|" not in key
                for h in answer.get("hits") or []]
        out += _run(derive_column.execute(params, pd.DataFrame(hits), CTX)).to_dict("records")
    return out


def _identify(rows: list[dict]) -> pd.DataFrame:
    steps = _bound_steps()
    catalog = _run(derive_column.execute(steps["s02c_catalog"]["params"],
                                         pd.DataFrame(_tables()["log_action_catalog"]), CTX))
    frames = [pd.DataFrame(rows), catalog]
    return _run(path_template_lookup.execute(steps["s04_identify"]["params"], frames, CTX))


def _gate(anchor: str, steps: dict, *, chain: str = TENANT) -> dict:
    """``s01n_gate`` — what the read and the scope both start from (one step, one source)."""
    row = {"anchor": anchor, "chain": chain, "log_chain": "",
           "registry": _tables()["log_index_registry"]}
    got = _run(derive_column.execute(steps["s01n_gate"]["params"], pd.DataFrame([row]), CTX))
    return got.iloc[0].to_dict()


def _scope(anchor: str, as_of: str, window_from: str, window_to: str, *,
           saved: list | None = None, env: str = "ci", **over) -> dict:
    steps = _bound_steps(env)
    tables = _tables()
    gate = _gate(anchor, steps)
    row = {"anchor": anchor, "as_of": as_of,
           **{k: gate[k] for k in ("log_chain", "anchor_ok", "chain_ok", "env_ok", "chain_rows", "stop")},
           "limits": tables["log_trace_limits"],
           "window_from": window_from, "window_to": window_to,
           "saved": {"records": saved or []},  # s00_saved.rows as the run hands it on
           "order_created_at": "", "oms_created_at": "", "events": None, "started_at": "", **over}
    derived = _run(derive_column.execute(steps["s01a_scope"]["params"], pd.DataFrame([row]), CTX))
    decisions = partition(derived, steps["s01b_scope"]["params"]["rules"], "exceptions",
                          CTX.expr, check_form="conditions")
    assert len(decisions) == 1, decisions  # the scope rules are mutually exclusive
    return decisions.iloc[0].to_dict()


@pytest.mark.parametrize(("anchor", "as_of", "start", "end", "want"), [
    ("00000TEST00000001", "2026-11-04", "2026-11-03", "2026-11-03", "search"),
    ("", "2026-11-04", "2026-11-03", "2026-11-03", "missing_anchor"),
    ("a OR b", "2026-11-04", "2026-11-03", "2026-11-03", "missing_anchor"),
    ("00000TEST00000001", "2026-11-04", "2026-11-03", "2026-11-01", "bad_window"),
    # too long: clipped (never stopped), then the clipped window is past every retention
    ("00000TEST00000001", "2026-11-20", "2026-10-25", "2026-11-03", "log_expired"),
    ("00000TEST00000001", "2026-11-20", "2026-11-01", "2026-11-03", "log_expired"),
])
def test_scope_decision(anchor, as_of, start, end, want):
    assert _scope(anchor, as_of, start, end)["check_id"] == want


@pytest.mark.parametrize(("as_of", "start", "end", "want"), [
    # R-15: no window ⇒ to = as_of, from = the later of (to − max days, as_of − retention)
    ("2026-11-04", "", "", ("2026-10-31", "2026-11-04", 0)),
    ("2026-11-04", "", "2026-11-03", ("2026-10-31", "2026-11-03", 0)),
    ("2026-11-04", "2026-11-02", "", ("2026-11-02", "2026-11-04", 0)),
    # longer than the retention / the max days ⇒ clipped and searched, never stopped
    ("2026-11-04", "2026-10-20", "2026-11-03", ("2026-10-31", "2026-11-03", 1)),
    ("2026-11-04", "2026-11-01", "2026-11-03", ("2026-11-01", "2026-11-03", 0)),
])
def test_window_is_optional_and_clipped_to_retention(as_of, start, end, want):
    got = _scope("00000TEST00000001", as_of, start, end)
    assert (got["win_from_text"], got["win_to_text"], got["clipped"]) == want
    assert got["check_id"] == "search"
    assert ("đã được cắt" in got["reason"]) is bool(want[2])


def test_log_tools_search_the_derived_window():
    """R-12: the whole-window calls send the exact second (+07:00) s01a derived; the detail
    reads send each slice's own edges (plan_time_slices output, AD-13)."""
    steps = _bound_steps()
    for sid in ("s02p_profile", "s02v_views", "s02w_views", "s03i_errors"):
        params = steps[sid]["params"]
        assert params["from"] == "${s01b_scope.decisions.0.win_from_arg}", sid
        assert params["to"] == "${s01b_scope.decisions.0.win_to_arg}", sid
    for sid in ("s02_search", "s02y1_search", "s02y2_search"):
        assert (steps[sid]["params"]["from"], steps[sid]["params"]["to"]) == (
            "${item.from}", "${item.to}"), sid
        assert steps[sid]["params"]["scope"] == "actions", sid
    got = _scope("00000TEST00000001", "2026-11-04", "2026-11-03", "2026-11-03")
    assert (got["win_from_arg"], got["win_to_arg"]) == ("2026-11-03T00:00:00+07:00",
                                                        "2026-11-03T23:59:59+07:00")


def test_query_string_never_leaves_the_tagging_step():
    """Review Pass 1 (R-11): a logged path may carry a query (``?customer=…``, maybe PII);
    s02t keeps only the path, so neither the reply (Jira comment) nor the result table shows it."""
    params = _bound_steps()["s02t_rows"]["params"]
    rows = [{"method": "GET", "path": "/api/v1/order/X1?customer=SYNTH#f", "source": "rsa_order"},
            {"method": "GET", "path": None, "source": "rsa_order"}]
    out = _run(derive_column.execute(params, pd.DataFrame(rows), CTX))
    assert out["path"].tolist() == ["/api/v1/order/X1", ""]
    # #1866: a line without a path is "other" — never sent to the catalog as a user action
    assert out["svc_path"].tolist() == ["/rsa_order/api/v1/order/X1", ""]
    assert out["direction"].tolist() == ["inbound", "other"]


def test_timeline_in_vietnam_time():
    params = _bound_steps()["s04c_timeline"]["params"]
    # 2.0.0: the source's total rides on each row from s02f_found (no lookup step any more)
    rows = [{"ts": "2026-11-03T18:15:04.120Z", "log_source": "rsa_order", "source_total": "2",
             "last_ts": ""},
            {"ts": "2026-11-03T02:15:04.120Z", "log_source": "rsa_order", "source_total": "2",
             "last_ts": ""}]
    out = _run(derive_column.execute(params, pd.DataFrame(rows), CTX))
    assert out["source_total"].tolist() == ["2", "2"]
    assert out["ts_vn"].tolist() == ["04/11/2026 01:15:04", "03/11/2026 09:15:04"]

@pytest.mark.parametrize(("raw_env", "tier"), [
    ("", "development"), ("dev", "development"), ("ci", "ci"), ("uat", "staging"),
    ("prod", "production"),
])
def test_retention_is_read_from_the_registry_for_the_deploy_tier(raw_env, tier):
    """#1852: ``${deploy.env}`` (the tier of AGENTOS_ENVIRONMENT; unset = development, which
    is what the CI cluster runs as) selects the registry rows — never a tenant parameter."""
    got = _scope("00000TEST00000001", "2026-11-07", "2026-11-03", "2026-11-03",
                 env=raw_env or "development")
    want = {r["service"]: r["retention_days"] for r in _tables()["log_index_registry"]
            if r["env"] == tier and r["tenant_chain"] == TENANT}
    assert len(want) == 4 and got["env_ok"] == 1
    assert got["max_ret"] == max(want.values())
    live = sorted(s for s, d in want.items() if 4 <= d)
    assert sorted(s["source"] for s in got["sources"]) == live
    assert got["searchable"] == len(live)


@pytest.mark.parametrize("raw_env", ["producton", "staging-2"])
def test_an_environment_without_registry_rows_concludes_env_unknown(raw_env):
    """No row for the bound tier ⇒ env_unknown (no search), and the retention is NULL, never
    a silent 0 that would read as "no log coverage" (the S2-B ``or [0]`` fallback)."""
    got = _scope("00000TEST00000001", "2026-11-04", "2026-11-03", "2026-11-03", env=raw_env)
    assert got["check_id"] == "env_unknown" and got["env_ok"] == 0
    assert got["sources"] == [] and got["covered"] == 0  # nothing to read, never a silent 0 kept
    assert "unknown" in got["reason"]
    # a missing anchor still wins (it is what the requester must fix first)
    assert _scope("", "2026-11-04", "", "", env=raw_env)["check_id"] == "missing_anchor"


_SAVED = [{"id": "mock-log-0001", "ts": "2026-11-03T02:15:04.120", "_join_status": "both",
           "_saved_run_id": "run_001", "_saved_finished_at": "2026-11-04T03:00:00+00:00"}]


@pytest.mark.parametrize(("as_of", "saved", "want"), [
    # every source expired + a saved timeline ⇒ use it (no search)
    ("2026-11-20", _SAVED, "use_saved"),
    # every source expired, nothing saved ⇒ log_expired (unchanged)
    ("2026-11-20", None, "log_expired"),
    # a source still in retention ⇒ search again: fresh evidence wins over the saved one
    ("2026-11-04", _SAVED, "search"),
])
def test_saved_timeline_is_used_only_when_every_source_expired(as_of, saved, want):
    got = _scope("00000TEST00000001", as_of, "2026-11-03", "2026-11-03", saved=saved)
    assert got["check_id"] == want
    if want == "use_saved":
        assert (got["saved_rows"], got["saved_run_id"]) == (1, "run_001")
        assert got["saved_at"] == "2026-11-04T03:00:00+00:00"


def test_the_saved_step_reads_back_only_the_original_timeline():
    """No evidence laundering: s00 reuses ``s04c_timeline`` — the step that only runs on LIVE
    log rows (guarded on s04_identify) — and a use_saved run shows s04s, never s04c."""
    steps = _bound_steps()
    assert steps["s00_saved"]["params"] == {"step": "s04c_timeline"}
    assert steps["s00_saved"]["skill_ref"] == {"skill_id": "prior_run_table", "version": "1.0.0"}
    assert steps["s04c_timeline"]["guard"] == "s04_identify.rows_mapped.0"
    assert steps["s04_identify"]["guard"].startswith("s01b_scope.decisions.0.check_id == 'search'")
    assert steps["s04s_saved_timeline"]["guard"] == "s01b_scope.decisions.0.check_id == 'use_saved'"
    result_steps = {r["step"] for r in next(w for w in _pack()["workflows"] if w["id"] == WF)[
        "definition"]["result_steps"]}
    assert {"s04c_timeline", "s04s_saved_timeline"} <= result_steps


def test_s05_compare_matches_float_step_from_join_with_int_expected_step():
    """`process_step` comes out of the catalog join as a float (2.0) while the caller's
    expected events carry the integer 2: the reconcile must still pair them (a silent
    "unmatched" here would report a missing action that the log actually has)."""
    from services.runtime.operations import reconcile

    params = dict(_bound_steps()["s05_compare"]["params"])
    params["key"] = params.pop("keys")
    actual = pd.DataFrame([{"process_step": 2.0, "employee_code": "NV000123",
                            "ts": "2026-11-03T02:19:02.317Z"}])
    expected = pd.DataFrame([{"process_step": 2, "employee_code": "NV000123",
                              "ts": "2026-11-03T09:19:00+07:00"}])
    out = _run(reconcile.execute(params, {"left": actual, "right": expected}, CTX))
    assert len(out) == 1, out


def _compare(expected_ts: str) -> pd.DataFrame:
    from services.runtime.operations import reconcile

    params = dict(_bound_steps()["s05_compare"]["params"])
    params["key"] = params.pop("keys")
    expected = pd.DataFrame([{"process_step": 2, "employee_code": "NV000123", "ts": expected_ts}])
    log = pd.DataFrame([{"process_step": 2.0, "employee_code": "NV000123",
                         "ts": "2026-11-03T02:19:02.317Z", "id": "mock-log-0003"}])
    return _run(reconcile.execute(params, {"left": expected, "right": log}, CTX))


def test_s05_matches_within_the_time_window_from_the_limits_table():
    """#1850 (R-8/R-15): same step + employee AND |Δt| ≤ window ⇒ match; the window is the
    limits table's match_window_seconds (the step param is pinned to it — op params cannot
    read a table cell at install, so this test is the guard against drift)."""
    params = _bound_steps()["s05_compare"]["params"]
    window = _tables()["log_trace_limits"][0]["match_window_seconds"]
    assert params["time_window_seconds"] == window == 600
    assert params["time_fields"] == {"left": "ts", "right": "ts"}
    assert _bound_steps()["s05_compare"]["skill_ref"] == {"skill_id": "keyed_reconcile",
                                                           "version": "1.1.0"}
    inside = _compare("2026-11-03T09:10:00+07:00")  # 542 s before the log row
    assert inside["_match"].tolist() == ["match"]
    assert inside["_time_delta_seconds"].tolist() == [pytest.approx(542.317)]


def test_s05_outside_the_window_is_missing_on_both_sides():
    out = _compare("2026-11-03T09:00:00+07:00")  # 1142 s before: same key, outside 600 s
    assert sorted(out["_match"].tolist()) == ["missing_left", "missing_right"]
