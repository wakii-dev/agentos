"""Reranker on a multi-model gateway + component health (kb-learning-loop R-6, R-7).

Measured on CI 2026-10-29: the H100 rerank gateway speaks the TEI shape but routes on
``model`` (400 without it, 404 for an id it does not serve), and the deployed base URL
already ended in ``/rerank`` so every turn called ``…/rerank/rerank`` → 404, degraded
to the fused order, and nobody noticed for days. These tests pin the three fixes:

* the TEI adapter sends ``model`` when one is configured (and still not otherwise);
* a base URL ending in ``/rerank`` is a loud config error, never silently rewritten;
* every rerank fault — turn or probe — becomes a STATE in ``component_health`` that
  ``GET /kb/quality/health`` serves to the Dashboard AI tab.

HTTP is mocked at the gateway seam (``tools.http_gateway.fetch``), as in
``test_kb_rerank.py``. No model, no network.
"""
from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api.auth import current_principal
from services.runtime.ai import metrics as ai_metrics
from services.runtime.knowledge import component_health, rerank, rerank_adapters
from services.runtime.tools import http_gateway
from services.tests.test_kb_rerank import QUESTION, _fused_pool, _Gateway, _wrapped

from ._kb_identity import fake_idp, principal  # noqa: F401 - autouse fixture

GATEWAY_ROOT = "http://h100-gateway.example.test:8090"
MODEL = "BAAI/bge-reranker-v2-m3"
TEI_BODY = [{"index": 1, "score": 0.91}, {"index": 0, "score": 0.02}]


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for key in ("AGENTOS_RERANK_BACKEND", "AGENTOS_RERANK_BASE_URL",
                "AGENTOS_RERANK_MODEL", "AGENTOS_RERANK_TOP_K", "AGENTOS_RERANK_API_KEY",
                "AGENTOS_RERANK_TIMEOUT_S", "AGENTOS_RERANK_MAX_DOC_CHARS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(rerank_adapters.time, "sleep", lambda _s: None)
    rerank.reset_provider_cache()
    component_health.reset()
    yield
    rerank.reset_provider_cache()
    component_health.reset()


def _tei_env(monkeypatch, base: str = GATEWAY_ROOT, model: str = MODEL) -> None:
    monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "tei")
    monkeypatch.setenv("AGENTOS_RERANK_BASE_URL", base)
    monkeypatch.setenv("AGENTOS_RERANK_MODEL", model)


def _gauge(component: str) -> float:
    return ai_metrics.KB_COMPONENT_HEALTHY.labels(component=component)._value.get()


# ── R-7: the wire ────────────────────────────────────────────────────────────


class TestTeiSendsTheConfiguredModel:
    def test_a_configured_model_is_sent_to_the_gateway(self, monkeypatch):
        gw = _Gateway((200, TEI_BODY))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        provider = rerank_adapters.TeiRerankProvider(GATEWAY_ROOT, MODEL, 2.0)
        assert provider.score("q", ["a", "b"]) == [0.02, 0.91]
        call = gw.calls[0]
        assert call["url"] == GATEWAY_ROOT + "/rerank"
        assert call["json"]["model"] == MODEL
        assert call["json"]["texts"] == ["a", "b"] and "documents" not in call["json"]

    def test_no_model_configured_sends_none(self, monkeypatch):
        """A single-model TEI server serves its own ``--model-id``."""
        gw = _Gateway((200, TEI_BODY))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        rerank_adapters.TeiRerankProvider(GATEWAY_ROOT, "  ", 2.0).score("q", ["a", "b"])
        assert "model" not in gw.calls[0]["json"]

    def test_the_factory_passes_the_model_through_config(self, monkeypatch):
        _tei_env(monkeypatch)
        gw = _Gateway((200, TEI_BODY))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        pool = _fused_pool()[:2]
        rerank.rerank_hits(pool, query_text=QUESTION)
        assert gw.calls[0]["json"]["model"] == MODEL


class TestTheBaseUrlRule:
    @pytest.mark.parametrize("base", [GATEWAY_ROOT + "/rerank", GATEWAY_ROOT + "/rerank/",
                                      GATEWAY_ROOT + "/v1/ReRank"])
    def test_a_base_url_ending_in_rerank_is_a_config_error(self, base):
        with pytest.raises(rerank.RerankConfigError) as err:
            rerank_adapters.http_rerank_provider("tei", base_url=base, model=MODEL,
                                                 timeout_s=2.0)
        assert "must not end with /rerank" in str(err.value)
        assert "h100-gateway" not in str(err.value)  # path only, never the host

    def test_a_prefix_or_root_is_accepted(self):
        for base in (GATEWAY_ROOT, GATEWAY_ROOT + "/v1", GATEWAY_ROOT + "/reranker"):
            rerank_adapters.http_rerank_provider("tei", base_url=base, model=MODEL,
                                                 timeout_s=2.0)

    def test_the_turn_degrades_and_health_says_misconfigured(self, monkeypatch):
        _tei_env(monkeypatch, base=GATEWAY_ROOT + "/rerank")
        gw = _Gateway((200, TEI_BODY))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        pool = _fused_pool()
        assert rerank.rerank_hits(pool, query_text=QUESTION) is pool
        assert gw.calls == []  # never called …/rerank/rerank
        st = component_health.state("rerank")
        assert (st.status, st.reason, st.source) == ("misconfigured", "config", "turn")
        assert _gauge("rerank") == 0


# ── R-6: health from turns ───────────────────────────────────────────────────


class TestTurnsFeedHealth:
    def test_a_404_on_a_turn_is_misconfigured_and_counts_up(self, monkeypatch):
        _tei_env(monkeypatch)
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((404, {"error": "no route"})))
        for _ in range(3):
            rerank.rerank_hits(_fused_pool(), query_text=QUESTION)
        st = component_health.state("rerank")
        assert (st.status, st.reason, st.http_status) == ("misconfigured", "http_404", 404)
        assert st.consecutive_failures == 3 and st.backend == "tei" and st.model == MODEL

    def test_a_400_without_model_is_misconfigured(self, monkeypatch):
        _tei_env(monkeypatch, model="")
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((400, {"error": "model"})))
        rerank.rerank_hits(_fused_pool(), query_text=QUESTION)
        assert component_health.state("rerank").reason == "http_400"

    def test_a_timeout_is_degraded_not_misconfigured(self, monkeypatch):
        _tei_env(monkeypatch)
        monkeypatch.setattr(http_gateway, "fetch",
                            _Gateway(_wrapped(httpx.ReadTimeout("slow"))))
        rerank.rerank_hits(_fused_pool(), query_text=QUESTION)
        st = component_health.state("rerank")
        assert (st.status, st.reason) == ("degraded", "timeout")

    def test_a_wrong_shape_is_misconfigured(self, monkeypatch):
        _tei_env(monkeypatch)
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((200, {"results": []})))
        rerank.rerank_hits(_fused_pool(), query_text=QUESTION)
        assert component_health.state("rerank").reason == "shape"

    def test_a_success_after_faults_resets_to_ok(self, monkeypatch):
        _tei_env(monkeypatch)
        body = [{"index": i, "score": float(i)} for i in range(6)]
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((404, {}), (200, body)))
        rerank.rerank_hits(_fused_pool(), query_text=QUESTION)
        rerank.rerank_hits(_fused_pool(), query_text=QUESTION)
        st = component_health.state("rerank")
        assert (st.status, st.consecutive_failures, st.source) == ("ok", 0, "turn")
        assert st.last_ok_at is not None and _gauge("rerank") == 1

    def test_an_empty_pool_is_not_a_component_fault(self, monkeypatch):
        _tei_env(monkeypatch)
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((200, TEI_BODY)))
        rerank.rerank_hits([{"text": ""}, {"text": " "}], query_text=QUESTION)
        assert component_health.state("rerank").status == "unknown"


# ── R-6/R-7: the probe + snapshot ────────────────────────────────────────────


class TestProbeAndSnapshot:
    def test_an_unobserved_component_is_probed_on_first_read(self, monkeypatch):
        _tei_env(monkeypatch)
        monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "mock")
        gw = _Gateway((200, TEI_BODY))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        snap = component_health.snapshot()
        assert snap["status"] == "ok"
        by = {c["component"]: c for c in snap["components"]}
        assert by["rerank"]["status"] == "ok" and by["rerank"]["source"] == "probe"
        assert by["embedding"]["status"] == "ok"
        assert gw.calls[0]["json"]["texts"] == list(component_health.PROBE_PASSAGES)

    def test_a_fresh_observation_is_not_reprobed_until_refresh(self, monkeypatch):
        _tei_env(monkeypatch)
        monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "mock")
        gw = _Gateway((200, TEI_BODY))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        component_health.snapshot()
        component_health.snapshot()
        assert len(gw.calls) == 1
        component_health.snapshot(refresh=True)
        assert len(gw.calls) == 2

    def test_the_ci_misconfig_probe_is_red(self, monkeypatch):
        """The 2026-10-29 CI shape: vLLM backend + base URL already ending in /rerank."""
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "vllm")
        monkeypatch.setenv("AGENTOS_RERANK_BASE_URL", GATEWAY_ROOT + "/rerank")
        monkeypatch.setenv("AGENTOS_RERANK_MODEL", MODEL)
        monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "mock")
        snap = component_health.snapshot()
        assert snap["status"] == "degraded"
        rr = next(c for c in snap["components"] if c["component"] == "rerank")
        assert (rr["status"], rr["reason"]) == ("misconfigured", "config")

    def test_a_vllm_shape_against_the_tei_gateway_is_red(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "vllm")
        monkeypatch.setenv("AGENTOS_RERANK_BASE_URL", GATEWAY_ROOT)
        monkeypatch.setenv("AGENTOS_RERANK_MODEL", MODEL)
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((422, {"detail": "texts"})))
        st = component_health.probe_rerank()
        assert (st.status, st.reason, st.http_status) == ("misconfigured", "http_422", 422)

    def test_backend_off_reports_off(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "mock")
        snap = component_health.snapshot()
        rr = next(c for c in snap["components"] if c["component"] == "rerank")
        assert rr["status"] == "off" and snap["status"] == "ok"

    def test_a_local_embedding_model_is_not_loaded_by_a_probe(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "local")
        st = component_health.probe_embedding()
        assert (st.status, st.reason) == ("unknown", "not_probed_local")

    def test_a_probe_counts_its_outcome(self, monkeypatch):
        _tei_env(monkeypatch)
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((404, {})))
        metric = ai_metrics.KB_COMPONENT_PROBE.labels(component="rerank",
                                                      outcome="misconfigured")
        before = metric._value.get()
        component_health.probe_rerank()
        assert metric._value.get() == before + 1

    def test_the_state_never_carries_the_endpoint_url(self, monkeypatch):
        _tei_env(monkeypatch)
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((404, {})))
        component_health.probe_rerank()
        assert "h100-gateway" not in repr(component_health.state("rerank").as_dict())


# ── R-6: the API the Dashboard AI tab reads ──────────────────────────────────


def _client(*roles: str) -> TestClient:
    from services.api import routes_kb_quality
    from services.api.error_handlers import app_exception_handler
    from services.api.errors import AppException

    app = FastAPI()
    app.add_exception_handler(AppException, app_exception_handler)
    app.include_router(routes_kb_quality.router)
    app.dependency_overrides[current_principal] = lambda: principal("h.user", roles, "t1")
    return TestClient(app, raise_server_exceptions=False)


class TestHealthRoute:
    def test_kb_admin_reads_the_health_shape(self, monkeypatch):
        _tei_env(monkeypatch)
        monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "mock")
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((404, {})))
        res = _client("platform.admin").get("/kb/quality/health?refresh=true")
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["status"] == "degraded" and body["ttl_s"] == component_health.PROBE_TTL_S
        rr = next(c for c in body["components"] if c["component"] == "rerank")
        assert set(rr) == {"component", "status", "reason", "http_status", "backend",
                           "model", "source", "checked_at", "last_ok_at",
                           "consecutive_failures"}
        assert (rr["status"], rr["http_status"]) == ("misconfigured", 404)

    def test_without_kb_admin_the_health_is_closed(self):
        assert _client().get("/kb/quality/health").status_code == 403
