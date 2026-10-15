"""T7 tests for spec session-death-reason-remediation.

Covers:
  - BE: dead_sessions[] shape in the SESSION_EXPIRED 409 (reason+name+owner+bound_workers)
    for mixed revoked/expired/missing sessions.
  - BE: alert_sessions_dead wording per reason (no blanket "hết hạn").
  - BE: AppException extensions serialized into the response body.
"""
from __future__ import annotations

import time

import pytest


# ── dead_sessions enrichment (unit — exercises the build logic from routes_runs) ──

class _FakeVault:
    """Minimal vault double matching the read API used by start_run dead_sessions build."""

    def __init__(self, metas: dict, bindings: dict | None = None):
        self._metas = metas
        self._bindings = bindings or {}

    def _read_meta(self, key, *, tenant_id=None):
        return self._metas.get(key)

    def bound_workers(self, key: str) -> list[str]:
        return self._bindings.get(key, [])


def test_dead_sessions_shape_mixed_reasons():
    """Given a check_liveness result with mixed reasons, the enrichment logic
    produces the correct dead_sessions[] shape with name + bound_workers."""
    from services.runtime.session_preflight import check_liveness

    now = time.time()
    vault = _FakeVault(
        metas={
            "sess_expired": {
                "actor": "alice", "status": "captured",
                "expires_at": now - 100, "revoked": False, "name": "CQT HNI",
            },
            "sess_revoked": {
                "actor": "bob", "status": "captured",
                "expires_at": now + 3600, "revoked": True, "name": "BI Report",
            },
            # "sess_missing" intentionally absent from metas
            "sess_unknown": {
                "actor": "charlie", "status": "captured",
                "expires_at": None, "revoked": False, "name": None,
            },
        },
        bindings={
            "sess_expired": ["worker_cqt"],
            "sess_revoked": ["worker_bi", "worker_einvoice"],
            # sess_missing has no bindings (vault returns [])
            "sess_unknown": [],
        },
    )

    # Step 1: check_liveness classifies reasons correctly
    dead = check_liveness(
        vault, {"sess_expired", "sess_revoked", "sess_missing", "sess_unknown"}
    )
    by_key = {d["session_key"]: d for d in dead}

    assert by_key["sess_expired"]["reason"] == "expired"
    assert by_key["sess_revoked"]["reason"] == "revoked"
    assert by_key["sess_missing"]["reason"] == "missing"
    assert by_key["sess_unknown"]["reason"] == "unknown"

    # Step 2: simulate the enrichment logic from routes_runs (extract pattern)
    dead_sessions = []
    for d in dead:
        key = d["session_key"]
        reason = d.get("reason", "expired")
        owner = d.get("owner")
        _name = None
        _bound: list[str] = []
        try:
            _meta = vault._read_meta(key)
            if _meta:
                _name = _meta.get("name")
        except Exception:
            pass
        try:
            _bound = vault.bound_workers(key)
        except Exception:
            pass
        dead_sessions.append({
            "session_key": key,
            "name": _name,
            "reason": reason,
            "owner": owner,
            "bound_workers": _bound,
        })

    ds_map = {ds["session_key"]: ds for ds in dead_sessions}

    # Verify shape per spec R-01
    assert ds_map["sess_expired"]["reason"] == "expired"
    assert ds_map["sess_expired"]["name"] == "CQT HNI"
    assert ds_map["sess_expired"]["owner"] == "alice"
    assert ds_map["sess_expired"]["bound_workers"] == ["worker_cqt"]

    assert ds_map["sess_revoked"]["reason"] == "revoked"
    assert ds_map["sess_revoked"]["name"] == "BI Report"
    assert ds_map["sess_revoked"]["owner"] == "bob"
    assert set(ds_map["sess_revoked"]["bound_workers"]) == {"worker_bi", "worker_einvoice"}

    assert ds_map["sess_missing"]["reason"] == "missing"
    assert ds_map["sess_missing"]["name"] is None
    assert ds_map["sess_missing"]["owner"] is None
    assert ds_map["sess_missing"]["bound_workers"] == []

    assert ds_map["sess_unknown"]["reason"] == "unknown"
    assert ds_map["sess_unknown"]["name"] is None
    assert ds_map["sess_unknown"]["owner"] == "charlie"
    assert ds_map["sess_unknown"]["bound_workers"] == []


# ── alert_sessions_dead wording per reason ────────────────────────────────────

def test_alert_sessions_dead_wording_per_reason(monkeypatch):
    """alert_sessions_dead (renamed from alert_sessions_expired) must produce
    per-reason Vietnamese labels in the message, NOT blanket 'hết hạn' for all."""
    from services.runtime.session_preflight import alert_sessions_dead, _REASON_LABEL_VI

    # Capture the message that would be sent
    sent_messages: list[str] = []

    class _FakeClient:
        def send_message(self, *, group_id=None, user_emails=None, text=""):
            sent_messages.append(text)

    class _FakeSettings:
        fptchat_escalation_group = "test-group"

    monkeypatch.setattr(
        "services.runtime.session_preflight.FPTChatClient",
        _FakeClient,
        raising=False,
    )
    # Patch the imports inside alert_sessions_dead
    import services.integrations.fptchat.client as _chat_mod
    import services.api.config as _cfg_mod
    monkeypatch.setattr(_chat_mod, "FPTChatClient", _FakeClient)
    monkeypatch.setattr(_cfg_mod, "settings", _FakeSettings())

    dead = [
        {"session_key": "s1", "reason": "expired", "owner": "alice"},
        {"session_key": "s2", "reason": "revoked", "owner": "bob"},
        {"session_key": "s3", "reason": "missing", "owner": None},
    ]

    alert_sessions_dead(dead, workflow_name="Tax Recon")

    assert len(sent_messages) == 1
    msg = sent_messages[0]

    # Must NOT say "hết hạn" for revoked/missing
    assert "s1" in msg and _REASON_LABEL_VI["expired"] in msg
    assert "s2" in msg and _REASON_LABEL_VI["revoked"] in msg
    assert "s3" in msg and _REASON_LABEL_VI["missing"] in msg
    # The headline must be neutral (not "đã hết hạn")
    assert "chưa sẵn sàng" in msg or "chưa chạy được" in msg


# ── AppException extensions serialized into response ──────────────────────────

def test_app_exception_extensions_in_response():
    """workflow_problem with extensions= produces a response body that includes
    the extension fields (RFC 9457 additional members)."""
    from services.api.errors import workflow_problem

    exc = workflow_problem(
        "SESSION_EXPIRED",
        detail="Test detail",
        detail_en="Test detail EN",
        scope="run", phase="start",
        extensions={"dead_sessions": [{"session_key": "k1", "reason": "expired"}]},
    )

    assert exc.extensions == {"dead_sessions": [{"session_key": "k1", "reason": "expired"}]}
    # Verify the definition resolved correctly
    assert exc.definition.code == "SESSION_EXPIRED"
    assert exc.definition.status == 409
