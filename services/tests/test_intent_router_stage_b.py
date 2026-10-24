"""Stage B — the decision model over the Stage-A shortlist (spec R-6, R-6b, R-11).

The wire path is REAL: ``decision.choose_label`` → ``llm_decision.choose`` over an
``httpx.MockTransport`` that returns ``top_logprobs`` exactly like the vLLM endpoint
(one byte per symbol), so the logprob parsing, the symbol→label map held in code, the
calibration and the three bands are all under test — no model, no network.
"""
from __future__ import annotations

import json
import math

import httpx
import pytest

from services.runtime.ai import llm_decision
from services.runtime.intent import stage_a, stage_b
from services.runtime.intent.config import IntentSettings

S = IntentSettings()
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


def _transport(weights: dict[str, float], calls: list | None = None):
    first = next(iter(weights))

    def handle(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(json.loads(request.content))
        top = [{"token": t, "logprob": math.log(p), "bytes": [ord(t[0])]}
               for t, p in weights.items()]
        return httpx.Response(200, json={
            "choices": [{"message": {"content": first}, "logprobs": {"content": [{
                "token": first, "logprob": math.log(weights[first]),
                "bytes": [ord(first)], "top_logprobs": top}]}}],
            "usage": {"prompt_tokens": 60, "completion_tokens": 1}})
    return httpx.MockTransport(handle)


def _short(*labels):
    # 0.03 apart: each run clears ``effectful_margin`` (0.02) over the non-run readings
    # below it, so these tests read the bands; the margin re-check has its own tests
    # (test_intent_router_rfix.py).
    return tuple(stage_a.Scored(lab, 0.9 - i * 0.03, stage_a.family_of(lab), 0.9, 0.9)
                 for i, lab in enumerate(labels))


SHORT = _short("workflow:wf_a", "workflow:wf_b", "status:wf_a", "kb:default")
TITLES = {"workflow:wf_a": "Đối soát A", "workflow:wf_b": "Đối soát B",
          "status:wf_a": "Xem tình hình A", "kb:default": "Hỏi đáp quy định"}


def _run(weights, *, short=SHORT, is_question=False, calls=None, drop_status=False):
    return stage_b.run(None, tenant_id="t", text_redacted="đối soát giúp em",
                       short=short, titles=TITLES, settings=S, is_question=is_question,
                       drop_status=drop_status, transport=_transport(weights, calls))


def test_a_confident_letter_routes_to_the_label_the_code_holds():
    calls: list = []
    # wf_b is the picked letter B and also clears intent.effectful_margin over every
    # other reading (since R-fix the margin applies to a tier pick too)
    short = tuple(stage_a.Scored(lab, sc, stage_a.family_of(lab), sc, sc) for lab, sc in (
        ("workflow:wf_a", 0.85), ("workflow:wf_b", 0.90), ("status:wf_a", 0.84),
        ("kb:default", 0.81)))
    res = _run({"B": 0.9, "A": 0.05, "E": 0.03}, calls=calls, short=short)
    assert (res.band, res.label) == ("route", "workflow:wf_b")
    prompt = calls[0]["messages"][-1]["content"]
    assert "workflow:" not in prompt                  # descriptions, never raw labels
    assert prompt.rstrip().endswith("Trả lời:")
    assert "E) Không phương án nào phù hợp" in prompt  # the reserved last option
    assert res.payload["prompt_hash"].startswith("sha256:")
    assert res.payload["symbol_map"]["E"] == stage_b.NONE_LABEL


def test_the_middle_band_clarifies_with_the_top_three_chips():
    res = _run({"A": 0.55, "B": 0.40, "C": 0.05})
    assert res.band == "clarify" and res.reason == "low_confidence"
    assert res.chips[:2] == ("workflow:wf_a", "workflow:wf_b")
    assert res.chips[-1] == "kb:default"


def test_none_of_these_on_a_question_goes_to_the_kb():
    res = _run({"E": 0.9, "A": 0.05}, is_question=True)
    assert (res.band, res.label, res.reason) == ("route", "kb:default", "stage_b_none")


def test_none_of_these_on_a_work_turn_is_asked_not_sent_to_the_kb():
    """R-8 — RED when a low/"none" readout falls to KB for a work turn."""
    res = _run({"E": 0.9, "A": 0.05}, is_question=False)
    assert res.band == "clarify" and res.reason == "stage_b_none"


def test_a_low_readout_below_the_floor_is_the_low_band():
    assert stage_b.band({"workflow:wf_a": 0.30, "kb:default": 0.25}, S)[0] == "low"
    assert stage_b.band({"workflow:wf_a": 0.71}, S) == ("route", "workflow:wf_a")
    assert stage_b.band({"workflow:wf_a": 0.50}, S) == ("clarify", "workflow:wf_a")
    assert stage_b.band({}, S)[0] == "clarify"
    assert stage_b.band({"workflow:wf_a": 0.99}, S, calibrated=False)[0] == "clarify"


def test_the_bands_read_the_tenant_thresholds():
    strict = IntentSettings(t1_min_prob=0.95, t1_clarify_floor=0.6)
    assert stage_b.band({"workflow:wf_a": 0.90}, strict)[0] == "clarify"
    assert stage_b.band({"workflow:wf_a": 0.50}, strict)[0] == "low"


def test_a_command_is_not_offered_the_status_twin():
    calls: list = []
    _run({"A": 0.9}, calls=calls, drop_status=True)
    assert "Xem tình hình A" not in calls[0]["messages"][-1]["content"]


def test_never_more_than_eight_options_reach_the_model():
    many = _short(*[f"workflow:wf_{i}" for i in range(9)], "kb:default")
    labels = stage_b.option_labels(many)
    assert len(labels) == stage_b.MAX_OPTIONS and labels[-1] == "kb:default"


def test_an_unreachable_tier_clarifies_and_counts_it():
    from services.runtime.intent.metrics import INTENT_ERRORS

    def down(request):
        raise httpx.ConnectError("refused", request=request)

    before = INTENT_ERRORS.labels(stage="t1", code="unavailable")._value.get()
    res = stage_b.run(None, tenant_id="t", text_redacted="x", short=SHORT, titles=TITLES,
                      settings=S, is_question=False, transport=httpx.MockTransport(down))
    assert res.band == "clarify" and res.reason == "tier_unavailable"
    assert INTENT_ERRORS.labels(stage="t1", code="unavailable")._value.get() == before + 1


def test_an_endpoint_without_logprobs_fails_loud():
    def no_logprobs(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": "A"}}]})

    with pytest.raises(llm_decision.LogprobsUnsupportedError):
        stage_b.run(None, tenant_id="t", text_redacted="x", short=SHORT, titles=TITLES,
                    settings=S, is_question=False,
                    transport=httpx.MockTransport(no_logprobs))


def test_approved_card_titles_replace_the_rbac_titles(pg_conn):
    """IR-4 of R1: the option line is the approved card's ``option_title``."""
    from services.runtime.capabilities.card_render import option_title
    from services.runtime.capabilities.cards_ddl import statements

    with pg_conn.cursor() as cur:
        for sql in statements():
            cur.execute(sql)
    body = {"kind": "workflow", "family": "task", "label": "workflow:wf_a",
            "vi": {"name": "Tra thiếu phiếu thu", "purpose": "Kiểm phiếu thu chưa đẩy",
                   "keys": [], "examples": [], "not_this": [{"hint": "đẩy 2 lần"}]},
            "en": {"name": "", "purpose": ""}, "slots": [], "filters": {}, "source": {}}
    for status, label in (("approved", "workflow:wf_a"), ("draft", "workflow:wf_b")):
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO capability_cards (id, tenant_id, label, kind, card_version,"
                " card_hash, version_ref, version_hash, body, status, generated_by)"
                " VALUES (%s, 't', %s, 'workflow', 1, 'sha256:x', 'r', 'h', %s::jsonb, %s,"
                " 'test')", (f"cc_{status}", label, json.dumps({**body, "label": label}),
                             status))
    pg_conn.commit()
    titles = stage_b.card_titles(pg_conn, tenant_id="t",
                                 labels=["workflow:wf_a", "workflow:wf_b"])
    assert titles == {"workflow:wf_a": option_title(body, "vi")}   # drafts never shown
