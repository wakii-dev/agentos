"""A fake vendor built from DATA: the profile's request templates + the fixture's
``vendor_http`` canned answers (tools/mcp_mock/fixtures/<server_key>.json).

Generic — no vendor knowledge: a request is routed to the tool whose profile ``method`` +
``path`` template (vars rendered, every other ``{placeholder}`` = one segment) matches,
and answered with ``vendor_http[<mode>]`` of that tool. The profile's OAuth endpoints
(``auth.oauth`` token URL + the ``exchange``/``upgrade``/``refresh_request``/``revoke``
paths, each with its declared method, + the ``accounts.request`` path) answer from the
fixture's top-level ``vendor_oauth_http`` (``token`` | ``revoke`` | ``accounts`` →
``{mode: answer}``; mode key ``oauth_token`` / ``oauth_revoke`` / ``oauth_accounts``).
Several vendors can share one transport, told apart by host (``FakeVendors``). Every
request is recorded, so a test can assert "the vendor received N requests" (the
platform's ``/__stats`` = 0 check).

Used by ``services/tests/test_ext_t5_*.py`` (engine level) and by this directory's live
SDK tests; T-12 can serve the same data over HTTP for the kind lane (integration request).
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from urllib.parse import urlsplit

import httpx2

ADAPTER_DIR = Path(__file__).resolve().parents[1]
SDK_DIR = ADAPTER_DIR.parents[1] / "sdk"
for _p in (SDK_DIR, ADAPTER_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
ROOT = Path(__file__).resolve().parents[5]
FIXTURE_DIR = ROOT / "tools" / "mcp_mock" / "fixtures"
PROFILE_DIR = ROOT / "services" / "runtime" / "workforce_seed" / "vendor_profiles"
PHASE1 = ("meta-pages", "meta-instagram", "meta-whatsapp", "tiktok-shop", "tiktok-ads",
          "zalo-oa")
SYNTHETIC = ("acme-social",)
ALL_VENDORS = PHASE1 + SYNTHETIC
SAMPLE_APP_KEY = "SAMPLE-APP-KEY"
SAMPLE_APP_SECRET = "SAMPLE-APP-SECRET-NOT-REAL"


def profile_path(key: str) -> Path:
    return (PROFILE_DIR / "synthetic" if key in SYNTHETIC else PROFILE_DIR) / f"{key}.json"


def load(key: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(profile, fixture)`` raw JSON of one vendor."""
    return (json.loads(profile_path(key).read_text(encoding="utf-8")),
            json.loads((FIXTURE_DIR / f"{key}.json").read_text(encoding="utf-8")))


def _route(path_tpl: str, variables: dict[str, Any]) -> re.Pattern[str]:
    out, pos = "", 0
    for m in re.finditer(r"\{([a-z][a-z0-9_]*)\}", path_tpl):
        out += re.escape(path_tpl[pos:m.start()])
        name = m.group(1)
        out += re.escape(str(variables[name])) if name in variables else r"[^/]+"
        pos = m.end()
    return re.compile("^" + out + re.escape(path_tpl[pos:]) + "$")


def _oauth_routes(profile: dict[str, Any]) -> list[tuple[str, str, str]]:
    """``(path, op, method)`` of the profile's OAuth endpoints — each with the HTTP method
    the profile declares for it (the RFC 6749 default POST for the bare token URL) — and
    each also without the base URL's path prefix (an in-zone mock serves a vendor under
    ``/<server_key>``). Data only."""
    oauth = (profile.get("auth") or {}).get("oauth") or {}
    bases = {urlsplit(u).path.rstrip("/") for u in (profile.get("base_url_by_env") or {})
             .values()} - {""}
    token_paths = {urlsplit(u).path for u in (oauth.get("token_url_by_env") or {}).values()}
    routes: set[tuple[str, str, str]] = {(p, "token", "POST") for p in token_paths}
    for name, op in (("exchange", "token"), ("upgrade", "token"),
                     ("refresh_request", "token"), ("revoke", "revoke")):
        req = oauth.get(name)
        if not isinstance(req, dict):
            continue
        method = str(req.get("method") or "POST")
        if req.get("url_from") == "base_url":
            routes |= {(b + str(req.get("path") or ""), op, method) for b in bases or {""}}
        elif req.get("path"):
            routes.add((str(req["path"]), op, method))
        else:
            routes |= {(p, op, method) for p in token_paths}
    accounts = oauth.get("accounts") or {}
    if accounts.get("from") == "request" and (accounts.get("request") or {}).get("path"):
        variables = profile.get("vars") or {}
        path = re.sub(r"\{([a-z][a-z0-9_]*)\}", lambda m: str(variables.get(m.group(1),
                      m.group(0))), str(accounts["request"]["path"]))
        routes |= {(b + path, "accounts", "GET") for b in bases or {""}}
    out = set(routes)
    for path, op, method in routes:
        for base in bases:
            if path.startswith(base + "/"):
                out.add((path[len(base):], op, method))
    return sorted(out)


@dataclass
class FakeVendor:
    profile: dict[str, Any]
    fixture: dict[str, Any]
    modes: dict[str, str] = field(default_factory=dict)
    requests: list[httpx2.Request] = field(default_factory=list)

    def __post_init__(self) -> None:
        variables = self.profile.get("vars") or {}
        self._routes = [(t["method"], _route(t["path"], variables), name)
                        for name, t in self.profile["tools"].items() if "path" in t]
        self._http = {t["name"]: t.get("vendor_http") or {} for t in self.fixture["tools"]}
        routes = _oauth_routes(self.profile)
        self._oauth = {path: op for path, op, _m in routes}
        self._oauth_methods: dict[str, set[str]] = {}
        for path, _op, method in routes:
            self._oauth_methods.setdefault(path, set()).add(method)
        self._oauth_http = self.fixture.get("vendor_oauth_http") or {}

    def oauth_op(self, request: httpx2.Request) -> str | None:
        """The OAuth operation a request is (path + declared method), if canned."""
        path = request.url.path
        op = self._oauth.get(path)
        if op in self._oauth_http and request.method in self._oauth_methods.get(path, ()):
            return op
        return None

    def tool_of(self, request: httpx2.Request) -> str | None:
        for method, pattern, name in self._routes:
            if method == request.method and pattern.match(request.url.path):
                return name
        return None

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        op = self.oauth_op(request)
        if op is not None:
            spec = self._oauth_http[op][self.modes.get(f"oauth_{op}", "default")]
            return httpx2.Response(spec["status"], headers=spec.get("headers") or {},
                                   json=spec.get("json"), request=request)
        tool = self.tool_of(request)
        if tool is None:
            return httpx2.Response(404, json={"error": {"code": "no_route"}}, request=request)
        spec = self._http[tool][self.modes.get(tool, "default")]
        return httpx2.Response(spec["status"], headers=spec.get("headers") or {},
                               json=spec.get("json"), request=request)


class FakeVendors(httpx2.AsyncBaseTransport):
    """One transport for several fake vendors, routed by request host."""

    def __init__(self, vendors: dict[str, FakeVendor]) -> None:
        self.by_host = vendors
        self.unrouted: list[httpx2.Request] = []

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        await request.aread()
        vendor = self.by_host.get(request.url.host)
        if vendor is None:
            self.unrouted.append(request)
            return httpx2.Response(502, request=request)
        return vendor.answer(request)


def host_of(key: str) -> str:
    """The test host of a vendor (``--base-url key=https://<host>``)."""
    return f"{key}.vendor.test"


def fake_all(keys: tuple[str, ...] = ALL_VENDORS) -> tuple[FakeVendors, dict[str, FakeVendor]]:
    vendors = {}
    for key in keys:
        profile, fixture = load(key)
        vendors[key] = FakeVendor(profile, fixture)
    return FakeVendors({host_of(k): v for k, v in vendors.items()}), vendors


def no_sleep_recorder() -> tuple[list[float], Any]:
    """``(waits, sleep)``: a ``sleep`` that records instead of waiting."""
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    return waits, sleep


def make_engines(keys: tuple[str, ...] = ALL_VENDORS, *, sleep: Any = None,
                 app_credentials_dir: Any = None) -> tuple[dict[str, Any], dict[str, FakeVendor],
                                                           FakeVendors]:
    """Engines for ``keys`` built exactly as the image builds them (``vr_registry``), with
    each vendor's base URL overridden to its fake host and the fake transport underneath."""
    import tempfile

    from vr_registry import build_engines, load_pairs

    transport, vendors = fake_all(keys)
    with tempfile.TemporaryDirectory() as tmp:
        pdir = Path(tmp)
        for key in keys:
            (pdir / f"{key}.json").write_text(profile_path(key).read_text(encoding="utf-8"),
                                              encoding="utf-8")
        pairs = load_pairs(pdir, FIXTURE_DIR)
    hosts = frozenset(host_of(k) for k in keys)
    kw = {"sleep": sleep} if sleep is not None else {}
    with tempfile.TemporaryDirectory() as apps:
        for key in keys:  # placeholder app credentials for signing profiles (never real)
            folder = Path(apps) / key
            folder.mkdir()
            (folder / "app_key").write_text(SAMPLE_APP_KEY, encoding="utf-8")
            (folder / "app_secret").write_text(SAMPLE_APP_SECRET, encoding="utf-8")
        engines = build_engines(pairs, environment="ci", allowed_hosts=hosts,
                                overrides={k: f"https://{host_of(k)}" for k in keys},
                                app_credentials_dir=app_credentials_dir or apps,
                                inner_transport=transport, **kw)
    return engines, vendors, transport


__all__ = ["SAMPLE_APP_KEY", "SAMPLE_APP_SECRET", "make_engines", "no_sleep_recorder", "ALL_VENDORS", "FIXTURE_DIR", "PHASE1", "PROFILE_DIR", "SYNTHETIC", "FakeVendor",
           "FakeVendors", "fake_all", "host_of", "load", "profile_path"]
