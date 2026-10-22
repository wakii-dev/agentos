"""``openai_compat`` embedding backend — vLLM ``/v1/embeddings`` on card #2 (kb-v2-port
T-8, R-6).

Proves: the same ``query: ``/``passage: `` prefix contract as the local model, input
order restored by ``index``, every vector asserted against ``AGENTOS_EMBEDDING_DIM``
(mismatch ⇒ raise, never truncate), the canonical gateway's timeout + retry rule, no
localhost default and no fallback to another backend, and the existing latency/error
metrics at the one call site. HTTP is mocked at the gateway seam only
(``tools.http_gateway.fetch``). No model, no network.
"""
from __future__ import annotations

import json
import math

import httpx
import pytest

from services.runtime.activities.api_fetch import ApiFetchError
from services.runtime.knowledge import embedding, metrics, rerank_adapters
from services.runtime.knowledge.ingest import _embed_batch
from services.runtime.tools import http_gateway

E5 = "intfloat/multilingual-e5-base"
URL = "http://agentos-vllm-embedding-e5.agentos-infra.svc:8000/v1"


def _vec(seed: int, dim: int) -> list[float]:
    return [float((seed * 7 + i) % 11 + 1) for i in range(dim)]


class _Gateway:
    """Stands in for ``http_gateway.fetch``. Answers each request with one vector per
    input (REVERSED order, so a positional reader would be caught) unless a scripted
    reply (status/body tuple or exception) is queued."""

    def __init__(self, dim: int = 4, *script):
        self.dim = dim
        self.script = list(script)
        self.calls: list[dict] = []

    async def __call__(self, client, method, url, *, cap, policy, headers=None,
                       json_body=None, **_):
        self.calls.append({"url": url, "json": json_body, "headers": dict(headers or {}),
                           "policy": policy, "timeout": client.timeout, "cap": cap})
        if self.script:
            reply = self.script.pop(0)
            if isinstance(reply, BaseException):
                raise reply
            status, body = reply
        else:
            n = len(json_body["input"])
            body = {"object": "list", "model": json_body["model"],
                    "data": [{"index": i, "object": "embedding",
                              "embedding": _vec(i, self.dim)} for i in reversed(range(n))]}
            status = 200
        return http_gateway.HttpFetchResult(status_code=status,
                                            body=json.dumps(body).encode())


def _wrapped(httpx_exc: Exception) -> ApiFetchError:
    try:
        raise ApiFetchError("Lỗi gọi API") from httpx_exc
    except ApiFetchError as exc:
        return exc


@pytest.fixture
def no_sleep(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(rerank_adapters.time, "sleep", slept.append)
    return slept


def _provider(dim: int = 4, model: str = E5, api_key: str = ""):
    return embedding.OpenAICompatEmbeddingProvider(URL, model, dim, api_key=api_key)


class TestTheWire:
    def test_request_shape_prefix_and_endpoint(self, monkeypatch):
        gw = _Gateway()
        monkeypatch.setattr(http_gateway, "fetch", gw)
        _provider().embed(["Phép năm mấy ngày?"], kind="query")
        _provider().embed(["Điều 7. Nghỉ phép"], kind="passage")
        assert gw.calls[0]["url"] == f"{URL}/embeddings"
        assert gw.calls[0]["json"] == {"model": E5, "input": ["query: Phép năm mấy ngày?"],
                                       "encoding_format": "float"}
        assert gw.calls[1]["json"]["input"] == ["passage: Điều 7. Nghỉ phép"]

    def test_a_model_without_prefixes_is_sent_as_is(self, monkeypatch):
        gw = _Gateway()
        monkeypatch.setattr(http_gateway, "fetch", gw)
        _provider(model="BAAI/bge-m3").embed(["xin chào"], kind="query")
        assert gw.calls[0]["json"]["input"] == ["xin chào"]

    def test_vectors_come_back_in_input_order_and_normalised(self, monkeypatch):
        monkeypatch.setattr(http_gateway, "fetch", _Gateway())
        out = _provider().embed(["a", "b", "c"])
        for i, vec in enumerate(out):
            raw = _vec(i, 4)
            norm = math.sqrt(sum(v * v for v in raw))
            assert vec == pytest.approx([v / norm for v in raw])

    def test_a_large_input_is_split_into_batches_in_order(self, monkeypatch):
        gw = _Gateway()
        monkeypatch.setattr(http_gateway, "fetch", gw)
        n = embedding.OPENAI_COMPAT_BATCH + 3
        out = _provider().embed([f"t{i}" for i in range(n)])
        assert [len(c["json"]["input"]) for c in gw.calls] == [
            embedding.OPENAI_COMPAT_BATCH, 3]
        assert len(out) == n
        assert out[embedding.OPENAI_COMPAT_BATCH] == out[0]  # index 0 of batch 2

    def test_an_empty_input_makes_no_call(self, monkeypatch):
        gw = _Gateway()
        monkeypatch.setattr(http_gateway, "fetch", gw)
        assert _provider().embed([]) == [] and gw.calls == []

    def test_the_gateway_is_bounded_and_pinned(self, monkeypatch):
        gw = _Gateway()
        monkeypatch.setattr(http_gateway, "fetch", gw)
        _provider().embed(["a"])
        call = gw.calls[0]
        assert call["timeout"].read == embedding.OPENAI_COMPAT_TIMEOUT_S
        assert call["cap"] == embedding.OPENAI_COMPAT_RESPONSE_CAP_BYTES
        host = "agentos-vllm-embedding-e5.agentos-infra.svc"
        assert call["policy"].redirect == "reject"
        assert call["policy"].allowed_hosts == call["policy"].trusted_hosts == frozenset({host})

    def test_bearer_key_only_when_configured_and_never_in_repr(self, monkeypatch):
        gw = _Gateway()
        monkeypatch.setattr(http_gateway, "fetch", gw)
        keyed = _provider(api_key="test-key")
        keyed.embed(["a"])
        _provider().embed(["a"])
        assert gw.calls[0]["headers"]["Authorization"] == "Bearer test-key"
        assert "Authorization" not in gw.calls[1]["headers"]
        assert "test-key" not in repr(keyed)


class TestFailLoud:
    def test_a_dimension_mismatch_raises(self, monkeypatch):
        monkeypatch.setattr(http_gateway, "fetch", _Gateway(dim=5))
        with pytest.raises(embedding.EmbeddingDimensionError, match="AGENTOS_EMBEDDING_DIM=4"):
            _provider(dim=4).embed(["a"])

    def test_a_missing_vector_raises(self, monkeypatch):
        monkeypatch.setattr(http_gateway, "fetch", _Gateway(4, (200, {"data": [
            {"index": 0, "embedding": _vec(0, 4)}]})))
        with pytest.raises(embedding.EmbeddingWireError, match="no embedding returned"):
            _provider().embed(["a", "b"])

    def test_a_stray_index_raises(self, monkeypatch):
        monkeypatch.setattr(http_gateway, "fetch", _Gateway(4, (200, {"data": [
            {"index": 3, "embedding": _vec(0, 4)}]})))
        with pytest.raises(embedding.EmbeddingWireError, match="outside"):
            _provider().embed(["a"])

    def test_a_body_without_data_raises(self, monkeypatch):
        monkeypatch.setattr(http_gateway, "fetch", _Gateway(4, (200, {"error": "x"})))
        with pytest.raises(embedding.EmbeddingWireError):
            _provider().embed(["a"])

    def test_a_timeout_raises_without_retry(self, monkeypatch, no_sleep):
        gw = _Gateway(4, _wrapped(httpx.ReadTimeout("slow")))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        with pytest.raises(rerank_adapters.ModelEndpointError) as err:
            _provider().embed(["a"])
        assert err.value.reason == "timeout" and len(gw.calls) == 1 and no_sleep == []

    def test_connection_faults_are_retried_with_growing_jitter(self, monkeypatch, no_sleep):
        gw = _Gateway(4, _wrapped(httpx.ConnectError("refused")), (503, {"e": 1}))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        assert len(_provider().embed(["a"])) == 1
        assert len(gw.calls) == 3 == embedding.OPENAI_COMPAT_ATTEMPTS
        base = rerank_adapters.RETRY_BASE_DELAY_S
        assert base <= no_sleep[0] <= 2 * base and 2 * base <= no_sleep[1] <= 4 * base

    def test_retries_are_bounded(self, monkeypatch, no_sleep):
        gw = _Gateway(4, *([_wrapped(httpx.ConnectError("refused"))] * 5))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        with pytest.raises(rerank_adapters.ModelEndpointError):
            _provider().embed(["a"])
        assert len(gw.calls) == embedding.OPENAI_COMPAT_ATTEMPTS

    def test_a_4xx_is_not_retried(self, monkeypatch, no_sleep):
        gw = _Gateway(4, (404, {"error": "model not found"}))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        with pytest.raises(rerank_adapters.ModelEndpointError) as err:
            _provider().embed(["a"])
        assert err.value.status == 404 and len(gw.calls) == 1


@pytest.fixture
def compat_env(monkeypatch):
    monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "openai_compat")
    monkeypatch.setenv("AGENTOS_EMBEDDING_MODEL", E5)
    monkeypatch.setenv("AGENTOS_EMBEDDING_DIM", "4")
    monkeypatch.delenv("AGENTOS_EMBEDDING_API_KEY", raising=False)
    embedding.reset_provider_cache()
    yield monkeypatch
    embedding.reset_provider_cache()


class TestTheFactory:
    def test_no_base_url_fails_loud_with_no_fallback(self, compat_env):
        compat_env.delenv("AGENTOS_EMBEDDING_BASE_URL", raising=False)
        with pytest.raises(ValueError, match="AGENTOS_EMBEDDING_BASE_URL"):
            embedding.get_embedding_provider()

    def test_the_configured_endpoint_builds_the_provider(self, compat_env):
        compat_env.setenv("AGENTOS_EMBEDDING_BASE_URL", URL + "/")
        compat_env.setenv("AGENTOS_EMBEDDING_API_KEY", " k ")
        provider = embedding.get_embedding_provider()
        assert isinstance(provider, embedding.OpenAICompatEmbeddingProvider)
        assert (provider.base_url, provider.model_id, provider.dim) == (URL, E5, 4)
        assert provider._api_key == "k"
        assert isinstance(provider, embedding.EmbeddingProvider)

    def test_a_new_endpoint_yields_a_new_provider(self, compat_env):
        compat_env.setenv("AGENTOS_EMBEDDING_BASE_URL", "http://a:8000/v1")
        first = embedding.get_embedding_provider()
        assert embedding.get_embedding_provider() is first
        compat_env.setenv("AGENTOS_EMBEDDING_BASE_URL", "http://b:8000/v1")
        assert embedding.get_embedding_provider() is not first

    def test_an_unknown_backend_names_the_valid_ones(self, compat_env):
        compat_env.setenv("AGENTOS_EMBEDDING_BACKEND", "openai")
        with pytest.raises(ValueError, match="openai_compat"):
            embedding.get_embedding_provider()

    def test_a_failure_is_metered_and_propagates(self, compat_env, no_sleep):
        """No silent fallback: the error reaches the caller and the existing
        ``agentos_embedding_errors_total{backend=openai_compat}`` counts it."""
        compat_env.setenv("AGENTOS_EMBEDDING_BASE_URL", URL)
        compat_env.setattr(http_gateway, "fetch",
                           _Gateway(4, _wrapped(httpx.ReadTimeout("slow"))))
        errors = metrics.EMBED_ERRORS.labels(backend="openai_compat")
        before = errors._value.get()
        with pytest.raises(rerank_adapters.ModelEndpointError):
            _embed_batch(["a"], kind="query")
        assert errors._value.get() == before + 1

    def test_the_call_site_meters_latency_by_backend(self, compat_env):
        compat_env.setenv("AGENTOS_EMBEDDING_BASE_URL", URL)
        compat_env.setattr(http_gateway, "fetch", _Gateway(4))
        hist = metrics.EMBED_LATENCY.labels(backend="openai_compat")

        def count():
            return sum(s.value for f in hist.collect() for s in f.samples
                       if s.name.endswith("_count"))

        before = count()
        assert len(_embed_batch(["a", "b"], kind="passage")) == 2
        assert count() == before + 1
