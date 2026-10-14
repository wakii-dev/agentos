"""TD-0044: async analyze-failure canonical error.

Covers the extracted ``services.api._teams_analysis_error`` module and its integration via
``routes_teams._run_analysis``. A background analyze failure is surfaced as a canonical
RFC-9457 problem (``analysis_error_canonical``) — persisted on the session AND carried on the
``analysis_failed`` SSE event — so the FE renders a PERSISTENT banner (trace id + resolution),
not only a transient toast. Runs on the PG-only session-store harness.
"""
from __future__ import annotations

import asyncio

import services.api._teams_analysis_error as tae
import services.api.routes_teams as rt
from services.api._teams_session import get_store


def _analyzing_session():
    store = get_store()
    sid = store.create_session("fptshop", owner="finance.lead", name="UT-TD0044")
    store.update(sid, analyze_status="analyzing")
    return store, sid


class TestAnalysisErrorCanonicalBuilder:
    """The pure builder: a registered code → an FE-recognizable canonical problem; an
    unknown upstream code → the typed ANALYSIS_FAILED generic (never raises)."""

    def test_registered_code_builds_fe_recognizable_problem(self):
        c = tae._analysis_error_canonical("ANALYSIS_TIMEOUT", "quá giờ")
        assert c["code"] == "ANALYSIS_TIMEOUT"
        assert c["type"] == "/problems/analysis-timeout"
        assert c["category"] == "dependency"
        assert c["status"] == 504 and c["retryable"] is True
        assert c["instance"].startswith("/problem-instances/") and c["trace_id"]
        assert c["detail"] == "quá giờ" and c["resolution"]["detail"]

    def test_unknown_code_degrades_to_analysis_failed(self):
        c = tae._analysis_error_canonical("some.weird_upstream-code", None)
        assert c["code"] == "ANALYSIS_FAILED"
        assert c["type"] == "/problems/analysis-failed"
        # An absent message falls back to the definition title — never an empty detail.
        assert isinstance(c["detail"], str) and c["detail"]


class TestFailAnalysisSurfacing:
    """`_fail_analysis` persists the canonical AND carries it on the analysis_failed SSE
    event — the boundary the FE `resolveAnalysis` consumes to build a persistent banner."""

    def test_persists_and_emits_canonical(self, monkeypatch):
        emitted = []
        # `_fail_analysis` binds `_emit_sse` in the _teams_analysis_error namespace — patch it there.
        monkeypatch.setattr(tae, "_emit_sse", lambda sid, ev, data: emitted.append((ev, data)))
        store, sid = _analyzing_session()
        tae._fail_analysis(store, sid, "LLM_UNAVAILABLE", "AI chưa được cấu hình.")
        sess = store.get(sid)
        assert sess["analyze_status"] == "failed"
        assert sess["analysis_error"] == {"code": "LLM_UNAVAILABLE", "message_vi": "AI chưa được cấu hình."}
        canon = sess["analysis_error_canonical"]
        assert canon["code"] == "LLM_UNAVAILABLE"
        assert canon["type"] == "/problems/llm-unavailable"
        assert canon["category"] == "dependency"
        assert canon["trace_id"] and canon["instance"].startswith("/problem-instances/")
        assert "AI" in canon["detail"] and canon["resolution"]["detail"]
        failed = [d for ev, d in emitted if ev == "analysis_failed"]
        assert failed and failed[0]["analysis_error_canonical"]["code"] == "LLM_UNAVAILABLE"


class TestRunAnalysisCanonicalIntegration:
    """The success path (routes_teams._run_analysis) clears a prior canonical banner, so a
    re-analyze that succeeds does not leave a stale error on the resumed draft."""

    def test_success_after_failure_clears_the_canonical_banner(self, monkeypatch):
        store, sid = _analyzing_session()
        # A failure stamps the canonical banner…
        tae._fail_analysis(store, sid, "ANALYSIS_FAILED", "hỏng")
        assert store.get(sid)["analysis_error_canonical"]["code"] == "ANALYSIS_FAILED"
        # …then a successful (re-)analyze must clear it.
        monkeypatch.setattr(rt, "_record_audit", lambda *a, **k: None)
        monkeypatch.setattr(rt, "_emit_sse", lambda *a, **k: None)
        monkeypatch.setattr(
            "services.runtime.ai.job_analyzer.analyze_requirement",
            lambda *a, **k: {"ok": True, "data": {"analysis": {
                "confidence": 0.7, "data_sources": [], "business_rules": []}}},
        )
        store.update(sid, analyze_status="analyzing")
        asyncio.run(rt._run_analysis(
            session_id=sid, text="ok", tenant_id="fptshop", locale="vi",
            principal=None, audit_sources={}))
        sess = store.get(sid)
        assert sess["analyze_status"] == "analyzed"
        assert sess.get("analysis_error_canonical") in (None,)
