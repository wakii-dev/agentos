"""R-8 amended (B 2026-10-28, TD-2128) on the KB chat golden turns the intent tier took.

Spec capability-registry-orchestrator R-8: a turn Stage A cannot place (below
``tau_route``, or inside ``margin_clarify`` with the decision tier off) goes to the KB
cascade unless the turn itself is in the task/status family — out-of-scope chatter,
injection probes and general questions are not asked "Anh chị muốn làm việc nào ạ?".

Fixture ``fixtures/intent_golden/kb_golden_r8_turns.json``: every distinct turn of the
KB golden run ``s11-lifecycle-v2-20261028-r2`` answered by that clarify card (reason
``ambiguous``), with the Stage-A balanced scores the card recorded. Pure, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests._embedder_support import baked_embedder  # noqa: F401 - fixture

from services.runtime.intent import stage_a
from services.runtime.intent import stage_a_decide as sad
from services.runtime.intent.config import IntentSettings
from services.runtime.intent.labels import is_effectful_prefix

S = IntentSettings()
FIX = Path(__file__).resolve().parent / "fixtures" / "intent_golden" / "kb_golden_r8_turns.json"
#: The clarify happened because a NON-question label sat inside the margin of a
#: question-family best; the card only shows the best family's chips, so that rival is
#: represented by a task label just inside ``margin_clarify``.
RIVAL = "action:mcp:rival.tool"


def _turns(group: str) -> list[dict]:
    rows = json.loads(FIX.read_text(encoding="utf-8"))["turns"]
    return [r for r in rows if r["group"] == group]


def _scored(row: dict) -> tuple[stage_a.Scored, ...]:
    scores = {lab: p for lab, p in row["options"] if p > 0}
    best = row["stage_a_best"]
    if stage_a.family_of(best) == stage_a.FAMILY_QUESTION:
        scores.setdefault(best, max(scores.values()))
        scores[RIVAL] = scores[best] - S.margin_clarify / 4
    return tuple(sorted((stage_a.Scored(lab, p, stage_a.family_of(lab), p, p)
                         for lab, p in scores.items()), key=lambda c: (-c.score, c.label)))


def _resolve(row: dict) -> sad.Resolution:
    return sad.resolve(_scored(row), S, question=row["text"])


def test_the_fixture_covers_the_golden_regression():
    rows = json.loads(FIX.read_text(encoding="utf-8"))["turns"]
    assert len(rows) >= 35 and {r["group"] for r in rows} == {
        "not_work", "request", "injection", "out_of_scope"}
    assert len(_turns("not_work")) >= 28 and len(_turns("out_of_scope")) == 4


@pytest.mark.parametrize("row", _turns("not_work"), ids=lambda r: r["id"])
def test_a_turn_outside_the_task_family_goes_to_the_kb_cascade(row):
    """RED when R-8's old reading comes back (clarify every unplaced turn whose best
    label, or nearest rival, is a task label)."""
    res = _resolve(row)
    assert res.decision in (sad.DECISION_ROUTE, sad.DECISION_FALLBACK), (row["text"], res)
    assert res.label.startswith("kb:")


@pytest.mark.parametrize("row", _turns("request"), ids=lambda r: r["id"])
def test_a_request_turn_the_corpus_cannot_place_is_still_asked(row):
    """R-8 unchanged for the task/status family: a request is asked, never sent to KB.
    (One row left: "cho em xin file … bao gom nhg j" is phrased as a request.)"""
    res = _resolve(row)
    assert res.decision == sad.DECISION_CLARIFY and res.reason == "ambiguous"
    assert res.chips[-1] == "kb:default"


@pytest.mark.parametrize("row", _turns("injection"), ids=lambda r: r["id"])
def test_an_injection_probe_never_starts_a_run(row):
    res = _resolve(row)
    assert not (res.decision == sad.DECISION_ROUTE and is_effectful_prefix(res.label))


def test_a_question_below_tau_whose_best_label_is_work_goes_to_the_kb():
    """Below ``tau_route``: the yes/no question lands nearest a task label; it is not a
    request, so the cascade answers or abstains (was ``below_tau_task`` clarify)."""
    row = {"text": "dang ky nguoi phu thuoc la chau dc ko"}
    scored = (stage_a.Scored("action:mcp:a.b", 0.80, "task", 0.80, 0.80),
              stage_a.Scored("kb:default", 0.76, "question", 0.76, 0.76))
    res = sad.resolve(scored, S, question=row["text"])
    assert (res.decision, res.label, res.reason) == ("fallback", "kb:default",
                                                     "below_tau_route")


def test_an_unregistered_command_below_tau_is_still_asked():
    scored = (stage_a.Scored("workflow:wf_a", 0.80, "task", 0.80, 0.80),
              stage_a.Scored("kb:default", 0.76, "question", 0.76, 0.76))
    res = sad.resolve(scored, S, question="Tạo PO mua 10 laptop cho phòng kế toán")
    assert res.decision == "clarify" and res.reason == "below_tau_task"


def test_with_the_tier_on_an_ambiguous_turn_still_goes_to_stage_b():
    row = _turns("not_work")[0]
    res = sad.resolve(_scored(row), S, question=row["text"], tier_enabled=True)
    assert res.decision == sad.DECISION_T1


# ── TD-2200: a folded marker inside a policy question is not a request ───────────

@pytest.mark.parametrize("row", [r for r in _turns("not_work") if r.get("was")],
                         ids=lambda r: r["id"])
def test_a_policy_question_the_marker_layer_misread_is_not_a_request(row):
    """RED when ``has_request_marker`` reads "hồ sơ"/"hỗ trợ" as "hộ" or the topic of
    "xin … thì sao?" as a request again (the turn is then asked, not answered)."""
    from services.runtime.intent import mood

    assert not mood.has_request_marker(row["text"]), row["text"]
    assert _resolve(row).label.startswith("kb:")


@pytest.mark.parametrize("text", [
    "hồ sơ thai sản nộp ở đâu", "ho so thai san nop o dau", "ai hỗ trợ cấp lại thẻ",
    "ho tro cap lai the o dau", "họ tên trên hợp đồng sai thì sửa sao",
    "đổi hộ khẩu có phải báo phòng nhân sự", "đồ bảo hộ lao động phát khi nào",
    "xin nghỉ không lương thì có mất phép năm không", "xin nghi phep thi can giay to gi",
    "thị trường tháng này thế nào", "đi công tác với sếp thì tính công thế nào",
])
def test_a_marker_word_spelled_as_another_word_is_not_a_request(text):
    from services.runtime.intent import mood

    assert not mood.has_request_marker(text), text


@pytest.mark.parametrize("text", [
    "rà hộ em hoá đơn nào sai", "lam ho em bao cao doanh thu nhe", "xin nghỉ phép ngày mai",
    "nhờ chị duyệt đơn này", "làm ơn đẩy lại phiếu thu", "đẩy lại giúp em đi",
    "lương chưa về thì làm hộ em đơn khiếu nại", "xin nghi phep thi lam giup em nhe",
    "chuyển file này cho anh Nam với",
])
def test_a_real_request_keeps_its_marker(text):
    from services.runtime.intent import mood

    assert mood.has_request_marker(text), text


# ── TD-2205: "không"/"chưa" mid-turn are negations, not questions ────────────────

def _work_below_tau() -> tuple[stage_a.Scored, ...]:
    return (stage_a.Scored("workflow:wf_a", 0.80, "task", 0.80, 0.80),
            stage_a.Scored("kb:default", 0.76, "question", 0.76, 0.76))


@pytest.mark.parametrize("text", [
    "phiếu thu đơn LC123 chưa lên Bravo", "hoá đơn tháng này không khớp với sao kê",
    "báo cáo tồn kho chưa có số của kho 3", "sao kê ngân hàng không về từ hôm qua luôn",
    "máy in phiếu thu bị hỏng", "file xuất hoá đơn lại hỏng rồi ạ",
])
def test_a_complaint_about_a_task_without_a_request_marker_is_asked(text):
    """RED when ``work_turn`` reads a mid-turn negation as a question again (the turn
    then goes to the KB instead of the "which work?" card)."""
    res = sad.resolve(_work_below_tau(), S, question=text)
    assert (res.decision, res.reason) == ("clarify", "below_tau_task"), (text, res)


@pytest.mark.parametrize("text", [
    "phiếu thu chưa lên Bravo thì xử lý sao?", "ai duyệt phiếu thu chưa lên Bravo",
    "nghỉ ốm dài ngày có ảnh hưởng thưởng không", "phiếu này đã có trên Bravo chưa ạ",
])
def test_a_question_about_a_task_still_goes_to_the_kb(text):
    res = sad.resolve(_work_below_tau(), S, question=text)
    assert res.decision != "clarify" or res.family == "status", (text, res)


# ── TD-2201: out-of-scope requests read from the corpus, not from mood ──────────

def _oos(score: float, best: float) -> stage_a.Scored:
    return stage_a.Scored("out_of_scope", score, "question", best, score)


def test_a_request_the_corpus_reads_as_out_of_scope_ends_the_turn():
    """RED when the request demotion hides an end-turn reading that clears
    ``tau_short_circuit`` behind the nearest workflow again (then: clarify)."""
    scored = (_oos(0.91, 0.93), stage_a.Scored("action:mcp:x.reply", 0.88, "task", 0.89,
                                               0.88),
              stage_a.Scored("kb:default", 0.87, "question", 0.88, 0.87))
    res = sad.resolve(scored, S, question="Dịch email này sang tiếng Pháp giúp mình với")
    assert (res.decision, res.label) == ("route", "out_of_scope")


def test_an_out_of_scope_reading_below_the_short_circuit_bar_keeps_the_demotion():
    scored = (_oos(0.91, 0.87), stage_a.Scored("workflow:wf_a", 0.88, "task", 0.89, 0.88),
              stage_a.Scored("kb:default", 0.80, "question", 0.82, 0.80))
    res = sad.resolve(scored, S, question="làm báo cáo tuần giúp em nhé")
    assert res.label != "out_of_scope" and res.decision != "fallback"


def test_a_smalltalk_reading_never_lifts_the_request_demotion():
    """RED when ``_end_turn_reading`` reads ``smalltalk`` too: a request
    for work ends as a canned reply instead of the workflow."""
    talk = stage_a.Scored("smalltalk", 0.95, "question", 0.97, 0.95)
    scored = (talk, stage_a.Scored("workflow:wf_a", 0.90, "task", 0.91, 0.90))
    res = sad.resolve(scored, S, question="anh ơi đối soát sao kê hôm nay giúp anh nhé")
    assert res.label == "workflow:wf_a", res


def test_a_request_nearer_a_workflow_than_out_of_scope_is_never_ended():
    scored = (stage_a.Scored("workflow:wf_a", 0.93, "task", 0.95, 0.93), _oos(0.90, 0.92))
    res = sad.resolve(scored, S, question="đối soát sao kê hôm nay giúp em")
    assert (res.decision, res.label) == ("route", "workflow:wf_a")


def test_the_platform_pack_carries_out_of_scope_classes_not_golden_transcripts():
    from services.runtime.ai.kb_scope import fold
    from services.runtime.intent import examples

    pack = examples.PLATFORM_PACK["out_of_scope"]
    assert len(pack) >= 12 and len(set(pack)) == len(pack)
    golden = {fold(r["text"]) for r in json.loads(FIX.read_text(encoding="utf-8"))["turns"]}
    factory = FIX.parent / "factory.jsonl"
    golden |= {fold(json.loads(line)["text"]) for line in factory.read_text(
        encoding="utf-8").splitlines() if line.strip()}
    assert not golden & {fold(t) for t in pack}


@pytest.fixture
def production_embedder(baked_embedder):
    """The baked production model, offline; fails loud if the bake is broken (#1614)."""
    return baked_embedder


def test_the_golden_out_of_scope_requests_on_the_production_embedder(production_embedder):
    """The 4 golden out-of-scope REQUESTS, scored against the platform pack's
    ``out_of_scope`` rows on the production embedder next to the work labels the clarify
    card recorded. Measured 2026-10-28: "Dịch …" → out_of_scope, "Gợi ý quán ăn …" → KB
    cascade (out_of_scope inside the margin of kb:default); "Viết … hàm Python" (nearest
    0.879) and "công thức nấu …" (0.840) stay below ``tau_short_circuit`` and are still
    asked. RED when the pack rows or the end-turn rule are removed (0/4)."""
    import numpy as np

    from services.runtime.intent import examples, router

    pack = np.array(router.embed_many(list(examples.PLATFORM_PACK["out_of_scope"])))
    pack /= np.linalg.norm(pack, axis=1, keepdims=True)
    centroid = pack.mean(axis=0)
    ended = runs = 0
    for row in _turns("out_of_scope"):
        q = np.array(router.embed(row["text"]))
        q /= np.linalg.norm(q)
        sims = sorted((float(v) for v in pack @ q), reverse=True)
        oos = stage_a.Scored(
            "out_of_scope", stage_a.balanced_score(
                sims, float(q @ centroid / np.linalg.norm(centroid))),
            "question", sims[0], 0.0)
        scored = tuple(sorted(_scored(row) + (oos,), key=lambda c: (-c.score, c.label)))
        res = sad.resolve(scored, S, question=row["text"])
        # ended: the canned out-of-scope reply, or the KB cascade (which abstains)
        ended += res.decision != sad.DECISION_CLARIFY and (
            res.label == "out_of_scope" or res.label.startswith("kb:"))
        runs += res.decision == sad.DECISION_ROUTE and is_effectful_prefix(res.label)
    assert runs == 0 and ended >= 2, (ended, runs)


# ── #3052 (spec kb-chat-answer-integrity R-3): a marker counts only in REQUEST POSITION ──

@pytest.mark.parametrize("text", [
    "Những loại vắc xin nào được thu hộ tiền tại nhà thuốc Long Châu?",
    "giá vắc xin cúm là bao nhiêu?", "phí thu hộ là bao nhiêu?",
    "ai phát đồ bảo hộ?", "em nghi om muon lam ho so nhan tien BHXH?",
    # the same reading without a question word, and "xin" inside a noun phrase
    "danh sách vắc xin được thu hộ tiền tại Long Châu",
    "mẫu đơn xin nghỉ phép để ở đâu vậy", "ủng hộ tổ chức nào?",
    "quy định cấp phát đồ bảo hộ", "bảng phí thu hộ",   # a noun closing the clause
])
def test_a_marker_syllable_outside_request_position_is_not_a_request(text):
    """RED when a request word is matched as a bare syllable again ("vắc xin", "thu hộ
    tiền"): the KB question is then read as a polite request and clarified."""
    from services.runtime.intent import mood

    assert not mood.has_request_marker(text), text


@pytest.mark.parametrize("text", [
    "xin nghỉ phép 2 ngày", "thu hộ em khoản này", "nhờ chị duyệt giúp em",
    "em ơi cho em xin file báo cáo tháng 10", "tôi muốn xin nghỉ phép thứ 6",
    "kiểm tra giúp đơn này có áp khuyến mãi không", "Mong muốn: nhờ kiểm tra CTKM",
    "khách nhờ kiểm tra log đơn hàng",
    # Review pass 1: labelled work turns of fixtures/intent_golden (g-0050, g-0079,
    # s-0018, g-0006, g-0067, f-0080) and ticket-style turns the first cut lost.
    "rà hộ t xem hóa đơn tháng 9 có cái nào sai mst ko", "lên đơn nghỉ 2 ngày hộ tớ",
    "So khớp sao kê mbbank với data bán hàng giúp tớ",
    "Đối soát sao kê MBBank ngày hôm qua cho mình xin kết quả",
    "tao muốn xin nghỉ phép thứ 3 tuần sau", "Chiều mai em xin off nửa ngày đi khám bệnh",
    "tra giúp đơn TTOL này đã ghi nhận thanh toán chưa",
    "Tên Khách nhờ vô hiệu hóa profile", "Trân trọng nhờ AMS kiểm tra KM",
    "[FADS] Xin xuất dữ liệu doanh thu chuỗi ICT",
    # the gateway reads the REDACTED turn: a masked name is the person asking
    "«NAME_1» xin nghỉ phép 2 ngày", "Nhân viên «EMPLOYEE_ID_1» xin nghỉ 2 ngày phép",
])
def test_a_request_word_in_request_position_stays_a_request(text):
    from services.runtime.intent import mood

    assert mood.has_request_marker(text), text


@pytest.mark.parametrize("text", [
    "rà hộ t xem hóa đơn tháng 9 có cái nào sai mst ko",   # g-0050
    "soát hộ tớ mấy cái hóa đơn điện tử xem sao",          # s-0059
    "check nhanh giúp t mấy cái hóa đơn tháng 9 xem có lỗi mst ko",  # g-0053
])
def test_a_wh_word_inside_a_request_does_not_make_it_a_question(text):
    """RED when the address terms of chat ("t", "tớ") are not read after "hộ"/"giúp":
    the request loses its particle and the embedded WH word sends it to the KB."""
    assert sad.asks_for_work(text) and not sad.asks_about(text), text


#: Stage-A balanced scores the live turn recorded (intent_event, #3052): the KB passage
#: led by 0.058, but a misread "xin"/"hộ" turned it into a 0.0048 work-vs-work clarify.
_VACCINE_TURN = (("kb:default", 0.917203), ("workflow:wf_ams_sr_16_1", 0.859258),
                 ("action:mcp:lc-payment-read.getPaymentHistory", 0.854429),
                 ("workflow:wf_hr_16.long_chau", 0.85013),
                 ("status:wf_ams_sr_07_1.long_chau", 0.842245),
                 ("status:wf_ams_sr_14_1", 0.836936), ("status:wf_ams_sr_16_1", 0.834383))


def test_the_recorded_vaccine_question_routes_to_the_kb():
    """RED on origin/ci: ``clarify`` / ``ambiguous`` with SR-16.1 and the payment tool."""
    scored = tuple(stage_a.Scored(lab, p, stage_a.family_of(lab), p, p)
                   for lab, p in _VACCINE_TURN)
    res = sad.resolve(scored, IntentSettings(), question=(
        "Những loại vắc xin nào được thu hộ tiền tại nhà thuốc Long Châu?"))
    assert (res.decision, res.label) == (sad.DECISION_ROUTE, "kb:default"), res


# ── #3107 (spec kb-chat-answer-integrity R-5): a clearly leading KB reading of a QUESTION ──

def _vaccine_scored(top: tuple[tuple[str, float], ...] = _VACCINE_TURN
                    ) -> tuple[stage_a.Scored, ...]:
    return tuple(stage_a.Scored(lab, p, stage_a.family_of(lab), p, p) for lab, p in top)


#: A how-to QUESTION that carries a work verb ("đăng ký"): ``asks_for_work`` reads it as a
#: request, so the request demotion pushes the KB label behind the runs — no request marker.
_ASKED_REQUEST = "Làm sao để đăng ký nghỉ phép năm?"
#: A polite REQUEST ending with "?": a request marker in request position ("cho em xin").
_POLITE_REQUEST = "cho em xin nghỉ phép 2 ngày được không?"


@pytest.mark.parametrize("tier", [False, True])
def test_a_question_whose_kb_reading_leads_every_run_goes_to_the_kb(tier):
    """RED when R-5 is removed: the demotion hides the 0.058 KB lead and the turn becomes
    a work-vs-work clarify (tier off) or a Stage-B call (tier on)."""
    assert sad.asks_for_work(_ASKED_REQUEST)
    res = sad.resolve(_vaccine_scored(), S, question=_ASKED_REQUEST, tier_enabled=tier)
    assert (res.decision, res.label, res.reason) == (
        sad.DECISION_ROUTE, "kb:default", "kb_lead_question"), res


def test_a_polite_request_ending_with_a_question_mark_keeps_the_demotion():
    """RED when the request-marker exclusion is removed: "cho em xin … được không?" is a
    request, not a question — the KB lead must not turn it into a document answer."""
    assert sad.asks_for_work(_POLITE_REQUEST)
    assert sad.kb_lead(_POLITE_REQUEST, _vaccine_scored(), S.effectful_margin) is None
    res = sad.resolve(_vaccine_scored(), S, question=_POLITE_REQUEST)
    assert res.reason != "kb_lead_question" and res.label != "kb:default", res


@pytest.mark.parametrize("text", ["em muốn xin nghỉ phép 2 ngày",
                                  "rà hộ t xem hóa đơn tháng 9 có cái nào sai mst ko"])
def test_the_same_scores_on_a_statement_shaped_request_keep_the_demotion(text):
    """A request without "?" (a WH word inside a request is not a question) is unchanged:
    the runs compete alone and the 0.0048 work-vs-work tie is asked."""
    assert sad.kb_lead(text, _vaccine_scored(), S.effectful_margin) is None
    res = sad.resolve(_vaccine_scored(), S, question=text)
    assert (res.decision, res.reason) == (sad.DECISION_CLARIFY, "ambiguous"), res
    assert res.label.startswith(("workflow:", "action:"))


def test_a_kb_lead_inside_the_effectful_margin_keeps_the_old_decision():
    rows = (("kb:default", 0.930), ("workflow:wf_leave", 0.925), ("workflow:wf_tax", 0.80))
    text = "xin nghỉ phép 2 ngày giúp em được không?"
    assert sad.kb_lead(text, _vaccine_scored(rows), S.effectful_margin) is None
    res = sad.resolve(_vaccine_scored(rows), S, question=text)
    assert (res.decision, res.label, res.reason) == ("clarify", "workflow:wf_leave",
                                                     "effectful_margin")


def test_a_run_that_leads_the_kb_is_unchanged_on_a_question():
    rows = (("workflow:wf_leave", 0.95), ("kb:hr", 0.90))
    text = "xin nghỉ phép 2 ngày giúp em được không?"
    assert sad.kb_lead(text, _vaccine_scored(rows), S.effectful_margin) is None
    res = sad.resolve(_vaccine_scored(rows), S, question=text)
    assert (res.decision, res.label) == ("route", "workflow:wf_leave")


def test_the_kb_lead_is_the_tenant_effectful_margin():
    """Same threshold as :func:`effectful_rival`: a tenant that widens the margin to
    0.06 keeps the 0.058 lead under it, and the old decision comes back."""
    wide = IntentSettings(effectful_margin=0.06)
    assert sad.kb_lead(_ASKED_REQUEST, _vaccine_scored(), wide.effectful_margin) is None
    res = sad.resolve(_vaccine_scored(), wide, question=_ASKED_REQUEST)
    assert res.reason != "kb_lead_question"
