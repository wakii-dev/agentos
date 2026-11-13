"""SSO identity-provider list — spec v3-sso-login R-2 / R-5 / R-8 (T-2 + T-8 backend).

Each test is red when its fix is reverted:
  * public ``GET /auth/providers`` shape (+ contract) and no auth needed;
  * disabled entries never reach the public list;
  * admin routes are default-DENY (401 without token, 403 for a non-admin);
  * every admin write leaves an audit row;
  * a malformed ``AGENTOS_KEYCLOAK_IDP_ALIASES`` fails loud — at import (boot);
  * the alias must exist on the realm (broker endpoint 404 ⇒ 422, outage ⇒ 503);
  * ``/auth/me`` carries ``tenant_id`` + ``identity_provider``.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import jwt
import pytest
import yaml
from fastapi.testclient import TestClient

from services.api import sso_idp_verify
from services.api.app import app, get_store
from services.api.auth import make_dev_token, principal_from_claims
from services.api.config_infra import get_keycloak_idp_aliases
from services.runtime import sso_provider_store as sso_store

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "contracts" / "openapi" / "agentos-core.yaml"
_ENV = "AGENTOS_KEYCLOAK_IDP_ALIASES"
_SEED = [{"alias": "frt-identity", "label": "FPTShop"},
         {"alias": "frt-identity-lc", "label": "Long Châu"}]
_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _bust_cache() -> None:
    from services.runtime.sot_cache import invalidate
    invalidate("tenant_config")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    """No stored row + the two-entry seed; the per-test DB clone resets the row, the
    cache bust keeps a previous test's cached row from leaking in."""
    monkeypatch.setenv(_ENV, json.dumps(_SEED))
    _bust_cache()
    yield
    _bust_cache()


@pytest.fixture
def realm_ok(monkeypatch):
    """Every alias exists on the realm (no network)."""
    seen: list[str] = []
    monkeypatch.setattr("services.api.routes_admin_sso.verify_alias_on_realm", seen.append)
    return seen


@pytest.fixture(scope="module")
def spec() -> dict:
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


def _schema_keys(spec: dict, name: str) -> set[str]:
    return set(spec["components"]["schemas"][name]["properties"])


def _audits(event_type: str) -> list[dict]:
    rows = get_store().list_audit(page_size=200)[0]
    return [r for r in rows if r.get("event_type") == event_type]


# ── env seed: fail loud ──────────────────────────────────────────────────────

class TestEnvSeed:
    @pytest.mark.parametrize("raw", [
        "{not json", '{"alias": "x"}', '[{"alias": "frt-identity"}]',
        '[{"alias": "Bad Alias", "label": "x"}]', '[{"alias": "a", "label": ""}]',
        '[{"alias": "a", "label": "x", "extra": 1}]',
        '[{"alias": "a", "label": "x"}, {"alias": "a", "label": "y"}]',
    ])
    def test_malformed_raises(self, monkeypatch, raw):
        monkeypatch.setenv(_ENV, raw)
        with pytest.raises(ValueError, match=_ENV):
            get_keycloak_idp_aliases()

    def test_unset_is_empty_and_v2_shape_parses(self, monkeypatch):
        monkeypatch.delenv(_ENV, raising=False)
        assert get_keycloak_idp_aliases() == []
        monkeypatch.setenv(_ENV, json.dumps(
            [{"key": "long_chau", "label": " Long Châu ", "alias": "frt-identity-lc"}]))
        assert get_keycloak_idp_aliases() == [{"alias": "frt-identity-lc", "label": "Long Châu"}]

    def test_malformed_env_stops_the_api_at_import(self):
        """Boot fail-loud: importing ``routes_auth`` (what ``app`` does) must raise."""
        env = {**os.environ, _ENV: "{not json"}
        proc = subprocess.run([sys.executable, "-c", "import services.api.routes_auth"],
                              cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
        assert proc.returncode != 0
        assert f"{_ENV} is not valid JSON" in proc.stderr


# ── public GET /auth/providers ───────────────────────────────────────────────

class TestPublicProviders:
    def test_shape_without_auth_from_seed(self, client, spec):
        r = client.get("/auth/providers")
        assert r.status_code == 200, r.text
        body = r.json()
        assert set(body) == _schema_keys(spec, "AuthProviders") == {
            "authority", "providers", "tenant_hints"}
        assert body["providers"] == _SEED
        assert body["tenant_hints"] == {}
        for p in body["providers"]:
            assert set(p) == _schema_keys(spec, "AuthProvider")
        assert spec["paths"]["/auth/providers"]["get"]["security"] == []

    def test_disabled_entries_are_hidden_and_order_is_kept(self, client):
        store = get_store()
        sso_store.update_provider(store, "frt-identity", actor="t", enabled=False)
        sso_store.create_provider(store, alias="zz-first", label="Z", enabled=True,
                                  order=0, actor="t")
        sso_store.update_provider(store, "frt-identity-lc", actor="t", order=5)
        r = client.get("/auth/providers")
        assert r.status_code == 200
        assert r.json()["providers"] == [{"alias": "zz-first", "label": "Z"},
                                         {"alias": "frt-identity-lc", "label": "Long Châu"}]

    def test_db_row_wins_over_env_once_saved(self, client, monkeypatch):
        sso_store.update_provider(get_store(), "frt-identity", actor="t", label="FPT Shop")
        monkeypatch.setenv(_ENV, "[]")
        aliases = [p["alias"] for p in client.get("/auth/providers").json()["providers"]]
        assert aliases == ["frt-identity", "frt-identity-lc"]

    def test_corrupt_row_fails_loud(self):
        from services.runtime.governance_policy_store import PLATFORM_TENANT
        from services.runtime.tenant_config_store import set_value
        set_value(get_store(), PLATFORM_TENANT, "auth.sso_providers",
                  json.dumps([{"alias": "a", "label": "x", "enabled": "yes", "order": 0,
                               "updated_by": None, "updated_at": None}]))
        with pytest.raises(sso_store.SsoProviderStoreCorrupt):
            sso_store.enabled_providers(get_store())


# ── admin API: default DENY ──────────────────────────────────────────────────

class TestAdminDeny:
    @pytest.mark.parametrize("method,path,body", [
        ("GET", "/admin/sso-providers", None),
        ("POST", "/admin/sso-providers", {"alias": "frt-x", "label": "X"}),
        ("PATCH", "/admin/sso-providers/frt-identity", {"enabled": False}),
    ])
    def test_401_without_token_and_403_for_non_admin(self, client, realm_ok, method, path, body):
        assert client.request(method, path, json=body).status_code == 401
        assert client.request(method, path, json=body,
                              headers=_hdr(_NON_ADMIN)).status_code == 403
        assert realm_ok == []
        assert sso_store.list_providers(get_store())[1] == "env"


# ── admin API: list / create / update (+ audit) ──────────────────────────────

class TestAdminWrites:
    def test_list_shape_and_source(self, client, spec):
        r = client.get("/admin/sso-providers", headers=_hdr(_ADMIN))
        assert r.status_code == 200, r.text
        body = r.json()
        assert set(body) == _schema_keys(spec, "SsoProviderList")
        assert body["source"] == "env"
        assert [p["alias"] for p in body["providers"]] == ["frt-identity", "frt-identity-lc"]
        for p in body["providers"]:
            assert set(p) == _schema_keys(spec, "SsoProvider")

    def test_create_verifies_saves_and_audits(self, client, realm_ok, spec):
        r = client.post("/admin/sso-providers", headers=_hdr(_ADMIN),
                        json={"alias": "frt-identity-new", "label": "Mới"})
        assert r.status_code == 201, r.text
        entry = r.json()
        assert set(entry) == _schema_keys(spec, "SsoProvider")
        assert entry["enabled"] is True and entry["order"] == 2
        assert entry["updated_by"] == _ADMIN and entry["updated_at"]
        assert realm_ok == ["frt-identity-new"]
        listed = client.get("/admin/sso-providers", headers=_hdr(_ADMIN)).json()
        assert listed["source"] == "db" and len(listed["providers"]) == 3
        rows = _audits("admin.sso_provider.create")
        assert any(r["actor"] == _ADMIN and "frt-identity-new" in json.dumps(r) for r in rows)

    def test_create_duplicate_is_409(self, client, realm_ok):
        r = client.post("/admin/sso-providers", headers=_hdr(_ADMIN),
                        json={"alias": "frt-identity", "label": "again"})
        assert r.status_code == 409, r.text
        assert r.json()["code"] == "RESOURCE_CONFLICT"

    def test_create_bad_alias_is_422_before_any_network(self, client, realm_ok):
        r = client.post("/admin/sso-providers", headers=_hdr(_ADMIN),
                        json={"alias": "../evil", "label": "x"})
        assert r.status_code == 422 and realm_ok == []

    def test_alias_not_on_realm_is_422_and_nothing_saved(self, client, monkeypatch):
        def _missing(alias):
            raise sso_idp_verify.IdpAliasNotOnRealm(alias)
        monkeypatch.setattr("services.api.routes_admin_sso.verify_alias_on_realm", _missing)
        r = client.post("/admin/sso-providers", headers=_hdr(_ADMIN),
                        json={"alias": "frt-nope", "label": "x"})
        assert r.status_code == 422, r.text
        assert r.json()["code"] == "VALIDATION_ERROR"
        assert sso_store.list_providers(get_store())[1] == "env"

    def test_realm_unreachable_is_503(self, client, monkeypatch):
        def _down(alias):
            raise sso_idp_verify.IdpVerifyUnavailable("down")
        monkeypatch.setattr("services.api.routes_admin_sso.verify_alias_on_realm", _down)
        r = client.post("/admin/sso-providers", headers=_hdr(_ADMIN),
                        json={"alias": "frt-nope", "label": "x"})
        assert r.status_code == 503 and r.json()["code"] == "KEYCLOAK_UNAVAILABLE"

    def test_realm_check_runs_off_the_event_loop_thread(self, client, monkeypatch):
        """TD-0632: the sync httpx realm check must not block the event loop."""
        import threading

        loop_threads: list[int] = []
        verify_threads: list[int] = []
        real_get = sso_store.get_provider

        def _spy_get(*a, **kw):  # called directly by the async route => loop thread
            loop_threads.append(threading.get_ident())
            return real_get(*a, **kw)

        monkeypatch.setattr(sso_store, "get_provider", _spy_get)
        monkeypatch.setattr("services.api.routes_admin_sso.verify_alias_on_realm",
                            lambda alias: verify_threads.append(threading.get_ident()))

        r = client.post("/admin/sso-providers", headers=_hdr(_ADMIN),
                        json={"alias": "frt-identity-thread", "label": "t"})
        assert r.status_code == 201, r.text
        assert len(verify_threads) == 1 and loop_threads
        assert verify_threads[0] != loop_threads[0]

        r = client.patch("/admin/sso-providers/frt-identity", headers=_hdr(_ADMIN),
                         json={"enabled": False})
        assert r.status_code == 200, r.text
        loop_threads.clear()
        verify_threads.clear()
        r = client.patch("/admin/sso-providers/frt-identity", headers=_hdr(_ADMIN),
                         json={"enabled": True})
        assert r.status_code == 200, r.text
        assert len(verify_threads) == 1 and loop_threads
        assert verify_threads[0] != loop_threads[0]

    def test_disable_hides_publicly_and_audits_before_after(self, client, realm_ok):
        r = client.patch("/admin/sso-providers/frt-identity", headers=_hdr(_ADMIN),
                         json={"enabled": False})
        assert r.status_code == 200, r.text
        assert r.json()["enabled"] is False
        assert realm_ok == []  # disabling needs no realm check
        public = client.get("/auth/providers").json()["providers"]
        assert [p["alias"] for p in public] == ["frt-identity-lc"]
        rows = [r for r in _audits("admin.sso_provider.update") if r["actor"] == _ADMIN]
        assert rows, "expected admin.sso_provider.update audit event"
        payload = rows[0].get("payload") or json.loads(rows[0].get("payload_json") or "{}")
        assert payload["alias"] == "frt-identity"
        assert payload["before"]["enabled"] is True and payload["after"]["enabled"] is False

    def test_reenable_rechecks_realm(self, client, realm_ok):
        client.patch("/admin/sso-providers/frt-identity", headers=_hdr(_ADMIN),
                     json={"enabled": False})
        r = client.patch("/admin/sso-providers/frt-identity", headers=_hdr(_ADMIN),
                         json={"enabled": True})
        assert r.status_code == 200 and realm_ok == ["frt-identity"]

    def test_update_unknown_is_404(self, client):
        r = client.patch("/admin/sso-providers/frt-none", headers=_hdr(_ADMIN),
                         json={"label": "x"})
        assert r.status_code == 404 and r.json()["code"] == "SSO_PROVIDER_NOT_FOUND"


# ── R-9: tenant_hint → public tenant_hints (the BFF's `tenantId` cookie) ──────

_GUID = "3f2a9c1e-0b7d-4c55-9a1e-6d2f8b0c4e11"


class TestTenantHint:
    def test_patch_sets_publishes_and_audits(self, client, realm_ok):
        r = client.patch("/admin/sso-providers/frt-identity-lc", headers=_hdr(_ADMIN),
                         json={"tenant_hint": _GUID})
        assert r.status_code == 200, r.text
        assert r.json()["tenant_hint"] == _GUID
        assert client.get("/auth/providers").json()["tenant_hints"] == {
            "frt-identity-lc": _GUID}
        rows = [r for r in _audits("admin.sso_provider.update") if r["actor"] == _ADMIN]
        payload = rows[0].get("payload") or json.loads(rows[0].get("payload_json") or "{}")
        assert payload["before"]["tenant_hint"] is None
        assert payload["after"]["tenant_hint"] == _GUID

    def test_omitted_keeps_and_explicit_null_clears(self, client, realm_ok):
        client.patch("/admin/sso-providers/frt-identity-lc", headers=_hdr(_ADMIN),
                     json={"tenant_hint": _GUID})
        kept = client.patch("/admin/sso-providers/frt-identity-lc", headers=_hdr(_ADMIN),
                            json={"label": "Long Châu"}).json()
        assert kept["tenant_hint"] == _GUID
        cleared = client.patch("/admin/sso-providers/frt-identity-lc", headers=_hdr(_ADMIN),
                               json={"tenant_hint": None}).json()
        assert cleared["tenant_hint"] is None
        assert client.get("/auth/providers").json()["tenant_hints"] == {}

    def test_create_with_hint(self, client, realm_ok):
        r = client.post("/admin/sso-providers", headers=_hdr(_ADMIN),
                        json={"alias": "frt-x", "label": "X", "tenant_hint": "LC01"})
        assert r.status_code == 201, r.text
        assert r.json()["tenant_hint"] == "LC01"

    @pytest.mark.parametrize("bad", ["a;Domain=evil.com", "a b", "a=b", "a,b", "", "x" * 65,
                                     "đơn-vị"])
    def test_cookie_injection_shapes_are_422_and_nothing_saved(self, client, realm_ok, bad):
        r = client.patch("/admin/sso-providers/frt-identity-lc", headers=_hdr(_ADMIN),
                         json={"tenant_hint": bad})
        assert r.status_code == 422, r.text
        assert sso_store.list_providers(get_store())[1] == "env"

    def test_store_rejects_bad_hint_even_without_the_api(self):
        # "LC01\n": `re.match` lets `$` match before a trailing newline — fullmatch must not.
        for bad in ("x;Path=/", "LC01\n"):
            with pytest.raises(ValueError):
                sso_store.update_provider(get_store(), "frt-identity", actor="t",
                                          tenant_hint=bad)

    def test_disabled_provider_hint_is_not_public(self, client):
        sso_store.update_provider(get_store(), "frt-identity-lc", actor="t",
                                  tenant_hint=_GUID, enabled=False)
        assert client.get("/auth/providers").json()["tenant_hints"] == {}

    def test_row_saved_before_r9_still_reads(self):
        """Backward compatible: a stored entry without ``tenant_hint`` reads as None."""
        from services.runtime.governance_policy_store import PLATFORM_TENANT
        from services.runtime.tenant_config_store import set_value
        set_value(get_store(), PLATFORM_TENANT, "auth.sso_providers", json.dumps([
            {"alias": "frt-identity", "label": "FPTShop", "enabled": True, "order": 0,
             "updated_by": "t", "updated_at": None}]))
        _bust_cache()
        entries, source = sso_store.list_providers(get_store())
        assert source == "db" and entries[0]["tenant_hint"] is None

    def test_corrupt_stored_hint_fails_loud(self):
        from services.runtime.governance_policy_store import PLATFORM_TENANT
        from services.runtime.tenant_config_store import set_value
        set_value(get_store(), PLATFORM_TENANT, "auth.sso_providers", json.dumps([
            {"alias": "frt-identity", "label": "FPTShop", "enabled": True, "order": 0,
             "tenant_hint": "x; Domain=evil", "updated_by": "t", "updated_at": None}]))
        _bust_cache()
        with pytest.raises(sso_store.SsoProviderStoreCorrupt):
            sso_store.enabled_tenant_hints(get_store())

    def test_pattern_matches_contract(self, spec):
        assert spec["components"]["schemas"]["TenantHint"]["pattern"] == \
            sso_store.TENANT_HINT_PATTERN
        # `tenant_hints` keys copy IdpAlias.pattern inline (a $ref generates unhashable keys).
        schemas = spec["components"]["schemas"]
        assert schemas["AuthProviders"]["properties"]["tenant_hints"]["propertyNames"][
            "pattern"] == schemas["IdpAlias"]["pattern"]

    def test_bff_and_ui_copies_match_the_store_pattern(self):
        """The code becomes a Set-Cookie value in the BFF: every copy of the pattern must
        be the store's, or one side accepts what the other refuses."""
        root = Path(__file__).resolve().parents[2]
        bff = (root / "services/bff/src/authProviders.ts").read_text(encoding="utf-8")
        ui = (root / "services/ui-v2/src/lib/ssoApi.ts").read_text(encoding="utf-8")
        assert f"const TENANT_HINT = /{sso_store.TENANT_HINT_PATTERN}/;" in bff
        # ssoApi.ts holds an HTML `pattern` string literal (`\\-` = escaped hyphen).
        ui_literal = sso_store.TENANT_HINT_PATTERN.replace("9-]", "9\\\\-]")
        assert f'TENANT_HINT_PATTERN = "{ui_literal}";' in ui


# ── realm check (broker endpoint) ────────────────────────────────────────────

class TestVerifyAlias:
    def _fake(self, monkeypatch, outcome):
        seen: dict = {}

        def _get(url, **kw):
            seen["url"], seen["kw"] = url, kw
            if isinstance(outcome, Exception):
                raise outcome
            return httpx.Response(outcome, request=httpx.Request("GET", url))
        monkeypatch.setattr(sso_idp_verify.httpx, "get", _get)
        return seen

    def test_known_alias_400_passes(self, monkeypatch):
        seen = self._fake(monkeypatch, 400)
        sso_idp_verify.verify_alias_on_realm("frt-identity")
        assert seen["url"].endswith("/broker/frt-identity/endpoint")
        assert seen["kw"]["follow_redirects"] is False

    def test_unknown_alias_404_raises(self, monkeypatch):
        self._fake(monkeypatch, 404)
        with pytest.raises(sso_idp_verify.IdpAliasNotOnRealm):
            sso_idp_verify.verify_alias_on_realm("frt-nope")

    @pytest.mark.parametrize("outcome", [502, httpx.ConnectError("boom")])
    def test_outage_is_unavailable_never_yes(self, monkeypatch, outcome):
        self._fake(monkeypatch, outcome)
        with pytest.raises(sso_idp_verify.IdpVerifyUnavailable):
            sso_idp_verify.verify_alias_on_realm("frt-identity")


# ── /auth/me (R-5) ───────────────────────────────────────────────────────────

class TestAuthMe:
    def _token(self, **extra) -> str:
        from services.api.auth import JWT_DEV_SECRET, KEYCLOAK_AUDIENCE, SEED_USERS
        user = SEED_USERS["finance.lead"]
        now = int(time.time())
        claims = {"iss": "agentos-dev", "aud": KEYCLOAK_AUDIENCE, "sub": "finance.lead",
                  "preferred_username": "finance.lead", "email": user["email"],
                  "name": user["name"], "roles": user["roles"], "groups": user["groups"],
                  "chain": user.get("chain"), "iat": now, "exp": now + 600, **extra}
        return jwt.encode(claims, JWT_DEV_SECRET, algorithm="HS256")

    def test_me_has_tenant_and_identity_provider(self, client, spec):
        r = client.get("/auth/me", headers={
            "Authorization": f"Bearer {self._token(identity_provider='frt-identity-lc')}"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert set(body) == _schema_keys(spec, "AuthMe")
        assert body["identity_provider"] == "frt-identity-lc"
        assert body["tenant_id"] == principal_from_claims(
            jwt.decode(self._token(), options={"verify_signature": False})).tenant_id

    def test_password_session_has_null_identity_provider(self, client):
        body = client.get("/auth/me", headers=_hdr("finance.lead")).json()
        assert body["identity_provider"] is None

    @pytest.mark.parametrize("raw,expected", [("frt-identity", "frt-identity"), ("", None),
                                              (["x"], None), (None, None)])
    def test_claim_mapping(self, raw, expected):
        claims = {"preferred_username": "u", "identity_provider": raw}
        assert principal_from_claims(claims).identity_provider == expected
