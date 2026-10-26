"""vendor-rest — the ONE generic adapter behind ``agentos-mcp-external-gateway``
(spec mcp-external-gateway T-5, R-8/R-9/R-12/R-13).

Serves every active vendor profile at ``/<server_key>/mcp`` — plus the hidden OAuth
admin tools at ``/vendor-oauth/mcp`` (``vr_oauth``, T-8) — from one process (same routing
as ``tools/mcp_mock --server all``). Each vendor is DATA — a profile (``vr_profile``) plus a
catalog (``catalog.json`` shape) — and runs through the same engine (``vr_engine``): there
is no vendor name and no vendor branch in this directory. Adding a vendor = a profile file
+ a catalog file + one render of the chart values; no code.

Everything MCP — bearer requirement, ``tools/list`` from the catalog, argument/result
validation, error shape, per-tool metrics — is ``agentos_mcp_sdk.server.build_app``.

Run::

    python server.py --profiles-dir /etc/vendor-rest/profiles \\
        --catalog-dir /etc/vendor-rest/catalogs --environment ci \\
        --allowed-hosts api.vendor-a.example,api.vendor-b.example \\
        --egress-proxy http://agentos-mcp-ext-proxy.agentos-external.svc.cluster.local:3128 \\
        [--app-credentials-dir /var/run/vendor-rest/apps] [--base-url key=url ...] \\
        [--gateway-key-file /var/run/vendor-rest/gateway-key/key]

Configuration is CLI arguments (the Deployment ``args:``), never env reads; there is no
default URL, no default proxy and no service token: the vendor token arrives per call.
"""
from __future__ import annotations

import argparse
import contextlib
import logging
import sys
from typing import Any

from agentos_mcp_sdk.contract import load_catalog
from agentos_mcp_sdk.server import build_app, read_bearer_key
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from vr_asgi import dispatch, idempotency_from_meta, run_lifespans
from vr_auth import load_app_credentials
from vr_egress import parse_allowed_hosts
from vr_oauth import CATALOG_PATH, OAUTH_SERVER_KEY, OAuthService
from vr_profile import ProfileError
from vr_registry import build_engines, load_pairs, parse_overrides


def _handler(engine: Any, tool: str) -> Any:
    async def handle(args: dict[str, Any], call: Any) -> dict[str, Any]:
        return await engine.call(tool, args, dict(call.headers))

    return handle


def create_app(*, profiles_dir: str, catalog_dir: str, environment: str,
               allowed_hosts: str, egress_proxy: str | None = None,
               base_urls: list[str] | None = None, app_credentials_dir: str | None = None,
               only: list[str] | None = None, inner_transport: Any = None,
               gateway_key_file: str | None = None) -> Any:
    # The gateway → adapter key (chart Secret agentos-mcp-ext-adapter-key): with it, only
    # the gateway reaches /<key>/mcp — not Prometheus, which may reach :8000 for /metrics.
    # A configured but missing/empty file refuses to start (BearerKeyError).
    bearer_key = read_bearer_key(gateway_key_file)
    pairs = load_pairs(profiles_dir, catalog_dir, only)
    if any(p.server_key == OAUTH_SERVER_KEY for p, _ in pairs):
        raise ProfileError(f"server_key {OAUTH_SERVER_KEY!r} is reserved (hidden OAuth tools)")
    hosts, overrides = parse_allowed_hosts(allowed_hosts), parse_overrides(base_urls)
    engines = build_engines(pairs, environment=environment, allowed_hosts=hosts,
                            egress_proxy=egress_proxy, overrides=overrides,
                            app_credentials_dir=app_credentials_dir,
                            inner_transport=inner_transport)
    apps = {}
    for profile, catalog in pairs:
        engine = engines[profile.server_key]
        apps[profile.server_key] = build_app(
            catalog, {name: _handler(engine, name) for name in catalog.tools},
            bearer_key=bearer_key)
    # Hidden OAuth admin tools: their OWN server (not in any vendor catalog), T-8.
    oauth = OAuthService(
        engines, environment=environment, allowed_hosts=hosts, egress_proxy=egress_proxy,
        base_urls={p.server_key: overrides.get(p.server_key) or p.base_url(environment)
                   for p, _ in pairs},
        apps=load_app_credentials(app_credentials_dir, [p.server_key for p, _ in pairs]),
        inner_transport=inner_transport)
    apps[OAUTH_SERVER_KEY] = build_app(load_catalog(CATALOG_PATH), oauth.handlers(),
                                       bearer_key=bearer_key)

    @contextlib.asynccontextmanager
    async def lifespan(_root: Any):
        async with contextlib.AsyncExitStack() as stack:
            for engine in engines.values():
                stack.push_async_callback(engine.aclose)
            stack.push_async_callback(oauth.aclose)
            await stack.enter_async_context(run_lifespans(apps))
            yield

    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "servers": sorted(apps),
                             "environment": environment})

    root = Starlette(routes=[Route("/healthz", healthz, methods=["GET"])], lifespan=lifespan)
    return idempotency_from_meta(dispatch(apps, root))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="vendor-rest MCP adapter (external zone)")
    p.add_argument("--profiles-dir", required=True)
    p.add_argument("--catalog-dir", required=True)
    p.add_argument("--environment", required=True, choices=("ci", "uat", "prod"))
    p.add_argument("--allowed-hosts", required=True,
                   help="comma-separated egress allow-list of this environment (exact hosts)")
    p.add_argument("--egress-proxy", help="egress proxy URL (required for Internet hosts)")
    p.add_argument("--app-credentials-dir", help="mounted Secret: <server_key>/app_key|app_secret")
    p.add_argument("--gateway-key-file",
                   help="mounted gateway → adapter key; /<key>/mcp then admits only it")
    p.add_argument("--base-url", action="append", default=[], metavar="KEY=URL")
    p.add_argument("--server", action="append", default=[], help="serve only these keys")
    p.add_argument("--host", default="0.0.0.0")  # noqa: S104 - container port, ClusterIP only
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s | %(name)s | %(levelname)s | %(message)s")
    import uvicorn

    app = create_app(profiles_dir=a.profiles_dir, catalog_dir=a.catalog_dir,
                     environment=a.environment, allowed_hosts=a.allowed_hosts,
                     egress_proxy=a.egress_proxy, base_urls=a.base_url,
                     app_credentials_dir=a.app_credentials_dir, only=a.server or None,
                     gateway_key_file=a.gateway_key_file)
    # access_log off: request lines are not needed and headers are never logged anyway.
    uvicorn.run(app, host=a.host, port=a.port, log_level="info", access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
