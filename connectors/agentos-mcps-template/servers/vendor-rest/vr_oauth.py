"""Hidden OAuth admin tools of the adapter (spec mcp-external-gateway §Design "Tool quản trị
ẩn", T-8): ``oauth_authorize_url`` · ``oauth_exchange_code`` · ``oauth_refresh`` ·
``oauth_revoke``.

They let the platform (api/worker, which have NO Internet egress) obtain, refresh and
revoke vendor tokens through the external zone. They are served by ONE extra MCP server,
:data:`OAUTH_SERVER_KEY` (``/vendor-oauth/mcp``), never by a vendor's own server, so no
vendor catalog (and no ``tools/list`` a worker sees) contains them; the gateway's CEL RBAC
admits only the admin client to that target (chart, T-3).

Generic over every profile — the code never names a vendor. HOW a vendor grants a token
is DATA in ``auth.oauth`` (contracts/schemas/vendor-profile.schema.json):

* ``authorize_params``  query of the authorize URL (default: RFC 6749 + RFC 7636);
* ``exchange``          code → token (default: RFC 6749 form POST to ``token_url``);
* ``upgrade``           optional second step on that token (short → long-lived);
* ``accounts``          how one grant becomes one connection per vendor account —
                        a GET on the API (token placed + signed like a tool call), a
                        list inside the token answer, or the redirect's own parameters;
* ``refresh_request``   refresh token → new pair (default: RFC 6749 form POST);
* ``revoke``            optional vendor-side revocation.

Template refs (``vr_mapping`` language): ``$.client_id`` (the app's public id: Secret file
``client_id``, else ``app_key``), ``$.app_key``, ``$.client_secret`` (``app_secret``),
``$.code``, ``$.code_verifier``, ``$.redirect_uri``, ``$.state``, ``$.scope``,
``$.code_challenge``, ``$.code_challenge_method``, ``$.refresh_token``, ``$.access_token``,
``$.callback.<name>``.

Secrets: the refresh/access token of ``oauth_refresh`` / ``oauth_revoke`` arrives in the
token header (``auth.token_header``), never as an argument; app secrets come from the
mounted Secret. Tokens leave only in the tool OUTPUT to the admin caller (who writes them
to the vault); nothing here logs a value and no error message carries a vendor body.
Every request goes through ``agentos_mcp_sdk.upstream.Upstream`` on the same
:class:`vr_egress.GuardedTransport` (host allow-list per request, egress proxy, no
redirect).
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

from agentos_mcp_sdk.contract import ToolFailure
from agentos_mcp_sdk.upstream import Upstream
from prometheus_client import Counter
from vr_auth import AppCredentials, call_token, place, sign
from vr_egress import GuardedTransport, needs_proxy
from vr_engine import VendorEngine
from vr_mapping import MappingError, lookup, query_value, render, render_path
from vr_oauth_spec import (
    FORM_MARKER, STANDARD_RETURNS, FormEncodingTransport, HostRoutedTransport, OAuthSpec,
    normalise_tokens, oauth_spec, token_value,
)

OAUTH_SERVER_KEY = "vendor-oauth"
CATALOG_PATH = Path(__file__).resolve().parent / "oauth_catalog.json"
#: Opaque vendor account id — the same rule as ``mcp_credentials.account_ref`` (DDL CHECK).
ACCOUNT_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
MAX_ACCOUNTS = 50

OAUTH_CALLS = Counter("agentos_mcp_external_adapter_oauth_total",
                      "Hidden OAuth admin tool calls", ["vendor", "op", "outcome"])


class OAuthService:
    """The four hidden tools for every profile served by this adapter."""

    def __init__(self, engines: Mapping[str, VendorEngine], *, environment: str,
                 base_urls: Mapping[str, str], allowed_hosts: frozenset[str],
                 egress_proxy: str | None, apps: Mapping[str, AppCredentials],
                 inner_transport: Any = None) -> None:
        self._engines = dict(engines)
        self._env = environment
        self._base_urls = dict(base_urls)
        self._apps = dict(apps)
        self._specs: dict[str, OAuthSpec] = {}
        for key, engine in self._engines.items():
            spec = oauth_spec(engine.profile)
            if spec is not None:
                self._specs[key] = spec
        transport = inner_transport if inner_transport is not None else \
            HostRoutedTransport(egress_proxy)
        self._upstream = Upstream(
            OAUTH_SERVER_KEY, "https://oauth.invalid", timeout_s=15.0,
            transport=GuardedTransport(OAUTH_SERVER_KEY, allowed_hosts,
                                       FormEncodingTransport(transport)))
        self._allowed = allowed_hosts
        self._direct_test = inner_transport is not None
        self._egress_proxy = egress_proxy
        self._check_token_hosts()

    def _check_token_hosts(self) -> None:
        """Start-up (fail loud): every token URL of this environment is an egress-legal
        host; one outside the cluster needs the egress proxy. The authorize URL is opened
        by the person's browser, never called by the adapter, so it is not checked here."""
        from vr_egress import EgressConfigError, check_base_url

        for key, spec in self._specs.items():
            url = (spec.raw.get("token_url_by_env") or {}).get(self._env)
            if not url:
                continue
            check_base_url(url, self._allowed, what=f"{key} token URL ({self._env})")
            if not self._direct_test and needs_proxy(url) and not self._egress_proxy:
                raise EgressConfigError(f"{key}: token URL {url} is outside the cluster — "
                                        "--egress-proxy is required")

    @property
    def server_keys(self) -> list[str]:
        return sorted(self._specs)

    async def aclose(self) -> None:
        await self._upstream.aclose()

    # ── shared helpers ───────────────────────────────────────────────────────
    def _spec(self, args: Mapping[str, Any]) -> tuple[str, OAuthSpec]:
        key = str(args.get("server_key") or "")
        spec = self._specs.get(key)
        if spec is None:
            raise ToolFailure("invalid_arguments",
                              f"Hãng {key!r} không có cấu hình OAuth ở máy chủ công cụ này.")
        return key, spec

    def _app(self, key: str) -> AppCredentials:
        app = self._apps.get(key)
        if app is None:
            raise ToolFailure("internal", f"Chưa cấu hình ứng dụng của hãng {key} ở môi trường "
                                          f"{self._env} (app_key/app_secret).")
        return app

    def _app_doc(self, key: str) -> dict[str, Any]:
        app = self._app(key)
        return {"client_id": app.client_id or app.app_key, "app_key": app.app_key,
                "client_secret": app.app_secret}

    def _url(self, key: str, spec: OAuthSpec, req: Mapping[str, Any]) -> str:
        engine = self._engines[key]
        if req.get("url_from", "token_url") == "base_url":
            base = self._base_urls[key].rstrip("/")
            path = req.get("path") or ""
        else:
            token_url = (spec.raw.get("token_url_by_env") or {}).get(self._env)
            if not token_url:
                raise ToolFailure("internal", f"Hãng {key} chưa có token URL ở môi trường "
                                              f"{self._env}.")
            parts = urlsplit(token_url)
            base, path = f"{parts.scheme}://{parts.netloc}", req.get("path") or parts.path
        try:
            rendered = render_path(path, args={}, variables=engine.profile.variables,
                                   account_ref=None) if path else ""
        except MappingError as exc:
            raise ToolFailure("internal", f"Cấu hình OAuth của hãng {key} sai: {exc}") from exc
        return base + rendered

    async def _send(self, key: str, spec: OAuthSpec, op: str, req: Mapping[str, Any],
                    doc: dict[str, Any]) -> Any:
        method = req["method"]
        encoding = req.get("encoding") or ("form" if method == "POST" else "query")
        fields = {k: v for k, v in (render(req.get("params") or {}, doc) or {}).items()
                  if v is not None}
        headers = {}
        for name, ref in (req.get("headers") or {}).items():
            value = lookup(doc, ref)
            if value is not None:
                headers[name] = str(value)
        url = self._url(key, spec, req)
        params, body = None, None
        if encoding == "query":
            params = {k: query_value(v) for k, v in fields.items()}
        else:
            body = fields
            if encoding == "form":
                headers[FORM_MARKER] = "1"
        try:
            answer = await self._upstream.request(f"{key}.{op}", method, url, token=None,
                                                  json_body=body, params=params or None,
                                                  headers=headers or None)
        except ToolFailure as exc:
            code = "upstream_unauthorized" if exc.code in (
                "invalid_arguments", "upstream_unauthorized", "upstream_forbidden",
                "not_found", "conflict") else exc.code
            raise ToolFailure(code, f"Hãng {key} từ chối bước OAuth {op} — người kết nối cần "
                                    "thực hiện lại.") from exc
        path = req.get("error_code_path")
        success = req.get("success_codes")
        if path and success is not None and isinstance(answer, dict):
            value = lookup(answer, path)
            if value is not None and str(value) not in {str(c) for c in success}:
                raise ToolFailure("upstream_unauthorized",
                                  f"Hãng {key} từ chối bước OAuth {op} — người kết nối cần "
                                  "thực hiện lại.")
        return answer

    def _count(self, key: str, op: str, outcome: str) -> None:
        OAUTH_CALLS.labels(key or "?", op, outcome).inc()

    # ── tools ────────────────────────────────────────────────────────────────
    async def authorize_url(self, args: dict[str, Any], _call: Any) -> dict[str, Any]:
        key, spec = self._spec(args)
        base = (spec.raw.get("authorize_url_by_env") or {}).get(self._env)
        if not base:
            raise ToolFailure("internal", f"Hãng {key} chưa có authorize URL ở môi trường "
                                          f"{self._env}.")
        pkce = bool(spec.raw.get("pkce", True))
        challenge = args.get("code_challenge")
        if pkce and not challenge:
            raise ToolFailure("invalid_arguments", f"Hãng {key} yêu cầu PKCE (code_challenge).")
        separator = "," if spec.raw.get("scope_separator") == "comma" else " "
        doc = {**self._app_doc(key), "redirect_uri": args["redirect_uri"],
               "state": args["state"], "scope": separator.join(spec.raw.get("scopes") or [])
               or None,
               "code_challenge": challenge if pkce else None,
               "code_challenge_method": "S256" if pkce else None}
        doc.pop("client_secret")  # the authorize URL is shown to a browser
        params = {k: query_value(v) for k, v in (render(spec.authorize, doc) or {}).items()
                  if v not in (None, "")}
        joiner = "&" if urlsplit(base).query else "?"
        self._count(key, "authorize_url", "ok")
        return {"authorize_url": f"{base}{joiner}{urlencode(params)}",
                "pkce": pkce, "callback_params": list(spec.callback_params)}

    async def exchange_code(self, args: dict[str, Any], _call: Any) -> dict[str, Any]:
        key, spec = self._spec(args)
        try:
            out = await self._exchange(key, spec, args)
        except ToolFailure as exc:
            self._count(key, "exchange", exc.code)
            raise
        self._count(key, "exchange", "ok")
        return out

    async def _exchange(self, key: str, spec: OAuthSpec, args: dict[str, Any]) -> dict:
        callback = {k: str(v) for k, v in (args.get("callback") or {}).items()
                    if k in spec.callback_params}
        doc = {**self._app_doc(key), "code": args["code"], "redirect_uri": args["redirect_uri"],
               "code_verifier": args.get("code_verifier"), "callback": callback}
        answer = await self._send(key, spec, "exchange", spec.exchange, doc)
        grant = normalise_tokens(answer, spec.exchange.get("returns") or STANDARD_RETURNS, key)
        if spec.upgrade is not None:
            answer = await self._send(key, spec, "upgrade", spec.upgrade,
                                      {**doc, "access_token": grant["access_token"]})
            upgraded = normalise_tokens(answer, spec.upgrade.get("returns") or STANDARD_RETURNS, key)
            grant = {**grant, **{k: v for k, v in upgraded.items() if v not in (None, [])}}
        accounts = await self._accounts(key, spec, grant, answer, callback)
        if not accounts:
            raise ToolFailure("not_found", f"Hãng {key} không cấp quyền tài khoản nào cho ứng "
                                           "dụng — chọn ít nhất một tài khoản khi kết nối.")
        return {"server_key": key, "accounts": accounts}

    async def _accounts(self, key: str, spec: OAuthSpec, grant: dict[str, Any],
                        answer: Any, callback: dict[str, str]) -> list[dict[str, Any]]:
        engine = self._engines[key]
        kinds = engine.profile.raw.get("account_kinds") or []
        rule = spec.accounts
        kind = (rule or {}).get("account_kind") or (kinds[0] if kinds else None)
        if rule is None:
            items: list[Any] = [{"account_ref": grant["_account_ref"],
                                 "display_name": grant["_display_name"]}]
            mapping: dict[str, Any] = {"account_ref": "$.account_ref",
                                       "display_name": "$.display_name"}
        else:
            source: Any
            if rule["from"] == "callback":
                source = {"callback": callback}
            elif rule["from"] == "token_answer":
                source = answer
            else:
                source = await self._accounts_request(key, engine, rule, grant["access_token"])
            found = lookup(source, rule["list"]) if isinstance(source, (dict, list)) else None
            items = found if isinstance(found, list) else ([found] if found is not None else [])
            mapping = rule["map"]
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in items[:MAX_ACCOUNTS]:
            ref = render(mapping["account_ref"], item)
            ref = str(ref) if isinstance(ref, (str, int)) and not isinstance(ref, bool) else ""
            if not ACCOUNT_REF_RE.match(ref) or ref in seen:
                continue  # not an opaque vendor id (or a duplicate): never stored
            seen.add(ref)
            name = render(mapping.get("display_name"), item) if mapping.get("display_name") \
                else None
            own = render(mapping.get("access_token"), item) if mapping.get("access_token") \
                else None
            account = {"account_ref": ref, "account_kind": kind,
                       "display_name": str(name)[:120] if isinstance(name, (str, int)) else None,
                       "scopes": grant["scopes"]}
            if own:  # a token of the account itself (e.g. a Page token): no refresh, no expiry
                account.update(access_token=token_value(own, "access token", key),
                               refresh_token=None, expires_in=None, refresh_expires_in=None)
            else:
                account.update({k: grant[k] for k in ("access_token", "refresh_token",
                                                      "expires_in", "refresh_expires_in")})
            out.append(account)
        return out

    async def _accounts_request(self, key: str, engine: VendorEngine, rule: dict[str, Any],
                                token: str) -> Any:
        req = rule["request"]
        path = render_path(req["path"], args={}, variables=engine.profile.variables,
                           account_ref=None)
        placement = place(engine.profile.auth, token)
        params = {k: query_value(v) for k, v in (render(req.get("query") or {}, {}) or {}).items()
                  if v is not None}
        params.update(placement.params)
        params.update(sign(engine.profile.auth, self._apps.get(key), path=path, params=params,
                           body=b""))
        try:
            return await engine.upstream.request("oauth_accounts", "GET", path,
                                                 token=placement.bearer, params=params,
                                                 headers=dict(placement.headers) or None)
        except ToolFailure as exc:
            raise ToolFailure(exc.code if exc.code != "invalid_arguments" else
                              "upstream_unauthorized",
                              f"Hãng {key}: không đọc được danh sách tài khoản đã cấp quyền.") \
                from exc

    async def refresh(self, args: dict[str, Any], call: Any) -> dict[str, Any]:
        key, spec = self._spec(args)
        if spec.refresh is None:
            raise ToolFailure("invalid_arguments", f"Token của hãng {key} không làm mới được "
                                                   "(refresh: none).")
        token = call_token(self._engines[key].profile.auth, dict(call.headers))
        try:
            answer = await self._send(key, spec, "refresh", spec.refresh,
                                      {**self._app_doc(key), "refresh_token": token})
            out = normalise_tokens(answer, spec.refresh.get("returns") or STANDARD_RETURNS, key)
        except ToolFailure as exc:
            self._count(key, "refresh", exc.code)
            raise
        self._count(key, "refresh", "ok")
        return {k: v for k, v in out.items() if not k.startswith("_")}

    async def revoke(self, args: dict[str, Any], call: Any) -> dict[str, Any]:
        key, spec = self._spec(args)
        if spec.revoke is None:
            self._count(key, "revoke", "unsupported")
            return {"revoked": False, "vendor_supported": False}
        token = call_token(self._engines[key].profile.auth, dict(call.headers))
        try:
            await self._send(key, spec, "revoke", spec.revoke,
                             {**self._app_doc(key), "access_token": token})
        except ToolFailure as exc:
            self._count(key, "revoke", exc.code)
            raise
        self._count(key, "revoke", "ok")
        return {"revoked": True, "vendor_supported": True}

    def handlers(self) -> dict[str, Any]:
        return {"oauth_authorize_url": self.authorize_url,
                "oauth_exchange_code": self.exchange_code,
                "oauth_refresh": self.refresh, "oauth_revoke": self.revoke}


__all__ = ["CATALOG_PATH", "OAUTH_SERVER_KEY", "OAuthService", "oauth_spec"]
