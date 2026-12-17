"""Factory Stage 3 W2 "Điều tra đơn hàng & thanh toán" — the finished pack (13 workflows).

Pinned (red when the property is broken):
  * the finished pack is the generator draft + the authoring overlay, merged by the ONE
    finish path, lints with 0 findings and differs from the draft ONLY in author data;
  * read-only investigation: every MCP tool is a READ except the templated Jira comment
    (L2); INC-14.1 2.0.0 only reads isPayment (no dry-run payment, #2171 — own file);
  * no comment carries the customer's phone; PL comes from the template (INC-07.1) or the
    AMS run input ``pl`` — never invented — and an absent PL skips the hand-back loudly;
  * INC-10.1 / INC-15.x stay ``tested`` (Promotion lookup by SĐT has no definition yet);
  * INC-15.1 (spec ams-inc-15-1-aegis) reads four Long Châu aegis servers with the runner's
    token, concludes once and hands every conclusion to WF-W1-02 with the run's images, except
    the missing-info one (Bước 8), which goes to WF-W1-04 (#2260);
  * INC-08.1 (spec ams-inc-08-1-aegis) is FPTShop only and reads ONE aegis server,
    ict-order-read, with the requester's token; payments[] is folded by rule_check_summary,
    laid out as the payment table + one-row totals, reconciled OMS <-> gateway and concluded
    by rule_table_decision (ONE conclusion, the mismatch first — OQ-10); no order / no
    payment skips every later step and degrades the run with the reason, no omsPayments
    skips the reconcile and the conclusion with its own reason;
  * PG: installs per workflow tenant as ``tested``; publish refuses until bound, then
    publishes.
"""
from __future__ import annotations

import itertools
import json
import sys

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compiled_definition, install_libraries, publish,
    seed_cli, set_header_names, workflow_row,
)
from services.tests._dwf_finish_support import (block_step_ids, finished_text, omitted_steps,
                                                without_block_steps, without_notice_gates)

PACK_ID = "ams-w2-order-payment-investigation"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
OVERLAY = PACKS / "authoring" / PACK_FILE
TEMPLATES = ROOT.parents[1] / "tmp"  # the use-case workbooks live outside the repo (B's files)
#: ``title``: an author may reword a stale template cell (INC-08.1 "RSA Thuốc" → "RSA ICT")
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each",
               "title", "skill_ref"}
#: S3i-gen: the phone lookup (mcp_promotion_find_vouchers_by_phone) closed the last gap.
# #2253: INC-20.1 merged into INC-03.1 (AMS 2026-11-17) — kept as evidence, never re-published
TESTED: set[str] = {"wf_ams_inc_20_1"}
COMMENT = ("jira-confluence", "jira_add_comment")
LIBRARIES = ("library-rsa", "library-ict-sales", "library-promotion", "library-ptt-notify",
             "library-outbound-fsell",
             "library-jira-confluence", "library-rules", "library-table", "library-reconcile",
             "library-workflow", "library-report", "library-lc")

#: spec ams-inc-08-1-aegis: the aegis server INC-08.1 reads with the REQUESTER's token
INC08 = "wf_ams_inc_08_1"
INC08_SERVER, INC08_TOOL = "ict-order-read", "getOrderByOrderCode"
#: v1.7.0 (R-15, AD-53…AD-57): the read runs once per order code (for_each); the fold gathers
#: every order (read or not, with its reason); the payments / OMS records become tables with
#: the order code, are totalled and reconciled per order, and give one facts row per order
INC08_ORDER, INC08_FOLD = "s01a_get_order_by_order_code", "s01b_order_list"
INC08_PAYMENTS, INC08_ROWS, INC08_TABLE, INC08_TOTALS = (
    "s01d_payments", "s01e_payment_rows", "s01f_payment_table", "s01g_payment_totals")
INC08_GATEWAY = "s01h_gateway_rows"
INC08_RECONCILE, INC08_STATE, INC08_MISMATCH = ("s01k_oms_reconcile", "s01l_reconcile_state",
                                                "s01m_reconcile_summary")
INC08_FACTS = "s01p_order_facts"
#: after the conclusions: the PL + team + priority lookup, the worst order first, the note
#: lines, the evidence image, ONE hand-off (AD-56, AD-57)
INC08_LOOKUP, INC08_TOP = "s03b_conclusion", "s03c_conclusion_order"
INC08_EVIDENCE, INC08_HANDOFF = "s03f_evidence", "s03h_handoff"
#: #2024 (AD-68): the conclusion table the run page and the chat show — declared columns only
INC08_RESULT = "s03g_result"
INC08_STEPS = (INC08_ORDER, INC08_FOLD, "s01c_order_rows", INC08_PAYMENTS, INC08_ROWS,
               INC08_TABLE, INC08_TOTALS, INC08_GATEWAY, "s01i_oms_rows", "s01j_oms_columns",
               INC08_RECONCILE, INC08_STATE, INC08_MISMATCH, "s01n_order_totals",
               "s01o_order_reconcile", INC08_FACTS, "s03a_detect", INC08_LOOKUP, INC08_TOP,
               "s03d_order_lines", "s03e_ticket_text", INC08_EVIDENCE, INC08_RESULT, INC08_HANDOFF)
#: entry check (require an image/clip, v1.6.0): read the ticket with the runner's PAT, derive
#: has_media; then (v1.7.0) the order codes of the run; no comment, no write of any kind
INC08_ENTRY = ("s00a_jira_get_issue", "s00b_media_check", "s00c_order_codes")
#: spec ams-sr-02-1-aegis R-10: SR-02.1 adds two reads on the same aegis server
SR021, SR021_READS, SR231, SR232, SR233, SR222, SR131 = "wf_ams_sr_02_1", ("getOrderCheckSnapshot",), "wf_ams_sr_23_1", "wf_ams_sr_23_2", "wf_ams_sr_23_3", "wf_ams_sr_22_2", "wf_ams_sr_13_1"  # SR131: #2172, a fragment replacing its draft
#: no owner credential gates publish (aegis user token: INC-08.1 R-4, SR-02.1 R-12)
USER_TOKEN_ONLY = {INC08, SR021, "wf_ams_inc_21_1"}
#: spec ams-inc-15-1-aegis (#2032): INC-15.1 reads these Long Châu aegis servers (one tool each)
INC15, INC031, INC21 = "wf_ams_inc_15_1", "wf_ams_inc_03_1", "wf_ams_inc_21_1"
INC15_SERVERS = {"lc-rsa-order-read": "getOrderHistory", "lc-voucher-read": "getVoucherBySeriesCode",
                 "lc-rsa-order-customer-read": "getOrderCustomer",
                 "lc-loyalty-point-read": "getPointTransactionsByPhone"}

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
    pack, authored = _pack(), json.loads(OVERLAY.read_text(encoding="utf-8"))["workflows"]
    assert [w["id"] for w in pack["workflows"]] == [w["id"] for w in draft["workflows"] if w["id"] != SR131] + [SR231, SR232, SR233, SR222, "wf_ams_sr_22_1", "wf_ams_inc_19_1", "wf_ams_inc_13_1", SR131, "wf_ams_sr_24_1", "wf_ams_inc_06_1", "wf_ams_sr_02_1_vac", "wf_ams_sr_02_2_vac", "wf_ams_inc_24_1", "wf_ams_sr_20_1", "wf_ams_inc_26_1"]  # SR-20.1: #2756; INC-26.01: #2681
    for wf in [w for w in pack["workflows"] if w["id"] in {d["id"] for d in draft["workflows"]} - {SR131}]:  # #2753 (was [:-10]); the others are (+ INC-06.1 #2025) the SR-23.1 / SR-23.2 / SR-23.3 / SR-22.2 / SR-22.1 (#2132) / INC-19.1 (#2219) / INC-13.1 (#2293) / SR-24.01 (#2205) / SR-13.1 (#2172, replaces its draft: overlay `deploy: false`) fragments: no draft
        src = _wf(draft, wf["id"])
        # ``version`` is authored since S3i-gen; ``name`` may be (#2057: 'INC-15.1 - …')
        for key in ("name", "source_ref", "triggers", "description"):
            assert wf[key] == authored.get(wf["id"], {}).get(key, src[key]), (wf["id"], key)
        got = without_block_steps(without_notice_gates(wf["definition"]["steps"]))  # #2275
        dropped = omitted_steps(PACK_ID).get(wf["id"], set())  # the author's `omit: true`
        gen = [s for s in src["definition"]["steps"] if s["id"] not in dropped]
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
    # HO-shared, per-workflow scope (G-c); spec ams-sr-02-1-aegis AD-5 / AD-4 / OQ-6: the
    # author scopes SR-02.1 to fptshop and gives fptshop its data (retention; 1.3.0 no flag)
    authored = {**draft["deployment"], "workflow_tenants": {
        **draft["deployment"]["workflow_tenants"], SR021: ["fptshop"], SR231: ["fptshop"], SR232: ["fptshop"], SR233: ["fptshop"], SR222: ["long_chau"],
        "wf_ams_sr_22_1": ["long_chau"], "wf_ams_inc_19_1": ["long_chau"], "wf_ams_inc_13_1": ["long_chau"], "wf_ams_sr_24_1": ["long_chau"], "wf_ams_inc_06_1": ["long_chau"], "wf_ams_sr_02_1_vac": ["long_chau"], "wf_ams_sr_02_2_vac": ["long_chau"], "wf_ams_inc_24_1": ["long_chau"], "wf_ams_sr_20_1": ["fptshop"], "wf_ams_inc_26_1": ["long_chau"]},  # #2132, #2219, #2293, #2205, #2025; #2753: later fragments (SR-20.1: #2756)
        # #2132 Log Center 7 days (SR-22.1); #2420 aegis image shrink limits (jira_get_attachment)
        "tenant_params": {t: {"image_max_bytes": "300000", "image_max_px": "1600",
                              "sr021_log_retention_days": "7", **({"sr2401_fallback_assignee": "105671"} if t == "long_chau" else {})} for t in ("fptshop", "long_chau")}}  # #2377
    assert pack["deployment"] == authored


def test_status_published_except_the_promotion_phone_lookup_gap():
    pack = _pack()
    assert {w["id"] for w in pack["workflows"] if w["status"] == "tested"} == TESTED
    assert {w["status"] for w in pack["workflows"] if w["id"] not in TESTED} == {"published"}
    # S3i-gen: the phone lookups use the reviewed by-phone definition (binding `definitions`)
    # INC-15.1 / INC-15.2 (aegis) read the order's serial / loyalty exchange instead (#2055)
    refs = [s["skill_ref"]["skill_id"] for s in _wf(pack, "wf_ams_inc_10_1")["definition"]["steps"]
            if "voucher" in s["id"]]
    assert refs and set(refs) == {"mcp_promotion_find_vouchers_by_phone"}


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
    for wf in [w for w in pack["workflows"] if w["id"] not in (INC031, "wf_ams_inc_03_2", INC21, "wf_ams_sr_22_3", SR231, SR232, "wf_ams_inc_11_1", SR233, SR222, "wf_ams_sr_02_1_vac", "wf_ams_sr_22_1", "wf_ams_inc_14_1", "wf_ams_inc_13_1", SR131, "wf_ams_sr_24_1", "wf_ams_inc_06_1", "wf_ams_sr_02_2_vac", "wf_ams_inc_24_1", "wf_ams_sr_20_1", "wf_ams_inc_26_1")]:  # own files (INC-26.01: #2681, steps of SR-13.1) (SR-22.1: #2132; INC-14.1: #2171; INC-13.1: #2293; SR-13.1: #2172, PL from the table)
        hand = next(s for s in wf["definition"]["steps"] if s["id"].endswith("_handoff")
                    and s["id"][:3] != "ib_" and "wf_ams_w1_02" in s["params"]["allowed_targets"])
        pl = hand["params"]["handoff_inputs"]["pl"]
        if wf["id"] in ("wf_ams_inc_07_1", "wf_ams_inc_19_1"):  # 2.0.0 (#2177 / #2219): PL from the table, ranked per ticket
            assert pl == "${s03c_ticket_text.rows_derived.0.handoff_pl?}"
            assert hand["guard"] == "s00b_ticket_facts.rows_derived.0.has_monitor == 1"
            assert not hand.get("degrade_when_skipped")  # every conclusion hands over to W1-02
            continue
        elif wf["id"] in (INC15, "wf_ams_inc_15_2"):  # R-8: every conclusion hands over; PL: table
            text = "${s04d_ticket_text.rows_derived.0.handoff_pl?}"
            guard = "s04b_conclusion.rows_mapped.0.check_id" + (
                " and s04d_ticket_text.rows_derived.0.route == 'w1_02'" if wf["id"] == INC15 else "")
            assert pl == text and hand["guard"] == guard
            assert hand["params"]["handoff_inputs"]["assignee"] == \
                "${s04d_ticket_text.rows_derived.0.handoff_assignee?}"
            assert not hand.get("degrade_when_skipped")  # it runs on every conclusion
            continue
        elif wf["id"] == INC08:  # draft 5 (R-10): the table's PL by conclusion, AMS may override
            # v1.7.0 (AD-56): the worst order's row; a matched row carries its conclusion
            assert pl == f"${{pl || {INC08_TOP}.rows_sorted.0.pl}}"
            assert hand["guard"] == (f"{INC08_TOP}.rows_sorted.0.check_id and (pl or "
                                     f"{INC08_TOP}.rows_sorted.0.conclusion)")
        else:
            assert pl == "${pl}" and hand["guard"].startswith("pl"), wf["id"]
            decl = next(i for i in wf["definition"]["inputs"] if i["name"] == "pl")
            assert decl["required"] is False
        assert hand["degrade_when_skipped"]["reason"], wf["id"]
    table = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
    assert table["version"] == "1.59.0"  # 1.51.0: ci (#2774); 1.50.0: + SR-20.1 FADS all_passed → ICT5 · FADS-3347 (#2756); 1.27.0: INC-03.x epic TADS-18205 (#2383); 1.26.0: ci (#2395); 1.25.0: + column epic (#2334); 1.24.0: + INC-06.1 rsa_shipment_mismatch / shipment_missing (#2025); 1.23.0: + SR-24.01 (#2205; ci has 1.22.0); 1.22.0: + SR-13.1 not_sent → PL2.3 · VietHQ3 for TADS and VADS (#2172); 1.21.0: + INC-13.1 ready / data_mismatch → payment · PayNT, missing_fields → Monitor (#2293); 1.20.0: + INC-19.1 no_refund_line → PL1.1 · payment · PayNT (#2219); 1.19.0: + INC-14.1 paid → PL1.1 · payment · PayNT (#2171); 1.18.0: INC-15.1 / INC-15.2 team loyalty (#2138); 1.17.0: + SR-22.1 order_read → PL1.1 (#2132); 1.16.0: + SR-22.2 → PL1.1 (#2090); 1.15.0: + SR-23.1 order_read → ICT1 (#2126); …1.10.0 INC-15.2 (#2055); 1.11.0 SR-22.3 R-12 (#2108); 1.12.0 SR-23.3 (#2085); 1.13.0: + einvoice_not_compared, einvoice_issued_unchecked (review F-3 / F-4); 1.14.0: INC-21.1 not_in_boom_data / price_not_positive → PL Data, no team (#2120)
    assert {r["conclusion"]: r["priority"] for r in table["rows"] if r["use_case"] == "INC-08.1"} == {
        "oms_gateway_mismatch": 1, "not_paid": 2, "partly_paid": 3, "paid": 4}
    assert all(r["priority"] is None for r in table["rows"] if r["use_case"] not in ("INC-08.1", "INC-21.1", "INC-11.1", "SR-02.1-VAC", "SR-02.2-VAC"))  # INC-11.1 (#2091) / SR-02.x-VAC (#2087, #2558): own files
    own = ("INC-03.1", "INC-03.2", "INC-06.1", "INC-11.1", "INC-13.1", "INC-14.1", "INC-19.1", "INC-21.1", "INC-24.1", "SR-02.1-VAC", "SR-02.2-VAC", "SR-13.1", "SR-20.1", "SR-22.1", "SR-22.2", "SR-22.3", "SR-23.1", "SR-23.2", "SR-23.3", "SR-24.01", "INC-26.01")  # INC-26.01: own rows in test_ams_2681 / dòng riêng ghim ở test_ams_2681
    assert {(r["use_case"], r["pl"], r["team"]) for r in table["rows"] if r["use_case"] not in own} == {
        ("INC-07.1", "PL1", ""), ("INC-07.1", "PL2.2", ""), ("INC-08.1", "ICT1", "ict"), ("INC-08.1", "ICT1", "payment"),
        ("INC-15.1", "PL2.2", "loyalty"), ("INC-15.2", "PL2.2", "loyalty")}  # own files pin theirs (SR-22.1: #2132; SR-13.1: #2172, test_ams_2172_sr131_pack.py); #2138 Loyalty SM
    assert {(r["use_case"], r["project"], r["conclusion"], r["assignee"]) for r in table["rows"] if r["assignee"]} == {("SR-13.1", "TADS", "not_sent", "VietHQ3"), ("SR-13.1", "VADS", "not_sent", "VietHQ3"),
        ("SR-13.1", "TADS", "noti_not_received", "VietHQ3"), ("SR-13.1", "VADS", "noti_not_received", "VietHQ3"), ("SR-24.01", "TADS", "orphan_book", "105671")} | {("INC-26.01", "TADS", "notify_sent", "67442"), ("INC-26.01", "TADS", "notify_not_sent", "67442"), ("INC-26.01", "TADS", "noti_not_received", "67442")}  # #2681 Notify (ThoaNTT), noti cũng về Notify;  # SR-24.01 1.6.1: orphan_book gán thẳng 105671 (chuongnv16); #2377: read_failed no longer carries the developer (W1-04 → Monitor); #2068: an assignee must exist on Jira (CuongVD14 không có); #2172: VietHQ3 is in ams_assignee_by_pl (TADS PL2.3), VADS alike (AMS sr-13.1-Q-2b)
    assert {r["conclusion"]: r["team"] for r in table["rows"] if r["use_case"] == "INC-08.1"} == {
        "paid": "ict", "oms_gateway_mismatch": "ict", "partly_paid": "payment", "not_paid": "payment"}
    assert all(r["project"] == "FADS" and r["in_masterdata"] and r["labels"] == [] for r in table["rows"] if r["use_case"] == "INC-08.1")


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
    assert INC08_TOOL in s["allow_tools"]  # + SR-02.1's reads on the same server (SR021_READS)
    assert sorted(s["allow_tools"]) == sorted({INC08_TOOL, *SR021_READS})
    assert {t["name"]: t["effects"] for t in load_fixture(INC08_SERVER)["tools"]} == \
        dict.fromkeys((INC08_TOOL, "getOrderCheckSnapshot", "getEInvoiceByOrderCode"), "read")
    assert "rsa-by-project" in servers
    steps = compiled_definition(pack, INC08)["steps"]
    calls = [st["inputs"] for st in steps if st.get("activity") == "mcp_call"]
    assert [(c["server"], c["tool"], c["compiled_effects"], c["arguments"]) for c in calls
            if c["server"] == INC08_SERVER] == \
        [(INC08_SERVER, INC08_TOOL, "read", {"orderCode": "${order.code}"})]
    # the entry check reads the ticket with the runner's PAT; INC-08.1 calls nothing that writes
    assert [(c["server"], c["tool"], c["compiled_effects"]) for c in calls
            if c["server"] != INC08_SERVER] == [("jira-requester-read", "jira_get_issue", "read")]
    assert {c["compiled_effects"] for c in calls} == {"read"}
    assert tuple(st["id"] for st in steps) == (*INC08_ENTRY, *INC08_STEPS)
    by_id = _steps(INC08)
    refs = {sid: (st["skill_ref"]["skill_id"], st["skill_ref"]["version"])
            for sid, st in by_id.items()}
    derive, unnest = ("column_derive", "1.0.1"), ("table_unnest", "1.0.0")
    assert refs == {
        "s00a_jira_get_issue": ("mcp_jira_requester_read_jira_get_issue", "1.0.1"),
        "s00b_media_check": derive, "s00c_order_codes": derive,
        INC08_ORDER: ("mcp_ict_order_read_get_order_by_order_code", "1.1.0"),  # omsPayments
        INC08_FOLD: derive, "s01c_order_rows": unnest, INC08_PAYMENTS: unnest,
        INC08_ROWS: derive, INC08_TABLE: ("template_columns_select", "1.0.1"),
        INC08_TOTALS: ("table_group_summary", "1.0.1"), INC08_GATEWAY: unnest,
        "s01i_oms_rows": unnest, "s01j_oms_columns": derive,
        INC08_RECONCILE: ("keyed_reconcile", "1.0.0"), INC08_STATE: derive,
        INC08_MISMATCH: ("table_group_summary", "1.0.1"),
        "s01n_order_totals": ("table_lookup", "1.0.0"),
        "s01o_order_reconcile": ("table_lookup", "1.0.0"), INC08_FACTS: derive,
        "s03a_detect": ("rule_table_decision", "1.1.0"), INC08_LOOKUP: ("table_lookup", "1.0.0"),
        INC08_TOP: ("table_sort", "1.0.1"), "s03d_order_lines": derive,
        "s03e_ticket_text": derive, INC08_EVIDENCE: ("table_evidence_image", "1.0.0"),
        INC08_RESULT: ("template_columns_select", "1.0.1"),
        INC08_HANDOFF: ("workflow_handoff", "1.3.0")}  # #2259: item_key + item_version + single_card
    # R-15 / AD-53: one read per code, at most 10, a failed read goes on; #2349: as the Monitor
    assert by_id[INC08_ORDER]["for_each"] == {
        "over": "${s00c_order_codes.rows_derived.0.lookup}", "as": "order",
        "actor_from": "${order.monitor_email}", "max_items": 10, "on_item_error": "continue"}
    assert by_id[INC08_FOLD]["inputs"]["rows"][0]["items"] == f"${{{INC08_ORDER}.items}}"
    assert by_id[INC08_ORDER]["title"].startswith("Tra RSA ICT:")
    assert "Thuốc" not in json.dumps(_wf(pack, INC08)["definition"], ensure_ascii=False)
    # #1818 F-1: result_steps display metadata changed the definition hash ⇒ new version.
    # #1825: issue_key / order_code carry a pattern (chat reads them from the turn) ⇒ 1.4.1;
    # #1832 R-21: the ticket envelope derives issue_key / project_key / issue_type ⇒ 1.4.2.
    # #1888 draft 5: PL + team from the table, amount_unknown, the evidence image ⇒ 1.5.0.
    # #1888 first CI run: the money sentence + readable wording ⇒ 1.5.1.
    # entry check (the ticket needs an image/clip before any RSA call) ⇒ 1.6.0.
    # requester_read get_issue 1.0.1 (#1966) ⇒ 1.6.1; every order code of the ticket ⇒ 1.7.0.
    assert _wf(pack, INC08)["version"] == "1.11.1"  # #2361: lean evidence image (title / 5 columns / footer, reasons without system names); #2349: ict-order-read as the ticket Monitor (item_actor_sso); #2334: reply_result / reply_cause / epic → W1-02; #2259: keyed single_card hand-off; #2024: result table step (AD-68)  # #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)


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


#: the tool answer → (is the order read, the ONE reason it is not)
_NO_ORDER, _NO_PAYMENT = "Không tìm thấy đơn", "chưa có giao dịch thanh toán"


def _fold(*answers, codes=None) -> dict:
    """The fold's one row (s01b_order_list) on the read results ``answers`` (None = failed)."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    codes = codes or [f"ICT-{i}" for i in range(1, len(answers) + 1)]
    report = [{"index": i, "status": "failed" if a is None else "succeeded",
               **({"error": "McpCallError: hỏng"} if a is None else {})}
              for i, a in enumerate(answers)]
    rows = pd.DataFrame([{"codes": codes, "items": list(answers), "report": report,
                          "use_case": "INC-08.1", "project": "FADS"}])
    out = asyncio.run(derive_column.execute(_steps(INC08)[INC08_FOLD]["params"], rows,
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


@pytest.mark.parametrize(("order", "read", "reason"), [
    ({}, False, _NO_ORDER),                                            # aegis: no order
    ({"orderCode": None}, False, _NO_ORDER),
    ({"orderCode": ""}, False, _NO_ORDER),                             # empty code
    ({"orderCode": None, "payments": [{"isPayment": True}]}, False, _NO_ORDER),
    ({"orderCode": "ICT-1"}, False, _NO_PAYMENT),                      # payments key absent
    ({"orderCode": "ICT-1", "payments": None}, False, _NO_PAYMENT),
    ({"orderCode": "ICT-1", "payments": []}, False, _NO_PAYMENT),
    (None, False, "Chưa tra được đơn ICT-1 trên RSA ICT (McpCallError: hỏng)"),  # the read failed
    ({"orderCode": "ICT-1", "payments": [{"isPayment": False}]}, True, None),
])
def test_inc08_no_step_reads_an_empty_order_or_no_payment(order, read, reason):
    """R-3 / R-15: the fold reads an order only with its code AND a payment; otherwise the
    order is "chưa tra được" with exactly ONE reason, contributes no payment row, and — the
    only order of the run — the payment step is skipped with that reason (no conclusion
    invented), the hand-off then reads a missing row and says nothing more."""
    from services.runtime.specs.guard import eval_guard_strict

    row = _fold(order)
    (o,) = row["orders"]
    assert o["resolved"] == (1 if read else 0) and row["resolved_count"] == o["resolved"]
    assert bool(row["pay_rows"]) is read
    if read:
        assert o["unresolved_reason"] is None
        return
    assert reason in o["unresolved_reason"] and row["unresolved_text"] == o["unresolved_reason"]
    by_id = {s["id"]: s for s in compiled_definition(_pack(), INC08)["steps"]}
    vars_ = {"pl": None, INC08_FOLD: {"rows_derived": [row]},
             "s00b_media_check": {"rows_derived": [{"has_media": True}]},
             "s00c_order_codes": {"rows_derived": [{"run_count": 1, "has_monitor": 1}]}}
    step = by_id[INC08_PAYMENTS]
    assert not eval_guard_strict(step["guard"], vars_, raise_with=RuntimeError)
    declared = step["degrade_when_skipped"]
    assert not eval_guard_strict(declared["unless"], vars_, raise_with=RuntimeError)
    said = [c["reason"] for c in declared["cases"]
            if eval_guard_strict(c["when"], vars_, raise_with=RuntimeError)]
    assert said == ["${" + INC08_FOLD + ".rows_derived.0.unresolved_text}"]
    for later in INC08_STEPS[3:]:  # each later step reads a missing output ⇒ skipped
        assert not eval_guard_strict(by_id[later]["guard"], vars_, raise_with=RuntimeError), later
        vars_[later] = {"skipped": True}
    assert eval_guard_strict(by_id[INC08_HANDOFF]["degrade_when_skipped"]["unless"], vars_,
                             raise_with=RuntimeError)  # the PL sentence is NOT said too


def test_inc08_without_oms_data_skips_only_the_reconcile_and_still_concludes():
    """R-9 / OQ-10 (review P1): omsPayments ABSENT or null on every order ⇒ the reconcile
    steps are skipped with ONE degrade reason naming the orders (resolvable: AMS reconciles
    OMS by hand) while the conclusion still runs on isPayment. An EMPTY omsPayments is OMS
    data — it is reconciled (every gateway code only on one side)."""
    from services.runtime.specs.guard import eval_guard_strict

    by_id = {s["id"]: s for s in compiled_definition(_pack(), INC08)["steps"]}
    order = {"orderCode": "ICT-1", "payments": [{"paymentCode": "P1", "isPayment": True}]}

    def ev(expr, vars_):
        return eval_guard_strict(expr, vars_, raise_with=RuntimeError)

    gateway = by_id[INC08_GATEWAY]
    for oms in ({}, {"omsPayments": None}):
        row = _fold({**order, **oms})
        assert (row["oms_count"], row["no_oms_text"], row["gw_rows"]) == (0, "ICT-1", [])
        vars_ = {INC08_FOLD: {"rows_derived": [row]},
                 "s00b_media_check": {"rows_derived": [{"has_media": True}]},
                 "s00c_order_codes": {"rows_derived": [{"run_count": 1, "has_monitor": 1}]}}
        assert not ev(gateway["guard"], vars_), oms
        declared = gateway["degrade_when_skipped"]
        assert not ev(declared["unless"], vars_)  # its reason IS said
        (case,) = declared["cases"]
        assert ev(case["when"], vars_) and case["reason"].startswith(
            "Chưa có dữ liệu ghi nhận OMS từ RSA ICT — chưa đối chiếu")
        for later in ("s01i_oms_rows", "s01j_oms_columns", INC08_RECONCILE, INC08_STATE,
                      INC08_MISMATCH, "s01o_order_reconcile"):
            assert not ev(by_id[later]["guard"], vars_), later
        assert ev(by_id["s03a_detect"]["guard"], vars_)  # the conclusion still runs
    for oms in ([], [{"paymentCode": "P1", "total": 1}]):
        row = _fold({**order, "omsPayments": oms})
        assert row["oms_count"] == 1 and len(row["gw_rows"]) == 1, oms


def _rows(table) -> list[dict]:
    return list(table["records"]) if isinstance(table, dict) else list(table)


def _fires(rules: list[dict], fact: dict) -> list[str]:
    import pandas as pd

    from services.runtime.operations._conditions_vectorised import conditions_mask

    frame = pd.DataFrame([fact])
    return [r["id"] for r in rules
            if bool(conditions_mask(frame, r["conditions"], r.get("match") or "all").iloc[0])]


def test_inc08_concludes_exactly_once_and_the_oms_mismatch_first():
    """OQ-10: ``oms_gateway_mismatch`` has precedence over paid / partly_paid / not_paid,
    only when OMS was reconciled (``oms_checked`` = codes reconciled > 0). Each isPayment
    conclusion has three exclusive rows — reconciled and clean, reconciled with an amount
    missing on one side (R-11: concludes from isPayment and says so), or not reconciled
    (``oms_checked == 0``, mismatch facts null) — so EVERY fact row gets exactly ONE
    conclusion (the detect op would otherwise join two ids into one "a; b" cell)."""
    import itertools

    rules = _steps(INC08)["s03a_detect"]["params"]["rules"]
    assert [r["id"] for r in rules] == ["order_unresolved", "oms_gateway_mismatch",
                                        *["paid"] * 3, *["partly_paid"] * 3, *["not_paid"] * 3]
    # R-15: an order not read has null facts — only order_unresolved fires on it
    assert _fires(rules, {"resolved": 0, "payments": None, "paid": None, "unpaid": None,
                          "oms_checked": None, "mismatch": None,
                          "amount_unknown": None}) == ["order_unresolved"]
    for payments, paid, checked, mismatch, unknown in itertools.product(
            (1, 2, 3), (0, 1, 2, 3), (0, 1, 2), (None, 0, 1, 2), (None, 0, 1, 2)):
        if paid > payments or (checked == 0) != (mismatch is None) \
                or (checked == 0) != (unknown is None):
            continue
        fact = {"resolved": 1, "payments": payments, "paid": paid, "unpaid": payments - paid,
                "oms_checked": checked, "mismatch": mismatch, "amount_unknown": unknown}
        got = _fires(rules, fact)
        want = ("oms_gateway_mismatch" if mismatch else "paid" if paid == payments
                else "not_paid" if paid == 0 else "partly_paid")
        assert got == [want], (fact, got)
        if not checked:
            reason = next(r["reason"] for r in rules if r["id"] == want
                          and r["conditions"][-1]["column"] == "oms_checked")
            assert "chưa đối chiếu giữa các nguồn" in reason  # #2361: no system name in a reason
    # R-10: PL is the table's now — no reason may still send AMS to conclude it
    assert not any("AMS kết luận PL" in r["reason"] or "template chưa nêu" in r["reason"]
                   for r in rules)


def test_inc08_paid_amount_keeps_an_unknown_remaining_null():
    """AD-18: paid = total − remainingAmount WITHOUT num() — a null remainingAmount gives a
    null paid amount (shown "chưa có"), never the whole amount; the totals count those rows
    instead of reading them as 0 owing."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    step = _steps(INC08)[INC08_ROWS]
    exprs = {d["as"]: d["expr"] for d in step["params"]["derivations"]}
    assert exprs["paid_amount"] == "total - remainingAmount"
    assert not any("num(" in e for e in exprs.values())
    rows = pd.DataFrame([{"paymentCode": "A", "isPayment": False, "total": 1290000,
                          "remainingAmount": None, "methods": []},
                         {"paymentCode": "B", "isPayment": True, "total": 500000,
                          "remainingAmount": 0, "methods": None}])
    out = asyncio.run(derive_column.execute(step["params"], rows,
                                            OpContext(expr=ExprEngine())))
    paid = out["paid_amount"].tolist()
    assert pd.isna(paid[0]) and paid[1] == 500000  # null (NaN in a number column), never 1290000
    assert out["remaining_unknown"].tolist() == [1, 0]
    assert out["methods_text"].tolist() == ["", None]  # no method ≠ unknown methods
    aggs = {a["as"]: a for a in _steps(INC08)[INC08_TOTALS]["params"]["aggregations"]}
    assert aggs["Số mã chưa có số còn phải thu"] == {
        "field": "remaining_unknown", "func": "sum", "as": "Số mã chưa có số còn phải thu"}


def test_inc08_reconcile_counts_a_code_only_on_the_gateway_side():
    """R-9 "chỉ một bên": the mocks have a code only in OMS (0807); the other side — a
    gateway payment OMS never recorded — runs here on the compiled reconcile + count steps
    (real interpreter), with an amount mismatch beside it."""
    from services.tests._golden_fake_engine import _interpret

    by_id = {s["id"]: s for s in compiled_definition(_pack(), INC08)["steps"]}
    left = [{"orderCode": "O", "paymentCode": "P1", "total": 100},
            {"orderCode": "O", "paymentCode": "P2", "total": 200},
            {"orderCode": "O", "paymentCode": "P3", "total": 300}]
    right = [{"orderCode": "O", "paymentCode": "P1", "total": 100},
             {"orderCode": "O", "paymentCode": "P3", "total": 290}]
    rec = _interpret(by_id[INC08_RECONCILE]["config"]["skill_spec"],
                     {"left": left, "right": right}, "run_t", INC08_RECONCILE)["reconciled"]
    assert {r["paymentCode"]: r["_match"] for r in rec} == {
        "P1": "match", "P2": "missing_right", "P3": "mismatch"}
    state = _interpret(by_id[INC08_STATE]["config"]["skill_spec"], {"rows": rec}, "run_t",
                       INC08_STATE)["rows_derived"]
    (summary,) = _rows(_interpret(by_id[INC08_MISMATCH]["config"]["skill_spec"],
                                  {"rows": state}, "run_t", INC08_MISMATCH)["summary"])
    assert summary == {"orderCode": "O", "n_checked_row": 3, "n_oms_mismatch_row": 2,
                       "n_amount_mismatch_row": 1, "n_amount_unknown_row": 0,
                       "n_oms_only_row": 0, "n_gateway_only_row": 1}


@pytest.mark.parametrize(("left", "right", "state", "unknown", "real"), [
    (None, 100, "amount_unknown", 1, 0),     # the gateway has no amount (order …592086099)
    (100, None, "amount_unknown", 1, 0),     # OMS has no amount
    (100, 90, "mismatch", 0, 1),             # both known and different: a real mismatch
    (0, 100, "mismatch", 0, 1),              # 0 is an amount, never "empty"
    (100, 100, "match", 0, 0),
])
def test_inc08_a_missing_amount_is_not_a_mismatch(left, right, state, unknown, real):
    """R-11 / AD-31: keyed_reconcile keeps its generic rule (null vs a number = ``mismatch``);
    the state step words that row ``amount_unknown`` and the count keeps it out of the
    mismatch rows. A real difference, including against 0, stays a mismatch."""
    from services.tests._golden_fake_engine import _interpret

    by_id = {s["id"]: s for s in compiled_definition(_pack(), INC08)["steps"]}
    rec = _interpret(by_id[INC08_RECONCILE]["config"]["skill_spec"],
                     {"left": [{"orderCode": "O", "paymentCode": "P", "total": left}],
                      "right": [{"orderCode": "O", "paymentCode": "P", "total": right}]},
                     "run_t",
                     INC08_RECONCILE)["reconciled"]
    assert rec[0]["_match"] == ("match" if state == "match" else "mismatch")
    rows = _interpret(by_id[INC08_STATE]["config"]["skill_spec"], {"rows": rec}, "run_t",
                      INC08_STATE)["rows_derived"]
    assert rows["records"][0]["_match"] == state
    (got,) = _rows(_interpret(by_id[INC08_MISMATCH]["config"]["skill_spec"], {"rows": rows},
                              "run_t", INC08_MISMATCH)["summary"])
    assert (got["n_amount_unknown_row"], got["n_oms_mismatch_row"],
            got["n_amount_mismatch_row"]) == (unknown, real, real)


def test_inc08_declares_its_result_tables():
    """T-15 / OQ-11: the run page shows the conclusion, the totals, the payment table and
    the reconcile — ids of THIS definition (pack_checks.check_result_steps)."""
    from services.runtime.workforce_seed.pack_checks import check_result_steps

    from services.runtime.run_result_tables import declared_result_entries

    definition = _wf(_pack(), INC08)["definition"]
    entries = {e.step_id: e.columns for e in declared_result_entries(definition)}
    assert list(entries) == [INC08_RESULT, INC08_TOTALS, INC08_TABLE, INC08_STATE]
    # F-4 / AD-26: each table declares its display order — conclusion + reason first, the
    # payment table + totals in their authored (template) order, the reconcile key first.
    assert entries[INC08_RESULT][:3] == ["orderCode", "check_id", "reason"]
    steps = {s["id"]: s for s in definition["steps"]}
    facts = {c["column"] for r in steps["s03a_detect"]["params"]["rules"] for c in r["conditions"]}
    assert facts - {"resolved"} <= set(entries[INC08_RESULT])
    assert entries[INC08_TABLE] == [c["as"] for c in steps[INC08_TABLE]["params"]["columns"]]
    assert entries[INC08_TOTALS] == ["orderCode"] + [
        a["as"] for a in steps[INC08_TOTALS]["params"]["aggregations"]
        if a["as"] not in ("Số mã chưa thu", "Số mã còn phải thu")]  # the conclusion shows those
    assert entries[INC08_STATE] == ["orderCode", "paymentCode", "total_left", "total_right",
                                    "_match"]
    # #1818 R-5 / OQ-1: the conclusion's chat headline + 8 key fields (in order) and the
    # labels a reader sees — every labelled column/value is one this table really has.
    meta = {e.step_id: e for e in declared_result_entries(definition)}
    head = meta[INC08_RESULT]
    assert head.headline == "reason"
    assert head.key_columns == ["orderCode", "order_status", "total_bill", "payments", "paid",
                                "paid_display", "owing_display", "mismatch"]
    assert set(head.labels) == set(entries[INC08_RESULT])
    assert head.labels["mismatch"] == "Lệch OMS"
    assert head.labels["amount_unknown"] == "Chưa có số tiền để đối chiếu"  # R-11
    assert head.value_labels == {"check_id": {
        "paid": "Đã thu đủ", "partly_paid": "Thu một phần", "not_paid": "Chưa thu",
        "oms_gateway_mismatch": "Lệch ghi nhận thanh toán", "order_unresolved": "Chưa tra được"}}
    rec = meta[INC08_STATE]
    assert set(rec.labels) == set(entries[INC08_STATE])
    assert rec.value_labels["_match"] == {
        "match": "Khớp", "mismatch": "Lệch số tiền", "missing_left": "Chỉ có ở OMS",
        "missing_right": "Chỉ có ở cổng thanh toán",
        "amount_unknown": "Chưa có số tiền để đối chiếu"}
    assert rec.headline is None and rec.key_columns is None
    assert meta[INC08_TABLE].labels is None
    assert meta[INC08_TOTALS].labels == {
        "orderCode": "Mã đơn", "Tổng đã thu": "Tổng đã thu (cộng các mã có số)",
        "Tổng còn thiếu": "Tổng còn thiếu (cộng các mã có số)"}
    check_result_steps(definition)
    with pytest.raises(ValueError, match="does not have"):
        check_result_steps({**definition, "steps": [s for s in definition["steps"]
                                                   if s["id"] != INC08_STATE]})


# ── INC-15.1 on aegis (spec ams-inc-15-1-aegis R-1…R-8, #2032) ─────────────────


def test_inc15_reads_four_lc_aegis_servers_as_the_monitor():
    """R-1…R-4/R-6/R-22: Long Châu only; ticket via owner; aegis server default stays the
    runner's token, INC-15.1 overrides it to the Monitor's session (#2065, its own test)."""
    from services.runtime.workforce_seed import pack_v2

    pack, wf = _pack(), _wf(_pack(), INC15)
    assert pack_v2.workflow_scope(pack, INC15) == ["long_chau"] and wf["version"] == "1.11.8"  # #3246: monitor_seen; #2259: 1.8.1 (single_card); #2275: 1.9.0; #2287: 1.10.1; #2297: 1.11.0; #2332: 1.11.1 (fields_plan@1.1.0); #2333: 1.11.2 (required_check@1.1.0)  # #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    for key, tool in INC15_SERVERS.items():
        s = servers[key]
        assert (s["transport"], s["token_strategy"], s["delegation_level"]) == \
            ("aegis", "user", "L0"), key
        assert s["allow_tools"] == [tool], key
        assert s["base_url"] == f"http://mcp-mock-{key}.agentos.svc.cluster.local:8000/mcp/{key}"
    calls = {(s["inputs"]["server"], s["inputs"]["tool"])
             for s in compiled_definition(pack, INC15)["steps"] if s.get("activity") == "mcp_call"}
    assert calls == {*INC15_SERVERS.items(), ("jira", "jira_get_issue"), ("jira", "jira_get_user_access")}  # R-22, #2218 Monitor email
    assert servers["jira"]["token_strategy"] == "skill_owner_secret"  # like SR-10.1, not runner
    steps = _steps(INC15)
    assert list(steps) == [
        "s00a_jira_get_issue", "s00m_monitor_email", "s00n_order_codes", "s00b_ticket_facts",
        *block_step_ids("ams_ticket_intake"), "s00c_requester_info",
        "s01a_get_order_history", "s01b_order_list", "s01b_order_facts", "s01c_order_plan",
        "s02a_get_voucher_by_series_code", "s02b_voucher_rows", "s02c_voucher_evidence",
        "s03a_get_order_customer", "s03b_ledger_items", "s03b_get_point_transactions_by_phone",
        "s03c_orders", "s03c_points_ledger", "s03d_points_marks", "s03e_orders", "s03e_points_rows",
        "s03f_points_sorted", "s03g_points_window", "s03h_points_stt", "s04a_facts", "s04a_detect",
        "s04b_conclusion", "s04c_points_evidence", "s04d_order_text", "s04d_ticket_text",
        "s04e_handoff", "s04f_handoff"]  # s04f (→ W1-04): the comment-only conclusions (#2260 R-25, #2297); Draft 4.1: window + images
    assert steps["s04c_points_evidence"]["skill_ref"]["version"] == "1.2.0"  # decision: FULL ledger; #2297 one image per order
    assert steps["s03c_orders"]["inputs"]["rows"][0]["reads"].startswith("${s03b_get_point")
    assert steps["s03e_points_rows"]["inputs"]["rows"] == "${s03e_orders.rows_derived.0.orders}"
    assert steps["s02a_get_voucher_by_series_code"]["for_each"]["on_item_error"] == "continue"
    assert steps["s03a_get_order_customer"]["guard"].endswith("and not customer_phone")
    assert steps["s03a_get_order_customer"]["for_each"]["max_items"] == 5   # #2297: one read per order
    assert steps["s03b_get_point_transactions_by_phone"]["params"]["max_result_count"] == 1000
    required = {i["name"] for i in wf["definition"]["inputs"] if i.get("required")}
    assert {"issue_key", "monitor"} <= required and not {"order_code", "customer_phone"} & required
    assert "omit" not in json.dumps(wf)
    w1_04 = [sid for sid, s in steps.items() if "wf_ams_w1_04" in json.dumps(s)]
    assert w1_04 == ["s04f_handoff"]  # #2260: the one W1-04 hand-off (#2297: every comment-only conclusion)


def test_inc15_concludes_exactly_once_on_every_reachable_fact_row():
    rules = _steps(INC15)["s04a_detect"]["params"]["rules"]
    seen = set()
    for found, cancelled, voucher, read, refunded, short in itertools.product((0, 1), repeat=6):
        if (read and not (found and cancelled and voucher)) or (not read and (refunded or short)):
            continue  # the ledger is read only for a cancelled order with a voucher line
        fact = {"order_found": found, "cancelled": cancelled, "voucher_line": voucher,
                "points_read": read, "refunded": refunded, "history_short": short, "requester_ok": 1}
        if not found:
            fact.update(cancelled=0, voucher_line=0)
        fired = _fires(rules, fact)
        assert len(fired) == 1, (fact, fired)
        seen.update(fired)
    assert seen == {r["id"] for r in rules} - {"missing_requester_info"}  # #2150: its own file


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

    install_libraries(tuple(sorted(p.stem for p in PACKS.glob("library-*.json"))))  # W1 too (#2753)
    pack = _pack()
    owner = pack["worker"]["owner_sub"]
    assert seed_cli(["--pack", "ams-w1-ticket-coordination"]) == 0
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path
    servers = [s["server_key"] for s in pack["mcp_servers"]]
    for tenant in pack["deployment"]["tenants"]:
        set_header_names(pg_conn, tenant, servers)
    published = 0
    for wf in pack["workflows"]:
        for tenant in pack_v2.workflow_scope(pack, wf["id"]):
            wf_id = pack_v2.instance_id(wf["id"], tenant, True)
            if workflow_row(pg_conn, wf_id)["status"] == "published":  # nothing to bind: the install publishes it
                assert wf["status"] == "published", wf_id
                published += 1
                continue
            assert workflow_row(pg_conn, wf_id)["status"] == "tested", wf_id
            if wf["status"] != "published":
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
    assert published == sum(len(pack_v2.workflow_scope(pack, w["id"])) for w in pack["workflows"] if w["status"] == "published")  # #2753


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
