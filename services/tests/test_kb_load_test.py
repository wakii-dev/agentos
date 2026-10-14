"""Pure tests for the KB load test tool (R-16, TD-0313).

No cluster, no real network: the pure helpers (percentile, saturation,
Prometheus parsing, question normalisation, level summary) are called directly,
``timed_ask`` is driven over an in-memory ``httpx.MockTransport``, and the report
is rendered from hand-made stats. Every fixture is invented.

Run:
    bash tmp/pgtest.sh services/tests/test_kb_load_test.py -q -p no:cacheprovider
"""
from __future__ import annotations

import asyncio

import httpx
import pytest

from services.runtime.ai.eval import kb_load_test as lt
from services.runtime.ai.eval import kb_load_test_report as report_mod

# ── questions / levels ───────────────────────────────────────────────────────


def test_normalize_questions_reads_golden_conversations_and_plain_rows():
    questions = lt.normalize_questions([
        {"id": "a", "tenant": "fptshop",
         "turns": [{"user": "Phép năm bao nhiêu ngày?"}, {"user": "follow-up"}]},
        {"question": "Công tác phí tỉnh khác?", "tenant": "long_chau"},
        {"message": "Explicit user", "tenant": "fptshop", "user": "someone.else"},
    ])
    assert [q.text for q in questions] == [
        "Phép năm bao nhiêu ngày?", "Công tác phí tỉnh khác?", "Explicit user"]
    # First turn only (follow-ups need conversation state a load turn lacks).
    assert questions[0].user == lt.TENANT_USERS["fptshop"] == "finance.lead"
    assert questions[1].tenant == "long_chau"
    assert questions[1].user == lt.TENANT_USERS["long_chau"] == "admin.platform"
    assert questions[2].user == "someone.else"  # explicit user wins


def test_normalize_questions_skips_rows_without_text_and_defaults_tenant():
    questions = lt.normalize_questions([{"turns": []}, {"foo": "bar"},
                                        {"question": "Hỏi gì đó?"}])
    assert len(questions) == 1
    assert questions[0].tenant == lt.DEFAULT_TENANT == "fptshop"


def test_load_questions_reads_jsonl(tmp_path):
    path = tmp_path / "q.jsonl"
    path.write_text('{"question": "A?", "tenant": "fptshop"}\n\n'
                    '{"question": "B?", "tenant": "long_chau"}\n', encoding="utf-8")
    questions = lt.load_questions(path)
    assert [q.text for q in questions] == ["A?", "B?"]


def test_parse_levels_preserves_ramp_order_and_rejects_bad_input():
    assert lt.parse_levels("1,2,4,8,12") == [1, 2, 4, 8, 12]
    assert lt.parse_levels(" 3 , 6 ") == [3, 6]
    with pytest.raises(ValueError):
        lt.parse_levels("0,1")
    with pytest.raises(ValueError):
        lt.parse_levels(" , ")


# ── percentile ───────────────────────────────────────────────────────────────


def test_percentile_nearest_rank_and_edges():
    values = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    assert lt.percentile(values, 0.5) == 50.0   # idx round(0.5*9)=4 → 50
    assert lt.percentile(values, 0.95) == 100.0  # idx round(0.95*9)=9 → 100
    assert lt.percentile(values, 0.0) == 10.0
    assert lt.percentile([], 0.5) is None
    assert lt.percentile([None, "x", 7.5], 0.95) == 7.5  # non-numbers ignored


# ── prometheus parsing ───────────────────────────────────────────────────────

# Shaped exactly like the real /metrics exposition (verified by generating it
# from ai.llm_concurrency: the counter keeps the `_total` suffix and emits a
# sibling `_created` gauge that must NOT be summed into the total).
_METRICS = """# HELP agentops_llm_inflight_calls Blocking LLM calls in flight
# TYPE agentops_llm_inflight_calls gauge
agentops_llm_inflight_calls 3.0
# TYPE agentops_llm_concurrency_rejected_total counter
agentops_llm_concurrency_rejected_total{feature="kb_answer"} 5.0
agentops_llm_concurrency_rejected_total{feature="guard.input"} 2.0
agentops_llm_concurrency_rejected_created{feature="kb_answer"} 1.79e+09
# TYPE agentops_llm_concurrency_limit gauge
agentops_llm_concurrency_limit 8.0
http_requests_total{code="200"} 42
"""


def test_parse_prometheus_sums_label_sets_and_skips_comments():
    totals = lt.parse_prometheus(_METRICS)
    assert totals["agentops_llm_inflight_calls"] == 3.0
    assert totals["agentops_llm_concurrency_rejected_total"] == 7.0  # 5 + 2
    assert totals["agentops_llm_concurrency_limit"] == 8.0
    assert totals["http_requests_total"] == 42.0


def test_llm_signals_reads_td0313_metrics():
    signals = lt.llm_signals(lt.parse_prometheus(_METRICS))
    assert signals == {"inflight": 3.0, "rejected_total": 7.0, "limit": 8.0}


def test_llm_signals_defaults_rejected_to_zero_when_absent():
    assert lt.llm_signals({})["rejected_total"] == 0.0
    assert lt.llm_signals({})["inflight"] is None


# ── saturation ───────────────────────────────────────────────────────────────


def test_detect_saturation_flags_first_p95_blowup():
    levels = [
        {"concurrency": 1, "total_p95": 2.0, "error_rate": 0.0},
        {"concurrency": 2, "total_p95": 3.0, "error_rate": 0.0},   # 3 < 2×2
        {"concurrency": 4, "total_p95": 5.0, "error_rate": 0.0},   # 5 > 2×2
        {"concurrency": 8, "total_p95": 9.0, "error_rate": 0.0},
    ]
    sat = lt.detect_saturation(levels)
    assert sat["saturated"] is True and sat["concurrency"] == 4
    assert "p95" in sat["reasons"][0] and sat["baseline_concurrency"] == 1


def test_detect_saturation_flags_error_rate():
    levels = [
        {"concurrency": 1, "total_p95": 2.0, "error_rate": 0.0},
        {"concurrency": 8, "total_p95": 2.4, "error_rate": 0.05},  # > 1%
    ]
    sat = lt.detect_saturation(levels)
    assert sat["saturated"] is True and sat["concurrency"] == 8
    assert "error rate" in sat["reasons"][0]


def test_detect_saturation_none_when_stable():
    levels = [
        {"concurrency": 1, "total_p95": 2.0, "error_rate": 0.0},
        {"concurrency": 2, "total_p95": 2.5, "error_rate": 0.0},
        {"concurrency": 4, "total_p95": 3.5, "error_rate": 0.0},   # < 2×2
    ]
    sat = lt.detect_saturation(levels)
    assert sat["saturated"] is False and sat["concurrency"] is None


def test_detect_saturation_handles_baseline_with_no_latency():
    # All turns at baseline failed → p95 None; error_rate still trips saturation.
    levels = [{"concurrency": 1, "total_p95": None, "error_rate": 1.0}]
    sat = lt.detect_saturation(levels)
    assert sat["saturated"] is True and sat["concurrency"] == 1
    assert lt.detect_saturation([])["saturated"] is False


# ── timed_ask over a mock transport (no real network) ────────────────────────


def _mock_client(body: bytes, status: int = 200) -> httpx.AsyncClient:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, content=body,
                              headers={"content-type": "text/event-stream"})
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


_Q = lt.Question("Phép năm bao nhiêu ngày?", "fptshop", "finance.lead")


def test_timed_ask_measures_ttff_and_reads_verdict_tier():
    sse = (b'event: delta\ndata: {"text": "Ban duoc "}\n\n'
           b'event: delta\ndata: {"text": "nghi 12 ngay."}\n\n'
           b'event: done\ndata: {"verdict": "answered", "tier": "T2", '
           b'"reply": "Ban duoc nghi 12 ngay."}\n\n')

    async def go():
        async with _mock_client(sse) as http:
            return await lt.timed_ask(http, "https://agentops.test/api", "tok", _Q,
                                      concurrency=4, timeout=5.0)

    result = asyncio.run(go())
    assert result.ok is True and result.status == 200
    assert result.verdict == "answered" and result.tier == "T2"
    assert result.ttff_s is not None and result.total_s >= 0.0
    assert result.error is None and result.concurrency == 4


def test_timed_ask_records_http_error_without_crashing():
    async def go():
        async with _mock_client(b"service unavailable", status=503) as http:
            return await lt.timed_ask(http, "https://agentops.test/api", "tok", _Q,
                                      concurrency=8, timeout=5.0)

    result = asyncio.run(go())
    assert result.ok is False and result.status == 503
    assert result.error == "HTTP_503" and result.ttff_s is None


def test_timed_ask_surfaces_a_stream_error_frame():
    # An `error` SSE frame (e.g. LLM_UNAVAILABLE fail-closed) is a failed turn.
    sse = b'event: error\ndata: {"error": "LLM_UNAVAILABLE"}\n\n'

    async def go():
        async with _mock_client(sse) as http:
            return await lt.timed_ask(http, "https://agentops.test/api", "tok", _Q,
                                      concurrency=12, timeout=5.0)

    result = asyncio.run(go())
    assert result.ok is False and result.error == "LLM_UNAVAILABLE"
    assert result.verdict is None


def test_poll_healthz_reports_latency_and_status():
    async def go():
        async with _mock_client(b'{"status": "ok"}') as http:
            return await lt.poll_healthz(http, "https://agentops.test/api")

    sample = asyncio.run(go())
    assert sample["ok"] is True and sample["status"] == 200
    assert sample["latency_s"] >= 0.0


def test_fetch_metrics_parses_signals():
    async def go():
        async with _mock_client(_METRICS.encode("utf-8")) as http:
            return await lt.fetch_metrics(http, "https://agentops.test/api")

    signals = asyncio.run(go())
    assert signals == {"inflight": 3.0, "rejected_total": 7.0, "limit": 8.0}


# ── level summary ────────────────────────────────────────────────────────────


def test_summarize_level_computes_rates_percentiles_and_deltas():
    results = [
        lt.TurnResult(True, 200, 0.10, 1.0, "answered", "T2", None, "fptshop", 4),
        lt.TurnResult(True, 200, 0.20, 3.0, "answered", "T1_faq", None, "fptshop", 4),
        lt.TurnResult(False, 503, None, 0.5, None, None, "HTTP_503", "fptshop", 4),
    ]
    healthz = [{"latency_s": 0.05, "ok": True},
               {"latency_s": 3.2, "ok": True},
               {"latency_s": 0.1, "ok": False, "status": "ReadTimeout"}]
    before = {"inflight": 0.0, "rejected_total": 10.0, "limit": 8.0}
    after = {"inflight": 1.0, "rejected_total": 13.0, "limit": 8.0}

    stats = lt.summarize_level(4, results, healthz, elapsed=3.0,
                               before=before, after=after)
    assert stats["concurrency"] == 4 and stats["turns"] == 3 and stats["errors"] == 1
    assert stats["error_rate"] == round(1 / 3, 4)
    assert stats["throughput_rps"] == 1.0
    assert stats["total_p50"] is not None and stats["total_p95"] == 3.0
    assert stats["ttff_p95"] == 0.2
    assert stats["healthz_max_s"] == 3.2 and stats["healthz_errors"] == 1
    assert stats["rejected_delta"] == 3.0
    assert stats["verdicts"]["answered"] == 2
    assert stats["tiers"]["T1_faq"] == 1
    assert stats["statuses"]["503"] == 1


def test_summarize_level_handles_all_errors_and_missing_metrics():
    results = [lt.TurnResult(False, 503, None, 0.4, None, None, "HTTP_503", "fptshop", 8)]
    stats = lt.summarize_level(8, results, [], elapsed=2.0, before=None, after=None)
    assert stats["error_rate"] == 1.0
    assert stats["total_p95"] is None          # no successful turn
    assert stats["healthz_max_s"] is None
    assert stats["rejected_delta"] is None      # no metric snapshot


# ── report rendering (fake data) ─────────────────────────────────────────────


def _fake_report() -> dict:
    return {
        "meta": {"base_url": "https://agentops.test/api", "levels": [1, 2, 4],
                 "duration_s": 60.0, "question_count": 50, "tls_verify": False,
                 "generated_at": "2026-10-11T13:40:00+0700"},
        "levels": [
            {"concurrency": 1, "turns": 40, "errors": 0, "error_rate": 0.0,
             "throughput_rps": 0.67, "ttff_p50": 0.8, "ttff_p95": 1.2,
             "total_p50": 1.4, "total_p95": 2.0, "healthz_max_s": 0.05,
             "rejected_delta": 0.0},
            {"concurrency": 2, "turns": 70, "errors": 0, "error_rate": 0.0,
             "throughput_rps": 1.1, "ttff_p50": 0.9, "ttff_p95": 1.6,
             "total_p50": 1.8, "total_p95": 3.0, "healthz_max_s": 0.2,
             "rejected_delta": 0.0},
            # Saturated level: no successful turns (p95 None) + all errors.
            {"concurrency": 4, "turns": 20, "errors": 20, "error_rate": 1.0,
             "throughput_rps": 0.33, "ttff_p50": None, "ttff_p95": None,
             "total_p50": None, "total_p95": None, "healthz_max_s": 6.5,
             "rejected_delta": 24.0},
        ],
        "saturation": {"saturated": True, "concurrency": 4,
                       "reasons": ["error rate 100.0% > 1%"],
                       "baseline_p95": 2.0, "baseline_concurrency": 1},
    }


def test_render_report_is_self_contained_html():
    out = report_mod.render_report(_fake_report())
    assert out.startswith("<!doctype html>")
    assert "<style>" in out and "prefers-color-scheme" in out
    assert "<svg" in out  # inline SVG charts
    assert "mermaid" not in out and "cdn" not in out and "http://" not in out
    assert "Điểm bão hoà" in out  # saturation callout
    assert "Thông lượng" in out and "/healthz" in out
    # x-axis labels (concurrency) present
    for label in (">1<", ">2<", ">4<"):
        assert label in out


def test_render_report_tolerates_empty_and_no_saturation():
    empty = report_mod.render_report({"meta": {}, "levels": [],
                                      "saturation": {"saturated": False}})
    assert empty.startswith("<!doctype html>")
    assert "Chưa chạm bão hoà" in empty


def test_render_report_escapes_untrusted_meta():
    report = _fake_report()
    report["meta"]["base_url"] = "<script>alert('x')</script>"
    out = report_mod.render_report(report)
    assert "<script>alert" not in out
    assert "&lt;script&gt;" in out


def test_nice_ceiling_rounds_to_clean_tops():
    assert report_mod._nice_ceiling(0) == 1.0
    assert report_mod._nice_ceiling(1.3) == 2.0
    assert report_mod._nice_ceiling(3.1) == 5.0
    assert report_mod._nice_ceiling(7.0) == 10.0
    assert report_mod._nice_ceiling(42.0) == 50.0
