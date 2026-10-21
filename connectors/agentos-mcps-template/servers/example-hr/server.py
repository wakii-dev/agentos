"""example-hr — the template MCP server (type 2: an API without an OpenAPI spec).

Copy this folder to ``servers/<system>/`` and change three things: ``catalog.json``
(the tools), the handlers below (how each tool maps to the system's HTTP API) and
``deploy/gateway-target.yaml`` (registration with agentgateway). Everything else —
the MCP protocol, bearer requirement, validation, error shape, retries, metrics —
comes from ``agentos_mcp_sdk`` and must not be re-implemented here.

Run::

    python server.py --mock                                   # canned answers, no upstream
    python server.py --upstream-url http://hr-api.internal    # real upstream

Configuration is CLI arguments (set in the Deployment ``args:``), not env reads.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Any

from agentos_mcp_sdk import load_catalog
from agentos_mcp_sdk.server import CallContext, Handler, build_app
from agentos_mcp_sdk.upstream import Upstream

CATALOG_PATH = Path(__file__).with_name("catalog.json")


def make_handlers(upstream: Upstream) -> dict[str, Handler]:
    """One handler per catalog tool. Arguments arrive already validated against
    ``inputSchema``; the return value is validated against ``outputSchema``."""

    async def get_employee(args: dict[str, Any], call: CallContext) -> dict[str, Any]:
        data = await upstream.request(
            "get_employee", "GET", f"/employees/{args['employee_id']}", token=call.token)
        return {
            "employee_id": str(data["id"]),
            "full_name": data["name"],
            "department": data["dept"],
            **({"start_date": data["joined"]} if data.get("joined") else {}),
        }

    async def update_onboarding_status(args: dict[str, Any], call: CallContext) -> dict[str, Any]:
        data = await upstream.request(
            "update_onboarding_status", "PATCH", f"/onboarding/{args['employee_id']}",
            token=call.token, json_body={"status": args["status"]})
        return {"employee_id": str(data["id"]), "status": data["status"],
                **({"updated_at": data["updatedAt"]} if data.get("updatedAt") else {})}

    return {"get_employee": get_employee, "update_onboarding_status": update_onboarding_status}


def create_app(*, mock: bool, upstream_url: str | None = None, timeout_s: float = 10.0,
               transport: Any = None) -> Any:
    catalog = load_catalog(CATALOG_PATH)
    if mock:
        return build_app(catalog, {}, mock=True)
    if not upstream_url:
        raise SystemExit("--upstream-url is required unless --mock")  # fail loud, no default
    upstream = Upstream(catalog.server_key, upstream_url, timeout_s=timeout_s,
                        transport=transport)
    return build_app(catalog, make_handlers(upstream))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="example-hr MCP server")
    p.add_argument("--mock", action="store_true", help="answer from catalog fixtures")
    p.add_argument("--upstream-url", help="base URL of the HR API")
    p.add_argument("--timeout", type=float, default=10.0)
    p.add_argument("--host", default="0.0.0.0")  # noqa: S104 - container port, ClusterIP only
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s | %(name)s | %(levelname)s | %(message)s")
    import uvicorn

    uvicorn.run(create_app(mock=a.mock, upstream_url=a.upstream_url, timeout_s=a.timeout),
                host=a.host, port=a.port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
