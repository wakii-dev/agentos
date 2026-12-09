"""mail — the AgentOS MCP server for tracked Outlook mail (spec mail-worker T-3, Lớp 3).

One process, three routes, three keys (R-4, R-6). Each route is its own ``build_app``
(one catalog each) wrapped by ``require_bearer`` with ITS key, so the key of one route
never opens another:

    /mcp/send      catalogs/send.json      send_tracked_mail   --send-key-file
    /mcp/dispatch  catalogs/dispatch.json  get_mail_dispatch   --dispatch-key-file
    /mcp/replies   catalogs/replies.json   list_mail_replies   --replies-key-file

``/healthz`` and ``/metrics`` are open. All Graph secrets stay in this process (AD-1);
one replica holds and writes the rotating refresh token (R-5). Graph calls go through
``m365_connector`` (``GraphM365Connector`` + ``RefreshTokenProvider``).

Run::

    python server.py --mock --send-key-file k1 --dispatch-key-file k2 --replies-key-file k3
    python server.py --send-key-file … --dispatch-key-file … --replies-key-file … \
        --mailbox bot@example.com --allowed-domain fpt.com \
        --graph-tenant-file … --graph-client-id-file … --graph-client-secret-file … \
        --refresh-token-file /var/run/mail-token/refresh_token --token-secret mcp-mail-graph \
        --store-url http://minio.agentos-infra.svc.cluster.local:9000 --store-bucket agentos \
        --store-access-key-file … --store-secret-key-file …

Configuration is CLI arguments (the Deployment ``args:``), never env reads.
"""
from __future__ import annotations

import argparse
import contextlib
import logging
import sys
from pathlib import Path
from typing import Any

from agentos_mcp_sdk import load_catalog
from agentos_mcp_sdk.server import build_app, read_bearer_key
from mail_asgi import route_by_path, run_lifespans
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

HERE = Path(__file__).resolve().parent
CATALOGS = {"send": HERE / "catalogs" / "send.json",
            "dispatch": HERE / "catalogs" / "dispatch.json",
            "replies": HERE / "catalogs" / "replies.json"}


def _keys(send: str | None, dispatch: str | None, replies: str | None) -> dict[str, str]:
    keys = {}
    for route, path in (("send", send), ("dispatch", dispatch), ("replies", replies)):
        if not path:
            raise SystemExit(f"--{route}-key-file is required (no route may start open)")
        keys[route] = read_bearer_key(path)  # missing / empty file ⇒ BearerKeyError
    if len(set(keys.values())) != len(keys):
        raise SystemExit("the three route keys must differ")
    return keys


def assemble(keys: dict[str, str], handlers: dict[str, dict[str, Any]] | None, *,
             mock: bool, on_shutdown: Any = None) -> Any:
    """Three bearer-guarded MCP apps at /mcp/<route> + open /healthz, /metrics."""
    # Mail always runs behind Aegis, which carries the tenant in arguments (mail-worker AD-8).
    apps = {route: build_app(load_catalog(path), {} if mock else handlers[route],
                             mock=mock, bearer_key=keys[route], tenant_via_args=True)
            for route, path in CATALOGS.items()}

    @contextlib.asynccontextmanager
    async def lifespan(_app: Any):
        async with run_lifespans(apps):
            try:
                yield
            finally:
                if on_shutdown is not None:
                    await on_shutdown()

    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "server": "mail", "mock": mock,
                             "routes": sorted(apps)})

    async def metrics(_request: Request) -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    root = Starlette(routes=[Route("/healthz", healthz, methods=["GET"]),
                             Route("/metrics", metrics, methods=["GET"])], lifespan=lifespan)
    return route_by_path(apps, root)


def create_app(*, mock: bool, send_key_file: str | None, dispatch_key_file: str | None,
               replies_key_file: str | None, mailbox: str | None = None,
               allowed_domains: list[str] | None = None, connector: Any = None, store: Any = None,
               store_bucket: str | None = None, on_shutdown: Any = None) -> Any:
    keys = _keys(send_key_file, dispatch_key_file, replies_key_file)
    if mock:
        return assemble(keys, None, mock=True)
    from mail_config import parse_allowed_domains
    from mail_handlers import MailTools

    if not (mailbox and connector is not None and store is not None
            and store_bucket):
        raise SystemExit("--mailbox, Graph and object-store settings are "
                         "required unless --mock")
    tools = MailTools(connector=connector, store=store,
                      allowed_domains=parse_allowed_domains(allowed_domains),
                      mailbox=mailbox, bucket=store_bucket)
    return assemble(keys, tools.handlers(), mock=False, on_shutdown=on_shutdown)


def _real_parts(a: argparse.Namespace) -> tuple[Any, Any, Any]:
    from mail_config import read_secret_file
    from mail_graph import HttpxTransport, KubeSecretPersister, build_graph_connector
    from mail_store import S3ObjectStore

    if not a.token_secret:
        raise SystemExit("--token-secret is required unless --mock")
    transport = HttpxTransport(timeout_s=a.timeout)
    connector = build_graph_connector(
        transport=transport,
        tenant=read_secret_file(a.graph_tenant_file, "--graph-tenant-file"),
        client_id=read_secret_file(a.graph_client_id_file, "--graph-client-id-file"),
        client_secret=read_secret_file(a.graph_client_secret_file,
                                       "--graph-client-secret-file"),
        refresh_token=read_secret_file(a.refresh_token_file, "--refresh-token-file"),
        persist=KubeSecretPersister(a.token_secret))
    if not a.store_url:
        raise SystemExit("--store-url is required unless --mock")
    store = S3ObjectStore(
        endpoint_url=a.store_url,
        access_key=read_secret_file(a.store_access_key_file, "--store-access-key-file"),
        secret_key=read_secret_file(a.store_secret_key_file, "--store-secret-key-file"))
    return connector, store, transport.aclose


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="mail MCP server (three routes)")
    p.add_argument("--mock", action="store_true", help="answer from catalog fixtures")
    for route in ("send", "dispatch", "replies"):
        p.add_argument(f"--{route}-key-file", help=f"bearer key of /mcp/{route}")
    p.add_argument("--mailbox", help="the server's own mailbox (never a tool argument)")
    p.add_argument("--allowed-domain", action="append", dest="allowed_domains",
                   help="recipient domain allowed for To/CC (repeatable; required unless --mock)")
    p.add_argument("--graph-tenant-file")
    p.add_argument("--graph-client-id-file")
    p.add_argument("--graph-client-secret-file")
    p.add_argument("--refresh-token-file", help="initial refresh token (mounted Secret)")
    p.add_argument("--token-secret", help="Secret this pod patches with the rotated token")
    p.add_argument("--store-url", help="object store endpoint (MinIO/S3)")
    p.add_argument("--store-bucket", help="bucket of platform refs")
    p.add_argument("--store-access-key-file")
    p.add_argument("--store-secret-key-file")
    p.add_argument("--timeout", type=float, default=30.0)
    p.add_argument("--host", default="0.0.0.0")  # noqa: S104 - container port, ClusterIP only
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s | %(name)s | %(levelname)s | %(message)s")
    import uvicorn

    connector = store = closer = None
    if not a.mock:
        connector, store, closer = _real_parts(a)
    app = create_app(mock=a.mock, send_key_file=a.send_key_file,
                     dispatch_key_file=a.dispatch_key_file, replies_key_file=a.replies_key_file,
                     mailbox=a.mailbox, allowed_domains=a.allowed_domains, connector=connector,
                     store=store, store_bucket=a.store_bucket, on_shutdown=closer)
    uvicorn.run(app, host=a.host, port=a.port, log_level="info", access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
