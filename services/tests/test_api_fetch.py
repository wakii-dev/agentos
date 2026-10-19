"""Backend unit + integration tests for the API fetch source (spec
``docs/specs/teams-new-api-fetch-source.html``).

Covers the new/changed runtime code:
  * ``services.runtime.api_credentials`` — key convention + vault put/load/cache,
    authz propagation vs. swallow, empty/unknown-kind rejection (FAKE in-memory vault).
  * ``services.runtime.specs.fetch_sources`` — canonical api params carry-over,
    ``apply_fetch_config`` deep-merge + raw-secret strip + refusals; the ``live``
    REGRESSION (still present + canonical).
  * ``services.runtime.activities.api_fetch`` — SSRF guard with IP pinning,
    ``_parse_to_frame``, ``_build_auth`` per type, ``fetch_api_to_frame``
    (httpx.AsyncClient monkeypatched globally — ALL HTTP, incl. the oauth2/login token
    POSTs, goes through ``client.stream`` returning an async-CM with ``status_code`` +
    ``aiter_bytes``), ``resolve_api_fetch_data``.
  * ``services.runtime.ai._intake_build_parts.build_api_skill`` + the intake builder
    ``build_from_mapped`` — an api source now BUILDS a runnable fetch skill.

All deterministic, no network: httpx is monkeypatched (respx is not installed); the
vault is a tiny in-memory stub (no Postgres SessionVault needed).
"""
from __future__ import annotations

import io

import pytest


# ════════════════════════════════════════════════════════════════════════════
# FAKE in-memory vault stub — implements only put/get/bind_worker over a dict.
# Mirrors the SessionVault surface api_credentials wraps (key, bytes, actor,
# source_system, ttl_seconds, tenant_id) + the access-control denial contract.
# ════════════════════════════════════════════════════════════════════════════


class FakeVault:
    """Minimal SessionVault double: put/get/bind_worker over a dict. ``get`` enforces
    the same tenant gate + skill-binding the real vault does so authz-propagation tests
    are honest; ``expired`` flips a stored row to raise the ``expired`` PermissionError."""

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.bindings: dict[str, set[str]] = {}

    def put(self, key, value, *, actor=None, source_system=None,
            ttl_seconds=None, tenant_id=None):
        self.rows[key] = {
            "value": value, "actor": actor, "source_system": source_system,
            "ttl_seconds": ttl_seconds, "tenant_id": tenant_id or "__legacy__",
            "expired": False,
        }

    def get(self, key, *, tenant_id=None, caller_kind="human", caller_worker_id=None,
            actor=None, roles=None, is_admin=False, **_):
        row = self.rows.get(key)
        if not row:
            return None
        if caller_kind == "service" and not tenant_id:
            raise PermissionError("service read requires tenant scope")
        if tenant_id is not None and row["tenant_id"] != tenant_id:
            raise PermissionError("tenant mismatch")
        if caller_kind == "service":
            if not caller_worker_id or caller_worker_id not in self.bindings.get(key, set()):
                raise PermissionError("session not bound to this skill")
        if row["expired"]:
            raise PermissionError("session expired")
        return row["value"]

    def bind_worker(self, key, skill_id, *, bound_by=None):
        self.bindings.setdefault(key, set()).add(skill_id)


# ════════════════════════════════════════════════════════════════════════════
# 1. api_credentials.py
# ════════════════════════════════════════════════════════════════════════════


class TestApiCredentials:
    def test_api_secret_key_convention(self):
        from services.runtime.api_credentials import api_secret_key

        assert api_secret_key("fptshop", "ag.op", "token") == "api_cred:fptshop:ag.op:token"
        # blanks fall back to deterministic placeholders, never an empty segment.
        assert api_secret_key("", "", "token") == "api_cred:__legacy__:op:token"
        assert api_secret_key("  fptshop ", " ag.op ", " token ") == "api_cred:fptshop:ag.op:token"

    def test_put_returns_key_stores_bytes_binds_skill(self):
        from services.runtime.api_credentials import api_secret_key, put_api_secret

        v = FakeVault()
        ref = put_api_secret(
            v, tenant_id="fptshop", op_ref="ag.op", kind="token",
            secret="S3CRET", worker_id="ag", actor="alice")
        assert ref == api_secret_key("fptshop", "ag.op", "token")
        # stored ENCODED (bytes), with the tenant + source_system tagged.
        row = v.rows[ref]
        assert row["value"] == b"S3CRET"
        assert row["tenant_id"] == "fptshop"
        assert row["source_system"] == "api"
        # the skill is bound to the key (service-caller access-control).
        assert "ag" in v.bindings[ref]

    def test_put_no_skill_skips_binding(self):
        from services.runtime.api_credentials import put_api_secret

        v = FakeVault()
        ref = put_api_secret(v, tenant_id="fptshop", op_ref="ag.op", kind="token",
                             secret="x", actor="alice")
        assert ref not in v.bindings  # no skill_id → no binding

    def test_load_round_trips(self):
        from services.runtime.api_credentials import load_api_secret, put_api_secret

        v = FakeVault()
        put_api_secret(v, tenant_id="fptshop", op_ref="ag.op", kind="token",
                       secret="rt-secret", worker_id="ag", actor="alice")
        got = load_api_secret(
            v, tenant_id="fptshop", op_ref="ag.op", kind="token",
            caller_kind="service", caller_worker_id="ag")
        assert got == "rt-secret"

    def test_load_returns_none_on_missing_row(self):
        from services.runtime.api_credentials import load_api_secret

        v = FakeVault()
        got = load_api_secret(
            v, tenant_id="fptshop", op_ref="ag.op", kind="token",
            caller_kind="service", caller_worker_id="ag")
        assert got is None

    def test_load_api_secret_propagates_permission_error(self):
        # An access-control denial (unbound skill / expired) must PROPAGATE — only the
        # missing-row case returns None. (A wrong tenant is a DIFFERENT vault key, so it
        # is a missing-row, not an authz denial — see test_load_wrong_tenant_is_missing.)
        from services.runtime.api_credentials import load_api_secret, put_api_secret

        v = FakeVault()
        put_api_secret(v, tenant_id="fptshop", op_ref="ag.op", kind="token",
                       secret="x", worker_id="ag", actor="alice")
        # skill NOT bound → PermissionError propagates.
        with pytest.raises(PermissionError):
            load_api_secret(v, tenant_id="fptshop", op_ref="ag.op", kind="token",
                            caller_kind="service", caller_worker_id="other_skill")
        # an expired row → the vault raises "expired"; load_api_secret PROPAGATES it
        # (unlike load_cached_token which swallows it).
        from services.runtime.api_credentials import api_secret_key

        v.rows[api_secret_key("fptshop", "ag.op", "token")]["expired"] = True
        with pytest.raises(PermissionError):
            load_api_secret(v, tenant_id="fptshop", op_ref="ag.op", kind="token",
                            caller_kind="service", caller_worker_id="ag")

    def test_load_wrong_tenant_is_missing_row(self):
        # The tenant is part of the vault key, so a wrong-tenant lookup targets a key
        # that does not exist → None (a missing row), not a raised authz denial.
        from services.runtime.api_credentials import load_api_secret, put_api_secret

        v = FakeVault()
        put_api_secret(v, tenant_id="fptshop", op_ref="ag.op", kind="token",
                       secret="x", worker_id="ag", actor="alice")
        assert load_api_secret(
            v, tenant_id="long_chau", op_ref="ag.op", kind="token",
            caller_kind="service", caller_worker_id="ag") is None

    def test_cache_access_token_round_trips_with_ttl(self):
        from services.runtime.api_credentials import (
            api_secret_key, cache_access_token, load_cached_token)

        v = FakeVault()
        ref = cache_access_token(
            v, tenant_id="fptshop", op_ref="ag.op", token="minted", ttl_seconds=120,
            worker_id="ag", actor="svc")
        assert ref == api_secret_key("fptshop", "ag.op", "access_token")
        assert v.rows[ref]["ttl_seconds"] == 120
        assert "ag" in v.bindings[ref]
        got = load_cached_token(v, tenant_id="fptshop", op_ref="ag.op",
                                caller_kind="service", caller_worker_id="ag")
        assert got == "minted"

    def test_cache_access_token_clamps_ttl_to_at_least_one(self):
        from services.runtime.api_credentials import cache_access_token

        v = FakeVault()
        ref = cache_access_token(v, tenant_id="fptshop", op_ref="ag.op",
                                 token="t", ttl_seconds=-50)
        assert v.rows[ref]["ttl_seconds"] == 1  # max(1, int(ttl))

    def test_load_cached_token_returns_none_on_missing(self):
        from services.runtime.api_credentials import load_cached_token

        v = FakeVault()
        assert load_cached_token(v, tenant_id="fptshop", op_ref="ag.op",
                                 caller_kind="service", caller_worker_id="ag") is None

    def test_load_cached_token_swallows_permission_error(self):
        # The cache is non-authoritative — ANY vault denial (incl. expired) means
        # "re-acquire", so PermissionError is SWALLOWED → None (unlike load_api_secret).
        from services.runtime.api_credentials import cache_access_token, load_cached_token

        v = FakeVault()
        ref = cache_access_token(v, tenant_id="fptshop", op_ref="ag.op",
                                 token="t", ttl_seconds=60, worker_id="ag")
        v.rows[ref]["expired"] = True  # vault.get will raise PermissionError("expired")
        got = load_cached_token(v, tenant_id="fptshop", op_ref="ag.op",
                                caller_kind="service", caller_worker_id="ag")
        assert got is None  # swallowed, not raised
        # wrong tenant also swallowed.
        assert load_cached_token(v, tenant_id="other", op_ref="ag.op",
                                 caller_kind="service", caller_worker_id="ag") is None

    def test_empty_secret_rejected(self):
        from services.runtime.api_credentials import put_api_secret

        v = FakeVault()
        with pytest.raises(ValueError):
            put_api_secret(v, tenant_id="fptshop", op_ref="ag.op", kind="token", secret="")
        with pytest.raises(ValueError):
            put_api_secret(v, tenant_id="fptshop", op_ref="ag.op", kind="token", secret="   ")

    def test_empty_access_token_rejected(self):
        from services.runtime.api_credentials import cache_access_token

        v = FakeVault()
        with pytest.raises(ValueError):
            cache_access_token(v, tenant_id="fptshop", op_ref="ag.op", token="", ttl_seconds=60)

    def test_unknown_kind_rejected(self):
        from services.runtime.api_credentials import put_api_secret

        v = FakeVault()
        with pytest.raises(ValueError):
            put_api_secret(v, tenant_id="fptshop", op_ref="ag.op", kind="not_a_kind", secret="x")
        # the short-lived access_token kind is NOT a put_api_secret kind either.
        with pytest.raises(ValueError):
            put_api_secret(v, tenant_id="fptshop", op_ref="ag.op", kind="access_token", secret="x")


# ════════════════════════════════════════════════════════════════════════════
# 2. fetch_sources.py — canonical api params, apply_fetch_config, live regression
# ════════════════════════════════════════════════════════════════════════════


class TestCanonicalFetchParamsApi:
    def test_api_carries_all_config_keys_from_prior(self):
        from services.runtime.specs.fetch_sources import canonical_fetch_params

        prior = {
            "source": "api", "url": "https://x.test/api", "method": "POST",
            "query": {"q": "1"}, "headers": {"X-Trace": "t"}, "body": {"a": 1},
            "response_format": "json", "record_path": "data.rows",
            "timeout_seconds": 45,
            "auth": {"type": "bearer", "secret_ref": "api_cred:fptshop:ag.op:token"},
        }
        out = canonical_fetch_params("api", skill_id="ag", prior=prior)
        assert out["source"] == "api"
        assert out["url"] == "https://x.test/api"
        assert out["method"] == "POST"
        assert out["query"] == {"q": "1"}
        assert out["headers"] == {"X-Trace": "t"}
        assert out["body"] == {"a": 1}
        assert out["response_format"] == "json"
        assert out["record_path"] == "data.rows"
        assert out["timeout_seconds"] == 45
        assert out["auth"]["type"] == "bearer"
        assert out["auth"]["secret_ref"] == "api_cred:fptshop:ag.op:token"

    def test_api_defaults_url_empty_method_get(self):
        from services.runtime.specs.fetch_sources import canonical_fetch_params

        out = canonical_fetch_params("api", skill_id="ag", prior=None)
        assert out == {"source": "api", "url": "", "method": "GET"}

    def test_api_omits_none_config_keys(self):
        from services.runtime.specs.fetch_sources import canonical_fetch_params

        out = canonical_fetch_params("api", skill_id="ag",
                                     prior={"source": "api", "url": "https://x.test"})
        # absent keys are not materialised (no record_path/auth/etc.)
        assert "record_path" not in out
        assert "auth" not in out
        assert "headers" not in out

    def test_unknown_source_rejected(self):
        from services.runtime.specs.fetch_sources import canonical_fetch_params

        with pytest.raises(ValueError):
            canonical_fetch_params("nope", skill_id="ag")


class TestLiveRegression:
    """The price-intel ``live`` source is STILL in FETCH_SOURCES + canonical still
    handles it (do NOT assume it was removed)."""

    def test_live_still_in_fetch_sources(self):
        from services.runtime.specs.fetch_sources import FETCH_SOURCES

        assert "live" in FETCH_SOURCES
        assert set(FETCH_SOURCES) == {"recording", "live", "upload", "api", "url"}

    def test_canonical_handles_live(self):
        from services.runtime.specs.fetch_sources import canonical_fetch_params

        out = canonical_fetch_params("live", skill_id="ag", prior={"format": "csv"})
        assert out["source"] == "live"
        assert out["format"] == "csv"  # source-agnostic carry-over preserved


class TestApplyFetchConfig:
    def _api_spec(self, **op_params):
        params = {"source": "api", "url": "", "method": "GET", **op_params}
        return {
            "skill_id": "ag",
            "operations": [
                {"id": "op_fetch", "kind": "fetch", "params": params},
                {"id": "op_other", "kind": "transform", "params": {}},
            ],
        }

    def _op(self, spec, op_id="op_fetch"):
        return next(o for o in spec["operations"] if o["id"] == op_id)

    def test_merges_non_secret_config(self):
        from services.runtime.specs.fetch_sources import apply_fetch_config

        spec = self._api_spec()
        out = apply_fetch_config(spec, "op_fetch", {
            "url": "https://x.test/api", "method": "POST",
            "record_path": "data", "response_format": "json",
        })
        p = self._op(out)["params"]
        assert p["url"] == "https://x.test/api"
        assert p["method"] == "POST"
        assert p["record_path"] == "data"

    def test_deep_merges_auth_keeps_prior_type_and_header(self):
        from services.runtime.specs.fetch_sources import apply_fetch_config

        spec = self._api_spec(auth={"type": "api_key", "header_name": "X-Key"})
        # setting only secret_ref must KEEP the prior type + header_name.
        out = apply_fetch_config(spec, "op_fetch", {"auth": {"secret_ref": "ref123"}})
        auth = self._op(out)["params"]["auth"]
        assert auth["type"] == "api_key"
        assert auth["header_name"] == "X-Key"
        assert auth["secret_ref"] == "ref123"

    def test_strips_raw_secret_keys_from_auth(self):
        from services.runtime.specs.fetch_sources import apply_fetch_config

        spec = self._api_spec()
        out = apply_fetch_config(spec, "op_fetch", {"auth": {
            "type": "bearer", "secret": "RAW", "password": "RAW",
            "client_secret": "RAW", "token": "RAW", "value": "RAW",
            "secret_ref": "okref",
        }})
        auth = self._op(out)["params"]["auth"]
        # every raw-secret key dropped; only non-secret config persists.
        for k in ("secret", "password", "client_secret", "token", "value"):
            assert k not in auth, f"raw secret key {k!r} leaked into the spec"
        assert auth["type"] == "bearer"
        assert auth["secret_ref"] == "okref"

    def test_ignores_unknown_top_level_config_keys(self):
        from services.runtime.specs.fetch_sources import apply_fetch_config

        spec = self._api_spec()
        out = apply_fetch_config(spec, "op_fetch", {"url": "https://x.test", "evil": "x"})
        p = self._op(out)["params"]
        assert p["url"] == "https://x.test"
        assert "evil" not in p

    def test_raises_when_op_missing(self):
        from services.runtime.specs.fetch_sources import apply_fetch_config

        spec = self._api_spec()
        with pytest.raises(ValueError):
            apply_fetch_config(spec, "op_does_not_exist", {"url": "https://x.test"})

    def test_non_api_op_accepts_config_and_ignores_api_keys(self):
        # apply_fetch_config is now OPEN for every source (per the per-source fetch-config
        # feature) — it dispatches by the op's source instead of the old api-only raise.
        # Passing an api-only key (url) to an upload op is IGNORED (not an upload config
        # key), mirroring the api branch's unknown-key drop — never a raise.
        from services.runtime.specs.fetch_sources import apply_fetch_config

        spec = {
            "skill_id": "ag",
            "operations": [{"id": "op_fetch", "kind": "fetch",
                            "params": {"source": "upload"}}],
        }
        out = apply_fetch_config(spec, "op_fetch", {"url": "https://x.test"})
        p = next(o for o in out["operations"] if o["id"] == "op_fetch")["params"]
        assert p["source"] == "upload"
        assert "url" not in p  # api-only key dropped, not persisted on an upload op


# ════════════════════════════════════════════════════════════════════════════
# 3. api_fetch.py — SSRF guard
# ════════════════════════════════════════════════════════════════════════════


def _patch_getaddrinfo(monkeypatch, mapping):
    """Force socket.getaddrinfo to return a fixed IP per host (no network)."""
    import services.runtime.activities.api_fetch as mod

    def fake_getaddrinfo(host, port, *a, **k):
        ip = mapping.get(host)
        if ip is None:
            raise OSError(f"no fake mapping for {host!r}")
        return [(2, 1, 6, "", (ip, port or 0))]

    monkeypatch.setattr(mod.socket, "getaddrinfo", fake_getaddrinfo)


class TestSsrfCheckUrl:
    def test_accepts_https_public_host(self, monkeypatch):
        from services.runtime.activities.api_fetch import ssrf_check_url

        _patch_getaddrinfo(monkeypatch, {"example.com": "93.184.216.34"})
        ssrf_check_url("https://example.com")  # must not raise

    def test_accepts_http_for_mock_hosts(self, monkeypatch):
        from services.runtime.activities.api_fetch import ssrf_check_url

        _patch_getaddrinfo(monkeypatch, {"mock-portal": "93.184.216.34",
                                         "mock-api": "93.184.216.34"})
        ssrf_check_url("http://mock-portal/data")
        ssrf_check_url("http://mock-api/data")

    def test_rejects_http_to_non_mock_host(self, monkeypatch):
        from services.runtime.activities.api_fetch import ApiFetchError, ssrf_check_url

        _patch_getaddrinfo(monkeypatch, {"example.com": "93.184.216.34"})
        with pytest.raises(ApiFetchError):
            ssrf_check_url("http://example.com")  # http to a public host → blocked

    def test_rejects_empty_url(self):
        from services.runtime.activities.api_fetch import ApiFetchError, ssrf_check_url

        with pytest.raises(ApiFetchError):
            ssrf_check_url("")

    def test_rejects_non_http_scheme(self):
        from services.runtime.activities.api_fetch import ApiFetchError, ssrf_check_url

        with pytest.raises(ApiFetchError):
            ssrf_check_url("ftp://example.com/x")
        with pytest.raises(ApiFetchError):
            ssrf_check_url("file:///etc/passwd")

    @pytest.mark.parametrize("ip", ["10.0.0.5", "192.168.1.1", "127.0.0.1", "0.0.0.0"])
    def test_rejects_private_loopback_unspecified_ips_via_literal(self, ip):
        # Literal-IP url → getaddrinfo returns that literal, deterministically blocked.
        from services.runtime.activities.api_fetch import ApiFetchError, ssrf_check_url

        with pytest.raises(ApiFetchError):
            ssrf_check_url(f"https://{ip}/data")

    def test_rejects_cloud_metadata_link_local(self):
        from services.runtime.activities.api_fetch import ApiFetchError, ssrf_check_url

        # 169.254.169.254 = the cloud metadata endpoint (link-local) — blocked.
        with pytest.raises(ApiFetchError):
            ssrf_check_url("https://169.254.169.254/latest/meta-data/")

    def test_rejects_hostname_resolving_to_private_ip(self, monkeypatch):
        # A public-looking host that RESOLVES to an internal IP is blocked (DNS rebinding).
        from services.runtime.activities.api_fetch import ApiFetchError, ssrf_check_url

        _patch_getaddrinfo(monkeypatch, {"evil.test": "10.1.2.3"})
        with pytest.raises(ApiFetchError):
            ssrf_check_url("https://evil.test/data")

    def test_rejects_unresolvable_host(self, monkeypatch):
        from services.runtime.activities.api_fetch import ApiFetchError, ssrf_check_url

        import services.runtime.activities.api_fetch as mod

        def boom(host, port, *a, **k):
            raise OSError("nxdomain")

        monkeypatch.setattr(mod.socket, "getaddrinfo", boom)
        with pytest.raises(ApiFetchError):
            ssrf_check_url("https://nope.invalid/data")


# ════════════════════════════════════════════════════════════════════════════
# 3b. api_fetch.py — _parse_to_frame
# ════════════════════════════════════════════════════════════════════════════


def _xlsx_bytes(columns, rows):
    import pandas as pd

    buf = io.BytesIO()
    pd.DataFrame(rows, columns=columns).to_excel(buf, index=False)
    return buf.getvalue()


class TestParseToFrame:
    def test_json_record_path_nested_dict_one_row(self):
        from services.runtime.activities.api_fetch import _parse_to_frame

        content = b'{"data": {"rates": {"USD": 1.1, "EUR": 0.9}}}'
        frame = _parse_to_frame(content, response_format="json", record_path="data.rates")
        assert len(frame) == 1  # a single dict → one row
        assert frame.iloc[0]["USD"] == 1.1
        assert frame.iloc[0]["EUR"] == 0.9

    def test_json_record_path_nested_list_n_rows(self):
        from services.runtime.activities.api_fetch import _parse_to_frame

        content = b'{"data": {"rows": [{"a": 1}, {"a": 2}, {"a": 3}]}}'
        frame = _parse_to_frame(content, response_format="json", record_path="data.rows")
        assert len(frame) == 3
        assert list(frame["a"]) == [1, 2, 3]

    def test_json_empty_record_path_uses_root(self):
        from services.runtime.activities.api_fetch import _parse_to_frame

        content = b'[{"a": 1}, {"a": 2}]'
        frame = _parse_to_frame(content, response_format="json", record_path=None)
        assert len(frame) == 2

    def test_json_missing_record_path_raises(self):
        from services.runtime.activities.api_fetch import ApiFetchError, _parse_to_frame

        content = b'{"data": {"rates": []}}'
        with pytest.raises(ApiFetchError):
            _parse_to_frame(content, response_format="json", record_path="data.nope")

    def test_json_record_path_scalar_raises(self):
        from services.runtime.activities.api_fetch import ApiFetchError, _parse_to_frame

        content = b'{"data": 42}'
        with pytest.raises(ApiFetchError):
            _parse_to_frame(content, response_format="json", record_path="data")

    def test_json_invalid_raises(self):
        from services.runtime.activities.api_fetch import ApiFetchError, _parse_to_frame

        with pytest.raises(ApiFetchError):
            _parse_to_frame(b"not json", response_format="json", record_path=None)

    def test_csv_bytes(self):
        from services.runtime.activities.api_fetch import _parse_to_frame

        content = b"col_a,col_b\n1,x\n2,y\n"
        frame = _parse_to_frame(content, response_format="csv", record_path=None)
        assert len(frame) == 2
        assert list(frame.columns) == ["col_a", "col_b"]
        assert list(frame["col_b"]) == ["x", "y"]

    def test_xlsx_bytes(self):
        from services.runtime.activities.api_fetch import _parse_to_frame

        content = _xlsx_bytes(["k", "v"], [["a", 1], ["b", 2]])
        frame = _parse_to_frame(content, response_format="xlsx", record_path=None)
        assert len(frame) == 2
        assert list(frame["k"]) == ["a", "b"]

    def test_unsupported_format_raises(self):
        from services.runtime.activities.api_fetch import ApiFetchError, _parse_to_frame

        with pytest.raises(ApiFetchError):
            _parse_to_frame(b"<xml/>", response_format="xml", record_path=None)

    def test_row_cap_applied(self, monkeypatch):
        import services.runtime.activities.api_fetch as mod

        monkeypatch.setattr(mod, "API_FETCH_ROW_CAP", 5)
        content = ("[" + ",".join('{"a": %d}' % i for i in range(20)) + "]").encode()
        frame = mod._parse_to_frame(content, response_format="json", record_path=None)
        assert len(frame) == 5  # capped via frame.head(API_FETCH_ROW_CAP)


# ════════════════════════════════════════════════════════════════════════════
# 3c. api_fetch.py — _build_auth per type (FAKE vault)
# ════════════════════════════════════════════════════════════════════════════


def _bound_vault(op_ref="ag.op_fetch", worker_id="ag", **secrets):
    """A FakeVault pre-loaded with the given secrets (kind=value), bound to the skill."""
    from services.runtime.api_credentials import put_api_secret

    v = FakeVault()
    for kind, value in secrets.items():
        put_api_secret(v, tenant_id="fptshop", op_ref=op_ref, kind=kind,
                       secret=value, worker_id=worker_id, actor="svc")
    return v


@pytest.mark.asyncio
class TestBuildAuth:
    async def test_none(self):
        from services.runtime.activities.api_fetch import _build_auth

        headers, httpx_auth = await _build_auth(
            {"type": "none"}, tenant_id="fptshop", op_ref="ag.op_fetch",
            worker_id="ag", vault=None)
        assert headers == {} and httpx_auth is None

    async def test_none_when_auth_is_none(self):
        from services.runtime.activities.api_fetch import _build_auth

        headers, httpx_auth = await _build_auth(
            None, tenant_id="fptshop", op_ref="ag.op_fetch", worker_id="ag", vault=None)
        assert headers == {} and httpx_auth is None

    async def test_bearer(self):
        from services.runtime.activities.api_fetch import _build_auth

        v = _bound_vault(token="tok-123")
        headers, httpx_auth = await _build_auth(
            {"type": "bearer"}, tenant_id="fptshop", op_ref="ag.op_fetch",
            worker_id="ag", vault=v)
        assert headers == {"Authorization": "Bearer tok-123"}
        assert httpx_auth is None

    async def test_bearer_missing_secret_raises(self):
        from services.runtime.activities.api_fetch import ApiFetchError, _build_auth

        with pytest.raises(ApiFetchError):
            await _build_auth({"type": "bearer"}, tenant_id="fptshop",
                              op_ref="ag.op_fetch", worker_id="ag", vault=FakeVault())

    async def test_api_key_custom_header(self):
        from services.runtime.activities.api_fetch import _build_auth

        v = _bound_vault(token="key-val")
        headers, httpx_auth = await _build_auth(
            {"type": "api_key", "header_name": "X-Api-Key"}, tenant_id="fptshop",
            op_ref="ag.op_fetch", worker_id="ag", vault=v)
        assert headers == {"X-Api-Key": "key-val"}
        assert httpx_auth is None

    async def test_api_key_missing_header_name_raises(self):
        from services.runtime.activities.api_fetch import ApiFetchError, _build_auth

        v = _bound_vault(token="key-val")
        with pytest.raises(ApiFetchError):
            await _build_auth({"type": "api_key"}, tenant_id="fptshop",
                              op_ref="ag.op_fetch", worker_id="ag", vault=v)

    async def test_basic(self):
        import httpx

        from services.runtime.activities.api_fetch import _build_auth

        v = _bound_vault(basic_password="pw")
        headers, httpx_auth = await _build_auth(
            {"type": "basic", "username": "user"}, tenant_id="fptshop",
            op_ref="ag.op_fetch", worker_id="ag", vault=v)
        assert headers == {}
        assert isinstance(httpx_auth, httpx.BasicAuth)

    async def test_basic_missing_password_raises(self):
        from services.runtime.activities.api_fetch import ApiFetchError, _build_auth

        with pytest.raises(ApiFetchError):
            await _build_auth({"type": "basic", "username": "u"}, tenant_id="fptshop",
                              op_ref="ag.op_fetch", worker_id="ag", vault=FakeVault())

    async def test_no_vault_for_secret_auth_raises(self):
        from services.runtime.activities.api_fetch import ApiFetchError, _build_auth

        with pytest.raises(ApiFetchError):
            await _build_auth({"type": "bearer"}, tenant_id="fptshop",
                              op_ref="ag.op_fetch", worker_id="ag", vault=None)

    async def test_unsupported_auth_type_raises(self):
        from services.runtime.activities.api_fetch import ApiFetchError, _build_auth

        with pytest.raises(ApiFetchError):
            await _build_auth({"type": "wat"}, tenant_id="fptshop",
                              op_ref="ag.op_fetch", worker_id="ag", vault=FakeVault())

    async def test_oauth2_mints_and_caches_bearer(self, monkeypatch):
        from services.runtime.activities.api_fetch import _build_auth
        from services.runtime.api_credentials import load_cached_token

        v = _bound_vault(client_secret="cs")
        _patch_getaddrinfo(monkeypatch, {"auth.test": "93.184.216.34"})
        # NEW contract: the token POST goes through client.stream (no .post any more).
        reqs = _patch_httpx_stream_routes(monkeypatch, {
            "https://auth.test/token": (200, _json_body(
                {"access_token": "minted-oauth", "expires_in": 3600}))})
        auth = {"type": "oauth2_client_credentials", "token_url": "https://auth.test/token",
                "client_id": "cid", "scope": "read"}
        headers, httpx_auth = await _build_auth(
            auth, tenant_id="fptshop", op_ref="ag.op_fetch", worker_id="ag", vault=v)
        assert headers == {"Authorization": "Bearer minted-oauth"}
        assert httpx_auth is None
        # the token endpoint was streamed once (POST), with the client_credentials grant.
        assert len(reqs) == 1
        assert reqs[0]["method"] == "POST"
        # IP pinning: connect url host is the vetted IP; the original host rides in SNI.
        assert reqs[0]["host"] == "auth.test"
        assert reqs[0]["data"]["grant_type"] == "client_credentials"
        assert reqs[0]["data"]["client_id"] == "cid"
        assert reqs[0]["data"]["client_secret"] == "cs"
        # the minted token is cached for reuse (under the config-hash variant the
        # executor uses — read it back via the same load helper, which the executor uses).
        from services.runtime.activities.api_fetch import _config_variant

        assert load_cached_token(
            v, tenant_id="fptshop", op_ref="ag.op_fetch", variant=_config_variant(auth),
            caller_kind="service", caller_worker_id="ag") == "minted-oauth"

    async def test_oauth2_reuses_cached_token(self, monkeypatch):
        from services.runtime.activities.api_fetch import _build_auth, _config_variant
        from services.runtime.api_credentials import cache_access_token

        v = _bound_vault(client_secret="cs")
        auth = {"type": "oauth2_client_credentials", "token_url": "https://auth.test/token",
                "client_id": "cid"}
        # seed the cache under the SAME config-hash variant the executor will look up.
        cache_access_token(v, tenant_id="fptshop", op_ref="ag.op_fetch",
                           token="cached-tok", ttl_seconds=600, worker_id="ag",
                           variant=_config_variant(auth))
        reqs = _patch_httpx_stream_routes(monkeypatch, {})  # KeyError if any request fires
        headers, _ = await _build_auth(
            auth, tenant_id="fptshop", op_ref="ag.op_fetch", worker_id="ag", vault=v)
        assert headers == {"Authorization": "Bearer cached-tok"}
        assert reqs == []  # no mint — cached token reused

    async def test_oauth2_missing_client_secret_raises(self, monkeypatch):
        from services.runtime.activities.api_fetch import ApiFetchError, _build_auth

        _patch_getaddrinfo(monkeypatch, {"auth.test": "93.184.216.34"})
        _patch_httpx_stream_routes(monkeypatch, {})
        auth = {"type": "oauth2_client_credentials", "token_url": "https://auth.test/token",
                "client_id": "cid"}
        with pytest.raises(ApiFetchError):
            await _build_auth(auth, tenant_id="fptshop", op_ref="ag.op_fetch",
                              worker_id="ag", vault=FakeVault())

    async def test_oauth2_error_status_raises(self, monkeypatch):
        from services.runtime.activities.api_fetch import ApiFetchError, _build_auth

        v = _bound_vault(client_secret="cs")
        _patch_getaddrinfo(monkeypatch, {"auth.test": "93.184.216.34"})
        # a >=400 from the token endpoint → _acquire_oauth2_token raises.
        _patch_httpx_stream_routes(monkeypatch, {
            "https://auth.test/token": (401, _json_body({}))})
        auth = {"type": "oauth2_client_credentials", "token_url": "https://auth.test/token",
                "client_id": "cid"}
        with pytest.raises(ApiFetchError):
            await _build_auth(auth, tenant_id="fptshop", op_ref="ag.op_fetch",
                              worker_id="ag", vault=v)

    async def test_login_exchange_mints_extracts_token(self, monkeypatch):
        from services.runtime.activities.api_fetch import _build_auth

        v = _bound_vault(login_password="pw")
        _patch_getaddrinfo(monkeypatch, {"login.test": "93.184.216.34"})
        # NEW contract: the login POST goes through client.stream (no .post any more).
        reqs = _patch_httpx_stream_routes(monkeypatch, {
            "https://login.test/auth": (200, _json_body({"data": {"jwt": "logged-in-tok"}}))})
        auth = {"type": "login_exchange", "login_url": "https://login.test/auth",
                "username": "user", "token_json_path": "data.jwt"}
        headers, httpx_auth = await _build_auth(
            auth, tenant_id="fptshop", op_ref="ag.op_fetch", worker_id="ag", vault=v)
        assert headers == {"Authorization": "Bearer logged-in-tok"}
        assert httpx_auth is None
        assert reqs[0]["method"] == "POST"
        assert reqs[0]["host"] == "login.test"  # IP-pinned, original host in SNI
        assert reqs[0]["json"] == {"username": "user", "password": "pw"}

    async def test_login_exchange_missing_token_in_response_raises(self, monkeypatch):
        from services.runtime.activities.api_fetch import ApiFetchError, _build_auth

        v = _bound_vault(login_password="pw")
        _patch_getaddrinfo(monkeypatch, {"login.test": "93.184.216.34"})
        _patch_httpx_stream_routes(monkeypatch, {
            "https://login.test/auth": (200, _json_body({"nope": True}))})
        auth = {"type": "login_exchange", "login_url": "https://login.test/auth",
                "username": "user", "token_json_path": "data.jwt"}
        with pytest.raises(ApiFetchError):
            await _build_auth(auth, tenant_id="fptshop", op_ref="ag.op_fetch",
                              worker_id="ag", vault=v)


# ════════════════════════════════════════════════════════════════════════════
# 3d. api_fetch.py — fetch_api_to_frame (httpx monkeypatched)
# ════════════════════════════════════════════════════════════════════════════

class _FakeStreamResp:
    """Fake streaming response for client.stream(...) — async context manager that
    yields status_code + aiter_bytes() (the NEW contract; ALL HTTP — data fetch AND the
    oauth2/login token POSTs — goes through client.stream)."""

    def __init__(self, status_code, body_bytes, headers=None):
        self.status_code = status_code
        self._body = body_bytes
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def aiter_bytes(self):
        # one chunk is enough for the parser; mirror httpx's async generator.
        yield self._body


def _json_body(payload):
    """Encode a dict as JSON bytes for a fake stream body (token/login responses)."""
    import json as _json

    return _json.dumps(payload).encode("utf-8")


def _patch_httpx_stream_routes(monkeypatch, url_to_resp):
    """Patch httpx.AsyncClient so .stream(method, url, ...) returns a fake streaming
    response per ORIGINAL hostname. Records every request into the returned list.

    Used by the oauth2/login token paths: those POST the token/login endpoint via
    client.stream (NO .post any more). The executor IP-pins the connection (url.host is
    the vetted IP, the original hostname rides in extensions['sni_hostname'] + the Host
    header), so routing keys on the original hostname recovered from there."""
    import httpx

    requests: list[dict] = []

    class FakeAsyncClient:
        def __init__(self, *a, **k):
            self.kwargs = k

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        def stream(self, method, url, *, params=None, headers=None, json=None,
                   data=None, auth=None, extensions=None, **k):
            ext = extensions or {}
            host = ext.get("sni_hostname") or (headers or {}).get("Host")
            requests.append({
                "method": method, "url": url, "host": host, "params": params,
                "headers": headers, "json": json, "data": data, "auth": auth,
                "extensions": ext,
            })
            # Route by original hostname (the connect url.host is the pinned IP).
            scheme = httpx.URL(url).scheme
            origin = f"{scheme}://{host}" if host else str(url)
            match = next((v for key, v in url_to_resp.items()
                          if key.rstrip("/").startswith(origin)), None)
            if match is None:
                raise KeyError(f"unexpected request to host {host!r} ({url})")
            status, payload = match
            return _FakeStreamResp(status, payload)

    monkeypatch.setattr("httpx.AsyncClient", FakeAsyncClient)
    return requests


def _patch_httpx_stream(monkeypatch, *, status=200, body=b"[]", capture=None):
    """Patch httpx.AsyncClient so .stream(method, url, ...) yields a fake streaming
    response. Accepts the FULL new-contract kwarg set (incl. ``data`` + ``extensions``).
    Records the request into ``capture`` (a dict) when provided, recovering the ORIGINAL
    hostname from ``extensions['sni_hostname']`` / the ``Host`` header (the connect url is
    pinned to the vetted IP — TOCTOU-safe)."""
    import httpx

    class FakeAsyncClient:
        def __init__(self, *a, **k):
            if capture is not None:
                capture["client_kwargs"] = k

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        def stream(self, method, url, *, params=None, headers=None, json=None,
                   data=None, auth=None, extensions=None, **k):
            if capture is not None:
                ext = extensions or {}
                capture["request"] = {
                    "method": method, "url": url, "params": params,
                    "headers": headers, "json": json, "data": data, "auth": auth,
                    "extensions": ext,
                    # convenience: original host (sni) + the pinned connect host (the IP).
                    "host": ext.get("sni_hostname") or (headers or {}).get("Host"),
                    "connect_host": httpx.URL(url).host,
                }
            return _FakeStreamResp(status, body)

    monkeypatch.setattr("httpx.AsyncClient", FakeAsyncClient)


@pytest.mark.asyncio
class TestFetchApiToFrame:
    async def test_happy_path_json(self, monkeypatch):
        from services.runtime.activities.api_fetch import fetch_api_to_frame

        _patch_getaddrinfo(monkeypatch, {"api.test": "93.184.216.34"})
        capture: dict = {}
        _patch_httpx_stream(
            monkeypatch, status=200,
            body=b'{"data": {"rows": [{"sku": "A", "qty": 3}, {"sku": "B", "qty": 7}]}}',
            capture=capture)
        params = {
            "source": "api", "url": "https://api.test/inventory", "method": "GET",
            "query": {"warehouse": "HN"}, "headers": {"X-Trace": "t1"},
            "response_format": "json", "record_path": "data.rows",
        }
        frame = await fetch_api_to_frame(
            params, tenant_id="fptshop", worker_id="ag", op_id="op_fetch", vault=None)
        assert len(frame) == 2
        assert list(frame["sku"]) == ["A", "B"]
        # the request carried our query + headers (auth=none → no Authorization).
        assert capture["request"]["method"] == "GET"
        assert capture["request"]["params"] == {"warehouse": "HN"}
        assert capture["request"]["headers"]["X-Trace"] == "t1"
        # IP PINNING (TOCTOU-safe): the connection is opened to the vetted public IP
        # (getaddrinfo returned 93.184.216.34), while the original hostname is preserved
        # in the Host header + TLS SNI so httpx never re-resolves the name.
        assert capture["request"]["connect_host"] == "93.184.216.34"
        assert capture["request"]["headers"]["Host"] == "api.test"
        assert capture["request"]["extensions"]["sni_hostname"] == "api.test"

    async def test_ssrf_runs_before_request(self, monkeypatch):
        # An internal-IP url must be rejected before httpx ever opens a connection:
        # ssrf_check_url is the FIRST thing in _pinned_request, so .stream() is never
        # reached. (The client object may be constructed, but no request is issued.)
        from services.runtime.activities.api_fetch import ApiFetchError, fetch_api_to_frame

        class NoStreamClient:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            def stream(self, *a, **k):
                raise AssertionError(
                    "client.stream must not be called for an SSRF-blocked url")

        monkeypatch.setattr("httpx.AsyncClient", NoStreamClient)
        with pytest.raises(ApiFetchError):
            await fetch_api_to_frame(
                {"source": "api", "url": "https://10.0.0.1/x", "method": "GET"},
                tenant_id="fptshop", worker_id="ag", op_id="op_fetch", vault=None)

    async def test_injects_bearer_auth_header(self, monkeypatch):
        from services.runtime.activities.api_fetch import fetch_api_to_frame

        _patch_getaddrinfo(monkeypatch, {"api.test": "93.184.216.34"})
        capture: dict = {}
        _patch_httpx_stream(monkeypatch, status=200, body=b"[]", capture=capture)
        v = _bound_vault(op_ref="ag.op_fetch", token="bear-tok")
        params = {
            "source": "api", "url": "https://api.test/x", "method": "GET",
            "auth": {"type": "bearer"},
        }
        # empty body → no rows → resolver would reject, but fetch_api_to_frame returns []
        frame = await fetch_api_to_frame(
            params, tenant_id="fptshop", worker_id="ag", op_id="op_fetch", vault=v)
        assert len(frame) == 0
        assert capture["request"]["headers"]["Authorization"] == "Bearer bear-tok"

    async def test_error_status_raises(self, monkeypatch):
        from services.runtime.activities.api_fetch import ApiFetchError, fetch_api_to_frame

        _patch_getaddrinfo(monkeypatch, {"api.test": "93.184.216.34"})
        _patch_httpx_stream(monkeypatch, status=500, body=b"")
        with pytest.raises(ApiFetchError):
            await fetch_api_to_frame(
                {"source": "api", "url": "https://api.test/x", "method": "GET"},
                tenant_id="fptshop", worker_id="ag", op_id="op_fetch", vault=None)

    async def test_post_sends_body(self, monkeypatch):
        from services.runtime.activities.api_fetch import fetch_api_to_frame

        _patch_getaddrinfo(monkeypatch, {"api.test": "93.184.216.34"})
        capture: dict = {}
        _patch_httpx_stream(monkeypatch, status=200, body=b'[{"a": 1}]', capture=capture)
        params = {
            "source": "api", "url": "https://api.test/x", "method": "POST",
            "body": {"filter": "all"}, "record_path": None,
        }
        await fetch_api_to_frame(params, tenant_id="fptshop", worker_id="ag",
                                 op_id="op_fetch", vault=None)
        assert capture["request"]["method"] == "POST"
        assert capture["request"]["json"] == {"filter": "all"}


# ════════════════════════════════════════════════════════════════════════════
# 3e. api_fetch.py — resolve_api_fetch_data
# ════════════════════════════════════════════════════════════════════════════


def _api_skill_spec(op_id="op_fetch", auth=None):
    params = {"source": "api", "url": "https://api.test/x", "method": "GET",
              "record_path": "data.rows"}
    if auth is not None:
        params["auth"] = auth
    return {
        "skill_id": "ag",
        "operations": [{"id": op_id, "kind": "fetch", "params": params}],
    }


@pytest.mark.asyncio
class TestResolveApiFetchData:
    async def test_populates_fetch_data_for_api_op(self, monkeypatch):
        from services.runtime.activities import api_fetch as mod

        _patch_getaddrinfo(monkeypatch, {"api.test": "93.184.216.34"})
        _patch_httpx_stream(
            monkeypatch, status=200,
            body=b'{"data": {"rows": [{"x": 1}, {"x": 2}]}}')
        out = await mod.resolve_api_fetch_data(
            _api_skill_spec(), {}, run_id="r1", task_id="t1", inputs={},
            store=None, tenant_id="fptshop")
        assert "fetch_data" in out
        frame = out["fetch_data"]["op_fetch"]
        assert len(frame) == 2
        assert list(frame["x"]) == [1, 2]

    async def test_no_op_when_no_api_op(self):
        from services.runtime.activities import api_fetch as mod

        spec = {"skill_id": "ag", "operations": [
            {"id": "op_up", "kind": "fetch", "params": {"source": "upload"}}]}
        out = await mod.resolve_api_fetch_data(
            spec, {"existing": 1}, run_id="r1", task_id="t1", inputs={},
            store=None, tenant_id="fptshop")
        assert out == {"existing": 1}  # unchanged, no fetch_data added

    async def test_leaves_already_supplied_op_untouched(self, monkeypatch):
        # A trial fixture pre-populates fetch_data[op_id] → resolver must NOT re-fetch.
        from services.runtime.activities import api_fetch as mod

        import httpx

        def boom(*a, **k):
            raise AssertionError("must not fetch when op is already supplied")

        monkeypatch.setattr(httpx, "AsyncClient", boom)
        fixture_frame = object()  # sentinel; left untouched
        out = await mod.resolve_api_fetch_data(
            _api_skill_spec(), {"fetch_data": {"op_fetch": fixture_frame}},
            run_id="r1", task_id="t1", inputs={}, store=None, tenant_id="fptshop")
        assert out["fetch_data"]["op_fetch"] is fixture_frame

    async def test_empty_rows_rejected(self, monkeypatch):
        from services.runtime.activities import api_fetch as mod

        _patch_getaddrinfo(monkeypatch, {"api.test": "93.184.216.34"})
        _patch_httpx_stream(monkeypatch, status=200, body=b'{"data": {"rows": []}}')
        with pytest.raises(mod.ApiFetchError):
            await mod.resolve_api_fetch_data(
                _api_skill_spec(), {}, run_id="r1", task_id="t1", inputs={},
                store=None, tenant_id="fptshop")


# ════════════════════════════════════════════════════════════════════════════
# 4. _intake_build_parts.build_api_skill + intake_builder.build_from_mapped
# ════════════════════════════════════════════════════════════════════════════


class TestBuildApiSkill:
    def test_build_api_skill_shape(self):
        from services.runtime.ai._intake_build_parts import build_api_skill

        spec, node = build_api_skill(0, {"name": "API ERP", "url": "https://erp.test/api"})
        assert spec["skill_type"] == "fetch"
        op = spec["operations"][0]
        assert op["kind"] == "fetch"
        assert op["params"]["source"] == "api"
        assert op["params"]["url"] == "https://erp.test/api"
        assert op["params"]["method"] == "GET"
        assert node["type"] == "fetch"
        # the built spec is schema-valid (runnable, not a stub).
        from services.runtime.specs.validator import validate_skill_spec

        assert validate_skill_spec(spec).ok

    def test_build_api_skill_empty_url_ok(self):
        # The url may start empty (filled post-build via fetch-config).
        from services.runtime.ai._intake_build_parts import build_api_skill

        spec, _node = build_api_skill(1, {"name": "API kho"})
        assert spec["operations"][0]["params"]["url"] == ""
        from services.runtime.specs.validator import validate_skill_spec

        assert validate_skill_spec(spec).ok


class TestBuildFromMappedApiSource:
    def test_api_source_builds_a_runnable_fetch_skill(self):
        from services.runtime.ai.intake_mapper import map_intake
        from services.runtime.ai.intake_builder import build_from_mapped
        from services.runtime.ai import intake_schema as s

        # Build a clean intake: an api source + a file source → join → output.
        intake = s.make_empty()
        intake["goal"] = "Đối soát API ERP với file kho."
        intake["sources"] = [
            {"name": "API ERP", "kind": "api", "auth": "none", "role": "input",
             "description": "Tồn kho từ ERP."},
            {"name": "File kho", "kind": "file", "auth": "none", "role": "input",
             "match": "*.xlsx", "description": "Tồn kho file."},
        ]
        intake["transforms"] = [
            {"op": "join", "params": {"on": ["SKU"], "how": "outer"},
             "description": "Gộp theo SKU."},
        ]
        intake["output"] = [{"name": "Chênh lệch", "format": "xlsx",
                             "description": "Lệch tồn."}]

        # The mapper marks kind=api → buildable (primitive api-fetch, unknown=False).
        proposal = map_intake(intake, tenant_id="fptshop")
        api_entry = next(m for m in proposal.mapped if m["element_ref"] == "sources[0]")
        assert api_entry["primitive"] == "api-fetch"
        assert api_entry["unknown"] is False

        result = build_from_mapped(
            intake, proposal.as_dict(), tenant_id="fptshop", name="Đối soát ERP")
        assert result["ok"] is True, result.get("issues")
        # No "chưa dựng được" refusal for the api source.
        issues_text = " ".join(result.get("issues") or [])
        assert "chưa dựng được" not in issues_text

        # The built definition carries an api fetch skill (skill_type fetch, source=api).
        definition = result["definition"]
        api_steps = []
        for step in definition["steps"]:
            spec = step.get("config", {}).get("skill_spec") or {}
            for op in spec.get("operations") or []:
                if op.get("kind") == "fetch" and (op.get("params") or {}).get("source") == "api":
                    api_steps.append((spec, op))
        assert api_steps, "expected a built api fetch skill in the definition"
        spec, op = api_steps[0]
        assert spec["skill_type"] == "fetch"
        assert op["params"]["source"] == "api"
