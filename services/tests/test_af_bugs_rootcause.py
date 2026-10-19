"""Root-cause regression tests for AF-team bugs 2.1 + 2.4.

2.1 — session_vault.bind_worker must REFRESH bound_at on re-bind so the
      "newest wins" resolver (ORDER BY b.bound_at DESC) picks the session the
      user most recently assigned, not a stale one.
2.4 — the analysis lane must read TABLE content (not just paragraphs); the shared
      flatten_doc_content combines text + flattened tables so a table-only .docx is
      never analysed as empty.
"""
from __future__ import annotations

import uuid

import pytest


# ── 2.1 bind_worker newest-wins ───────────────────────────────────────────────
class TestBindWorkerNewestWins:
    """The vault double mirrors production's ON CONFLICT DO UPDATE bound_at=NOW():
    a re-bind refreshes the newest-wins order. (The real SQL is verified against PG
    in-cluster; the double must honour the SAME contract so resolver-dependent tests
    are faithful — its prior set-only model is why this bug escaped the suite.)"""

    def test_rebind_bumps_order_so_reselected_session_wins(self):
        from services.runtime.session_vault import SessionVault
        vault = SessionVault()
        worker = f"an_test_{uuid.uuid4().hex[:8]}"
        sess_a = f"sess_a_{uuid.uuid4().hex[:8]}"
        sess_b = f"sess_b_{uuid.uuid4().hex[:8]}"

        vault.bind_worker(sess_a, worker, bound_by="user1")
        vault.bind_worker(sess_b, worker, bound_by="user1")
        # B bound later → it currently wins.
        assert vault.newest_session_for(worker) == sess_b

        # User RE-assigns A. With the old DO NOTHING this kept A's stale order and B
        # still won (the bug). The refresh must make A win now.
        vault.bind_worker(sess_a, worker, bound_by="user2")
        assert vault.newest_session_for(worker) == sess_a

    def test_rebind_updates_bound_by(self):
        from services.runtime.session_vault import SessionVault
        vault = SessionVault()
        worker = f"an_test_{uuid.uuid4().hex[:8]}"
        sess = f"sess_{uuid.uuid4().hex[:8]}"
        vault.bind_worker(sess, worker, bound_by="user1")
        vault.bind_worker(sess, worker, bound_by="user2")
        assert vault._bound_by[(sess, worker)] == "user2"


# ── 2.4 flatten_doc_content (shared text+tables) ─────────────────────────────
class TestFlattenDocContent:
    def test_combines_paragraphs_and_tables(self):
        from services.api._intake_helpers import flatten_doc_content
        content = {"text": "Tiêu đề quy trình", "tables": [[["Bước", "Hành động"], ["1", "Tải báo cáo"]]]}
        out = flatten_doc_content(content)
        assert "Tiêu đề quy trình" in out
        assert "Bước | Hành động" in out
        assert "1 | Tải báo cáo" in out

    def test_table_only_doc_is_not_empty(self):
        """The exact bug: a .docx whose entire body is a table → paragraph text empty.
        flatten_doc_content must still yield the table content (not '')."""
        from services.api._intake_helpers import flatten_doc_content
        content = {"text": "", "tables": [[["STT khác", "Nội dung"], ["1", "Đối soát quỹ"]]]}
        out = flatten_doc_content(content)
        assert out.strip() != ""
        assert "Đối soát quỹ" in out

    def test_empty_content_returns_empty_string(self):
        from services.api._intake_helpers import flatten_doc_content
        assert flatten_doc_content({"text": "", "tables": []}) == ""
        assert flatten_doc_content({}) == ""
        assert flatten_doc_content(None) == ""

    def test_parse_uploaded_doc_still_returns_combined(self, monkeypatch):
        """Regression: parse_uploaded_doc now delegates to flatten_doc_content — the
        intake lane must still get text+tables combined."""
        import services.api._intake_helpers as ih
        monkeypatch.setattr(
            ih, "parse_document",
            lambda _p: {"ok": True, "content": {"text": "Mở đầu", "tables": [[["Cột"], ["Giá trị"]]]}},
            raising=False,
        )
        # patch the name imported inside the function scope
        import services.runtime.onboarding.doc_parser as dp
        monkeypatch.setattr(dp, "parse_document",
                            lambda _p: {"ok": True, "content": {"text": "Mở đầu", "tables": [[["Cột"], ["Giá trị"]]]}})
        out = ih.parse_uploaded_doc("/tmp/whatever.docx")
        assert "Mở đầu" in out and "Giá trị" in out


# ── 2.3 taught-status single source (badge == detail) ────────────────────────
class TestTaughtStatusSingleSource:
    """get_draft now runs bind_recordings_into_proposal (hydrate config_draft AND rewrite
    the embedded op) so the badge ("Đề xuất" → config_draft.recording_id) and the detail
    ("Đặc tả" → op.params.recording_id) read ONE resolved source. Previously get_draft
    stamped only config_draft, leaving the op on rec_pending_* → badge "Đã dạy" vs detail
    "Cần dạy"."""

    def test_op_is_resolved_to_match_config_draft(self):
        from services.api._teams_trial_binding import bind_recordings_into_proposal
        rid = f"rec_real_{uuid.uuid4().hex[:8]}"
        proposal = {"skills": [{
            "id": "skill_fetch", "name": "An Tải",
            "config_draft": {"recording_id": rid},  # badge source (authoritative taught id)
            "skill_spec": {"skill_id": "skill_fetch", "operations": [
                {"id": "op_fetch", "kind": "fetch",
                 "params": {"source": "recording", "access_method": "browser_recording",
                            "recording_id": "rec_pending_skill_fetch"}},
            ]},
        }]}
        bind_recordings_into_proposal(proposal)
        a = proposal["skills"][0]
        op = a["skill_spec"]["operations"][0]
        # Single source: the detail (op) now reflects the SAME real recording as the badge.
        assert a["config_draft"]["recording_id"] == rid
        assert op["params"]["recording_id"] == rid  # was rec_pending_* → resolved to match

    def test_untaught_skill_stays_consistent_not_taught(self):
        """An skill with no real recording (op pending, config_draft empty) must stay
        consistently 'needs teaching' on BOTH surfaces — no phantom badge."""
        from services.api._teams_trial_binding import bind_recordings_into_proposal
        proposal = {"skills": [{
            "id": "skill_fetch2", "name": "An Tải 2",
            "config_draft": {},
            "skill_spec": {"skill_id": "skill_fetch2", "operations": [
                {"id": "op_fetch", "kind": "fetch",
                 "params": {"source": "recording", "access_method": "browser_recording",
                            "recording_id": "rec_pending_skill_fetch2"}},
            ]},
        }]}
        bind_recordings_into_proposal(proposal)
        a = proposal["skills"][0]
        op = a["skill_spec"]["operations"][0]
        # No real binding → both surfaces stay pending/empty (consistent "needs teaching").
        assert not a["config_draft"].get("recording_id")
        assert op["params"]["recording_id"].startswith("rec_pending_")


# ── 2.2 session liveness (3 layers) ──────────────────────────────────────────
class TestSessionLiveness:
    # Layer 1 — TTL from JWT exp OR cookie expires (fewer NULL expires_at).
    def test_ttl_from_cookie_expires_when_no_jwt(self):
        import time as _t
        from services.api.routes_sessions import _session_ttl_seconds
        future = int(_t.time()) + 3600
        ttl = _session_ttl_seconds({"cookies": [{"name": "sid", "value": "x", "expires": future}]})
        assert ttl is not None and 3000 < ttl <= 3600

    def test_ttl_ignores_session_cookie_and_returns_none(self):
        from services.api.routes_sessions import _session_ttl_seconds
        # A pure session cookie (expires -1) + no JWT → no expiry signal → None (unknown).
        assert _session_ttl_seconds({"cookies": [{"name": "sid", "value": "x", "expires": -1}]}) is None
        assert _session_ttl_seconds({}) is None

    def test_ttl_picks_longest_lived_signal(self):
        import time as _t
        from services.api.routes_sessions import _session_ttl_seconds
        now = int(_t.time())
        ttl = _session_ttl_seconds({"cookies": [
            {"name": "short", "value": "a", "expires": now + 600},
            {"name": "long", "value": "b", "expires": now + 7200},
        ]})
        assert ttl is not None and ttl > 3600  # the longer cookie wins

    # Layer 2 — NULL expiry = "unknown", not "alive forever".
    def test_check_liveness_flags_null_expiry_as_unknown(self):
        from services.runtime.session_preflight import check_liveness

        class _FakeVault:
            def __init__(self, metas):
                self._metas = metas
            def _read_meta(self, key, *, tenant_id=None):
                return self._metas.get(key)

        import time as _t
        now = int(_t.time())
        vault = _FakeVault({
            "s_live": {"actor": "u", "status": "captured", "expires_at": now + 3600},
            "s_null": {"actor": "u", "status": "captured", "expires_at": None},
            "s_exp": {"actor": "u", "status": "captured", "expires_at": now - 10},
        })
        dead = check_liveness(vault, {"s_live", "s_null", "s_exp"})
        by_key = {d["session_key"]: d["reason"] for d in dead}
        assert "s_live" not in by_key            # known-future expiry → alive
        assert by_key.get("s_null") == "unknown"  # NULL → unknown (NOT silently alive)
        assert by_key.get("s_exp") == "expired"

    # Layer 3 — login-redirect decision (the probe brain; browser nav is E2E-gated).
    @pytest.mark.parametrize("url,expected", [
        ("https://identity.frt.vn/Account/Login?ReturnUrl=%2F", True),
        ("https://report.frt.vn/signin-oidc/signin?code=a&state=b", True),
        ("https://id.example.com/connect/authorize", True),
        ("https://report.frt.vn/", False),
        ("https://report.frt.vn/report/ict/ictFund", False),
        ("", False),
        (None, False),
    ])
    def test_is_login_redirect(self, url, expected):
        from services.runtime.session_probe import is_login_redirect
        assert is_login_redirect(url) is expected
