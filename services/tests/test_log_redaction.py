"""TD-0149 — infra log sinks must redact raw exception messages.

Each of the five audited sinks catches an exception and logs it. A DB/browser/proxy
error message can embed a DSN (host/port), a URL with a query string / fragment, or a
``user:password@`` userinfo component. These tests drive every sink with an exception
whose message IS such a secret and assert the verbatim secret never reaches the log while
the safe ``exception_type=<Name>`` token does.

Pure fakes, no DB: the sinks are exercised at their narrowest seam so the redaction
contract is proven deterministically and fast.
"""
from __future__ import annotations

import logging

import pytest

# A single sentinel that packs every shape TD-0149 calls out: userinfo (user:password@),
# host:port (a DSN), a query string and a fragment.
_SECRET = "postgresql://svc_user:S3cr3tPw@db.prod.internal:5432/agentops?sslmode=require#frag"
_SECRET_FRAGMENTS = ("S3cr3tPw", "db.prod.internal", "sslmode=require", _SECRET)


def _assert_no_leak(caplog_text: str, *, expected_type: str) -> None:
    for frag in _SECRET_FRAGMENTS:
        assert frag not in caplog_text, f"leaked secret fragment {frag!r} into logs"
    assert f"exception_type={expected_type}" in caplog_text, "safe exception type not logged"


# ── the shared renderer itself ────────────────────────────────────────────────

def test_redacted_cause_returns_type_name_only():
    from services.runtime.log_redaction import redacted_cause

    exc = RuntimeError(_SECRET)
    assert redacted_cause(exc) == "RuntimeError"
    assert _SECRET not in redacted_cause(exc)
    # Subclass keeps its own leaf name (routes an operator to the failing class).
    class MyError(ValueError):
        pass
    assert redacted_cause(MyError(_SECRET)) == "MyError"


# ── sink 1: session_identity._catalog_row ─────────────────────────────────────

def test_catalog_read_failure_redacts_message(caplog):
    from services.runtime import session_identity

    class _BoomVault:
        def get_portal(self, source_system, *, tenant_id):
            raise RuntimeError(_SECRET)

    with caplog.at_level(logging.WARNING):
        row = session_identity._catalog_row(_BoomVault(), "cqt_portal", "fptshop")
    assert row is None  # degrade-to-resolvable
    _assert_no_leak(caplog.text, expected_type="RuntimeError")


# ── sink 2: session_outcome._read_context ─────────────────────────────────────

def test_probe_context_failure_redacts_message(caplog):
    from services.runtime import session_outcome

    class _BoomVault:
        def probe_context(self, key, *, tenant_id=None):
            raise RuntimeError(_SECRET)

    with caplog.at_level(logging.WARNING):
        ctx, failure = session_outcome._read_context(_BoomVault(), "k1", "fptshop")
    assert ctx is None and failure is not None
    _assert_no_leak(caplog.text, expected_type="RuntimeError")


# ── sink 3: session_vault_probe._recording_boundary ───────────────────────────

def test_recording_boundary_failure_redacts_message(caplog):
    from services.runtime.session_vault_probe import SessionVaultProbeMixin

    class _BoomConn:
        def execute(self, *a, **k):
            raise RuntimeError(_SECRET)

    with caplog.at_level(logging.WARNING):
        got = SessionVaultProbeMixin._recording_boundary(_BoomConn(), "sess_k", "fptshop")
    assert got is None  # optional enrichment, degrade-to-resolvable
    _assert_no_leak(caplog.text, expected_type="RuntimeError")


# ── sink 4: session_remediation_ref.pending_remediation_id ────────────────────

def test_remediation_lookup_failure_redacts_dsn(caplog, monkeypatch):
    from services.runtime import session_remediation_ref
    from services.runtime.session_run_outcome import REMEDIABLE_ACTIONS

    action = next(iter(REMEDIABLE_ACTIONS))

    # get_db_url + pooled_connection are imported INSIDE the function; patch at the source.
    import services.api.config as api_config
    import services.runtime.db_pool as db_pool

    monkeypatch.setattr(api_config, "get_db_url", lambda: "postgresql://ignored@localhost/db")

    def _boom(_dsn):
        raise OSError(_SECRET)

    monkeypatch.setattr(db_pool, "pooled_connection", _boom)

    with caplog.at_level(logging.WARNING):
        got = session_remediation_ref.pending_remediation_id(
            tenant_id="fptshop", session_key="sess_k", action=action
        )
    assert got is None  # the refusal stands, without a CTA
    _assert_no_leak(caplog.text, expected_type="OSError")


# ── sink 5: _session_remediation_apply.load_authorized (feeds _stale's log) ───

def test_stale_descriptor_log_redacts_message(caplog, monkeypatch):
    from services.api import _session_remediation_apply as mod

    def _boom(*_a, **_k):
        raise ValueError(_SECRET)

    monkeypatch.setattr(mod, "load", _boom)

    class _Principal:
        is_admin = False
        username = "finance.lead"

    with caplog.at_level(logging.WARNING):
        with pytest.raises(mod.AppException):
            mod.load_authorized(object(), "rem_1", tenant_id="fptshop", principal=_Principal())
    _assert_no_leak(caplog.text, expected_type="ValueError")
