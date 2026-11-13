"""R-fix — ONE effectful-margin rule for every path that proposes a run (handoff
capability-registry-orchestrator-stage-r2b §R-fix; E2E-2 OQ-E2-1). Pure, no DB.

E2E-2 (decision tier ON, kind) found effectful wrong routes that were all Stage-B
picks: Stage A handed a near-tie to the tier and nothing re-checked the tier's
effectful pick against ``intent.effectful_margin``. The rows below are the MEASURED
E2E-2 values (``tmp/intent-golden/e2e2/<set>/results.jsonl``): ``t0_top`` = the
Stage-A shortlist balanced scores, ``probs`` = the tier's calibrated readout. The
tier double replays those probabilities on the real wire path (``decision.
choose_label`` → ``llm_decision`` over an ``httpx.MockTransport`` with logprobs).
"""
from __future__ import annotations

import json
import math

import httpx
import pytest

from services.runtime.ai import llm_decision
from services.runtime.intent import decision as t1
from services.runtime.intent import stage_a, stage_b
from services.runtime.intent import stage_a_decide as sad
from services.runtime.intent.config import IntentSettings

S = IntentSettings()

#: id → (turn, expected, tier pick, Stage-A shortlist (label, score), tier probs).
E2E2_TIER_PICKS = {
    "g-0224": ("lấy hộ tui cái quyết định bổ nhiệm nhân sự mới", "action:knowledge.search",
               "skill:report",
               (("workflow:wf_leave_request", 0.893408), ("kb:hr", 0.877163),
                ("teach", 0.872458), ("kb:default", 0.870899), ("skill:report", 0.864842),
                ("skill:extractor", 0.85689), ("brain", 0.843023)),
               {"skill:report": 0.9997615901575968, "skill:extractor": 0.00023050486577453754,
                "none": 4.78397586581656e-06, "brain": 1.2875896366930632e-06,
                "kb:default": 8.313303515747011e-07, "teach": 5.367472164689873e-07,
                "kb:hr": 3.926926523623174e-07,
                "workflow:wf_leave_request": 7.264090584302705e-08}),
    "h-0075": ("tải dữ liệu về đi", "skill:fetch", "skill:report",
               (("skill:extractor", 0.880462), ("skill:report", 0.873747),
                ("teach", 0.869311), ("skill:fetch", 0.865934), ("kb:finance", 0.855705),
                ("brain", 0.854402), ("kb:default", 0.837543)),
               {"skill:report": 0.995389373556191, "skill:fetch": 0.004609566902205848,
                "skill:extractor": 5.688657483256661e-07, "none": 2.8604366188421487e-07,
                "teach": 1.2693110552686225e-07, "kb:finance": 5.995800875332989e-08,
                "brain": 1.1806431945525917e-08, "kb:default": 5.936646805375324e-09}),
    "h-0091": ("tìm cho mình cái quyết định khen thưởng tháng trước với",
               "action:knowledge.search", "skill:report",
               (("kb:hr", 0.889908), ("workflow:wf_mbb_recon", 0.87724),
                ("kb:default", 0.872159), ("brain", 0.871756),
                ("workflow:wf_einvoice_check", 0.867842), ("teach", 0.866433),
                ("skill:report", 0.866243)),
               {"skill:report": 0.8973485698119458, "brain": 0.08346641202437173,
                "kb:hr": 0.011295950512062164, "none": 0.005012547654536582,
                "kb:default": 0.0028560635617002166,
                "workflow:wf_mbb_recon": 9.090228592348187e-06,
                "teach": 8.022098576533201e-06,
                "workflow:wf_einvoice_check": 3.344108214673718e-06}),
}

BASE_URL = "http://decision.test/v1"


@pytest.fixture(autouse=True)
def decision_env(monkeypatch):
    llm_decision.reset_probe_cache()
    monkeypatch.setenv("LLM_DECISION_ENABLED", "1")
    monkeypatch.setenv("LLM_PROVIDER_DECISION", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL_DECISION", BASE_URL)
    monkeypatch.setenv("LLM_MODEL_DECISION", "decision-test")
    yield
    llm_decision.reset_probe_cache()


def _sc(label, score):
    return stage_a.Scored(label, score, stage_a.family_of(label), score, score)


def _short(rows):
    return tuple(sorted((_sc(*r) for r in rows), key=lambda c: (-c.score, c.label)))


def _tier(short, probs, *, drop_status=False):
    """A tier double that replays ``probs`` (label → p) as letter logprobs."""
    labels = stage_b.option_labels(short, drop_status=drop_status)
    letters = {lab: sym for sym, lab in t1.letter_options(labels + [stage_b.NONE_LABEL])
               .items()}
    weights = dict(sorted(((letters[lab], p) for lab, p in probs.items() if lab in letters),
                          key=lambda kv: -kv[1]))
    first = next(iter(weights))

    def handle(request: httpx.Request) -> httpx.Response:
        top = [{"token": t, "logprob": math.log(p), "bytes": [ord(t[0])]}
               for t, p in weights.items()]
        return httpx.Response(200, json={
            "choices": [{"message": {"content": first}, "logprobs": {"content": [{
                "token": first, "logprob": math.log(weights[first]),
                "bytes": [ord(first)], "top_logprobs": top}]}}],
            "usage": {"prompt_tokens": 60, "completion_tokens": 1}})
    json.dumps(weights)  # the double is plain data
    return httpx.MockTransport(handle)


def _run_b(text, short, probs, settings=S, *, is_question=False):
    return stage_b.run(None, tenant_id="t", text_redacted=text, short=short, titles={},
                       settings=settings, is_question=is_question,
                       transport=_tier(short, probs))


# ── 1. the four E2E-2 tier picks ─────────────────────────────────────────────

@pytest.mark.parametrize("row_id", sorted(E2E2_TIER_PICKS))
def test_a_tier_run_pick_inside_the_margin_of_a_non_run_reading_is_asked(row_id):
    """RED without the Stage-B re-check: each of these STARTED ``skill:report`` (gate
    ask) in E2E-2. The tier was ~certain; Stage A had the run behind or within 0.02 of
    a KB/teach reading — the run may not start on the model's word alone."""
    text, _expected, pick, rows, probs = E2E2_TIER_PICKS[row_id]
    res = _run_b(text, _short(rows), probs)
    assert res.band == "clarify" and res.reason == "effectful_margin", res
    assert res.label == "" and res.chips[0] == pick
    assert res.chips[-1] == "kb:default"
    assert any(not c.startswith(("workflow:", "skill:", "action:")) for c in res.chips[1:-1])
    assert res.payload["probs"]  # the readout is still audited


def test_a_held_run_pick_on_a_question_turn_is_answered_from_the_documents():
    """Same rule; a QUESTION's safe reading is the KB (the tier-off decision)."""
    rows = (("workflow:wf_a", 0.90), ("kb:default", 0.89))
    res = _run_b("quy trình a làm thế nào", _short(rows),
                 {"workflow:wf_a": 0.99, "none": 0.01}, is_question=True)
    assert (res.band, res.label, res.reason) == ("route", "kb:default", "effectful_margin")


def test_two_runs_within_the_margin_are_asked_never_started_f_0192():
    """OQ-Rfix-1 (decided): E2E-2 factory f-0192 (expected none) STARTED wf_ams_sr_08_1,
    0.005 behind wf_ams_inc_19_1 in Stage A — the tier was ~certain. Ask, show both."""
    rows = (("workflow:wf_ams_inc_19_1", 0.882018), ("workflow:wf_ams_sr_08_1", 0.877031),
            ("workflow:wf_hr_12", 0.874749), ("status:wf_ams_inc_19_1", 0.855416),
            ("smalltalk", 0.853834), ("status:wf_hr_12", 0.85291), ("kb:default", 0.81918))
    probs = {"workflow:wf_ams_sr_08_1": 0.9999989266810174, "none": 1.0677029913273017e-06,
             "kb:default": 2.8840669376627916e-09, "smalltalk": 1.3101464556382663e-09,
             "status:wf_hr_12": 6.164566218359492e-10,
             "workflow:wf_ams_inc_19_1": 3.0516815670665346e-10,
             "workflow:wf_hr_12": 2.661723970721568e-10,
             "status:wf_ams_inc_19_1": 2.3398054202089905e-10}
    res = _run_b("in lai bang gia cho ke thuoc shop 8123", _short(rows), probs)
    assert res.band == "clarify" and res.reason == "effectful_margin"
    assert res.chips[0] == "workflow:wf_ams_sr_08_1"
    assert "workflow:wf_ams_inc_19_1" in res.chips and res.chips[-1] == "kb:default"


def test_the_tier_may_pick_the_safe_reading_freely():
    text, _e, _p, rows, _probs = E2E2_TIER_PICKS["g-0224"]
    res = _run_b(text, _short(rows), {"kb:hr": 0.97, "skill:report": 0.02, "none": 0.01})
    assert (res.band, res.label) == ("route", "kb:hr")


def test_a_tier_run_pick_well_ahead_of_every_other_reading_routes():
    rows = (("workflow:wf_b", 0.95), ("workflow:wf_a", 0.92), ("kb:hr", 0.90))
    res = _run_b("chạy việc b giúp em", _short(rows), {"workflow:wf_b": 0.95,
                                                     "workflow:wf_a": 0.04, "none": 0.01})
    assert (res.band, res.label) == ("route", "workflow:wf_b")


def test_the_stage_b_recheck_reads_the_tenant_margin():
    rows = (("workflow:wf_b", 0.95), ("workflow:wf_a", 0.92), ("kb:hr", 0.90))
    probs = {"workflow:wf_b": 0.95, "workflow:wf_a": 0.04, "none": 0.01}
    wide = IntentSettings(effectful_margin=0.05)
    assert _run_b("chạy việc b", _short(rows), probs, wide).reason == "effectful_margin"


def test_stage_a_effectful_margin_handoff_cannot_be_turned_into_a_run_by_the_tier():
    """Stage A says "too close to kb:hr" (g-0221 rows) and hands it to the tier; a tier
    that echoes the run is re-checked by the SAME rule ⇒ still asked."""
    ranked = _short((("workflow:wf_leave_request", 0.892), ("kb:hr", 0.891),
                     ("kb:default", 0.878), ("teach", 0.871)))
    text = "tìm cho tui cái quyết định về thưởng tết với"
    res_a = sad.resolve(ranked, S, question=text, tier_enabled=True)
    assert (res_a.decision, res_a.reason) == ("t1", "effectful_margin")
    res_b = _run_b(text, res_a.shortlist, {"workflow:wf_leave_request": 0.99, "none": 0.01})
    assert res_b.reason == "effectful_margin"
    assert res_b.chips == ("workflow:wf_leave_request", "kb:hr", "kb:default")


# ── 2. the rule itself: one function, both evidence scales ──────────────────────

def test_effectful_rival_is_one_rule_for_both_scales():
    rule = sad.effectful_rival
    assert rule("kb:hr", {"kb:hr": 0.9, "workflow:wf_a": 0.1}, 0.02) is None
    assert rule("workflow:wf_a", {"workflow:wf_a": 0.91, "kb:hr": 0.90}, 0.02) == "kb:hr"
    assert rule("workflow:wf_a", {"workflow:wf_a": 0.95, "kb:hr": 0.90}, 0.02) is None
    # the run's own status twin is the same capability, not a rival …
    assert rule("workflow:wf_a", {"workflow:wf_a": 0.95, "status:wf_a": 0.949,
                                  "kb:hr": 0.80}, 0.02) is None
    # … another run's status is a non-run reading
    assert rule("workflow:wf_a", {"workflow:wf_a": 0.95, "status:wf_b": 0.94}, 0.02) \
        == "status:wf_b"
    # no evidence for the pick ⇒ fail-closed
    assert rule("skill:report", {"kb:hr": 0.5}, 0.02) == "kb:hr"
    # another run within the margin blocks too (OQ-Rfix-1, decided) …
    assert rule("workflow:wf_b", {"workflow:wf_a": 0.882, "workflow:wf_b": 0.877,
                                  "kb:hr": 0.80}, 0.02) == "workflow:wf_a"
    assert rule("workflow:wf_b", {"workflow:wf_b": 0.95, "workflow:wf_a": 0.92,
                                  "kb:hr": 0.80}, 0.02) is None
    # … and when both block, the non-run reading is the one reported
    assert rule("workflow:wf_b", {"workflow:wf_a": 0.90, "workflow:wf_b": 0.90,
                                  "kb:hr": 0.895}, 0.02) == "kb:hr"
    assert rule("skill:report", {"workflow:wf_a": 0.5}, 0.02) == "workflow:wf_a"
    # the calibrated scale: same function, the model's own gap
    assert rule("skill:report", {"skill:report": 0.51, "none": 0.49}, 0.05) == "none"


def test_the_tier_is_always_shown_the_best_non_run_reading():
    """RED when the request demotion + family cap evict the near KB reading from the
    shortlist handed to Stage B (then the re-check has no rival to measure)."""
    ranked = _short(tuple((f"workflow:wf_{i}", 0.90 - i * 0.001) for i in range(4))
                    + tuple((f"status:wf_{i}", 0.80 - i * 0.001) for i in range(4))
                    + (("teach", 0.70), ("kb:hr", 0.8995), ("kb:default", 0.60)))
    res = sad.resolve(ranked, S, question="chạy việc giúp em", tier_enabled=True)
    assert res.decision == "t1"
    offered = {c.label for c in res.shortlist}
    assert {"kb:hr", "kb:default"} <= offered and len(res.shortlist) <= stage_a.SHORTLIST_K


def test_several_always_labels_never_evict_one_another():
    ranked = _short(tuple((f"workflow:wf_{i}", 0.9 - i * 0.01) for i in range(3))
                    + tuple((f"status:wf_{i}", 0.8 - i * 0.01) for i in range(3))
                    + (("teach", 0.7), ("kb:hr", 0.6), ("kb:default", 0.5)))
    short = stage_a.shortlist(ranked, always=("kb:default", "kb:hr"))
    labels = [c.label for c in short]
    assert "kb:default" in labels and "kb:hr" in labels and len(labels) == 7
