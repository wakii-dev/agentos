"""Unit tests for the perf LLM simulator (``tools/llm_sim``).

The load-bearing test is :func:`test_kb_answer_passes_real_verifier`: the sim's KB
reply, built from a context assembled by the REAL ``kb_answer_prompt.build_user_prompt``
(and wrapped by the REAL ``injection_defense.defended_prompt`` as the cascade does),
must pass the REAL ``kb_answer_verify.verify_answer``. That is the whole contract — if
the sim's answer were not citation-valid, every perf turn would verify-fail and the
load numbers would be meaningless. The rest pin guard/rewrite detection, the config
parse, the latency model and the OpenAI wire shape (stream + non-stream).

No DB: everything imported here is pure (the conftest still binds ``AGENTOPS_TEST_PG_URL``
at import for the PG-only harness, so run via ``tmp/pgtest.sh``).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# ── make the repo-root ``tools`` package importable + pin a FAST sim config BEFORE
#    importing the app (its module-level SimConfig reads os.environ once). These
#    SIM_* vars are read by nothing else in the suite. ──
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
os.environ.setdefault("SIM_TTFT_MS", "0")
os.environ.setdefault("SIM_GUARD_TTFT_MS", "0")
os.environ.setdefault("SIM_TOKENS_PER_SEC", "100000")

import pytest  # noqa: E402

from services.runtime.ai import kb_answer_prompt as kap  # noqa: E402
from services.runtime.ai import kb_rewrite  # noqa: E402
from services.runtime.ai.guard.prompt import (  # noqa: E402
    build_input_prompt,
    build_output_prompt,
    parse_guard_verdict,
)
from services.runtime.ai.injection_defense import defended_prompt  # noqa: E402
from services.runtime.ai.kb_answer_verify import verify_answer  # noqa: E402
from tools.llm_sim import responder  # noqa: E402
from tools.llm_sim.config import SimConfig  # noqa: E402
from tools.llm_sim.latency import Admission, LatencyModel  # noqa: E402

# ── sample retrieved context (the shape KnowledgeRetriever.search returns) ──────
HITS = [
    {
        "chunk_id": 812, "document_id": 5, "doc_code": "HR-01",
        "title": "Chính sách nghỉ phép", "section_path": "Mục 2",
        "text": ("Nhân viên chính thức được nghỉ phép năm 12 ngày. "
                 "Ngày phép chưa dùng được chuyển sang quý 1 năm sau."),
    },
    {
        "chunk_id": 813, "document_id": 5, "doc_code": "HR-01",
        "title": "Chính sách nghỉ phép", "section_path": "Mục 3",
        "text": "Phụ cấp ăn trưa là 730.000 đồng mỗi tháng.",
    },
]
GROUPED_HITS = [
    {
        "chunk_id": 901, "document_id": 7, "doc_code": "FIN-02",
        "title": "Thưởng", "section_path": "Mục 1",
        "text": ("Mức thưởng tối đa là 1.500.000 đồng cho mỗi quý. "
                 "Khoản này áp dụng từ ngày 01/01/2026."),
    },
]


def _kb_messages(hits, question="Nghỉ phép bao nhiêu ngày?", *, wrap=True):
    """Build the messages the gateway sends for a KB composer turn."""
    user_prompt = kap.build_user_prompt(question, hits)
    if wrap:
        final_system, user, _events = defended_prompt(kap.SYSTEM_PROMPT, user_prompt)
    else:
        final_system, user = kap.SYSTEM_PROMPT, user_prompt
    return [{"role": "system", "content": final_system},
            {"role": "user", "content": user}]


# ── 1. the contract: citation-valid for the REAL verifier ──────────────────────
def test_kb_answer_passes_real_verifier():
    kind, text = responder.build_response(_kb_messages(HITS))
    assert kind == responder.KIND_KB_ANSWER
    result = verify_answer(text, HITS)
    assert result.ok, f"verifier rejected sim answer: {result} :: {text!r}"
    assert 812 in result.cited_ids


def test_kb_answer_valid_without_defense_wrap():
    _kind, text = responder.build_response(_kb_messages(HITS, wrap=False))
    assert verify_answer(text, HITS).ok


def test_kb_answer_grouped_number_preserved():
    _kind, text = responder.build_response(_kb_messages(GROUPED_HITS, question="Thưởng?"))
    assert "1.500.000" in text  # word-boundary trim never splits a grouped number
    assert verify_answer(text, GROUPED_HITS).ok


def test_kb_answer_cites_every_sentence():
    text = responder.kb_answer_text(_kb_messages(HITS, wrap=False)[1]["content"])
    # Two source sentences → the marker appears at least twice (per-sentence R-6/T-5).
    assert text.count("[c:812]") >= 2


def test_kb_answer_no_context_is_abstain_token():
    assert responder.kb_answer_text("no chunk here") == responder.NO_ANSWER_TOKEN


# ── 2. guard detection → allow verdict the real parser reads ────────────────────
GUARD_POLICY = {
    "categories": {"politics": {"describe": "chính trị", "action": "block"}},
    "allow_examples": ["nghỉ phép", "lương"],
    "fail_closed": True, "version": 3,
}


def test_guard_input_detected_and_allows():
    system, user = build_input_prompt(GUARD_POLICY, "Chính sách nghỉ phép thế nào?")
    kind, text = responder.build_response(
        [{"role": "system", "content": system}, {"role": "user", "content": user}])
    assert kind == responder.KIND_GUARD
    assert parse_guard_verdict(text) == ("allow", "none", True)


def test_guard_output_detected_and_allows():
    system, user = build_output_prompt(GUARD_POLICY, "câu hỏi", "câu trả lời nội bộ")
    kind, text = responder.build_response(
        [{"role": "system", "content": system}, {"role": "user", "content": user}])
    assert kind == responder.KIND_GUARD
    assert parse_guard_verdict(text) == ("allow", "none", True)


def test_guard_input_with_context_detected():
    system, user = build_input_prompt(
        GUARD_POLICY, "thế còn ngành khác thì sao?",
        context="Câu hỏi trước: Nghỉ phép bao nhiêu ngày?")
    assert responder.classify(
        [{"role": "system", "content": system}, {"role": "user", "content": user}]
    ) == responder.KIND_GUARD


# ── 3. rewrite detection → verbatim echo the real validator accepts ─────────────
def test_rewrite_detected_and_valid():
    history = [{"role": "user", "content": "Nhân viên Nhà thuốc nghỉ phép bao nhiêu?"},
               {"role": "assistant", "content": "12 ngày."}]
    question = "Vậy còn Điện máy thì sao?"
    user_prompt = kb_rewrite.build_prompt(question, history)
    kind, text = responder.build_response(
        [{"role": "system", "content": kb_rewrite.SYSTEM_PROMPT},
         {"role": "user", "content": user_prompt}])
    assert kind == responder.KIND_REWRITE
    history_text = "\n".join(r["content"] for r in history)
    reasons = kb_rewrite.validate_rewrite(
        text, question=question, history_text=history_text, scopes=[])
    assert reasons == ()


def test_generic_fallback():
    kind, text = responder.build_response(
        [{"role": "user", "content": "Tóm tắt tài liệu này giúp tôi."}])
    assert kind == responder.KIND_GENERIC
    assert text


# ── 4. stream tokeniser is lossless (accumulated delta == answer) ───────────────
@pytest.mark.parametrize("text", [
    "", "a", "a b. c", "Nhiều   khoảng   trắng cuối.",
    "Nhân viên được nghỉ 12 ngày. [c:1] Chi tiết. [c:1]",
])
def test_stream_tokens_rejoin(text):
    assert "".join(responder.stream_tokens(text)) == text


# ── 5. config parse (defaults, overrides, clamps) ───────────────────────────────
def test_config_defaults():
    cfg = SimConfig.from_env({})
    assert cfg.max_concurrency >= 1 and cfg.tokens_per_sec >= 1
    assert cfg.ttft_dist in ("fixed", "uniform", "lognormal")
    assert cfg.error_rate == 0.0 and cfg.slow_mode is False


def test_config_overrides_and_clamps():
    cfg = SimConfig.from_env({
        "SIM_MODEL": "sim-x", "SIM_TTFT_MS": "500", "SIM_TOKENS_PER_SEC": "120",
        "SIM_MAX_CONCURRENCY": "8", "SIM_MAX_QUEUE": "50", "SIM_ERROR_RATE": "9",
        "SIM_TTFT_DIST": "nonsense", "SIM_SLOW_MODE": "true", "SIM_SEED": "7",
    })
    assert cfg.model == "sim-x" and cfg.ttft_ms == 500 and cfg.tokens_per_sec == 120
    assert cfg.max_concurrency == 8 and cfg.max_queue == 50
    assert cfg.error_rate == 1.0  # clamped to [0,1]
    assert cfg.ttft_dist == "lognormal"  # invalid → default
    assert cfg.slow_mode is True and cfg.seed == 7


# ── 6. latency model ────────────────────────────────────────────────────────────
def test_latency_fixed_and_guard():
    cfg = SimConfig.from_env({"SIM_TTFT_DIST": "fixed", "SIM_TTFT_MS": "300",
                              "SIM_GUARD_TTFT_MS": "10", "SIM_TOKENS_PER_SEC": "50"})
    lm = LatencyModel(cfg)
    assert lm.ttft_seconds(responder.KIND_KB_ANSWER) == pytest.approx(0.300)
    assert lm.ttft_seconds(responder.KIND_GUARD) == pytest.approx(0.010)
    assert lm.inter_token_seconds() == pytest.approx(0.02)


def test_latency_slow_mode_scales():
    cfg = SimConfig.from_env({"SIM_TTFT_DIST": "fixed", "SIM_TTFT_MS": "100",
                              "SIM_TOKENS_PER_SEC": "50", "SIM_SLOW_MODE": "1",
                              "SIM_SLOW_FACTOR": "10"})
    lm = LatencyModel(cfg)
    assert lm.ttft_seconds(responder.KIND_KB_ANSWER) == pytest.approx(1.0)
    assert lm.inter_token_seconds() == pytest.approx(0.2)


def test_latency_error_rate_bounds():
    assert LatencyModel(SimConfig.from_env({"SIM_ERROR_RATE": "1"})).should_error() is True
    assert LatencyModel(SimConfig.from_env({"SIM_ERROR_RATE": "0"})).should_error() is False


@pytest.mark.asyncio
async def test_admission_queue_counts():
    import asyncio

    cfg = SimConfig.from_env({"SIM_MAX_CONCURRENCY": "1", "SIM_MAX_QUEUE": "1"})
    adm = Admission(cfg)

    async def hold(ev):
        async with adm.slot():
            await ev.wait()

    gate = asyncio.Event()
    t1 = asyncio.create_task(hold(gate))
    await asyncio.sleep(0.02)
    assert adm.inflight == 1 and adm.can_admit() is True
    t2 = asyncio.create_task(hold(gate))  # queues behind the slot
    await asyncio.sleep(0.02)
    assert adm.waiting == 1 and adm.can_admit() is False  # queue full
    gate.set()
    await asyncio.gather(t1, t2)
    assert adm.inflight == 0 and adm.waiting == 0


# ── 7. OpenAI wire (stream + non-stream) end-to-end through the app ─────────────
def _client():
    from fastapi.testclient import TestClient

    from tools.llm_sim import app as sim_app

    return TestClient(sim_app.app), sim_app


def test_app_stream_wire_citation_valid():
    client, _app = _client()
    body = {"model": "x", "stream": True, "stream_options": {"include_usage": True},
            "messages": _kb_messages(HITS)}
    resp = client.post("/v1/chat/completions", json=body)
    assert resp.status_code == 200
    content, saw_done, usage = "", False, None
    for line in resp.text.splitlines():
        if not line.startswith("data:"):
            continue
        data = line[len("data:"):].strip()
        if data == "[DONE]":
            saw_done = True
            continue
        chunk = json.loads(data)
        for choice in chunk.get("choices") or []:
            content += (choice.get("delta") or {}).get("content") or ""
        if chunk.get("usage"):
            usage = chunk["usage"]
    assert saw_done, "stream missing [DONE]"
    assert usage and usage["completion_tokens"] > 0 and usage["prompt_tokens"] > 0
    assert verify_answer(content, HITS).ok, f"streamed answer failed verify: {content!r}"


def test_app_nonstream_wire():
    client, _app = _client()
    body = {"model": "x", "stream": False, "messages": _kb_messages(HITS)}
    resp = client.post("/v1/chat/completions", json=body)
    assert resp.status_code == 200
    data = resp.json()
    content = data["choices"][0]["message"]["content"]
    assert data["usage"]["total_tokens"] > 0
    assert verify_answer(content, HITS).ok


def test_app_guard_wire_is_allow():
    client, _app = _client()
    system, user = build_input_prompt(GUARD_POLICY, "Nghỉ phép thế nào?")
    resp = client.post("/v1/chat/completions", json={
        "model": "guard", "stream": False,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}]})
    content = resp.json()["choices"][0]["message"]["content"]
    assert parse_guard_verdict(content) == ("allow", "none", True)


def test_app_injected_error_and_overload():
    client, app = _client()
    body = {"model": "x", "stream": False, "messages": _kb_messages(HITS)}
    app.LATENCY._cfg = SimConfig.from_env({"SIM_ERROR_RATE": "1"})  # force 500 (F1)
    app.LATENCY._rng.seed(0)
    assert client.post("/v1/chat/completions", json=body).status_code == 500
    app.LATENCY._cfg = SimConfig.from_env({})  # restore
    orig = app.ADMISSION.can_admit
    app.ADMISSION.can_admit = lambda: False  # force overload 503
    try:
        resp = client.post("/v1/chat/completions", json=body)
        assert resp.status_code == 503 and resp.headers.get("Retry-After")
    finally:
        app.ADMISSION.can_admit = orig


def test_app_healthz_and_metrics():
    client, _app = _client()
    assert client.get("/healthz").json()["status"] == "ok"
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "llm_sim_requests_total" in metrics.text
