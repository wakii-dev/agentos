"""TEI rerank backend — the kind/CPU lane (kb-v2-port S4, v2 parity).

Ported from v2 ``frt-aix-bo`` @ ``a51e47ba`` (``test_kb_rerank.py`` TEI cases). v3
delta: HTTP is mocked at the GATEWAY SEAM (``tools.http_gateway.fetch``), because the
adapter goes through the canonical gateway, and faults surface as
``ModelEndpointError`` (the shared transport), not raw ``httpx`` errors.

Red-when-reverted: dropping ``tei`` from ``RERANK_BACKENDS`` / the adapter factory, or
sending the vLLM shape (``documents`` / ``results[].relevance_score``) to TEI, fails
these tests. No model, no network, no DB.
"""
from __future__ import annotations

import httpx
import pytest

from services.runtime import kb_settings_store
from services.runtime.knowledge import metrics, rerank, rerank_adapters
from services.runtime.tools import http_gateway
from services.tests.test_kb_rerank import QUESTION, _fused_pool, _Gateway, _wrapped

#: TEI returns a BARE array, sorted by score (upstream ``router/src/http/types.rs``
#: ``RerankResponse(Vec<Rank>)``, ``Rank {index, text?, score}``) — the same shape the
#: dev machine's ``tei-reranker`` (cpu-arm64-1.9.4, BAAI/bge-reranker-base) returned on
#: 2026-10-21: ``[{"index":0,"score":0.6735954},{"index":1,"score":0.02274629}]``.
TEI_BODY = [{"index": 1, "score": 0.91}, {"index": 0, "score": 0.02}]
TEI_BASE = "http://host-reranker.agentos.svc.cluster.local:8081"


@pytest.fixture(autouse=True)
def _rerank_env(monkeypatch):
    for key in ("AGENTOS_RERANK_BACKEND", "AGENTOS_RERANK_BASE_URL",
                "AGENTOS_RERANK_MODEL", "AGENTOS_RERANK_TOP_K", "AGENTOS_RERANK_API_KEY",
                "AGENTOS_RERANK_TIMEOUT_S", "AGENTOS_RERANK_MAX_DOC_CHARS"):
        monkeypatch.delenv(key, raising=False)
    rerank.reset_provider_cache()
    yield
    rerank.reset_provider_cache()


@pytest.fixture
def no_sleep(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(rerank_adapters.time, "sleep", slept.append)
    return slept


class TestTheTeiWire:
    def test_the_request_is_the_tei_shape_and_scores_map_back_by_index(
            self, monkeypatch):
        gw = _Gateway((200, TEI_BODY))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        provider = rerank_adapters.TeiRerankProvider(TEI_BASE + "/", "", 6.0)
        assert provider.score("q", ["a", "b"]) == [0.02, 0.91]
        call = gw.calls[0]
        assert call["method"] == "POST" and call["url"] == TEI_BASE + "/rerank"
        # ``truncate`` is sent because TEI answers 413 instead of truncating when a
        # pair exceeds max_input_length (512 for bge-reranker-base) — a char cap is
        # not a token cap. TEI serves one model, so no ``model`` key.
        assert call["json"] == {"query": "q", "texts": ["a", "b"], "raw_scores": False,
                                "truncate": True, "truncation_direction": "right"}
        assert call["timeout"].read == 6.0
        policy = call["policy"]
        host = "host-reranker.agentos.svc.cluster.local"
        assert policy.redirect == "reject"
        assert policy.allowed_hosts == policy.trusted_hosts == frozenset({host})

    def test_the_bearer_key_is_never_sent_to_tei(self, monkeypatch):
        """The Marketplace key (vLLM lane) must not leak to a host-local server."""
        monkeypatch.setenv("AGENTOS_RERANK_API_KEY", "test-key")
        gw = _Gateway((200, TEI_BODY))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        provider = rerank_adapters.http_rerank_provider("tei", base_url=TEI_BASE, model="")
        provider.score("q", ["a", "b"])
        assert "Authorization" not in gw.calls[0]["headers"]
        assert not hasattr(provider, "_api_key")
        assert "test-key" not in repr(provider)

    def test_the_vllm_shape_is_a_wire_error_not_a_guess(self, monkeypatch):
        """A vLLM body (object with ``results``) reaching the TEI adapter = mis-deploy."""
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((200, {"results": [
            {"index": 0, "relevance_score": 0.5}]})))
        provider = rerank_adapters.TeiRerankProvider(TEI_BASE, "", 2.0)
        with pytest.raises(rerank_adapters.RerankWireError, match="list of results"):
            provider.score("q", ["a"])

    def test_a_hole_in_the_results_fails_loud(self, monkeypatch):
        monkeypatch.setattr(http_gateway, "fetch",
                            _Gateway((200, [{"index": 0, "score": 0.5}])))
        provider = rerank_adapters.TeiRerankProvider(TEI_BASE, "", 2.0)
        with pytest.raises(rerank_adapters.RerankWireError, match="no score returned"):
            provider.score("q", ["a", "b"])

    def test_an_index_outside_the_request_fails_loud(self, monkeypatch):
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((200, [
            {"index": 0, "score": 0.5}, {"index": 9, "score": 0.9}])))
        provider = rerank_adapters.TeiRerankProvider(TEI_BASE, "", 2.0)
        with pytest.raises(rerank_adapters.RerankWireError, match="outside the 2 sent"):
            provider.score("q", ["a", "b"])

    def test_a_413_is_a_status_fault_not_retried(self, monkeypatch, no_sleep):
        gw = _Gateway((413, {"error": "input too long"}))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        provider = rerank_adapters.TeiRerankProvider(TEI_BASE, "", 2.0)
        with pytest.raises(rerank_adapters.ModelEndpointError) as err:
            provider.score("q", ["a"])
        assert (err.value.reason, err.value.status, len(gw.calls)) == ("status", 413, 1)

    def test_a_connection_fault_is_retried_exactly_once(self, monkeypatch, no_sleep):
        gw = _Gateway(_wrapped(httpx.ConnectError("refused")),
                      (200, [{"index": 0, "score": 0.7}]))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        provider = rerank_adapters.TeiRerankProvider(TEI_BASE, "", 2.0)
        assert provider.score("q", ["a"]) == [0.7]
        assert len(gw.calls) == 2 and len(no_sleep) == 1

    def test_a_timeout_is_never_retried(self, monkeypatch, no_sleep):
        gw = _Gateway(_wrapped(httpx.ReadTimeout("too slow")))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        provider = rerank_adapters.TeiRerankProvider(TEI_BASE, "", 2.0)
        with pytest.raises(rerank_adapters.ModelEndpointError) as err:
            provider.score("q", ["a"])
        assert err.value.reason == "timeout" and len(gw.calls) == 1 and no_sleep == []

    def test_the_adapter_honours_the_provider_protocol(self):
        provider = rerank_adapters.TeiRerankProvider(TEI_BASE, "", 1.0)
        assert isinstance(provider, rerank.RerankProvider)
        assert provider.model_id == "tei-served-model"


class TestTheTeiBackendIsConfig:
    def test_tei_is_an_accepted_backend(self):
        assert "tei" in rerank.RERANK_BACKENDS

    def test_the_admin_choices_are_the_backends_minus_mock(self):
        """One source of truth: the admin enum cannot drift from the tier's set."""
        assert set(kb_settings_store.RERANK_ADMIN_BACKENDS) == (
            set(rerank.RERANK_BACKENDS) - {"mock"})

    def test_env_selects_the_tei_provider(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "tei")
        monkeypatch.setenv("AGENTOS_RERANK_BASE_URL", TEI_BASE)
        monkeypatch.setenv("AGENTOS_RERANK_MODEL", "BAAI/bge-reranker-base")
        monkeypatch.setenv("AGENTOS_RERANK_TIMEOUT_S", "6.0")
        provider = rerank.get_rerank_provider()
        assert isinstance(provider, rerank_adapters.TeiRerankProvider)
        assert (provider.backend, provider.model_id) == ("tei", "BAAI/bge-reranker-base")
        assert provider._timeout_s == 6.0

    def test_tei_without_a_base_url_is_a_loud_config_fault(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "tei")
        with pytest.raises(rerank.RerankConfigError, match="AGENTOS_RERANK_BASE_URL"):
            rerank.get_rerank_provider()


class TestTheTierOverTei:
    def test_the_tier_reorders_and_sends_only_the_redacted_question(self, monkeypatch):
        """End to end through ``rerank_hits``: §4.6 redaction applies to TEI too."""
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "tei")
        monkeypatch.setenv("AGENTOS_RERANK_BASE_URL", TEI_BASE)
        pool = _fused_pool()
        # Score = position from the end → the answer (last) comes first.
        body = [{"index": i, "score": float(i)} for i in range(len(pool))]
        gw = _Gateway((200, body))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        phone = "0912345678"
        out = rerank.rerank_hits(pool, query_text=f"{QUESTION}, gọi {phone}")
        assert out[0]["chunk_id"] == 99 and out[0][rerank.RANK_KEY] == 1
        sent = gw.calls[0]["json"]
        assert phone not in sent["query"] and "nghỉ phép" in sent["query"]
        assert len(sent["texts"]) == len(pool)

    def test_a_tei_outage_degrades_to_the_fused_order(self, monkeypatch, no_sleep):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "tei")
        monkeypatch.setenv("AGENTOS_RERANK_BASE_URL", TEI_BASE)
        monkeypatch.setattr(http_gateway, "fetch",
                            _Gateway(_wrapped(httpx.ConnectError("refused"))))
        before = metrics.RERANK_DEGRADED.labels(reason="endpoint")._value.get()
        pool = _fused_pool()
        order = [h["chunk_id"] for h in pool]
        out = rerank.rerank_hits(pool, query_text=QUESTION)
        assert [h["chunk_id"] for h in out] == order
        assert metrics.RERANK_DEGRADED.labels(reason="endpoint")._value.get() == before + 1


class TestHostileBodies:
    """T-22 pass 3: a NaN score or a doubly-reported index fails loud — never reaches the
    sort — and a malformed body degrades as ``shape`` (the backend answered), not as an
    outage."""

    @pytest.mark.parametrize("rows, match", [
        ([{"index": 0, "score": float("nan")}, {"index": 1, "score": 0.2}], "non-finite"),
        ([{"index": 0, "score": float("inf")}, {"index": 1, "score": 0.2}], "non-finite"),
        ([{"index": 0, "score": 0.1}, {"index": 0, "score": 0.9}], "scored twice"),
    ])
    def test_the_adapter_refuses(self, monkeypatch, rows, match):
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((200, rows)))
        provider = rerank_adapters.TeiRerankProvider(TEI_BASE, "", 2.0)
        with pytest.raises(rerank_adapters.RerankWireError, match=match):
            provider.score("q", ["a", "b"])

    def test_a_malformed_body_degrades_as_shape(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "tei")
        monkeypatch.setenv("AGENTOS_RERANK_BASE_URL", TEI_BASE)
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((200, {"results": []})))
        before = metrics.RERANK_DEGRADED.labels(reason="shape")._value.get()
        pool = _fused_pool()
        order = [h["chunk_id"] for h in pool]
        out = rerank.rerank_hits(pool, query_text=QUESTION)
        assert [h["chunk_id"] for h in out] == order
        assert metrics.RERANK_DEGRADED.labels(reason="shape")._value.get() == before + 1
