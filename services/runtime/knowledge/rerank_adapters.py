"""Wire to the self-hosted KB model endpoints (vLLM/TEI rerank + embeddings, card #2).

Ported from v2 ``frt-aix-bo`` @ ``a51e47ba`` (``knowledge/rerank_adapters.py``, incl.
the Bearer-key fix ``1da8cd3f``) by spec ``kb-v2-port`` T-8 (R-5, R-6).
:mod:`services.runtime.knowledge.rerank` owns the tier (backend choice, budget,
failure policy); :mod:`services.runtime.knowledge.embedding` owns the embedding
backend. This module owns only the **wire**: one transport
(:func:`post_model_json`) and the two rerank adapters — vLLM (card #2, CI/prod) and HF
text-embeddings-inference (``tei``, the kind/CPU lane on the dev machine; restored from
v2 by kb-v2-port S4 because the Marketplace key has no rerank entitlement on kind).

**Transport — the canonical HTTP gateway, not a second client.** Every POST goes
through :func:`services.runtime.tools.http_gateway.fetch` (rules §13.1.3): the host
is pinned to one vetted IP, redirects are REJECTED, and the response body is
byte-capped. The endpoint is operator config (never user input), so its own host is
both the only ``allowed_hosts`` entry and the ``trusted_hosts`` entry that lets an
in-cluster Service resolve to a private address over plain ``http``; loopback,
link-local/metadata and reserved ranges stay blocked. The gateway is async while
retrieval and ingest are sync, so :func:`_run_sync` drives it (on a worker thread when
the caller already sits inside an event loop).

**Retry — one rule for both endpoints** (v2 rule, the reasoning of
``ai.guard.retry``): only the transient CONNECTION class (refused/reset, or a
``502``/``503``) is retried, with the shared jitter formula
(``store_boot.jittered_delay``). A TIMEOUT has already spent the budget and is never
retried — doubling it would blow an end-user turn's latency target. Exhausted
attempts raise :class:`ModelEndpointError`; the caller decides (rerank degrades to
the fused order and counts it, embedding fails loud). There is no other fallback and
never an outside provider (rules §4.1).

Wire contract (Context7 ``/vllm-project/vllm``, *pooling_models/scoring*, re-checked
2026-10-21): ``POST {base}/rerank`` (vLLM serves ``/rerank``, ``/v1/rerank`` and
``/v2/rerank``) request ``{model, query, documents: [str], top_n?}``; response
``{id, model, usage, results: [{index, document: {text}, relevance_score}]}`` sorted
BY SCORE — ``index`` is the only safe way back to the caller's order. Only
``query``/``documents`` (+ ``model`` when configured) are sent: every optional knob is
version-dependent and a server that rejects one fails the whole request.

TEI wire (v2 contract, re-checked against the live ``cpu-arm64-1.9`` container
2026-10-21): ``POST {base}/rerank`` request ``{query, texts: [str], raw_scores: false,
truncate: true, truncation_direction: "right"}``; response a BARE array
``[{index, score}]`` sorted by score. ``truncate`` is sent because TEI answers 413
instead of truncating when a pair exceeds ``max_input_length`` (512 for
``bge-reranker-base``) — a char cap is not a token cap. No Bearer key (a host-local
server). ``model`` is sent ONLY when one is configured (kb-learning-loop R-7): a
single-model TEI server serves its own ``--model-id`` and needs none, while a
multi-model gateway speaking the TEI shape (the H100 rerank gateway, measured
2026-10-29) answers 400 without it and 404 for an id it does not serve.

**Base URL rule (R-7).** ``AGENTOS_RERANK_BASE_URL`` is the server PREFIX; the adapter
appends ``/rerank`` (``config_tunables.get_rerank_base_url``). A value that already
ends in ``/rerank`` would call ``…/rerank/rerank`` on every turn (the 2026-10-29 CI
outage), so :func:`http_rerank_provider` refuses it as a :class:`RerankConfigError`
instead of silently rewriting operator config.
"""
from __future__ import annotations

import asyncio
import logging
import math
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Coroutine
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

#: HTTP statuses that mean "this backend is momentarily gone" — the
#: ``guard.retry.RETRY_STATUSES`` cut. ``504`` (gateway TIMEOUT) and ``429`` (rate
#: limit, where retrying makes it worse) are deliberately absent.
RETRY_STATUSES = frozenset({502, 503})

#: Base delay for the jittered connection retry (seconds); doubles per attempt.
#: Short: the faults it covers are immediate, and a turn's latency is the constraint.
RETRY_BASE_DELAY_S = 0.05

#: Response byte cap for a rerank call (scores for ≤ ``AGENTOS_RERANK_TOP_K``
#: passages, plus the echoed document text vLLM includes).
RERANK_RESPONSE_CAP_BYTES = 4 * 1024 * 1024

#: ``ModelEndpointError.reason`` — a closed set (safe as a log/metric label).
ENDPOINT_FAULTS = ("timeout", "connection", "status", "blocked", "body")


class ModelEndpointError(RuntimeError):
    """A self-hosted model endpoint did not return a usable response.

    ``reason`` ∈ :data:`ENDPOINT_FAULTS`; ``status`` is the HTTP status when there
    was one. The message carries the URL without query string, never a header (the
    Bearer key lives only in the request headers)."""

    def __init__(self, message: str, *, reason: str, status: int | None = None):
        self.reason = reason
        self.status = status
        super().__init__(message)


class RerankWireError(RuntimeError):
    """A 2xx rerank body that does not match the documented contract.

    Raised instead of guessing: a reranker whose body we cannot read must leave the
    fused order alone (the tier counts ``reason="shape"``), never contribute a
    half-parsed ranking."""


def _run_sync(make_coro: Callable[[], Coroutine[Any, Any, Any]]) -> Any:
    """Run the async gateway from sync code.

    ``asyncio.run`` cannot nest inside a running loop (an async route or Temporal
    activity that calls retrieval inline), so in that case the coroutine runs on its
    own loop in a one-shot worker thread; the caller blocks either way."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(make_coro())
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, make_coro()).result()


def _classify(exc: BaseException) -> str:
    """Map a gateway failure onto :data:`ENDPOINT_FAULTS`.

    The gateway wraps every ``httpx.HTTPError`` in ``ApiFetchError`` *from* the
    original, so the httpx class is read structurally off ``__cause__`` — never off
    the message. ``TimeoutException`` and ``NetworkError`` are disjoint siblings under
    ``TransportError`` (httpx public hierarchy), so a timeout cannot be admitted as a
    connection fault."""
    cause = exc.__cause__ if exc.__cause__ is not None else exc
    if isinstance(cause, httpx.TimeoutException):
        return "timeout"
    if isinstance(cause, (httpx.NetworkError, httpx.RemoteProtocolError)):
        return "connection"
    if getattr(exc, "reason", "") in ("ssrf", "redirect", "oversize"):
        return "blocked"
    # A DNS miss (``getaddrinfo`` → OSError) is the in-cluster "Service not ready"
    # shape; any other transport error is a connection fault. A bad URL has no cause.
    if isinstance(cause, (httpx.TransportError, OSError)):
        return "connection"
    return "blocked"


def _post_once(url: str, payload: dict[str, Any], *, timeout_s: float, api_key: str,
               cap_bytes: int) -> Any:
    """One POST through the gateway; returns parsed JSON or raises
    :class:`ModelEndpointError`. ``api_key`` goes ONLY into the header."""
    import json

    from services.runtime._engine_stub import _EngineRemoved, EngineRemovedClass
    ApiFetchError = EngineRemovedClass
    _safe_url = _EngineRemoved('_safe_url')
    from services.runtime._engine_stub import _EngineRemoved, EngineRemovedClass
    HttpFetchPolicy = EngineRemovedClass
    fetch = _EngineRemoved('fetch')

    host = urlparse(url).hostname or ""
    policy = HttpFetchPolicy(redirect="reject", allowed_hosts=frozenset({host}),
                             trusted_hosts=frozenset({host}))
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    async def _call():
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout_s),
                                     follow_redirects=False) as client:
            return await fetch(client, "POST", url, cap=cap_bytes, policy=policy,
                               headers=headers, json_body=payload)

    try:
        result = _run_sync(_call)
    except ApiFetchError as exc:
        reason = _classify(exc)
        raise ModelEndpointError(f"{_safe_url(url)}: {reason} ({exc})",
                                 reason=reason) from exc
    if result.status_code >= 400:
        reason = "connection" if result.status_code in RETRY_STATUSES else "status"
        raise ModelEndpointError(f"{_safe_url(url)} returned {result.status_code}",
                                 reason=reason, status=result.status_code)
    try:
        return json.loads(result.body)
    except ValueError as exc:
        raise ModelEndpointError(f"{_safe_url(url)}: body is not JSON",
                                 reason="body", status=result.status_code) from exc


def post_model_json(url: str, payload: dict[str, Any], *, timeout_s: float,
                    api_key: str = "", cap_bytes: int, attempts: int = 2) -> Any:
    """POST ``payload`` to a self-hosted model endpoint and return the parsed JSON.

    Retries only ``reason="connection"`` faults, up to ``attempts`` calls in total,
    with jittered exponential backoff; anything else (timeout, 4xx/5xx other than
    502/503, a blocked address, a non-JSON body) raises on the first occurrence."""
    from services.runtime.store_boot import jittered_delay

    if attempts < 1:
        raise ValueError("attempts must be >= 1")
    delay = RETRY_BASE_DELAY_S
    for attempt in range(1, attempts + 1):
        try:
            return _post_once(url, payload, timeout_s=timeout_s, api_key=api_key,
                              cap_bytes=cap_bytes)
        except ModelEndpointError as exc:
            if exc.reason != "connection" or attempt == attempts:
                raise
            wait = jittered_delay(delay)
            logger.warning("model endpoint: connection fault (%s) — retry %d/%d in "
                           "%.0f ms", exc, attempt, attempts - 1, wait * 1000)
            time.sleep(wait)
            delay *= 2
    raise AssertionError("unreachable")  # pragma: no cover - loop always returns/raises


def _scores_by_index(rows: Any, *, count: int,
                     score_field: str = "relevance_score") -> list[float]:
    """Map ``[{index, <score_field>}, …]`` back onto the caller's input order.

    ``score_field`` is ``relevance_score`` (vLLM) or ``score`` (TEI).

    Fails loud (:class:`RerankWireError`) on a body that is not a list of objects,
    an index outside the request, a non-numeric or non-finite score (``json`` parses
    ``NaN``; a NaN poisons the sort), an index reported twice, or a MISSING score for
    any input passage — a hole would otherwise be silently filled and bury a passage
    the reranker simply did not report."""
    if not isinstance(rows, list):
        raise RerankWireError(f"expected a list of results, got {type(rows).__name__}")
    out: list[float | None] = [None] * count
    for row in rows:
        if not isinstance(row, dict):
            raise RerankWireError(f"result is not an object: {type(row).__name__}")
        try:
            idx = int(row["index"])
            score = float(row[score_field])
        except (KeyError, TypeError, ValueError) as exc:
            raise RerankWireError(f"result missing index/{score_field}: {exc}") from exc
        if not 0 <= idx < count:
            raise RerankWireError(f"result index {idx} outside the {count} sent")
        if not math.isfinite(score):
            raise RerankWireError(f"non-finite score for passage {idx}: {score}")
        if out[idx] is not None:
            raise RerankWireError(f"passage {idx} scored twice")
        out[idx] = score
    missing = [i for i, v in enumerate(out) if v is None]
    if missing:
        raise RerankWireError(f"no score returned for passage(s) {missing[:5]}")
    return [float(v) for v in out]  # type: ignore[arg-type]


class VllmRerankProvider:
    """vLLM ``POST {base}/rerank`` (Cohere/Jina shape) — card #2, CI + prod."""

    backend = "vllm"

    def __init__(self, base_url: str, model: str, timeout_s: float, api_key: str = ""):
        self.base_url = base_url.rstrip("/")
        self.model_id = model
        self._timeout_s = timeout_s
        self._api_key = api_key  # private: never part of repr/metric/log

    def __repr__(self) -> str:
        return f"VllmRerankProvider(base_url={self.base_url!r}, model={self.model_id!r})"

    def score(self, query: str, passages: list[str]) -> list[float]:
        payload: dict[str, Any] = {"query": query, "documents": passages}
        if self.model_id:
            payload["model"] = self.model_id
        data = post_model_json(f"{self.base_url}/rerank", payload,
                               timeout_s=self._timeout_s, api_key=self._api_key,
                               cap_bytes=RERANK_RESPONSE_CAP_BYTES, attempts=2)
        if not isinstance(data, dict):
            raise RerankWireError(f"expected an object, got {type(data).__name__}")
        return _scores_by_index(data.get("results"), count=len(passages))


class TeiRerankProvider:
    """HF text-embeddings-inference ``POST {base}/rerank`` — kind/CPU lane (v2 parity)."""

    backend = "tei"

    def __init__(self, base_url: str, model: str, timeout_s: float):
        self.base_url = base_url.rstrip("/")
        # A single-model TEI server serves its own ``--model-id``: with no model
        # configured nothing is sent. A configured model IS sent — a multi-model
        # gateway in TEI shape routes on it (R-7).
        self._wire_model = (model or "").strip()
        self.model_id = self._wire_model or "tei-served-model"
        self._timeout_s = timeout_s

    def __repr__(self) -> str:
        return f"TeiRerankProvider(base_url={self.base_url!r}, model={self.model_id!r})"

    def score(self, query: str, passages: list[str]) -> list[float]:
        payload: dict[str, Any] = {"query": query, "texts": passages,
                                   "raw_scores": False, "truncate": True,
                                   "truncation_direction": "right"}
        if self._wire_model:
            payload["model"] = self._wire_model
        data = post_model_json(f"{self.base_url}/rerank", payload,
                               timeout_s=self._timeout_s,
                               cap_bytes=RERANK_RESPONSE_CAP_BYTES, attempts=2)
        return _scores_by_index(data, count=len(passages), score_field="score")


def check_rerank_base_url(base_url: str) -> None:
    """Refuse a base URL that already carries the ``/rerank`` route (R-7).

    The adapter appends ``/rerank`` (the documented contract of
    ``config_tunables.get_rerank_base_url``), so such a value can only ever reach
    ``…/rerank/rerank``. Fail loud with the fix in the message rather than rewrite
    operator config silently. Only the PATH is echoed — never the host."""
    from services.runtime._engine_stub import EngineRemovedClass
    RerankConfigError = EngineRemovedClass

    path = (urlparse(base_url).path or "").rstrip("/")
    if path.lower().endswith("/rerank"):
        raise RerankConfigError(
            f"AGENTOS_RERANK_BASE_URL must not end with /rerank (path {path!r}): the "
            "adapter appends /rerank itself — set the server root/prefix instead")


def http_rerank_provider(backend: str, *, base_url: str, model: str,
                         timeout_s: float | None = None):
    """Build the HTTP provider for ``backend`` (``vllm`` | ``tei``).

    Raises :class:`services.runtime.knowledge.rerank.RerankConfigError` when the
    endpoint is not configured: there is **no localhost default** for a rerank backend
    (the ``config_llm._LLM_NO_DEFAULT_BASE_URL_TIERS`` posture), so a tier switched on
    without its endpoint is a loud mis-deploy rather than a tier that never works.

    ``timeout_s`` is what :func:`~.rerank.get_rerank_provider` resolved (and keyed its
    cache on); ``None`` resolves the ``kb.rerank.timeout_s`` setting here."""
    from services.api.config.tunables import get_rerank_api_key

    from services.runtime._engine_stub import _EngineRemoved, EngineRemovedClass
    effective = _EngineRemoved('effective')

    from services.runtime._engine_stub import _EngineRemoved
    RerankConfigError = EngineRemovedClass

    if backend not in ("vllm", "tei"):
        raise RerankConfigError(f"no HTTP rerank adapter for backend={backend!r}")
    if not base_url:
        raise RerankConfigError(
            f"rerank backend={backend!r} requires AGENTOS_RERANK_BASE_URL "
            "(no localhost default — set the endpoint or use backend=off)")
    check_rerank_base_url(base_url)
    budget = float(effective("kb.rerank.timeout_s")) if timeout_s is None else float(timeout_s)
    if backend == "tei":
        # Host-local server: the Bearer key (a Marketplace credential) is never sent.
        return TeiRerankProvider(base_url=base_url, model=model, timeout_s=budget)
    return VllmRerankProvider(base_url=base_url, model=model, timeout_s=budget,
                              api_key=get_rerank_api_key())


__all__ = ["ENDPOINT_FAULTS", "ModelEndpointError", "RerankWireError",
           "check_rerank_base_url",
           "TeiRerankProvider", "VllmRerankProvider", "http_rerank_provider",
           "post_model_json"]
