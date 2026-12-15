"""#2085 — spec ams-sr-23-ict-order-checks R-8: W1 routes a FADS e-invoice ticket to SR-23.3
(``wf_ams_sr_23_3``); log-thao-tác goes to SR-23.1 (#2126), promotions SR-23.2, TADS HĐĐT stays SR-22.3.

Same data path and helpers as the #2084 test (``ams_use_case_keywords`` read by W1-01 through
the real ``column_derive`` op). Red when the SR-23.3 rows are reverted (``_without_sr233``: the
pre-#2085 SR-02.1 row comes back) and, for the passing-mention matrix, when every SR-23.3 row
weighs 2 (``_heavy``).
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_2077_sr223_routing import _derived, _pack, _route, _steps, _table
from services.tests.test_ams_2084_sr232_routing import _literal

SR233 = "wf_ams_sr_23_3"
EINVOICE_TEXTS = [
    "Check log cấp phát hóa đơn điện tử đơn 31430001",  # the sheet's own title
    "Đơn ICT-0003 chưa có hoá đơn điện tử",
    "Nhờ kiểm tra giúp HĐĐT của đơn 3143000001",
    "Đơn 3143000001 đã xuất hoá đơn điện tử chưa?",
    "kiem tra hoa don dien tu don hang",  # no diacritics
    "Hoá đơn điện tử của đơn 3143000001 bị lỗi, khách chưa nhận được",
]


def _rows() -> list[dict]:
    return _table("ams_use_case_keywords")["rows"]


def _without_own() -> list[dict]:
    return [r for r in _rows() if r["use_case"] != "SR-23.3"]


def _without_sr233() -> list[dict]:
    return _without_own() + [{"use_case": "SR-02.1", "all_of": ["(?i)hoá\\ đơn\\ điện\\ tử"], "weight": 1,
                              "project": "FADS"}]  # the pre-#2085 row


def _heavy() -> list[dict]:  # the reverted form: every SR-23.3 row at weight 2
    return [dict(r, weight=2) if r["use_case"] == "SR-23.3" else r for r in _rows()]


@pytest.mark.parametrize("text", EINVOICE_TEXTS)
def test_fads_einvoice_ticket_routes_to_sr_23_3(text):
    assert _route("FADS-1", text) == "SR-23.3"
    assert _route("FADS-1", text, rules=_without_sr233()) != "SR-23.3"  # red when reverted


#: tickets of OTHER use cases that only mention an e-invoice in passing, with the route they keep
PASSING_MENTIONS = {
    "Lệch trạng thái đơn RSA, đơn đã xuất hoá đơn điện tử": "INC-18.1",
    "Check log thao tác user trên đơn hàng, đơn đã có hoá đơn điện tử": "SR-23.1",  # #2126
    "Nhờ kiểm tra khuyến mãi đơn ICT-0001, HĐĐT đã xuất": "SR-23.2",
}
PHRASES = ["hoá đơn điện tử", "HĐĐT", "hóa đơn điện tử đã xuất"]
#: review P2-7: a PROBLEM of the invoice (a state every order has) beside another use case's words
PROBLEMS = ["chưa xuất hoá đơn điện tử", "HĐĐT bị lỗi", "chưa có HĐĐT"]


@pytest.mark.parametrize("text", list(PASSING_MENTIONS))
def test_a_passing_einvoice_mention_keeps_the_other_use_cases_route(text):
    alone = _route("FADS-5", text, rules=_without_own())
    assert alone == PASSING_MENTIONS[text]
    assert _route("FADS-5", text) == alone  # the SR-23.3 rows never decide it


def _matrix(phrases: list[str] = PHRASES) -> list[tuple[str, str]]:
    """Every FADS use case a plain-literal keyword row routes to × every passing e-invoice phrase."""
    out = []
    for row in _without_own():
        if row["project"] not in ("", "FADS"):
            continue
        words = [_literal(p) for p in row["all_of"]]
        if None in words:
            continue
        text = " ".join(words)
        if _route("FADS-6", text, rules=_without_own()) != row["use_case"]:
            continue
        out += [(f"{text}, đơn có {phrase}", row["use_case"]) for phrase in phrases]
    return out


@pytest.mark.timeout(900)  # ma trận route ~4phút trên bảng keyword đầy đủ — 300s của gate quá sát
def test_no_passing_einvoice_phrase_steals_any_fads_use_case():
    matrix = _matrix()
    assert len({uc for _t, uc in matrix}) >= 8  # the matrix really spans the FADS use cases
    stolen = [(t, _route("FADS-6", t)) for t, uc in matrix if _route("FADS-6", t) != uc]
    assert stolen == []
    assert [t for t, uc in matrix if _route("FADS-6", t, rules=_heavy()) != uc]  # red when reverted


def _problem_rows_heavy() -> list[dict]:  # the reverted P2-7 form: the problem rows weigh 2
    return [dict(r, weight=2) if r["use_case"] == "SR-23.3" and r["weight"] == 0.05 else r
            for r in _rows()]


def _kept(text: str, uc: str, rules: list[dict] | None = None) -> bool:
    """The other use case keeps the ticket, or a VISIBLE tie names it (confirmation, never SR-23.3 alone)."""
    d = _derived("FADS-6", text, rules=rules)
    return d["use_case"] == uc or (d["use_case"] == "" and uc in d["kw_hits"])


def test_an_einvoice_problem_beside_another_use_case_never_steals_it():
    matrix = _matrix(PROBLEMS)
    # #2583: 240 combos — spec ams-w1-01-keyword-fix removed/narrowed broad single-word
    # rows (bare «shop», «mã shop» now needs a verb, …), so 4 fewer literal rows qualify.
    # #2837 scoped SR-03.1 rows to VADS, #2757 rewrote the SR-09.1 literal as a regex: 231.
    # SR-12.1 (#2459, spec ams-sr-12-1-aegis): 5 FADS literal rows became regexes
    # («Outside» → outside|ouside|outsite, …), each leaving the literal matrix — ci's
    # 225 minus 3 more regex-rewrites (2 of the 5 rows were already regex-shaped): 222.
    assert len(matrix) >= 222 and len({uc for _t, uc in matrix}) >= 8
    assert [(t, _route("FADS-6", t)) for t, uc in matrix if not _kept(t, uc)] == []
    stolen = [t for t, uc in matrix if not _kept(t, uc, rules=_problem_rows_heavy())]
    assert len(stolen) >= 0.9 * len(matrix)  # red when reverted: 246 / 252 went to SR-23.3 at weight 2 (#2552)


@pytest.mark.parametrize("text", ["Đơn 3143000001 chưa xuất hoá đơn điện tử",
                                  "HĐĐT của đơn 3143000001 bị lỗi", "Đơn ICT-0003 chưa có HĐĐT"])
def test_an_einvoice_problem_alone_still_routes_to_sr_23_3(text):
    assert _route("FADS-7", text) == "SR-23.3"


@pytest.mark.parametrize("key", ["TADS-3", "VADS-3"])
def test_einvoice_rows_score_on_fads_only(key):
    hit = {r["use_case"] for r in _derived(key, EINVOICE_TEXTS[0])["kw_hit_rules"]}
    assert "SR-23.3" not in hit


def test_tads_einvoice_still_routes_to_sr_22_3():
    assert _route("TADS-4", "Nhờ kiểm tra log cấp phát hoá đơn điện tử cho đơn 99001") == "SR-22.3"


def test_fads_log_ticket_routes_to_sr_23_1():
    assert _route("FADS-2", "Nhờ kiểm tra đơn hàng, log thao tác của user trên đơn ICT-0002") == "SR-23.1"


def test_sr_02_1_no_longer_owns_the_einvoice_keyword():
    rows = _rows()
    assert not [r for r in rows if r["use_case"] == "SR-02.1" and r["project"] == "FADS"
                and any("đơn\\ điện" in p for p in r["all_of"])]
    own = [r for r in rows if r["use_case"] == "SR-23.3"]
    assert own and {r["project"] for r in own} == {"FADS"}
    assert all(all(p.startswith("(?i)") and len(p) <= 200 for p in r["all_of"]) for r in own)


def test_route_fields_and_dispatch_carry_sr_23_3():
    pack = _pack()
    assert {"use_case": "SR-23.3", "workflow_id": SR233, "needs_confirmation": 0, "concludes": True} in _table("ams_use_case_routes", pack)["rows"]
    assert {"project": "FADS", "use_case": "SR-23.3", "pl": "", "epic": "", "assignee": "",
            "monitor_only": True, "monitor_ams_required": False,
            "ack_comment": "", "required_in_use_case": False, "labels": [], "final_assign_manual": False} in _table("ams_use_case_fields", pack)["rows"]  # + ack_comment (#2841), required_in_use_case (#2798)
    steps = _steps(pack)
    assert SR233 in steps["s07c_order_action"]["params"]["allowed_targets"]
    assert SR233 not in steps["s07c_action"]["params"]["allowed_targets"]


# ── chat routing: SR-02.1 does not claim the «log thao tác» sentences of wf_ams_log_trace ────
# (acceptance report e2e-ict-2 §4 + review-509 H-5, SR-02.1 side; ams-log-trace.json is MR !528's)

#: what SR-02.1 2.1.0 listed as positives while wf_ams_log_trace listed the same sentences
_SR021_OLD_EXAMPLES = [
    "check log thao tác của user trên đơn hàng", "kiểm tra thời gian tạo và hoàn tất của đơn",
    "hỗ trợ kiểm tra thông tin đơn hàng giúp em", "ai đã thao tác trên đơn này",
    "kiểm tra tiền thanh toán và mã sản phẩm của đơn", "đối chiếu số tiền khách trả với đơn hàng FPT Shop",
    "ai tạo đơn và ai thu tiền đơn FPT Shop này", "đơn FPT Shop hoàn tất lúc mấy giờ"]
#: the sentences of review-509 H-5 / the E2E picker that belong to the log trace (a «log» cue, or
#: «who operated»): SR-02.1 lists them as NEGATIVE examples
_LOG_TRACE_SENTENCES = [
    "check log thao tác của user trên đơn hàng", "ai đã thao tác trên đơn này"]
#: the plain OMS-snapshot questions (no «log» cue). Merge of ci 561e3956: !528 (log trace) decided
#: they are SR-02.1's — its negative examples point back at them and its test pins that — so
#: SR-02.1 keeps them as POSITIVES (the first cut of this MR moved them to negatives; the result
#: was a sentence that is a negative of BOTH workflows, i.e. nobody's)
_SR021_SNAPSHOT_SENTENCES = [
    "kiểm tra thời gian tạo và hoàn tất của đơn", "ai tạo đơn và ai thu tiền đơn FPT Shop này",
    "đơn FPT Shop hoàn tất lúc mấy giờ"]


def _intent(workflow_id: str, pack_file: str) -> dict:
    import json

    from services.tests._golden_fake_engine import PACKS

    pack = json.loads((PACKS / pack_file).read_text(encoding="utf-8"))
    return next(w for w in pack["workflows"] if w["id"] == workflow_id)


def _claims_log_trace(examples: list[str]) -> list[str]:
    return [e for e in examples if "log thao tác" in e.lower() or e in _LOG_TRACE_SENTENCES]


def test_sr_02_1_chat_examples_do_not_claim_the_log_trace_sentences():
    sr021 = _intent("wf_ams_sr_02_1", "ams-w2-order-payment-investigation.json")["intent"]
    assert _claims_log_trace(sr021["examples"]) == []
    assert _claims_log_trace(_SR021_OLD_EXAMPLES)  # red on the 2.1.0 list
    for sentence in _LOG_TRACE_SENTENCES:  # and each one is a NEGATIVE example of SR-02.1
        assert sentence in sr021["negative_examples"], sentence


def test_sr_02_1_keeps_the_snapshot_sentences_the_log_trace_points_back_at():
    """Merge of ci (!528 + !514): no sentence may be a negative example of BOTH workflows — it
    would belong to neither. The plain snapshot questions are SR-02.1's positives; the log trace
    (read only) lists them as ITS negatives."""
    sr021 = _intent("wf_ams_sr_02_1", "ams-w2-order-payment-investigation.json")["intent"]
    trace = _intent("wf_ams_log_trace", "ams-log-trace.json")["intent"]
    assert not set(sr021["negative_examples"]) & set(trace["negative_examples"])
    for sentence in _SR021_SNAPSHOT_SENTENCES:
        assert sentence in sr021["examples"], sentence
        assert sentence not in sr021["negative_examples"], sentence
        assert sentence in trace["negative_examples"], sentence


def test_sr_02_1_description_leaves_the_log_to_the_log_trace():
    wf = _intent("wf_ams_sr_02_1", "ams-w2-order-payment-investigation.json")
    text = wf["description"].lower()
    assert not text.startswith("check log")
    assert "check log thao tác" not in text and "check log thời gian" not in text
    assert "sr-23.1" in text  # it names the owner instead


def test_the_log_trace_still_owns_the_sentences_sr_02_1_gave_up():
    """The positives must live on the other side (read only — ams-log-trace.json is MR !528's)."""
    trace = _intent("wf_ams_log_trace", "ams-log-trace.json")["intent"]["examples"]
    assert "check log thao tác của đơn FPT Shop: ai tạo đơn, ai thu tiền, hoàn tất lúc mấy giờ" in trace
    assert any("log thao tác" in e for e in trace)


def test_invoice_template_wording_wins_or_surfaces_a_visible_promotion_tie():
    from services.tests.test_ams_2085_sr233_pack import GOAL, TEMPLATE

    rows = _rows()
    new_rows = [r for r in rows if r["use_case"] == "SR-23.3" and (
        r["none_of"] or any(p.startswith("(?i)th[ôo]ng") for p in r["all_of"]))]
    assert len(new_rows) == 2
    before = [r for r in rows if r not in new_rows]
    for goal in (GOAL, "Mong muốn: kiểm tra giúp em thời gian xuất hoá đơn điện tử",
                 "Mong muốn: kiểm tra thời gian xuất hóa đơn của đơn hàng",
                 "Mong muốn: check giúp giờ xuất hoá đơn điện tử",
                 "Mong muốn: xem thời gian phát hành hoá đơn điện tử"):
        text = "Kiểm tra đơn hàng " + TEMPLATE.replace(GOAL, goal)
        assert _route("FADS-1", text) == "SR-23.3"
        assert _route("FADS-1", text, rules=before) == "SR-23.1"
    tie = _derived("FADS-1", TEMPLATE.replace(GOAL, "Mong muốn: kiểm tra giúp khuyến mãi và hóa đơn"))
    assert tie["use_case"] == "" and tie["kw_hits"] == ["SR-23.2", "SR-23.3"]
    assert "SR-23.2 / SR-23.3" in tie["route_reason"]
    for project in ("TADS", "VADS"):
        assert "SR-23.3" not in {r["use_case"] for r in _derived(f"{project}-1", TEMPLATE)["kw_hit_rules"]}


@pytest.mark.parametrize(("expected", "template"), [
    ("SR-23.1", ("Số đơn hàng: 314381061191793593393161\n"
                 "Mô tả hành động cần check: kiểm tra user thao tác tạo đơn, thu tiền và hoàn tất đơn\n"
                 "Mã user thao tác: 106119\n"
                 "Mong muốn: kiểm tra giúp user nào đã thao tác trên đơn và thời gian tạo đơn, thu tiền, hoàn tất")),
    ("SR-23.2", ("Mã đơn hàng: 314381061191793593393161\n"
                 "Mã CTKM: KM-1026-0151\nThời gian áp dụng: 25/11/2026 10:20\nMã user thao tác: 106119\n"
                 "Mong muốn: kiểm tra giúp khuyến mãi có áp đúng không")),
])
def test_a_blank_invoice_header_keeps_the_completed_templates_route(expected, template):
    assert _route("FADS-1", template) == expected
    for header in ("Thông tin hóa đơn điện tử:", "*Thông tin hóa đơn điện tử:*", "Thông tin hóa đơn điện tử: | |"):
        for text in (template + "\n" + header, header + "\n" + template):
            assert _route("FADS-1", text) == expected, text


def test_order_lane_and_generic_lane_are_exclusive_and_own_their_stop_reason():
    from services.runtime.specs.guard import eval_guard_tristate
    from services.runtime.specs.run_terminal import degrade_causes

    steps = _steps()
    generic, order = (steps[s] for s in ("s07c_action", "s07c_order_action"))
    for target, project, active in (
        ("wf_ams_sr_23_1", "FADS", (False, True)),
        (SR233, "FADS", (False, True)),
        ("wf_ams_sr_23_2", "FADS", (True, False)),
        ("wf_ams_inc_11_1", "TADS", (False, False)),
    ):
        values = {
            "s03_evaluator": {"verdict": {"blocked": 0}},
            "s07b_route": {"rows_mapped": [{"workflow_id": target}]},
            "s07d_fields": {"rows_derived": [{"applies": 1, "monitor": "70480"}]},
            "s01t_tracking": {"rows_derived": [{"skip": False}]},
            "s07a_project_key": {"rows_derived": [{"project_key": project}]},
        }
        assert tuple(eval_guard_tristate(s["guard"], values) for s in (generic, order)) == active
        values["s03_evaluator"]["verdict"]["blocked"] = 1
        assert all(eval_guard_tristate(s["guard"], values) is False for s in (generic, order))
        assert tuple(bool(degrade_causes([s], {s["id"]: {"skipped": True}}, vars_=values))
                     for s in (generic, order)) == active
