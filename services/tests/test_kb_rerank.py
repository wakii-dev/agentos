"""Semantic rerank tier + the vLLM wire (kb-v2-port T-8, R-5; v2 kb-quality-wave-2 R-1).

Ported from v2 ``frt-aix-bo`` @ ``a51e47ba`` (``test_kb_rerank.py``). v3 deltas:

* the tier is exercised at :func:`rerank.rerank_hits` — the ``hybrid._fuse`` insertion
  point (cut AFTER rerank, tenant precedence first) is pinned by the retrieval merge
  T-6, which owns ``hybrid``;
* the TEI wire (kind/CPU lane, restored by kb-v2-port S4) lives in
  ``test_kb_rerank_tei.py``;
* HTTP is mocked at the GATEWAY SEAM only (``tools.http_gateway.fetch``), because the
  adapter now goes through the canonical gateway instead of its own ``httpx.Client``.

No model, no network, no DB.
"""
from __future__ import annotations

import ast
import asyncio
import json
import pathlib
import subprocess
import sys

import httpx
import pytest

from services.api import config_tunables
from services.runtime.activities.api_fetch import ApiFetchError
from services.runtime.knowledge import metrics, rerank, rerank_adapters
from services.runtime.tools import http_gateway

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _rerank_env(monkeypatch):
    """Every test starts from the production default (tier OFF) and a cold cache."""
    for key in ("AGENTOS_RERANK_BACKEND", "AGENTOS_RERANK_BASE_URL",
                "AGENTOS_RERANK_MODEL", "AGENTOS_RERANK_TOP_K", "AGENTOS_RERANK_API_KEY",
                "AGENTOS_RERANK_TIMEOUT_S", "AGENTOS_RERANK_MAX_DOC_CHARS"):
        monkeypatch.delenv(key, raising=False)
    rerank.reset_provider_cache()
    yield
    rerank.reset_provider_cache()


def _counter_value(reason: str) -> float:
    return metrics.RERANK_DEGRADED.labels(reason=reason)._value.get()


QUESTION = "nghỉ phép năm được bao nhiêu ngày"
_ANSWER_TEXT = "Chế độ nghỉ phép năm: nhân viên được nghỉ phép năm 12 ngày mỗi năm"
_DECOYS = (
    "Quy định đồng phục: nhân viên shop mặc đồng phục theo mẫu",
    "Nghỉ không lương: thủ tục xin nghỉ không lương tại cửa hàng",
    "Quy định chấm công: nhân viên chấm công mỗi ngày",
    "Chế độ bảo hiểm: nhân viên tham gia bảo hiểm theo luật",
    "Quy định công tác: nhân viên đi công tác được thanh toán",
)


def _fused_pool() -> list[dict]:
    """A fused pool (RRF order) whose answering chunk sits LAST, at rank 6."""
    pool = [{"chunk_id": i + 1, "text": t, "section_path": ""}
            for i, t in enumerate(_DECOYS)]
    pool.append({"chunk_id": 99, "text": _ANSWER_TEXT, "section_path": ""})
    return pool


class TestTheTier:
    def test_the_tier_promotes_the_answer_to_the_front(self, monkeypatch):
        """Red when the tier is removed: rank 6 must reach the head of the pool."""
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "mock")
        out = rerank.rerank_hits(_fused_pool(), query_text=QUESTION)
        assert out[0]["chunk_id"] == 99
        assert out[0][rerank.SCORE_KEY] > out[1][rerank.SCORE_KEY]
        assert out[0][rerank.RANK_KEY] == 1

    def test_with_the_backend_off_the_pool_is_untouched(self):
        pool = _fused_pool()
        out = rerank.rerank_hits(pool, query_text=QUESTION)
        assert out is pool
        assert [h["chunk_id"] for h in out] == [1, 2, 3, 4, 5, 99]
        assert all(rerank.SCORE_KEY not in h for h in out)

    def test_the_question_is_required_for_the_tier_to_run(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "mock")
        pool = _fused_pool()
        assert rerank.rerank_hits(pool, query_text="  ") is pool

    def test_only_the_first_top_k_candidates_are_scored(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "mock")
        monkeypatch.setenv("AGENTOS_RERANK_TOP_K", "3")
        out = rerank.rerank_hits(_fused_pool(), query_text=QUESTION)
        assert out[-1]["chunk_id"] == 99  # beyond the budget ⇒ not promoted
        assert sum(rerank.SCORE_KEY in h for h in out) == 3

    def test_a_candidate_beyond_the_budget_is_never_dropped(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "mock")
        monkeypatch.setenv("AGENTOS_RERANK_TOP_K", "2")
        out = rerank.rerank_hits(_fused_pool(), query_text=QUESTION)
        assert sorted(h["chunk_id"] for h in out) == [1, 2, 3, 4, 5, 99]
        assert [h["chunk_id"] for h in out if rerank.SCORE_KEY not in h] == [3, 4, 5, 99]

    def test_each_passage_is_capped_and_carries_its_section_label(self, monkeypatch):
        seen: list[list[str]] = []

        class Recorder:
            backend, model_id = "mock", "recorder"

            def score(self, query, passages):
                seen.append(list(passages))
                return [0.0] * len(passages)

        monkeypatch.setenv("AGENTOS_RERANK_MAX_DOC_CHARS", "40")
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: Recorder())
        hit = {"chunk_id": 1, "text": "x" * 500, "section_path": "Chương II > Điều 7"}
        rerank.rerank_hits([hit, dict(hit, chunk_id=2)], query_text=QUESTION)
        assert len(seen[0][0]) == 40
        assert seen[0][0].startswith("Chương II > Điều 7\n")


class TestDegradeToResolvable:
    """The reranker is never allowed to break (or silently skew) a turn."""

    def _pool(self) -> list[dict]:
        return [{"chunk_id": 1, "text": _ANSWER_TEXT, "section_path": ""},
                {"chunk_id": 2, "text": _DECOYS[0], "section_path": ""}]

    def _provider(self, exc: Exception):
        class Broken:
            backend, model_id = "vllm", "broken"

            def score(self, query, passages):
                raise exc

        return Broken()

    @pytest.mark.parametrize("reason", ["timeout", "connection", "status"])
    def test_an_endpoint_fault_keeps_the_fused_order(self, monkeypatch, reason):
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: self._provider(
            rerank_adapters.ModelEndpointError("x", reason=reason)))
        before = _counter_value("endpoint")
        pool = self._pool()
        out = rerank.rerank_hits(pool, query_text=QUESTION)
        assert out is pool and [h["chunk_id"] for h in out] == [1, 2]
        assert all(rerank.SCORE_KEY not in h and rerank.RANK_KEY not in h for h in out)
        assert _counter_value("endpoint") == before + 1

    def test_a_wrong_result_length_is_a_shape_degrade(self, monkeypatch):
        class Short:
            backend, model_id = "vllm", "short"

            def score(self, query, passages):
                return [1.0]

        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: Short())
        before = _counter_value("shape")
        out = rerank.rerank_hits(self._pool(), query_text=QUESTION)
        assert [h["chunk_id"] for h in out] == [1, 2]
        assert _counter_value("shape") == before + 1

    def test_a_missing_base_url_is_a_loud_config_degrade(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "vllm")
        with pytest.raises(rerank.RerankConfigError, match="AGENTOS_RERANK_BASE_URL"):
            rerank.get_rerank_provider()
        before = _counter_value("config")
        out = rerank.rerank_hits(self._pool(), query_text=QUESTION)
        assert [h["chunk_id"] for h in out] == [1, 2]
        assert _counter_value("config") == before + 1

    @pytest.mark.parametrize("backend", ["cohere", "jina"])
    def test_an_unknown_backend_fails_loud(self, monkeypatch, backend):
        """A backend with no adapter is a mis-deploy, never a silent ``off``."""
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", backend)
        with pytest.raises(rerank.RerankConfigError, match="unknown rerank backend"):
            rerank.get_rerank_provider()

    def test_a_pool_with_no_text_is_an_empty_degrade(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "mock")
        before = _counter_value("empty")
        pool = [{"chunk_id": 1, "text": "", "section_path": ""},
                {"chunk_id": 2, "text": "   ", "section_path": ""}]
        assert rerank.rerank_hits(pool, query_text=QUESTION) is pool
        assert _counter_value("empty") == before + 1

    def test_latency_is_observed_even_when_the_call_fails(self, monkeypatch):
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: self._provider(
            rerank_adapters.ModelEndpointError("slow", reason="timeout")))
        hist = metrics.RERANK_LATENCY.labels(backend="vllm")
        before = sum(s.value for f in hist.collect() for s in f.samples
                     if s.name.endswith("_count"))
        rerank.rerank_hits(self._pool(), query_text=QUESTION)
        after = sum(s.value for f in hist.collect() for s in f.samples
                    if s.name.endswith("_count"))
        assert after == before + 1

    def test_the_only_fallback_is_the_fused_order(self):
        """ADR-0057 / rules §4.1: no outside provider exists to fail over TO."""
        assert rerank.RERANK_BACKENDS == ("off", "mock", "vllm", "tei")
        for path in (rerank_adapters.__file__, rerank.__file__):
            body = pathlib.Path(path).read_text(encoding="utf-8").lower()
            assert "anthropic" not in body and "api.openai.com" not in body


class TestTheMockProxy:
    def test_it_is_deterministic(self):
        provider = rerank.MockRerankProvider()
        passages = [_ANSWER_TEXT, *_DECOYS]
        assert provider.score(QUESTION, passages) == provider.score(QUESTION, passages)

    def test_it_prefers_the_passage_that_covers_more_of_the_question(self):
        answer, decoy = rerank.MockRerankProvider().score(QUESTION, [_ANSWER_TEXT, _DECOYS[0]])
        assert answer > decoy

    def test_ties_keep_the_fused_order(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "mock")
        pool = [{"chunk_id": i, "text": _DECOYS[0], "section_path": ""} for i in (7, 3, 5)]
        out = rerank.rerank_hits(pool, query_text=QUESTION)
        assert [h["chunk_id"] for h in out] == [7, 3, 5]

    def test_a_surface_form_decoy_beats_the_synonym_answer(self):
        """The documented blind spot: the proxy is LEXICAL — never a model result."""
        answer = "Chính sách lên lương áp dụng sau 12 tháng làm việc"
        decoy = "Điều kiện nhận lương tháng 13"
        a, d = rerank.MockRerankProvider().score("điều kiện tăng lương", [answer, decoy])
        assert d > a

    def test_it_is_labelled_as_a_proxy_not_a_model(self):
        assert rerank.MockRerankProvider().model_id == "mock-lexical-proxy"
        assert isinstance(rerank.MockRerankProvider(), rerank.RerankProvider)


# ── the wire, mocked at the gateway seam ─────────────────────────────────────
#: Verbatim shape from the vLLM docs (Context7 ``/vllm-project/vllm``, scoring):
#: ``results`` is ordered BY SCORE, so the adapter must map back by ``index``.
VLLM_BODY = {
    "id": "rerank-fae51b2b664d4ed38f5969b612edff77",
    "model": "BAAI/bge-reranker-v2-m3",
    "usage": {"total_tokens": 56},
    "results": [
        {"index": 1, "document": {"text": "b"}, "relevance_score": 0.99853515625},
        {"index": 0, "document": {"text": "a"}, "relevance_score": 0.000586},
    ],
}


class _Gateway:
    """Stands in for ``http_gateway.fetch``; ``replies`` = responses or exceptions."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls: list[dict] = []

    async def __call__(self, client, method, url, *, cap, policy, headers=None,
                       json_body=None, **_):
        self.calls.append({"method": method, "url": url, "cap": cap, "policy": policy,
                           "headers": dict(headers or {}), "json": json_body,
                           "timeout": client.timeout})
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, BaseException):
            raise reply
        status, body = reply
        return http_gateway.HttpFetchResult(status_code=status,
                                            body=json.dumps(body).encode())


def _wrapped(httpx_exc: Exception) -> ApiFetchError:
    """What the gateway raises for a transport fault: ApiFetchError FROM the httpx error."""
    try:
        raise ApiFetchError("Lỗi gọi API") from httpx_exc
    except ApiFetchError as exc:
        return exc


@pytest.fixture
def no_sleep(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(rerank_adapters.time, "sleep", slept.append)
    return slept


class TestTheWire:
    def test_scores_map_back_by_index_through_the_gateway(self, monkeypatch):
        gw = _Gateway((200, VLLM_BODY))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        provider = rerank_adapters.VllmRerankProvider(
            "http://agentos-vllm-reranker.agentos-infra.svc:8000/v1",
            "BAAI/bge-reranker-v2-m3", 2.0)
        assert provider.score("q", ["a", "b"]) == [0.000586, 0.99853515625]
        call = gw.calls[0]
        assert call["method"] == "POST"
        assert call["url"] == "http://agentos-vllm-reranker.agentos-infra.svc:8000/v1/rerank"
        assert call["json"] == {"query": "q", "documents": ["a", "b"],
                                "model": "BAAI/bge-reranker-v2-m3"}
        assert call["timeout"].read == 2.0

    def test_the_gateway_policy_pins_the_configured_host_and_rejects_redirects(
            self, monkeypatch):
        gw = _Gateway((200, VLLM_BODY))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        rerank_adapters.VllmRerankProvider("http://reranker:8000/v1", "m", 2.0).score(
            "q", ["a", "b"])
        policy = gw.calls[0]["policy"]
        assert policy.redirect == "reject"
        assert policy.allowed_hosts == frozenset({"reranker"})
        assert policy.trusted_hosts == frozenset({"reranker"})

    def test_the_bearer_key_is_sent_only_when_configured(self, monkeypatch):
        """v2 fix 1da8cd3f: a key-gated gateway needs Bearer; in-cluster vLLM none."""
        gw = _Gateway((200, VLLM_BODY))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        rerank_adapters.VllmRerankProvider("https://gw.example.invalid/v1", "m", 2.0,
                                           api_key="test-key").score("q", ["a", "b"])
        rerank_adapters.VllmRerankProvider("http://vllm:8000/v1", "m", 2.0).score(
            "q", ["a", "b"])
        assert gw.calls[0]["headers"]["Authorization"] == "Bearer test-key"
        assert "Authorization" not in gw.calls[1]["headers"]

    def test_the_factory_reads_the_key_and_timeout_from_config(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_API_KEY", "  test-key  ")
        monkeypatch.setenv("AGENTOS_RERANK_TIMEOUT_S", "0.8")
        provider = rerank_adapters.http_rerank_provider(
            "vllm", base_url="https://gw.example.invalid/v1", model="m")
        assert provider._api_key == "test-key" and provider._timeout_s == 0.8
        assert "test-key" not in repr(provider)

    def test_a_hole_in_the_results_fails_loud(self, monkeypatch):
        monkeypatch.setattr(http_gateway, "fetch", _Gateway(
            (200, {"results": [{"index": 0, "relevance_score": 0.5}]})))
        provider = rerank_adapters.VllmRerankProvider("http://v:8000/v1", "m", 2.0)
        with pytest.raises(rerank_adapters.RerankWireError, match="no score returned"):
            provider.score("q", ["a", "b"])

    def test_an_index_outside_the_request_fails_loud(self, monkeypatch):
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((200, {"results": [
            {"index": 0, "relevance_score": 0.5}, {"index": 9, "relevance_score": 0.9}]})))
        provider = rerank_adapters.VllmRerankProvider("http://v:8000/v1", "m", 2.0)
        with pytest.raises(rerank_adapters.RerankWireError, match="outside the 2 sent"):
            provider.score("q", ["a", "b"])

    def test_a_non_list_body_fails_loud(self, monkeypatch):
        monkeypatch.setattr(http_gateway, "fetch",
                            _Gateway((200, {"results": {"index": 0}})))
        provider = rerank_adapters.VllmRerankProvider("http://v:8000/v1", "m", 2.0)
        with pytest.raises(rerank_adapters.RerankWireError):
            provider.score("q", ["a"])

    def test_a_500_is_not_retried(self, monkeypatch, no_sleep):
        gw = _Gateway((500, {"error": "boom"}))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        provider = rerank_adapters.VllmRerankProvider("http://v:8000/v1", "m", 2.0)
        with pytest.raises(rerank_adapters.ModelEndpointError) as err:
            provider.score("q", ["a"])
        assert err.value.reason == "status" and err.value.status == 500
        assert len(gw.calls) == 1

    @pytest.mark.parametrize("fault", [
        _wrapped(httpx.ConnectError("connection refused")),
        (503, {"error": "loading"}),
    ])
    def test_a_connection_fault_is_retried_once_with_jitter(self, monkeypatch, no_sleep,
                                                           fault):
        gw = _Gateway(fault, (200, {"results": [{"index": 0, "relevance_score": 0.7}]}))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        provider = rerank_adapters.VllmRerankProvider("http://v:8000/v1", "m", 2.0)
        assert provider.score("q", ["a"]) == [0.7]
        assert len(gw.calls) == 2
        assert len(no_sleep) == 1
        base = rerank_adapters.RETRY_BASE_DELAY_S
        assert base <= no_sleep[0] <= 2 * base

    def test_a_timeout_is_never_retried(self, monkeypatch, no_sleep):
        """Retrying a timeout would DOUBLE the wait on an end-user turn."""
        gw = _Gateway(_wrapped(httpx.ReadTimeout("too slow")))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        provider = rerank_adapters.VllmRerankProvider("http://v:8000/v1", "m", 2.0)
        with pytest.raises(rerank_adapters.ModelEndpointError) as err:
            provider.score("q", ["a"])
        assert err.value.reason == "timeout"
        assert len(gw.calls) == 1 and no_sleep == []

    def test_a_connection_fault_twice_gives_up(self, monkeypatch, no_sleep):
        gw = _Gateway(_wrapped(httpx.ConnectError("refused")))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        provider = rerank_adapters.VllmRerankProvider("http://v:8000/v1", "m", 2.0)
        with pytest.raises(rerank_adapters.ModelEndpointError, match="connection"):
            provider.score("q", ["a"])
        assert len(gw.calls) == 2

    def test_an_ssrf_block_is_not_retried(self, monkeypatch, no_sleep):
        gw = _Gateway(ApiFetchError("blocked", reason="ssrf"))
        monkeypatch.setattr(http_gateway, "fetch", gw)
        provider = rerank_adapters.VllmRerankProvider("http://169.254.169.254/v1", "m", 2.0)
        with pytest.raises(rerank_adapters.ModelEndpointError) as err:
            provider.score("q", ["a"])
        assert err.value.reason == "blocked" and len(gw.calls) == 1

    def test_the_wire_works_from_inside_a_running_event_loop(self, monkeypatch):
        """An async caller (route / activity) calling retrieval inline must not
        trip ``asyncio.run``'s nested-loop guard."""
        monkeypatch.setattr(http_gateway, "fetch", _Gateway((200, VLLM_BODY)))
        provider = rerank_adapters.VllmRerankProvider("http://v:8000/v1", "m", 2.0)

        async def inside():
            return provider.score("q", ["a", "b"])

        assert asyncio.run(inside()) == [0.000586, 0.99853515625]

    def test_the_adapter_honours_the_provider_protocol(self):
        assert isinstance(rerank_adapters.VllmRerankProvider("http://v/v1", "m", 1.0),
                          rerank.RerankProvider)


class TestTheConfigSurface:
    def test_the_backend_defaults_to_off(self):
        assert config_tunables.get_rerank_backend() == "off"
        assert rerank.get_rerank_provider() is None

    def test_changing_the_endpoint_yields_a_new_provider(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "vllm")
        monkeypatch.setenv("AGENTOS_RERANK_BASE_URL", "http://a:8000/v1")
        first = rerank.get_rerank_provider()
        assert rerank.get_rerank_provider() is first
        monkeypatch.setenv("AGENTOS_RERANK_BASE_URL", "http://b:8000/v1")
        assert rerank.get_rerank_provider() is not first

    def test_the_model_is_config_not_code(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "VLLM")
        monkeypatch.setenv("AGENTOS_RERANK_BASE_URL", "http://vllm:8000/v1")
        monkeypatch.setenv("AGENTOS_RERANK_MODEL", "BAAI/bge-reranker-v2-m3")
        provider = rerank.get_rerank_provider()
        assert (provider.backend, provider.model_id) == ("vllm", "BAAI/bge-reranker-v2-m3")

    def test_the_tier_loads_in_a_process_that_never_imported_the_api_config(self):
        code = (
            "import os;"
            "os.environ['AGENTOS_RERANK_BACKEND']='mock';"
            "from services.runtime.knowledge import rerank;"
            "hits=[{'chunk_id':1,'text':'Quy dinh dong phuc','section_path':''},"
            "      {'chunk_id':2,'text':'nghi phep nam 12 ngay','section_path':''}];"
            "out=rerank.rerank_hits(hits, query_text='nghi phep nam bao nhieu ngay');"
            "print('ORDER', [h['chunk_id'] for h in out])"
        )
        proc = subprocess.run([sys.executable, "-c", code], cwd=_REPO_ROOT,
                              capture_output=True, text=True, timeout=180)
        assert proc.returncode == 0, proc.stderr[-800:]
        assert "ORDER [2, 1]" in proc.stdout, proc.stdout

    def test_the_tier_reads_no_environment_itself(self):
        for module in (rerank, rerank_adapters):
            tree = ast.parse(pathlib.Path(module.__file__).read_text(encoding="utf-8"))
            reads = [n.attr for n in ast.walk(tree)
                     if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                     and n.value.id == "os" and n.attr in ("environ", "getenv")]
            assert reads == [], module.__name__

    def test_the_wire_opens_no_second_http_client(self):
        """rules §13.1.3: outbound HTTP goes through ``tools.http_gateway`` only."""
        tree = ast.parse(pathlib.Path(rerank_adapters.__file__).read_text(encoding="utf-8"))
        clients = [n.attr for n in ast.walk(tree)
                   if isinstance(n, ast.Attribute) and n.attr in ("Client", "post", "get")
                   and isinstance(n.value, ast.Name) and n.value.id in ("httpx", "requests")]
        assert clients == []


class TestTheMetricContract:
    def test_the_metric_names_are_the_v3_ones(self):
        metrics.record_rerank_degraded("endpoint")
        metrics.record_rerank_done("mock")
        with metrics.measure_rerank("mock"):
            pass
        exported = {s.name for m in (metrics.RERANK_LATENCY, metrics.RERANK_DEGRADED,
                                     metrics.RERANK_TOTAL)
                    for f in m.collect() for s in f.samples}
        assert {"agentos_kb_rerank_degraded_total", "agentos_kb_rerank_total",
                "agentos_kb_rerank_seconds_count"} <= exported

    def test_the_degrade_reasons_match_the_metric_mirror(self):
        assert metrics.RERANK_DEGRADE_REASONS == rerank.DEGRADE_REASONS

    def test_a_successful_rerank_is_counted(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "mock")
        before = metrics.RERANK_TOTAL.labels(backend="mock")._value.get()
        rerank.rerank_hits(_fused_pool()[:2], query_text=QUESTION)
        assert metrics.RERANK_TOTAL.labels(backend="mock")._value.get() == before + 1

    def test_the_new_hit_keys_do_not_collide_with_the_legacy_path(self):
        assert rerank.SCORE_KEY == "semantic_rerank_score"
        assert rerank.RANK_KEY == "semantic_rerank_rank"


class TestTheQueryLeavesRedacted:
    """§4.6 (T-22 pass 2): the question reaches the rerank backend — possibly external
    (TD-0709) — only through the canonical redactor; a redaction fault skips rerank
    (fused order kept, metered) instead of sending the raw text."""

    def _recorder(self, seen: list):
        class Recorder:
            backend, model_id = "mock", "recorder"

            def score(self, query, passages):
                seen.append(query)
                return [0.0] * len(passages)

        return Recorder()

    def test_personal_data_in_the_question_is_redacted_on_the_wire(self, monkeypatch):
        seen: list[str] = []
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: self._recorder(seen))
        phone = "0912345678"
        rerank.rerank_hits(_fused_pool(), query_text=f"{QUESTION}, gọi {phone}")
        assert seen and phone not in seen[0]
        assert "nghỉ phép" in seen[0], "the non-personal words still reach the reranker"

    def test_a_redaction_fault_keeps_the_fused_order_and_sends_nothing(self, monkeypatch):
        seen: list[str] = []
        monkeypatch.setattr(rerank, "get_rerank_provider", lambda: self._recorder(seen))

        def _boom(text):
            raise RuntimeError("redactor down")

        monkeypatch.setattr(rerank, "_redacted", _boom)
        before = _counter_value("redaction")
        pool = _fused_pool()
        out = rerank.rerank_hits(pool, query_text=QUESTION)
        assert out == pool and not seen
        assert _counter_value("redaction") == before + 1
