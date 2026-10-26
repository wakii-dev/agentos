"""In-zone vendor mock for kind/ci (spec mcp-external-gateway T-3, T-5 integration request 4).

Serves the SAME fake-vendor data the adapter tests use — each vendor's profile request
templates + the fixture's ``vendor_http`` canned answers — over HTTP at
``http://vendor-mock.agentos-external.svc.cluster.local:8000/<server_key>/<vendor path>``.
Routing and answers are ``fake_vendor.FakeVendor`` itself (mounted next to this file from
``connectors/agentos-mcps-template/servers/vendor-rest/tests/fake_vendor.py``), so the kind
lane and the unit tests can never disagree on what a vendor says. No vendor knowledge here.

Extra routes for the security lanes (T-12): ``GET /__stats`` (requests received per vendor —
the "0 requests reached the vendor" check), ``GET /__requests`` (per vendor, the count per
operation — tool name, ``oauth_token`` / ``oauth_revoke`` / ``oauth_accounts``, or
``unrouted`` — so a lane proves
"exactly one WRITE" rather than "one more request"; method + operation only, never a header
or a body) and ``PUT /__modes`` (``{key: {tool: mode}}``, selects a ``vendor_http`` mode such
as a 429 answer). Never deployed outside environment=ci
(the chart's guard).

Run: ``python vendor_mock.py --profiles-dir D --catalog-dir D --fake-vendor-dir D``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import httpx2
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

_HOP = {"content-length", "content-encoding", "transfer-encoding", "connection"}


def load_vendors(profiles_dir: Path, catalog_dir: Path) -> dict[str, Any]:
    from fake_vendor import FakeVendor

    vendors: dict[str, Any] = {}
    for path in sorted(profiles_dir.glob("*.json")):
        profile = json.loads(path.read_text(encoding="utf-8"))
        fixture = json.loads((catalog_dir / path.name).read_text(encoding="utf-8"))
        vendors[path.stem] = FakeVendor(profile, fixture)
    if not vendors:
        raise SystemExit(f"no vendor profile in {profiles_dir}")
    return vendors


def create_app(vendors: dict[str, Any]) -> Starlette:
    async def vendor(request: Request) -> Response:
        key, rest = request.path_params["key"], request.path_params["rest"]
        fake = vendors.get(key)
        if fake is None:
            # an OAuth request whose profile path is absolute on the token host (e.g. a
            # refresh path) arrives without the /<server_key> prefix: serve it only when
            # exactly ONE vendor owns that path (data only, never a guess)
            owners = [k for k, v in vendors.items()
                      if f"/{key}/{rest}" in v._oauth]  # noqa: SLF001 - the fake's own routing
            if len(owners) != 1:
                return JSONResponse({"error": {"code": "unknown_vendor"}}, status_code=404)
            key, rest, fake = owners[0], f"{key}/{rest}", vendors[owners[0]]
        inner = httpx2.Request(request.method, f"http://{key}.vendor.test/{rest}",
                               params=list(request.query_params.multi_items()),
                               headers=[(k, v) for k, v in request.headers.items()
                                        if k.lower() != "host"],
                               content=await request.body())
        answer = fake.answer(inner)
        headers = {k: v for k, v in answer.headers.items() if k.lower() not in _HOP}
        return Response(answer.content, status_code=answer.status_code, headers=headers)

    async def stats(_request: Request) -> JSONResponse:
        return JSONResponse({k: len(v.requests) for k, v in sorted(vendors.items())})

    async def requests_by_op(_request: Request) -> JSONResponse:
        out: dict[str, dict[str, int]] = {}
        for key, fake in sorted(vendors.items()):
            counts: dict[str, int] = {}
            for req in fake.requests:
                oauth = fake.oauth_op(req)
                op = f"oauth_{oauth}" if oauth else (fake.tool_of(req) or "unrouted")
                counts[op] = counts.get(op, 0) + 1
            out[key] = counts
        return JSONResponse(out)

    async def modes(request: Request) -> JSONResponse:
        body: Any = await request.json()
        if not isinstance(body, dict):
            return JSONResponse({"error": {"code": "bad_request"}}, status_code=400)
        for key, tools in body.items():
            if key not in vendors or not isinstance(tools, dict):
                return JSONResponse({"error": {"code": "unknown_vendor"}}, status_code=400)
            vendors[key].modes.update({str(t): str(m) for t, m in tools.items()})
        return JSONResponse({k: v.modes for k, v in sorted(vendors.items())})

    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "vendors": sorted(vendors)})

    return Starlette(routes=[
        Route("/healthz", healthz, methods=["GET"]),
        Route("/__stats", stats, methods=["GET"]),
        Route("/__requests", requests_by_op, methods=["GET"]),
        Route("/__modes", modes, methods=["PUT"]),
        Route("/{key}/{rest:path}", vendor,
              methods=["GET", "POST", "PUT", "PATCH", "DELETE"]),
    ])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="in-zone vendor mock (kind/ci only)")
    p.add_argument("--profiles-dir", required=True, type=Path)
    p.add_argument("--catalog-dir", required=True, type=Path)
    p.add_argument("--fake-vendor-dir", required=True, type=Path,
                   help="directory holding fake_vendor.py (the adapter tests' fake vendor)")
    p.add_argument("--host", default="0.0.0.0")  # noqa: S104 - container port, ClusterIP only
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args(argv)
    sys.path.insert(0, str(a.fake_vendor_dir))
    import uvicorn

    uvicorn.run(create_app(load_vendors(a.profiles_dir, a.catalog_dir)), host=a.host,
                port=a.port, log_level="info", access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
