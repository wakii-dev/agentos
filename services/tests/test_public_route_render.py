"""T-5 of spec ``prod-istio-routing``: the public VirtualService keeps the path/deny contract.

Renders ``infra/helm/agentos-public-route`` with ``helm template`` (no cluster contacted),
then replays a PROBE TABLE of public paths through the rendered ``http`` routes in order,
the way Envoy does: first match wins; ``regex`` is an RE2 full match on the path (query
excluded), ``prefix``/``exact`` are case-sensitive; ``rewrite.uri`` replaces the matched
prefix (prefix match) or the whole path (exact match).

Removing or reordering a deny route turns the corresponding probes red: the path then falls
through to a backend instead of 400/403.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "infra" / "helm" / "agentos-public-route"
NS = "agentos"
HOST = "agentos.example.com"

pytestmark = pytest.mark.skipif(
    shutil.which("helm") is None, reason="helm is not installed in this environment"
)

API = f"agentos-api.{NS}.svc.cluster.local"
BFF = f"agentos-bff.{NS}.svc.cluster.local"
EDGE = f"agentos-edge-gateway.{NS}.svc.cluster.local"
UI = f"agentos-ui-v2.{NS}.svc.cluster.local"
COWORK = f"cowork-updates.{NS}.svc.cluster.local"

# path → (status, None, None) for a direct response, or (None, backend host, upstream path).
PROBES: list[tuple[str, tuple[int | None, str | None, str | None]]] = [
    ("/api/healthz", (None, API, "/healthz")),
    ("/api", (None, API, "/")),
    ("/api/runs/r1/events", (None, API, "/runs/r1/events")),
    ("/healthz", (None, API, "/healthz")),
    ("/api/metrics", (403, None, None)),
    ("/api/Metrics/", (403, None, None)),
    ("//api/metrics", (403, None, None)),
    ("/api//metrics", (403, None, None)),
    ("/api/metrics/x", (403, None, None)),
    ("/api/internal/bff/login/check", (403, None, None)),
    ("/API/INTERNAL/BFF", (403, None, None)),
    ("/api%2Fmetrics", (400, None, None)),
    ("/api%2fmetrics", (400, None, None)),
    ("/api/internal%2Fbff/login/check", (400, None, None)),
    ("/api%5Cmetrics", (400, None, None)),
    ("/bff/metrics", (403, None, None)),
    ("/BFF/Metrics/x", (403, None, None)),
    ("/bff/api/x", (None, BFF, "/api/x")),
    ("/bff", (None, BFF, "/")),
    ("/bff/healthz", (None, BFF, "/healthz")),
    ("/edge/connect", (None, EDGE, "/edge/connect")),
    ("/cowork/updates/latest.json", (None, COWORK, "/cowork/updates/latest.json")),
    ("/", (None, UI, "/")),
    ("/teach", (None, UI, "/teach")),
    # Not a deny path: /api/metricsfoo is a (non-existent) api route, not /metrics.
    ("/api/metricsfoo", (None, API, "/metricsfoo")),
]


def _render(*args: str) -> list[dict]:
    out = subprocess.run(
        ["helm", "template", "agentos-public-route", str(CHART), "-n", NS,
         "--set", f"host={HOST}", *args],
        capture_output=True, text=True, check=True,
    ).stdout
    return [d for d in yaml.safe_load_all(out) if d]


def _vs(docs: list[dict]) -> dict:
    found = [d for d in docs if d["kind"] == "VirtualService"]
    assert len(found) == 1, "exactly ONE VirtualService per host (merge order is undefined)"
    return found[0]


def _match(m: dict, path: str) -> str | None:
    """Return the matched prefix ('' for regex/exact) or None when it does not match."""
    uri = m["uri"]
    if "regex" in uri:
        return "" if re.fullmatch(uri["regex"], path) else None
    if "exact" in uri:
        return "" if path == uri["exact"] else None
    if "prefix" in uri:
        return uri["prefix"] if path.startswith(uri["prefix"]) else None
    raise AssertionError(f"unsupported match {m}")


def _route(http: list[dict], path: str) -> tuple[int | None, str | None, str | None]:
    for r in http:
        for m in r.get("match") or [{"uri": {"prefix": "/"}}]:
            prefix = _match(m, path)
            if prefix is None:
                continue
            if "directResponse" in r:
                return r["directResponse"]["status"], None, None
            upstream = path
            if "rewrite" in r:
                new = r["rewrite"]["uri"]
                upstream = new + path[len(prefix):] if prefix else new
            (dest,) = r["route"]
            return None, dest["destination"]["host"], upstream
    raise AssertionError(f"no route matched {path}")


@pytest.fixture(scope="module")
def dev_docs() -> list[dict]:
    return _render("-f", str(CHART / "values-dev-eks.yaml"))


@pytest.mark.parametrize(("path", "expected"), PROBES, ids=[p for p, _ in PROBES])
def test_probe_table(dev_docs: list[dict], path: str, expected: tuple) -> None:
    assert _route(_vs(dev_docs)["spec"]["http"], path) == expected


def test_every_forwarding_route_has_no_overall_timeout(dev_docs: list[dict]) -> None:
    # Istio's route timeout caps the WHOLE response (nginx's was an idle timeout), so any
    # value would cut SSE/WS.
    http = _vs(dev_docs)["spec"]["http"]
    # Unset = disabled; Istio 1.30 CRD validation rejects an explicit "0s" (found on dev EKS).
    assert http and all("timeout" not in r for r in http)


def test_deny_routes_precede_the_first_catch_all(dev_docs: list[dict]) -> None:
    http = _vs(dev_docs)["spec"]["http"]
    kinds = ["deny" if "directResponse" in r else "route" for r in http]
    assert kinds[:3] == ["deny"] * 3 and "deny" not in kinds[3:]
    last = http[-1]
    assert last["match"] == [{"uri": {"prefix": "/"}}] and last["name"] == "ui-v2"


def test_upstream_never_gets_a_double_slash(dev_docs: list[dict]) -> None:
    http = _vs(dev_docs)["spec"]["http"]
    for path, _ in PROBES:
        _, _, upstream = _route(http, path)
        if upstream is not None and not path.startswith("//"):
            assert "//" not in upstream, (path, upstream)


def test_dev_binds_to_devops_gateway_and_renders_none(dev_docs: list[dict]) -> None:
    assert not [d for d in dev_docs if d["kind"] == "Gateway"]
    vs = _vs(dev_docs)["spec"]
    assert vs["hosts"] == [HOST]
    assert vs["gateways"] == ["istio-system/istio-external-gateway"]


def test_default_creates_own_gateway_for_the_host() -> None:
    docs = _render()
    (gw,) = [d for d in docs if d["kind"] == "Gateway"]
    assert gw["apiVersion"] == "networking.istio.io/v1"
    assert gw["spec"]["selector"] == {"istio": "external-gateway"}
    (server,) = gw["spec"]["servers"]
    assert server["hosts"] == [HOST] and server["port"]["protocol"] == "HTTP"
    assert _vs(docs)["spec"]["gateways"] == [f"{NS}/{gw['metadata']['name']}"]


def test_cowork_route_is_optional() -> None:
    http = _vs(_render("--set", "backends.coworkUpdates.enabled=false"))["spec"]["http"]
    assert _route(http, "/cowork/updates/latest.json") == (None, UI, "/cowork/updates/latest.json")


@pytest.mark.parametrize(
    "args",
    [(), ("--set", "gateway.create=false")],
    ids=["no-host", "no-gateway-ref"],
)
def test_missing_required_value_fails_loud(args: tuple[str, ...]) -> None:
    res = subprocess.run(
        ["helm", "template", "r", str(CHART), *args,
         *(("--set", f"host={HOST}") if args else ())],
        capture_output=True, text=True,
    )
    assert res.returncode != 0
    assert "is required" in res.stderr
