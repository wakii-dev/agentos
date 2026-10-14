"""FastAPI app exposing the OpenAI ``/v1/chat/completions`` wire for the sim.

Stream + non-stream, matching exactly what the gateway parses
(``llm_openai_compat`` blocking: ``choices[0].message.content`` + ``usage``;
``llm_openai_compat_stream``: ``data: {chunk}`` SSE lines with ``choices[0].delta.
content``, a terminal ``finish_reason``, a final ``usage`` chunk, then
``data: [DONE]``). The reply text comes from :mod:`responder`; the pacing +
concurrency come from :mod:`latency`.

PERF ONLY, in-cluster, UNAUTHENTICATED by design (same trust model as the ollama/
vLLM endpoints it stands in for — reachable only from the API/worker pods via the
ClusterIP Service, never through the ingress). Never wire it for functional E2E.

Run: ``uvicorn tools.llm_sim.app:app --host 0.0.0.0 --port 8000`` (see Dockerfile).
"""
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

from .config import SimConfig
from .latency import Admission, LatencyModel
from .responder import KIND_GUARD, build_response, stream_tokens

CFG = SimConfig.from_env()
LATENCY = LatencyModel(CFG)
ADMISSION = Admission(CFG)

app = FastAPI(title="llm-sim", docs_url=None, redoc_url=None, openapi_url=None)

# ── metrics ───────────────────────────────────────────────────────────────────
REQUESTS = Counter("llm_sim_requests_total", "Chat-completions requests",
                   ["kind", "stream", "status"])
ERRORS = Counter("llm_sim_errors_total", "Injected / overload responses", ["reason"])
TOKENS = Counter("llm_sim_tokens_total", "Simulated tokens", ["direction"])
TTFT = Histogram("llm_sim_ttft_seconds", "Time to first token",
                 buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8, 16, 32])
DURATION = Histogram("llm_sim_request_seconds", "Full generation time", ["kind"],
                     buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8, 16, 32, 60])
Gauge("llm_sim_inflight", "Sequences generating now").set_function(lambda: ADMISSION.inflight)
Gauge("llm_sim_queue_depth", "Callers waiting for a slot").set_function(lambda: ADMISSION.waiting)
Gauge("llm_sim_max_concurrency", "Configured sequence-slot ceiling").set_function(
    lambda: float(ADMISSION.limit))


def _estimate_tokens(text: str) -> int:
    """Rough token count (~4 chars/token) for the ``usage`` payload (min 1)."""
    return max(1, round(len(text or "") / 4))


def _prompt_tokens(messages: list[dict]) -> int:
    total = 0
    for msg in messages or ():
        content = msg.get("content") if isinstance(msg, dict) else ""
        if isinstance(content, str):
            total += len(content)
        elif isinstance(content, list):
            total += sum(len(str(p.get("text") or "")) for p in content
                         if isinstance(p, dict))
    return max(1, round(total / 4))


def _usage(prompt_tokens: int, completion_tokens: int) -> dict:
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "prompt_tokens_details": {"cached_tokens": 0},
    }


def _chunk(model: str, delta: dict | None, *, finish_reason: str | None = None,
           usage: dict | None = None) -> str:
    """One ``data: {chunk}`` SSE line in the OpenAI chat.completion.chunk shape."""
    obj: dict = {
        "id": "chatcmpl-sim", "object": "chat.completion.chunk",
        "created": int(time.time()), "model": model, "choices": [],
    }
    if delta is not None or finish_reason is not None:
        obj["choices"] = [{"index": 0, "delta": delta or {},
                           "finish_reason": finish_reason}]
    if usage is not None:
        obj["usage"] = usage  # usage-only frame keeps choices == [] (OpenAI shape)
    return "data: " + json.dumps(obj, ensure_ascii=False) + "\n\n"


async def _stream(model: str, kind: str, text: str, prompt_tokens: int,
                  completion_tokens: int) -> AsyncIterator[str]:
    """Emit the SSE stream: role → paced content → finish → usage → [DONE]."""
    started = time.perf_counter()
    status = "200"
    try:
        async with ADMISSION.slot():
            ttft = LATENCY.ttft_seconds(kind)
            await asyncio.sleep(ttft)
            TTFT.observe(ttft)
            yield _chunk(model, {"role": "assistant"})
            delay = LATENCY.inter_token_seconds()
            first = True
            for token in stream_tokens(text):
                if not first:
                    await asyncio.sleep(delay)
                first = False
                yield _chunk(model, {"content": token})
            yield _chunk(model, {}, finish_reason="stop")
            yield _chunk(model, None, usage=_usage(prompt_tokens, completion_tokens))
            yield "data: [DONE]\n\n"
            TOKENS.labels("prompt").inc(prompt_tokens)
            TOKENS.labels("completion").inc(completion_tokens)
    finally:
        DURATION.labels(kind).observe(time.perf_counter() - started)
        REQUESTS.labels(kind, "true", status).inc()


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    """OpenAI chat-completions: stream when ``stream: true``, else a JSON body."""
    try:
        body = await request.json()
    except (ValueError, json.JSONDecodeError):
        return JSONResponse(status_code=400,
                            content={"error": {"message": "invalid JSON body"}})
    messages = body.get("messages") or []
    stream = bool(body.get("stream"))
    model = str(body.get("model") or CFG.model)
    kind, text = build_response(messages)
    prompt_tokens = _prompt_tokens(messages)
    completion_tokens = _estimate_tokens(text)

    if not ADMISSION.can_admit():
        ERRORS.labels("overload").inc()
        REQUESTS.labels(kind, str(stream).lower(), "503").inc()
        return JSONResponse(status_code=503, headers={"Retry-After": "1"},
                            content={"error": {"message": "llm-sim overloaded",
                                               "type": "overloaded"}})
    if LATENCY.should_error():
        ERRORS.labels("error_rate").inc()
        REQUESTS.labels(kind, str(stream).lower(), "500").inc()
        return JSONResponse(status_code=500,
                            content={"error": {"message": "llm-sim injected error",
                                               "type": "server_error"}})

    if stream:
        return StreamingResponse(
            _stream(model, kind, text, prompt_tokens, completion_tokens),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    started = time.perf_counter()
    async with ADMISSION.slot():
        await asyncio.sleep(LATENCY.ttft_seconds(kind))
        if kind != KIND_GUARD:
            await asyncio.sleep(completion_tokens * LATENCY.inter_token_seconds())
    DURATION.labels(kind).observe(time.perf_counter() - started)
    TOKENS.labels("prompt").inc(prompt_tokens)
    TOKENS.labels("completion").inc(completion_tokens)
    REQUESTS.labels(kind, "false", "200").inc()
    return JSONResponse(content={
        "id": "chatcmpl-sim", "object": "chat.completion",
        "created": int(time.time()), "model": model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                     "finish_reason": "stop"}],
        "usage": _usage(prompt_tokens, completion_tokens),
    })


@app.get("/v1/models")
async def models():
    """Minimal model listing (some clients probe it before completing)."""
    return {"object": "list", "data": [{"id": CFG.model, "object": "model",
                                        "owned_by": "llm-sim"}]}


@app.get("/healthz")
async def healthz():
    return {"status": "ok", "max_concurrency": CFG.max_concurrency,
            "inflight": ADMISSION.inflight, "queue_depth": ADMISSION.waiting,
            "slow_mode": CFG.slow_mode}


@app.get("/metrics")
async def metrics():
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/")
async def root():
    return {"service": "llm-sim", "purpose": "platform perf testing only",
            "model": CFG.model}
