#!/usr/bin/env python3
"""Render the DATA half of the agentos-mcp-external-gateway values for one environment.

Usage (deploy step, CI/UAT/prod — same registry the internal gateway render reads):
    AGENTOS_DB_URL=postgresql://… python scripts/render_external_gateway_values.py --env ci \\
        > rendered.yaml
    helm upgrade --install agentos-mcp-external-gateway infra/helm/agentos-mcp-external-gateway \\
        -n agentos-external -f values.yaml -f <env overlay> -f rendered.yaml

Source of truth: ``mcp_endpoints`` rows with ``zone='external'``, through the ONE resolver
``mcp_endpoints.render_gateway_values`` (spec mcp-external-gateway R-2/R-11, T-4):

* ``egressProxy.allowList`` = ``render_gateway_values(env)["egress_allow_list"]`` — the only
  hosts the egress proxy may CONNECT to;
* ``adapter.servers`` / ``adapter.baseUrls`` = every RESOLVED external target and its URL;
* ``agentgateway-standalone.config.mcp.targets`` = one target per server, pointing at the
  in-zone adapter with the gateway→adapter bearer file (never ``passthrough``), plus the
  platform target :data:`OAUTH_TARGET` — the adapter's hidden OAuth tools (T-8), which the
  adapter ALWAYS serves; the overlay's RBAC admits only the runtime clients to it (T-10).

Fail loud (exit 2) when an active vendor profile dials a host missing from that
environment's allow-list (``vendor_profiles.profile_host_gaps``), when the allow-list holds a
host no active profile dials there (``allowed_host_surplus``; reserved ``.test`` placeholders
exempt), or when a target's
``gateway_target`` differs from its server_key (the adapter serves ``/<server_key>/mcp``).
The environment half (issuer, JWKS, audience, RBAC rules, images) is the overlay's job;
on kind it is ``values-local.yaml``, which ``services/tests/test_mcp_external_chart.py``
pins to this render of ``registry-local.json``.

Exit codes: 0 ok · 1 bad config/DB · 2 the registry renders an unsafe/incomplete zone.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TAG = "[render_external_gateway_values]"
ADAPTER_URL = "http://agentos-mcp-ext-adapter.agentos-external.svc.cluster.local:8000"
ADAPTER_KEY_FILE = "/var/run/ext-gateway/adapter-key/key"
#: The adapter's hidden OAuth server (``vr_oauth.OAUTH_SERVER_KEY`` = ``vendor_oauth.OAUTH_TARGET``).
OAUTH_TARGET = "vendor-oauth"


class RenderRefused(Exception):
    """The registry would render a zone that must not be deployed."""


def gateway_target(server_key: str) -> dict:
    return {"name": server_key,
            "mcp": {"host": f"{ADAPTER_URL}/{server_key}/mcp"},
            "policies": {"backendAuth": {"key": {"value": {"file": ADAPTER_KEY_FILE}}}}}


def render_overlay(conn, environment: str) -> dict:
    """The data overlay of ONE environment (a plain dict, YAML-ready)."""
    from services.runtime.tools.mcp_endpoints import render_gateway_values
    from services.runtime.tools.vendor_profiles import allowed_host_surplus, profile_host_gaps

    doc = render_gateway_values(conn, environment)
    external = [t for t in doc["targets"] if t["zone"] == "external"]
    for t in external:
        if t["gateway_target"] != t["server_key"]:
            raise RenderRefused(f"{t['server_key']}: gateway_target {t['gateway_target']!r} "
                                "must equal the server_key in the external zone")
    gaps = profile_host_gaps(conn, environment)
    if gaps:
        raise RenderRefused("profile hosts missing from allowed_hosts: " + ", ".join(
            f"{g['server_key']}:{g['path']}={g['host']}" for g in gaps))
    surplus = allowed_host_surplus(conn, environment)
    if surplus:
        raise RenderRefused("allowed_hosts no active profile dials in this environment "
                            "(R-11): " + ", ".join(f"{s['server_key']}={s['host']}"
                                                   for s in surplus))
    if not doc["egress_allow_list"] or not external:
        raise RenderRefused(f"no resolved external target in {environment!r}")
    keys = sorted(t["server_key"] for t in external)
    return {
        "environment": environment,
        "egressProxy": {"allowList": list(doc["egress_allow_list"])},
        "adapter": {"servers": keys,
                    "baseUrls": {t["server_key"]: t["base_url"] for t in
                                 sorted(external, key=lambda t: t["server_key"])}},
        "agentgateway-standalone": {"config": {"mcp": {
            "targets": [gateway_target(k) for k in keys] + [gateway_target(OAUTH_TARGET)]}}},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--env", required=True, choices=("ci", "uat", "prod"))
    args = ap.parse_args(argv)
    import yaml

    try:
        from import_mcp_endpoints import _open_store  # same store door as --render-gateway
        store = _open_store()
    except Exception as exc:  # noqa: BLE001 - a CLI edge prints, never tracebacks
        print(f"{TAG} ERROR: cannot open the store: {exc}", file=sys.stderr)
        return 1
    try:
        with store._conn() as conn:
            overlay = render_overlay(conn, args.env)
    except RenderRefused as exc:
        print(f"{TAG} REFUSED: {exc}", file=sys.stderr)
        return 2
    sys.stdout.write(f"# rendered by scripts/render_external_gateway_values.py --env {args.env}\n")
    sys.stdout.write(yaml.safe_dump(overlay, sort_keys=False, allow_unicode=True))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "scripts"))
    sys.exit(main())
