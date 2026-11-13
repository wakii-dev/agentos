"""Fetch-source column resolver (A2) + test-run header capture (A1).

Spec intake-fetch-column-sampling: a browser-recording FETCH source is never uploaded/
sampled, so the column-fidelity gate false-flagged its REAL columns COLUMN_NOT_IN_SAMPLE
(the report_frt trial block: replay OK, pre-activate gate rejects every fetched column).
These tests pin the two halves of the fix: capturing the download header at test-run (A1)
and resolving a recording's real columns for the gate (A2). Both fail-open.
"""
from __future__ import annotations

import contextlib
import inspect
import json

import pytest

from services.api._intake_fetch_columns import recording_fetch_columns


class _Store:
    """Minimal store double: ``_conn()`` context + ``_fetchone`` over an in-memory map
    ``{recording_id: test_result (dict|json-str|None)}``."""

    def __init__(self, rows: dict):
        self._rows = rows

    def _conn(self):
        @contextlib.contextmanager
        def _cm():
            yield None
        return _cm()

    def _fetchone(self, _c, _sql, params):
        rid = params[0]
        if rid not in self._rows:
            return None
        return {"test_result": self._rows[rid]}


# ── A2: recording_fetch_columns ───────────────────────────────────────────────────────


def test_resolver_reads_cached_columns():
    store = _Store({"rec_1": {"status": "success",
                              "downloads": [{"columns": ["Số RSA", "Mã đối soát"]}]}})
    assert recording_fetch_columns(store, ["rec_1"], "fptshop") == ["Số RSA", "Mã đối soát"]


def test_resolver_dedupes_and_orders_across_recordings():
    store = _Store({
        "rec_1": {"status": "success", "downloads": [{"columns": ["A", "B"]}]},
        "rec_2": {"status": "succeeded", "downloads": [{"columns": ["B", "C"]}]},
    })
    assert recording_fetch_columns(store, ["rec_1", "rec_2"], "t") == ["A", "B", "C"]


def test_resolver_skips_non_green_and_missing_and_pending():
    store = _Store({
        "rec_fail": {"status": "failed", "downloads": [{"columns": ["X"]}]},
        "rec_none": None,
    })
    # a failed run, a NULL test_result, and an absent recording all contribute nothing.
    assert recording_fetch_columns(store, ["rec_fail", "rec_none", "rec_absent"], "t") == []


def test_resolver_parses_json_string_test_result():
    store = _Store({"rec_1": json.dumps({"status": "success",
                                          "downloads": [{"columns": ["Z"]}]})})
    assert recording_fetch_columns(store, ["rec_1"], "t") == ["Z"]


def test_resolver_empty_inputs():
    assert recording_fetch_columns(None, ["rec_1"], "t") == []
    assert recording_fetch_columns(_Store({}), [], "t") == []


def test_resolver_fail_open_on_store_error():
    class _BadStore:
        def _conn(self):
            raise RuntimeError("db down")
    # A store error is caught per-recording → no fetch columns, gate behaves as before.
    assert recording_fetch_columns(_BadStore(), ["rec_1"], "t") == []


def test_resolver_minio_fallback_when_columns_not_cached(monkeypatch):
    """A recording taught BEFORE A1 has no cached ``columns`` — the resolver falls back to
    a bounded MinIO header read."""
    import pandas as pd
    monkeypatch.setattr(
        "services.runtime.specs.artifact_data.load_download_frame",
        lambda store, **k: pd.DataFrame(columns=["Diễn giải", "Số tiền Thu - Chi"]),
    )
    store = _Store({"rec_old": {"status": "success",
                                "downloads": [{"minio_key": "k1", "filename": "x.csv"}]}})  # no columns
    assert recording_fetch_columns(store, ["rec_old"], "t") == ["Diễn giải", "Số tiền Thu - Chi"]


def test_resolver_minio_fallback_fail_open(monkeypatch):
    def _boom(store, **k):
        raise RuntimeError("minio down")
    monkeypatch.setattr("services.runtime.specs.artifact_data.load_download_frame", _boom)
    store = _Store({"rec_old": {"status": "success", "downloads": [{"minio_key": "k1"}]}})
    assert recording_fetch_columns(store, ["rec_old"], "t") == []


def test_resolver_minio_fallback_unions_multiple_downloads(monkeypatch):
    """A pre-A1 recording may emit MORE THAN ONE download — the fallback must union every
    download's header (not just downloads[0]), mirroring the cache path. Generic: no
    single-download assumption."""
    import pandas as pd
    frames = {
        "k1": pd.DataFrame(columns=["A", "B"]),
        "k2": pd.DataFrame(columns=["B", "C"]),  # overlap dedupes, order-stable
    }
    monkeypatch.setattr(
        "services.runtime.specs.artifact_data.load_download_frame",
        lambda store, *, minio_key, **k: frames[minio_key],
    )
    store = _Store({"rec_old": {"status": "success", "downloads": [
        {"minio_key": "k1", "filename": "a.csv"},
        {"minio_key": "k2", "filename": "b.csv"},
    ]}})
    assert recording_fetch_columns(store, ["rec_old"], "t") == ["A", "B", "C"]


def test_resolver_minio_fallback_partial_failure_keeps_readable_downloads(monkeypatch):
    """One unreadable download must not sink the others — per-download best-effort."""
    import pandas as pd

    def _load(store, *, minio_key, **k):
        if minio_key == "bad":
            raise RuntimeError("corrupt")
        return pd.DataFrame(columns=["Ok1", "Ok2"])

    monkeypatch.setattr("services.runtime.specs.artifact_data.load_download_frame", _load)
    store = _Store({"rec_old": {"status": "success", "downloads": [
        {"minio_key": "bad"}, {"minio_key": "good", "filename": "g.csv"},
    ]}})
    assert recording_fetch_columns(store, ["rec_old"], "t") == ["Ok1", "Ok2"]


# ── A1: _capture_download_columns (test-run header stamping) ────────────────────────────


def test_capture_download_columns_stamps_header(monkeypatch):
    from services.api import routes_recording_library as mod
    import pandas as pd
    monkeypatch.setattr(
        "services.runtime.specs.artifact_data.load_download_frame",
        lambda store, **k: pd.DataFrame(columns=["Số RSA", "Mã đối soát"]),
    )
    rd = {"downloads": [{"minio_key": "k1", "filename": "f.csv"}]}
    mod._capture_download_columns(object(), rd, "fptshop")
    assert rd["downloads"][0]["columns"] == ["Số RSA", "Mã đối soát"]


def test_capture_download_columns_best_effort(monkeypatch):
    from services.api import routes_recording_library as mod
    def _boom(store, **k):
        raise RuntimeError("minio down")
    monkeypatch.setattr("services.runtime.specs.artifact_data.load_download_frame", _boom)
    rd = {"downloads": [{"minio_key": "k1"}]}
    mod._capture_download_columns(object(), rd, "t")  # must NOT raise
    assert "columns" not in rd["downloads"][0]


def test_capture_download_columns_skips_already_captured(monkeypatch):
    from services.api import routes_recording_library as mod
    called = {"n": 0}
    def _spy(store, **k):
        called["n"] += 1
        import pandas as pd
        return pd.DataFrame(columns=["new"])
    monkeypatch.setattr("services.runtime.specs.artifact_data.load_download_frame", _spy)
    rd = {"downloads": [{"minio_key": "k1", "columns": ["existing"]}]}
    mod._capture_download_columns(object(), rd, "t")
    assert rd["downloads"][0]["columns"] == ["existing"] and called["n"] == 0


# ── A2 WIRING: _fetch_source_columns (definition → resolver) ────────────────────────────
# The seam spec Task-4 requires: a BUILT definition's browser-recording fetch ops must
# resolve their REAL recording columns through the gate. Boundary (b): derive_required_sessions
# reads params.recording_id → the resolver only honours REAL, non-pending ids.

_FETCH_OP = {
    "kind": "fetch",
    "params": {"source": "recording", "access_method": "browser_recording",
               "recording_id": "rec_real123"},
}


def _fetch_definition(recording_id: str = "rec_real123") -> dict:
    """A built WorkflowDefinition carrying ONE browser-recording fetch op (the report_frt
    branch shape) — what derive_required_sessions consumes."""
    return {"steps": [{"id": "s1", "config": {"skill_spec": {
        "skill_id": "a1",
        "operations": [{**_FETCH_OP, "params": {**_FETCH_OP["params"], "recording_id": recording_id}}],
    }}}]}


def test_fetch_source_columns_resolves_definition_to_real_columns(monkeypatch):
    """R-1 wiring: definition → derive_required_sessions → recording_fetch_columns →
    the recording's real download header (grounds the gate)."""
    from services.api import _teams_contract as tc
    store = _Store({"rec_real123": {"status": "success",
                                    "downloads": [{"columns": ["Số RSA", "Mã đối soát"]}]}})
    monkeypatch.setattr("services.api.app.get_store", lambda: store)
    assert tc._fetch_source_columns(_fetch_definition(), "fptshop") == ["Số RSA", "Mã đối soát"]


def test_fetch_source_columns_pending_without_binding_returns_empty(monkeypatch):
    """A pending (untaught) recording with NO resolvable draft binding contributes nothing
    (R-5 fail-safe: the gate stays as-before, never falsely unblocks). The resolver consults
    the draft binding only when a session_id + skill is available; a miss yields no columns."""
    from services.api import _teams_contract as tc
    called = {"n": 0}

    def _spy(store, rec_ids, tenant):
        called["n"] += 1
        return ["X"]

    monkeypatch.setattr("services.api.app.get_store", lambda: _Store({}))
    monkeypatch.setattr("services.api._intake_fetch_columns.recording_fetch_columns", _spy)
    # No session_id → the draft-binding lookup is skipped; the pending definition id is
    # never treated as real → no recording ids → resolver never called → [].
    assert tc._fetch_source_columns(_fetch_definition("rec_pending_a1"), "t") == []
    assert called["n"] == 0


def test_fetch_source_columns_resolves_pending_via_draft_binding(monkeypatch):
    """The report_frt case: the built definition op is ``rec_pending`` (the proposal
    snapshot lacked config_draft.recording_id), but a DRAFT-scope workflow_session_binding
    maps the skill to the REAL recording — the SAME source the Mode-B trial replays. The
    gate must recover the real recording and resolve its columns."""
    from services.api import _teams_contract as tc

    class _BindStore:
        def _conn(self):
            import contextlib

            @contextlib.contextmanager
            def _cm():
                yield None
            return _cm()

        def _fetchone(self, _c, sql, params):
            if "workflow_session_bindings" in sql:
                return {"recording_id": "rec_real123"}  # draft binding → real recording
            if "skill_recordings" in sql and params and params[0] == "rec_real123":
                return {"test_result": {"status": "success",
                                        "downloads": [{"columns": ["Số RSA", "Mã đối soát"]}]}}
            return None

    monkeypatch.setattr("services.api.app.get_store", lambda: _BindStore())
    out = tc._fetch_source_columns(
        _fetch_definition("rec_pending_report_frt"), "fptshop", "ts_42c1004989b0")
    assert out == ["Số RSA", "Mã đối soát"], out


def test_fetch_source_columns_fail_open(monkeypatch):
    """R-5: any resolution failure (store down) yields [] so the gate behaves as before."""
    from services.api import _teams_contract as tc

    def _boom():
        raise RuntimeError("store unavailable")

    monkeypatch.setattr("services.api.app.get_store", _boom)
    assert tc._fetch_source_columns(_fetch_definition(), "t") == []


# ── A2 WIRING: _contract_issues_for_session (union + preflight skip) ─────────────────────


def _stub_contract_validate(monkeypatch, captured: dict | None = None) -> None:
    """Replace ``contract_validate`` with a no-issue stub bound to the REAL signature.

    TD-0655: hand-copied fakes drifted when ``_teams_contract`` started passing
    ``source_columns``. Binding against ``inspect.signature`` of the real function means
    any kwarg the real function lacks, or a required one the caller drops, raises
    ``TypeError`` here exactly as it would in production — the fake cannot drift again.
    """
    from services.runtime.ai import contract_validator
    real_sig = inspect.signature(contract_validator.contract_validate)

    def _fake_validate(*args, **kwargs):
        bound = real_sig.bind(*args, **kwargs)
        if captured is not None:
            captured["known"] = bound.arguments.get("known_columns")
        return []

    monkeypatch.setattr(contract_validator, "contract_validate", _fake_validate)


def _wire_contract(monkeypatch, *, upload, fetch, preflight="❌ chưa có mẫu", definition=None):
    """Monkeypatch the contract seam so we can assert the union + preflight-skip logic in
    isolation. Returns the captured ``known_columns`` passed to contract_validate."""
    from services.api import _teams_contract as tc
    captured: dict = {}
    definition = definition or _fetch_definition()
    monkeypatch.setattr(tc, "_build_definition_for_validation", lambda sess, tid, **_kw: (definition, []))
    monkeypatch.setattr(tc, "_declared_sessions_for_definition", lambda d, tid: [])
    monkeypatch.setattr(tc, "_session_known_columns", lambda sess: upload)
    monkeypatch.setattr(tc, "_fetch_source_columns", lambda d, tid, sid=None: fetch)
    monkeypatch.setattr(tc, "_resolve_fetch_recording_ids", lambda d, tid, sid=None: [])

    _stub_contract_validate(monkeypatch, captured)
    monkeypatch.setattr("services.api._intake_column_gate.sample_preflight_issue", lambda spec: preflight)
    issues, _defn = tc._contract_issues_for_session({}, "t")
    captured["issues"] = issues
    return captured


def test_contract_unions_fetch_columns_and_skips_preflight(monkeypatch):
    """R-1 + R-4: fetch columns are UNIONED into known_columns (uploaded ∪ fetch), and a
    team whose real data is a green fetch is NOT blocked by NEEDS_SAMPLE_PREFLIGHT."""
    cap = _wire_contract(monkeypatch, upload=["BravoCol"], fetch=["Số RSA", "Mã đối soát"])
    assert cap["known"] == ["BravoCol", "Số RSA", "Mã đối soát"]
    assert not any(i.get("code") == "NEEDS_SAMPLE_PREFLIGHT" for i in cap["issues"])


def test_contract_fetch_only_team_unblocks_preflight(monkeypatch):
    """The report_frt case: NO uploaded sample, only a fetch source → known_columns is the
    fetch header and preflight is skipped (R-4)."""
    cap = _wire_contract(monkeypatch, upload=None, fetch=["Số RSA"])
    assert cap["known"] == ["Số RSA"]
    assert not any(i.get("code") == "NEEDS_SAMPLE_PREFLIGHT" for i in cap["issues"])


def test_contract_no_fetch_preflight_fires_and_known_unchanged(monkeypatch):
    """R-5 no-regression: an upload-only team with no fetch source is UNCHANGED — no fetch
    columns unioned (known stays None when no upload) and preflight STILL fires."""
    upload_definition = _fetch_definition()
    spec = upload_definition["steps"][0]["config"]["skill_spec"]
    spec["inputs"] = [{"name": "rows", "source": "upload", "type": "table"}]
    spec["operations"][0]["params"] = {"source": "upload", "name": "rows"}
    cap = _wire_contract(monkeypatch, upload=None, fetch=[], definition=upload_definition)
    assert cap["known"] is None  # nothing to union → gate behaves exactly as before
    assert any(i.get("code") == "NEEDS_SAMPLE_PREFLIGHT" for i in cap["issues"])


def test_contract_url_fetch_does_not_require_tabular_sample(monkeypatch):
    definition = _fetch_definition()
    op = definition["steps"][0]["config"]["skill_spec"]["operations"][0]
    op["params"] = {"source": "url", "url": "https://example.test/report.pdf",
                    "content_kind": "document"}
    cap = _wire_contract(monkeypatch, upload=None, fetch=[], definition=definition)
    assert not any(i.get("code") == "NEEDS_SAMPLE_PREFLIGHT" for i in cap["issues"])


# ── ERROR-MESSAGE AUDIT: fetch-source columns unavailable → CLEAR, CTA-bearing block ────
# Principle 1 (fail-loud, no silent-fail) + Principle 2 (clear + CTA, not technical):
# a BOUND fetch recording whose columns can't be loaded must NOT surface the misleading
# generic COLUMN_NOT_IN_SAMPLE ("hãy chọn lại cột") — there's no sample to pick from.


def test_contract_fetch_columns_unavailable_gives_clear_cta_issue(monkeypatch):
    from services.api import _teams_contract as tc
    definition = _fetch_definition()
    monkeypatch.setattr(tc, "_build_definition_for_validation", lambda sess, tid, **_kw: (definition, []))
    monkeypatch.setattr(tc, "_declared_sessions_for_definition", lambda d, tid: [])
    monkeypatch.setattr(tc, "_session_known_columns", lambda sess: ["BravoCol"])
    monkeypatch.setattr(tc, "_fetch_source_columns", lambda d, tid, sid=None: [])       # cols unavailable
    monkeypatch.setattr(tc, "_resolve_fetch_recording_ids", lambda d, tid, sid=None: ["rec_real123"])  # but bound
    _stub_contract_validate(monkeypatch)
    monkeypatch.setattr("services.api._intake_column_gate.sample_preflight_issue", lambda spec: None)

    issues, defn = tc._contract_issues_for_session({"session_id": "ts_x"}, "t")
    # fail-loud with the RIGHT cause, prepended (user sees it first)
    assert issues[0]["code"] == "FETCH_SOURCE_COLUMNS_UNAVAILABLE"
    msg = issues[0]["message"]
    assert "Chạy thử" in msg and "cột" in msg   # user-facing + concrete CTA, not technical
    # and it BLOCKS (hard code)
    summary = tc._summarize_contract_issues(issues, defn)
    assert not summary["ok"]
    assert any(b["code"] == "FETCH_SOURCE_COLUMNS_UNAVAILABLE" for b in summary["blocking"])


def test_contract_no_fetch_unavailable_when_columns_resolve(monkeypatch):
    """Happy path (Liên): fetch columns resolve → NO FETCH_SOURCE_COLUMNS_UNAVAILABLE, and
    the extra id-resolve is skipped (only runs on the empty path)."""
    from services.api import _teams_contract as tc
    definition = _fetch_definition()
    called = {"resolve": 0}

    def _res(d, tid, sid=None):
        called["resolve"] += 1
        return ["rec_real123"]

    monkeypatch.setattr(tc, "_build_definition_for_validation", lambda sess, tid, **_kw: (definition, []))
    monkeypatch.setattr(tc, "_declared_sessions_for_definition", lambda d, tid: [])
    monkeypatch.setattr(tc, "_session_known_columns", lambda sess: None)
    monkeypatch.setattr(tc, "_fetch_source_columns", lambda d, tid, sid=None: ["Số RSA"])
    monkeypatch.setattr(tc, "_resolve_fetch_recording_ids", _res)
    _stub_contract_validate(monkeypatch)
    monkeypatch.setattr("services.api._intake_column_gate.sample_preflight_issue", lambda spec: None)

    issues, _ = tc._contract_issues_for_session({"session_id": "ts_x"}, "t")
    assert not any(i.get("code") == "FETCH_SOURCE_COLUMNS_UNAVAILABLE" for i in issues)
    assert called["resolve"] == 0  # not re-resolved when fetch_known is non-empty
