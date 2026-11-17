"""The deterministic Stage-A decision: tier-off fallback, the three bands' Stage-A
half, and the mood rules that pick the FAMILY (spec R-0, R-6b, R-7, R-8). Pure."""
from __future__ import annotations

from services.runtime.intent import stage_a
from services.runtime.intent import stage_a_decide as sad
from services.runtime.intent.config import IntentSettings

S = IntentSettings()


def _sc(label, score, best=None):
    return stage_a.Scored(label, score, stage_a.family_of(label),
                          score if best is None else best, score)


def _resolve(*pairs, text="", tier=False, names=None):
    scored = tuple(sorted((_sc(*p) for p in pairs), key=lambda c: (-c.score, c.label)))
    return sad.resolve(scored, S, question=text, names=names, tier_enabled=tier)


def test_nothing_scored_falls_back_to_the_kb():
    res = sad.resolve((), S)
    assert (res.decision, res.label, res.reason) == ("fallback", "kb:default", "no_candidate")


def test_a_confident_separated_work_turn_routes():
    res = _resolve(("workflow:wf_a", 0.93), ("kb:default", 0.85), text="làm việc a giúp em")
    assert (res.decision, res.label) == ("route", "workflow:wf_a")


def test_a_work_turn_below_tau_is_asked_never_sent_to_the_kb():
    """R-8 — RED when the old "below tau ⇒ KB" path comes back for the task family."""
    res = _resolve(("workflow:wf_a", 0.70), ("kb:default", 0.60), text="việc a")
    assert res.decision == "clarify" and res.reason == "below_tau_task"
    assert res.chips[0] == "workflow:wf_a" and res.chips[-1] == "kb:default"


def test_a_question_below_tau_goes_to_the_kb_cascade():
    res = _resolve(("kb:hr", 0.70), ("workflow:wf_a", 0.60), text="phép năm tính sao")
    assert (res.decision, res.label, res.reason) == ("fallback", "kb:default",
                                                     "below_tau_route")


def test_with_the_tier_off_an_ambiguous_turn_is_a_clarify_not_tier_unavailable():
    """R-0: tier off ⇒ Stage A decides alone (no "tier_unavailable" dead end)."""
    res = _resolve(("workflow:wf_a", 0.900), ("workflow:wf_b", 0.895), text="việc a b")
    assert res.decision == "clarify" and res.reason == "ambiguous"
    assert set(res.chips[:2]) == {"workflow:wf_a", "workflow:wf_b"}


def test_with_the_tier_on_the_same_turn_asks_stage_b():
    res = _resolve(("workflow:wf_a", 0.900), ("workflow:wf_b", 0.895), text="việc a b",
                   tier=True)
    assert res.decision == "t1" and res.reason == "ambiguous"


def test_two_close_question_labels_go_to_the_best_kb_scope_without_the_tier():
    res = _resolve(("kb:hr", 0.900), ("kb:default", 0.899), text="phép năm")
    assert (res.decision, res.label, res.reason) == ("route", "kb:hr", "ambiguous_question")
    # an end-turn label in the tie never answers with its canned reply
    tie = _resolve(("smalltalk", 0.900), ("out_of_scope", 0.899), text="hôm nay thế nào")
    assert (tie.decision, tie.label) == ("fallback", "kb:default")


def test_the_run_status_twin_is_not_a_rival():
    """``workflow:X`` / ``status:X`` share the name: the margin is measured against the
    nearest OTHER capability. RED when the twin sits inside the margin again."""
    res = _resolve(("workflow:wf_a", 0.930), ("status:wf_a", 0.929),
                   ("workflow:wf_b", 0.85), text="đối soát a giúp em")
    assert (res.decision, res.label) == ("route", "workflow:wf_a")
    assert res.margin > S.margin_clarify


def test_a_question_about_the_procedure_never_runs_it():
    res = _resolve(("workflow:wf_a", 0.95), ("kb:default", 0.80),
                   text="ai là người duyệt kết quả đối soát thuế?")
    assert (res.decision, res.label, res.reason) == ("fallback", "kb:default",
                                                     "mood_question")


def test_a_wh_word_inside_a_request_stays_a_request():
    res = _resolve(("workflow:wf_a", 0.95), ("kb:default", 0.80),
                   text="rà hộ em xem hoá đơn tháng 9 có cái nào sai mst ko")
    assert (res.decision, res.label) == ("route", "workflow:wf_a")


def test_the_measured_how_markers_win_over_a_request_particle():
    """Safety direction (wrong_route_effectful = 0): a turn the measured marker set
    reads as asking HOW never starts a run, even with "giúp"."""
    res = _resolve(("workflow:wf_a", 0.95), ("kb:default", 0.80),
                   text="quy trình đối soát làm thế nào giúp em với")
    assert res.decision == "fallback" and res.reason == "mood_question"


def test_a_request_is_not_out_voted_by_question_labels():
    """R-7 / R-8: on a REQUEST the question family stops competing — RED when a big KB
    label with a slightly higher balanced score takes the turn. Since R2b (orchestrator
    decision on OQ-R2b-1) a run that does not beat the best non-run reading by
    ``effectful_margin`` is ASKED with both readings, not started: the KB still never
    takes the turn, the run label leads the card."""
    res = _resolve(("kb:default", 0.930), ("workflow:wf_leave", 0.925),
                   ("workflow:wf_tax", 0.80), text="xin nghỉ phép 2 ngày giúp em nhé")
    assert (res.decision, res.label, res.reason) == ("clarify", "workflow:wf_leave",
                                                     "effectful_margin")
    assert res.chips[0] == "workflow:wf_leave" and res.chips[-1] == "kb:default"


def test_asking_for_information_is_not_a_work_request():
    res = _resolve(("kb:hr", 0.93), ("workflow:wf_leave", 0.90),
                   text="cho em hỏi về chính sách nghỉ phép với")
    assert res.label == "kb:hr" and res.decision == "route"


def test_a_progress_question_resolves_to_the_status_twin():
    res = _resolve(("workflow:wf_a", 0.93), ("status:wf_a", 0.92),
                   text="đơn nghỉ phép của em được duyệt chưa?")
    assert res.decision == "route" and res.label == "status:wf_a"


def test_an_end_turn_label_needs_the_short_circuit_bar_on_its_nearest_example():
    # A turn WITH a topic word: only cosine says "smalltalk", so the bar applies. (A
    # topic-free turn such as a bare "chào em" is decided by the deterministic
    # mood.topic_free rule instead — test_intent_router_r2b, OQ-R2-3.)
    text = "chào em, phép năm"
    res = _resolve(("smalltalk", 0.86, 0.85), ("kb:default", 0.70), text=text)
    assert (res.decision, res.reason) == ("fallback", "short_circuit_guard")
    sure = _resolve(("smalltalk", 0.90, 0.95), ("kb:default", 0.70), text=text)
    assert (sure.decision, sure.label) == ("route", "smalltalk")


def test_the_decision_is_deterministic():
    pairs = (("workflow:wf_a", 0.91), ("kb:default", 0.90), ("teach", 0.89))
    first = _resolve(*pairs, text="việc a")
    assert all(_resolve(*pairs, text="việc a") == first for _ in range(5))


def test_a_work_turn_whose_top_label_is_a_kb_scope_offers_the_workflows_not_end_turn_chips():
    # (text names a record: link + order code — see #2174)
    """#2169 — CI 2026-11-17: ticket + order + 'chưa hoàn điểm' scored kb:default 0.8817 over
    INC-14.1 / INC-15.1 / INC-19.1 (margin 0.0036, tier off). The chips were taken from the
    KB family (smalltalk / out_of_scope / kb) — RED when the work family is not offered."""
    res = _resolve(("kb:default", 0.8817, 0.8813), ("workflow:wf_a", 0.8781, 0.8684),
                   ("workflow:wf_b", 0.8774, 0.8756), ("workflow:wf_c", 0.8733, 0.8663),
                   ("smalltalk", 0.80), ("out_of_scope", 0.79),
                   text="https://x.example/browse/AB-1\nSO: 80046354291794451416479\nđơn đã hủy nhưng hệ thống chưa hoàn điểm cho khách")
    assert res.decision == "clarify" and res.reason == "ambiguous"
    assert res.chips == ("workflow:wf_a", "workflow:wf_b", "workflow:wf_c", "kb:default")


def test_a_mid_turn_chua_is_a_negation_not_a_progress_question():
    """#2174 — CI 2026-11-17: "đơn đã hủy nhưng hệ thống chưa hoàn điểm cho khách" matched the
    "đã … chưa" frame and routed to the run history. RED when the frame is unanchored."""
    from services.runtime.intent.mood import asks_status

    assert not asks_status("đơn đã hủy nhưng hệ thống chưa hoàn điểm cho khách")
    assert asks_status("bảng tổng hợp đã gửi nhân sự chưa em")
    assert asks_status("phiếu đã duyệt chưa")


def test_a_plain_statement_without_a_record_stays_with_the_kb_cascade():
    """#2174 — only a turn naming a record is read as a case to handle; a bare statement
    near a workflow still goes to the KB (R-8)."""
    res = _resolve(("kb:default", 0.8817, 0.8813), ("workflow:wf_a", 0.8781, 0.8684),
                   text="đối tượng được tham gia chương trình")
    assert (res.decision, res.reason) == ("route", "ambiguous_question")
