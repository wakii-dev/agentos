"""#2190 — handoff per item version + RSA 403 = order not found (specs ams-inc-03-1-aegis
R-19 / R-20, ams-inc-03-2-aegis R-15 / R-16; B approve 2026-11-17; CI cases TADS-67103,
TADS-67107).

Offline, no DB (the runtime rule of ``live_handoff`` is pinned on PG in
``test_dwf_handoff.py``). Here: the shipped library + pack carry the version to the handoff
step, and the pack routes RSA's own 403 as "không tìm thấy đơn" to the requester.

Red when reverted: skill 1.2.0 without ``item_version`` (the compile tests), W1-01
``s07c_action`` back on 1.1.0 / without ``item_version``, ``s03b`` back on the #2158 rule
(``test_ams_2158…`` pins the order classification; here the ticket routing and sentences).
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    PACKS,
    RSA_403,
    W1,
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _derive,
    _facts,
    _guard,
    _load,
    _orders,
    _steps,
    _ticket_text,
)
from services.tests.test_s3_w2_pack import _fires

LIBRARY = PACKS / "library-workflow.json"
VERSION_EXPR = "${s03v_requester_version.rows_derived.0.version || ticket.updated || s01a_jira_get_issue.updated || ''}"
NOT_FOUND_TEXT = "không tìm thấy đơn trên RSA Long Châu (đơn không tồn tại hoặc khách đã ẩn đơn)"


# ── R-19: the version travels through the library skill to the handoff step ─────────────

def _skill(version: str) -> dict:
    return next(e for e in _load(LIBRARY)["skills"]
                if e["skill_id"] == "workflow_handoff" and e["version"] == version)


def _compile(spec: dict) -> dict:
    from services.runtime.activities.handoff_compile import compile_handoff_step

    return compile_handoff_step({"id": "h", "type": "ai_generated",
                                 "config": {"skill_spec": spec}})


def test_workflow_handoff_1_2_0_carries_item_version_through_compile():
    from services.runtime.workforce_seed.skill_library import apply_params

    entry = _skill("1.2.0")
    assert {"name": "item_version", "required": False}.items() <= next(
        p for p in entry["parameters"] if p["name"] == "item_version").items()
    assert entry["delegation_level"] == "L1"           # same governance as 1.1.0 (OQ-22)
    usage = {"target_workflow": "wf_b", "handoff_inputs": {"ticket": "${ticket}"},
             "allowed_targets": ["wf_b"], "item_key": "${ticket.key}"}
    with_version = _compile(apply_params(entry["spec"], {**usage, "item_version": VERSION_EXPR},
                                         "u"))
    assert with_version["inputs"]["item_version"] == VERSION_EXPR
    assert with_version["inputs"]["item_key"] == "${ticket.key}"
    without = _compile(apply_params(entry["spec"], usage, "u"))
    assert "item_version" not in without["inputs"]      # absent ⇒ the 1.1.0 dedupe
    # 1.0.0 / 1.1.0 are unchanged (published versions are never edited)
    for old in ("1.0.0", "1.1.0"):
        assert "item_version" not in json.dumps(_skill(old))


def _w1_01() -> dict:
    return next(w for w in _load(W1)["workflows"] if w["id"] == "wf_ams_w1_01")


def test_w1_01_hands_the_use_case_the_tickets_version():
    wf = _w1_01()
    opt_in = {s["id"]: s for s in wf["definition"]["steps"]
              if (s.get("params") or {}).get("rerun_on_target_upgrade")}
    assert set(opt_in) == {"s07c_action", "s07c_exam_action", "s07c_order_action"}
    for act in opt_in.values():
        assert act["skill_ref"] == {"skill_id": "workflow_handoff", "version": "1.7.0"}
        assert act["params"]["item_key"] == "${ticket.key}"
        assert act["params"]["item_version"] == VERSION_EXPR
    assert {"wf_ams_inc_03_1", "wf_ams_inc_03_2"} <= set(opt_in["s07c_action"]["params"]["allowed_targets"])
    assert wf["version"] == "1.161.2"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2536: W1-01 1.87.0 (INC-24.1 route 1.17.0, keywords 1.28.0, fields 1.32.0, ams_required_fields 1.5.0, allowed target); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2465: W1-01 1.63.0 (SR-04.2 confirm); #2469: W1-01 1.62.1 (ams_use_case_fields 1.26.0, SR-24.01 monitor_ams_required); #2389: W1-01 1.62.0 (INC-02.2 allowed target); #2450: W1-01 1.61.0 (Oshin không chặn Re-Open); #2389: W1-01 1.60.1 (INC-02.2 fields row, ghép ci); #2420 (s08d image shrink); #2413 R-11 (Oshin stops a Re-Open only); #2411-#2413 (route@1.1.0, fields_plan@1.3.0, keywords 1.15.0); #2367 (code in name); #2414 INC-06.1 fields row; #2375 content version + tracking stop + daily cap; #2394 INC-21.1 shop + print_type rows (rebind); #2321 INC-02.1 fields row; #2302 INC-12.3 route / keywords / INC-12.x fields (ci sync); #2345: W1-01 1.53.0 (s03v_requester_version); #2357: W1-01 1.52.0 (fields_plan@1.2.0); #2201 K5 (s06_chat_confirm); #2025 W1-01 1.47.1 (+ INC-06.1 target), then #2332 fields_plan@1.1.0 (Monitor gate by route), then #2333 s03r_required; #2205 (+ wf_ams_sr_24_1 target, above ci 1.46.1); #2293 route INC-13.1; #2275 intake steps bind library-ams-intake; #2219 monitor chosen (fields 1.19.0); #2177 monitor chosen (fields 1.18.0); #2263 SR-05.1 (fields 1.17.0); #2090 monitor chosen (fields 1.16.0); #2259 (s07e/s07f single_card); #2253 1.44.2 (INC-20.1 merged); #2091 (fields 1.15.0); #2218 (s07d monitor_ams_required) after #2171 1.43.1


@pytest.mark.parametrize(("vars_", "want"), [
    ({"ticket": {"updated": "2026-11-17T10:36:00.000+0700"},
      "s01a_jira_get_issue": {"updated": "x"}}, "2026-11-17T10:36:00.000+0700"),  # the poll's
    ({"ticket": {"key": "TADS-1"},
      "s01a_jira_get_issue": {"updated": "2026-11-17T10:51:00.000+0700"}},
     "2026-11-17T10:51:00.000+0700"),                                            # a chat run
    ({"ticket": {"key": "TADS-1"}, "s01a_jira_get_issue": {}}, ""),             # ⇒ no version
])
def test_the_version_expression_prefers_the_scanned_ticket(vars_, want):
    from services.runtime.workflow_resolve import _resolve

    assert _resolve(VERSION_EXPR, vars_, fail_loud=True) == want


# ── R-20: RSA's 403 = no such order ⇒ ask the requester; the gateway's refusal ⇒ lookup ─

@pytest.mark.parametrize("wf", WORKFLOWS)
def test_rsa_403_is_order_not_found_and_asks_the_requester(wf):
    steps = _steps(W2, wf)
    order = _orders(wf, [None], [{"index": 0, "status": "failed", "error": RSA_403,
                                  "reason": "not_permitted", "code": "upstream_forbidden"}])[0]
    assert (order["found"], order["not_found"]) == (0, 1)
    rules = steps["s06a_detect"]["params"]["rules"]
    assert _fires(rules, {"state": "not_found", "pay_flag": "unknown",
                          "voucher_state": "not_checked"}) == ["order_not_found"]
    # #2266: the order line is the fact's own problem text (s04i → s06e), traced end to end
    fact = _facts(wf, [{"orderCode": "LC-1", "found": 0, "not_found": 1}], [])[0]
    assert (fact["state"], fact["problem_ask"]) == ("not_found", "kiểm tra lại mã đơn")
    line = _derive(steps["s06e_order_lines"], {
        **fact, "check_id": "order_not_found", "is_payment": "chưa có", "voucher_text": None})
    # #2415 (R-10): «Đơn X:» on its own line, the problem on a «+» line (capitalised, no stop)
    assert line["requester_line"] == "Đơn LC-1:\n+Không tìm thấy đơn trên RSA Long Châu (đơn " \
        "không tồn tại hoặc khách đã ẩn đơn)"
    assert (line["requester_field"], line["requester_ask"]) == ("mã đơn", "kiểm tra lại mã đơn")
    text = _ticket_text(wf, "needs_requester", has_monitor=1,
                        requester_lines=[line["requester_line"]], asks=[line["requester_ask"]])
    assert text["stop_to_monitor"] == 0
    assert text["reply_cause"] == (
        "Còn thiếu hoặc lệch bằng chứng của từng đơn:\n" + line["requester_line"])
    # #2266 (R-29): the reporter is greeted once ("Dear anh/chị [~…],"), the ask is untagged
    assert text["reply_greeting"] == "Dear anh/chị [~nv.mau],"
    assert text["reply_action"] == "Nhờ anh/chị kiểm tra lại mã đơn."
    vars_ = {"s06c_ticket_decision": {"decisions": [{"check_id": "needs_requester"}]},
             "s06f_ticket_text": {"rows_derived": [text]}}
    assert _guard(steps["s06j_handoff"]["guard"], vars_) is True


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_gateways_refusal_is_a_lookup_error_never_not_found(wf):
    order = _orders(wf, [None], [{"index": 0, "status": "failed", "error": "x",
                                  "reason": "not_permitted", "code": "forbidden"}])[0]
    assert (order["found"], order["not_found"]) == (0, 0)
    fact = _facts(wf, [{"orderCode": "LC-1", "found": 0, "not_found": 0}], [])[0]
    assert fact["state"] == "lookup_error"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_no_unviewable_branch_is_left_in_either_pack(wf):
    finished = json.dumps(_steps(W2, wf), ensure_ascii=False)
    overlay = json.dumps(_load(W2_OVERLAY)["workflows"][wf], ensure_ascii=False)
    for text in (finished, overlay):
        assert "unviewable" not in text and "thiếu quyền RSA" not in text
        assert "'upstream_forbidden'" in text and "not_found_code" in text
    tables = json.dumps(next(w for w in _load(W2)["workflows"] if w["id"] == wf),
                        ensure_ascii=False)
    assert "Chưa xem được đơn" not in tables     # value_labels follow


def test_the_versions_and_the_changelog_follow_the_change():
    w2 = {w["id"]: w["version"] for w in _load(W2)["workflows"]}
    assert (w2["wf_ams_inc_03_1"], w2["wf_ams_inc_03_2"]) == ("2.22.0", "2.21.0")  # #3089 R-24 (mã ngắn 5+7); #2823 R-5b source; #2823 T-13; #2823 T-5c; #2823; #2500; #2489; #2426 (detail re-read, partial); #2420 (aegis image shrink, 422 asks again); #2415 (near code ⇒ Monitor, other picture named, reply template); #2367 (code in name); #2383 (code by its 23-digit shape, epic, team comment); #2368 (code from the picture's OCR text); #2360; #2354 (picture usable by its read); #2323 (cross_text bound); #2305 (pictures read on the image); #2304 (image kind by rule); #2266 (evidence per order); #2259 (single_card; 2.4.1 = #2253 intent on ci); #2217, #2231, #2252
    overlay = _load(W2_OVERLAY)
    assert (overlay["workflows"]["wf_ams_inc_03_1"]["version"],
            overlay["workflows"]["wf_ams_inc_03_2"]["version"]) == ("2.22.0", "2.21.0")  # #3089 R-24 (mã ngắn 5+7); #2823 R-5b source; #2823 T-13; #2823 T-5c; #2823; #2500; #2489; #2420; #2415; #2367 (code in name); #2383; #2368; #2360; #2354; #2323; #2305; #2304; #2266; #2259; #2253; #2252
    assert overlay["pack"]["pack_version"] == _load(W2)["pack_version"] == "0.7.53"  # 0.7.53: SR-23.2 promo log (#2912); 0.7.30: + SR-20.1 (#2756); 0.7.21: + INC-24.1 (#2536); 0.7.5: SR-23.2 Monitor SSO (#2523); 0.7.4: INC-06.1 carrier (#2499); 0.7.2: #2489; 0.7.0: + INC-06.1 (#2025); OQ-22; #2253 0.4.1; #2219 0.5.0; #2293 0.6.0
    assert _load(W1)["pack_version"] == "0.1.1"
    w1_overlay = PACKS / "authoring/ams-w1-ticket-coordination.json"
    for path in (W1, W2, W2_OVERLAY, LIBRARY, w1_overlay):
        assert "#2190" in path.read_text(encoding="utf-8"), path.name
