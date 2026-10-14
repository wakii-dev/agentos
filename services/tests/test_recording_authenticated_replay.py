"""Unit tests for the authenticated browser-recording replay fix
(spec recording-authenticated-replay):

  * runtime.session_state.extract_storage_state / has_state — FULL storage_state
    (cookies + localStorage/origins), so an OIDC SPA replay authenticates.
  * smart_detection auth-callback boundary — the login phase ends AFTER the
    single-use OIDC callback, at the first real app navigation.
  * routes_recording._success_pattern_for_url — auto-derive the login
    success_pattern from the portal catalog by host (so recordings auto-capture).
"""
from __future__ import annotations

import pytest

_TENANT = "fptshop"


# ── session_state.extract_storage_state / has_state ──────────────────────────
class TestExtractStorageState:
    def test_nested_storage_state_key(self):
        from services.runtime.session_state import extract_storage_state
        payload = {"storage_state": {"cookies": [{"name": "a"}], "origins": [{"origin": "x"}]},
                   "jwt": "t", "sessionStorage": {}}
        out = extract_storage_state(payload)
        assert out == {"cookies": [{"name": "a"}], "origins": [{"origin": "x"}]}

    def test_flat_top_level(self):
        from services.runtime.session_state import extract_storage_state
        payload = {"cookies": [{"name": "c"}], "origins": [{"origin": "o", "localStorage": [{"name": "k", "value": "v"}]}]}
        out = extract_storage_state(payload)
        assert out["cookies"] == [{"name": "c"}]
        assert out["origins"][0]["localStorage"][0]["name"] == "k"

    def test_corrupted_non_list_coerced_to_empty(self):
        from services.runtime.session_state import extract_storage_state
        out = extract_storage_state({"cookies": "nope", "origins": None})
        assert out == {"cookies": [], "origins": []}

    @pytest.mark.parametrize("bad", [None, "string", 123, []])
    def test_non_dict_payload(self, bad):
        from services.runtime.session_state import extract_storage_state
        assert extract_storage_state(bad) == {"cookies": [], "origins": []}

    def test_has_state(self):
        from services.runtime.session_state import has_state
        assert has_state({"cookies": [{"x": 1}], "origins": []}) is True
        assert has_state({"cookies": [], "origins": [{"o": 1}]}) is True
        assert has_state({"cookies": [], "origins": []}) is False
        assert has_state(None) is False


# ── smart_detection: login phase ends AFTER the OIDC callback ────────────────
class TestAuthCallbackBoundary:
    @pytest.mark.parametrize("url,expected", [
        ("https://report.frt.vn/signin-oidc/signin?code=abc&state=xyz", True),
        ("https://id.example.com/connect/authorize?x=1", True),
        ("https://app.example.com/oauth2/callback", True),
        ("https://identity.frt.vn/Account/Login?ReturnUrl=%2F", True),
        ("https://sso.example.com/saml/acs", True),
        ("https://x.com/?code=a&state=b", True),          # auth-code redirect signature
        ("https://report.frt.vn/", False),                # real app root
        ("https://report.frt.vn/report/ict/ictFund", False),
        ("", False),
        (None, False),
    ])
    def test_is_auth_callback_url(self, url, expected):
        from services.runtime.smart_detection import _is_auth_callback_url
        assert _is_auth_callback_url(url) is expected

    def test_boundary_lands_after_oidc_callback(self):
        """OIDC flow: password (sensitive) → navigate signin-oidc?code=…&state=… →
        navigate app root. The login boundary must sit BEFORE the app-root navigate
        (skipping the single-use callback), not before the callback."""
        from services.runtime.smart_detection import detect_phases
        steps = [
            {"action": "navigate", "url": "https://identity.frt.vn/Account/Login", "seq": 0},
            {"action": "input", "value": "user", "sensitive": False, "seq": 1},
            {"action": "input", "value": "pw", "sensitive": True, "seq": 2},
            {"action": "click", "seq": 3},
            {"action": "navigate", "url": "https://report.frt.vn/signin-oidc/signin?code=abc&state=xyz", "seq": 4},
            {"action": "navigate", "url": "https://report.frt.vn/", "seq": 5},
            {"action": "click", "seq": 6},
        ]
        result = detect_phases(steps)
        actions = [s["action"] for s in result]
        assert "__login_phase_end" in actions
        bidx = actions.index("__login_phase_end")
        # The step right AFTER the marker is the real app navigation, NOT the callback.
        nxt = result[bidx + 1]
        assert nxt["action"] == "navigate"
        assert nxt["url"] == "https://report.frt.vn/"
        # The OIDC callback navigate is BEFORE the marker (inside the login phase).
        assert any(s.get("url", "").startswith("https://report.frt.vn/signin-oidc")
                   for s in result[:bidx])

    def test_non_sso_boundary_unchanged(self):
        """A direct-login portal (no OIDC callback) keeps the boundary at the first
        navigate after the password — the new skip is a no-op there."""
        from services.runtime.smart_detection import detect_phases
        steps = [
            {"action": "navigate", "url": "https://hoadondientu.gdt.gov.vn/login", "seq": 0},
            {"action": "input", "value": "pw", "sensitive": True, "seq": 1},
            {"action": "click", "seq": 2},
            {"action": "navigate", "url": "https://hoadondientu.gdt.gov.vn/trang-chu", "seq": 3},
        ]
        result = detect_phases(steps)
        actions = [s["action"] for s in result]
        bidx = actions.index("__login_phase_end")
        assert result[bidx + 1]["url"] == "https://hoadondientu.gdt.gov.vn/trang-chu"


# ── routes_recording._success_pattern_for_url ────────────────────────────────
class TestSuccessPatternForUrl:
    @pytest.fixture
    def rr(self, monkeypatch):
        from services.api import routes_recording as rr

        class _Vault:
            # TD-0140: the catalog read is tenant-scoped; the fake asserts the
            # caller actually threads a tenant rather than silently accepting any.
            def list_portals(self, *, tenant_id):
                assert tenant_id == _TENANT
                return [
                    {"login_url": "https://report.frt.vn", "success_pattern": "signin-oidc|/home|dashboard"},
                    {"login_url": "https://portal.alepay.vn/login", "success_pattern": "dashboard|merchant"},
                    {"login_url": "", "success_pattern": "ignored"},          # no host → skip
                    {"login_url": "https://x.vn", "success_pattern": ""},      # no pattern → skip
                ]

        monkeypatch.setattr(rr, "_get_vault", lambda: _Vault())
        return rr

    def test_matches_by_host_root(self, rr):
        assert rr._success_pattern_for_url("https://report.frt.vn/", tenant_id=_TENANT) == "signin-oidc|/home|dashboard"

    def test_matches_by_host_deep_path(self, rr):
        assert rr._success_pattern_for_url("https://report.frt.vn/report/ict/ictFund", tenant_id=_TENANT) == "signin-oidc|/home|dashboard"

    def test_matches_login_path_portal(self, rr):
        assert rr._success_pattern_for_url("https://portal.alepay.vn/something", tenant_id=_TENANT) == "dashboard|merchant"

    def test_unknown_host_returns_none(self, rr):
        assert rr._success_pattern_for_url("https://unknown.example.com/", tenant_id=_TENANT) is None

    @pytest.mark.parametrize("bad", ["", None, "not a url"])
    def test_bad_input_returns_none(self, rr, bad):
        assert rr._success_pattern_for_url(bad, tenant_id=_TENANT) is None
