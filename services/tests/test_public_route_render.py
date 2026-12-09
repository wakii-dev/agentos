"""T-5 of spec ``prod-istio-routing``: the public VirtualService keeps the path/deny contract.

Renders ``infra/helm/agentos-public-route`` with ``helm template`` (no cluster contacted),
then replays the PROBE TABLE ``probes.yaml`` (chart root, the one source — spec
prod-readiness T-5) through the rendered ``http`` routes in order, the way Envoy does: first match wins; ``regex`` is an RE2 full match on the path (query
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

UI = f"agentos-ui-v2.{NS}.svc.cluster.local"
PROBES_FILE = CHART / "probes.yaml"


def _load_probes() -> list[tuple[str, tuple[int | None, str | None, str | None]]]:
    """Load the ONE probe table (also read by scripts/deploy/smoke-prod.sh); fail loud on shape.

    Returns path → (status, None, None) for a direct response, or (None, backend FQDN, upstream).
    """
    raw = yaml.safe_load(PROBES_FILE.read_text())
    assert isinstance(raw, list) and raw, f"{PROBES_FILE} must be a non-empty list"
    probes = []
    for e in raw:
        assert set(e) == {"path", "expect", "live_status"}, e
        live = e["live_status"]
        assert live is None or (isinstance(live, int) and 100 <= live <= 599), e
        exp = e["expect"]
        if set(exp) == {"status"}:
            assert isinstance(exp["status"], int), e
            probes.append((e["path"], (exp["status"], None, None)))
        else:
            assert set(exp) == {"backend", "path"}, e
            host = f"{exp['backend']}.{NS}.svc.cluster.local"
            probes.append((e["path"], (None, host, exp["path"])))
    paths = [p for p, _ in probes]
    assert len(paths) == len(set(paths)), "duplicate probe path"
    return probes


PROBES = _load_probes()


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


def test_live_status_matches_direct_response() -> None:
    # A deny probe's live answer IS the rendered status; smoke-prod relies on it.
    for e in yaml.safe_load(PROBES_FILE.read_text()):
        if "status" in e["expect"]:
            assert e["live_status"] == e["expect"]["status"], e


def test_every_forwarding_route_has_no_overall_timeout(dev_docs: list[dict]) -> None:
    # Istio's route timeout caps the WHOLE response (nginx's was an idle timeout), so any
    # value would cut SSE/WS.
    http = _vs(dev_docs)["spec"]["http"]
    # Unset = disabled; Istio 1.30 CRD validation rejects an explicit "0s" (found on dev EKS).
    assert http and all("timeout" not in r for r in http)


def test_deny_routes_precede_the_first_catch_all(dev_docs: list[dict]) -> None:
    http = _vs(dev_docs)["spec"]["http"]
    kinds = ["deny" if "directResponse" in r else "route" for r in http]
    assert kinds[:4] == ["deny"] * 4 and "deny" not in kinds[4:]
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


#: The headers every public response carries (#2327 H-8). CSP is report-only (it blocks nothing
#: until it is measured against the real pages); HSTS belongs to Cloudflare, where TLS ends.
SECURITY_HEADERS = {"X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy",
                    "Permissions-Policy", "Content-Security-Policy-Report-Only"}


#: Route of the iframe-embedded chat page (spec kb-chat-mobile-embed §3c, #2849): the ONLY route
#: that drops keys, and only these two (nginx sends the page's real CSP with frame-ancestors).
EMBED_ROUTE = "embed-page"
EMBED_PAGE = "/embed-kb-chat.html"
EMBED_OMITTED = {"X-Frame-Options", "Content-Security-Policy-Report-Only"}

ENV_VALUES = ["values-dev-eks.yaml", "values-prod-eks.yaml"]


def _env_http(values: str) -> list[dict]:
    args = ["-f", str(CHART / values)]
    if values == "values-prod-eks.yaml":
        args += ["--set", "gateway.ref=istio-system/istio-external-gateway"]
    return _vs(_render(*args))["spec"]["http"]


@pytest.mark.parametrize("values", ENV_VALUES)
def test_every_route_sets_the_same_security_headers(values: str) -> None:
    """Deny routes included: no path of the host answers without the headers. Removing the
    helper from one route (or the map from values) turns this red. embed-page is the one route
    with the set minus EMBED_OMITTED, rendered by the same helper from the same map."""
    http = _env_http(values)
    sets = []
    embed = None
    for r in http:
        got = ((r.get("headers") or {}).get("response") or {}).get("set") or {}
        if r["name"] == EMBED_ROUTE:
            embed = got
            continue
        assert set(got) == SECURITY_HEADERS, (r["name"], sorted(got))
        sets.append(got)
    assert all(s == sets[0] for s in sets), "one header set for every route"
    h = sets[0]
    assert h["X-Content-Type-Options"] == "nosniff"
    assert h["X-Frame-Options"] == "SAMEORIGIN"
    assert "frame-ancestors 'self'" in h["Content-Security-Policy-Report-Only"]
    assert not {k.lower() for k in h} & {"content-security-policy", "strict-transport-security"}
    assert embed is not None, "embed-page route missing"
    assert embed == {k: v for k, v in h.items() if k not in EMBED_OMITTED}


@pytest.mark.parametrize("values", ENV_VALUES)
def test_embed_page_route_precedes_the_spa_and_hits_the_same_backend(values: str) -> None:
    http = _env_http(values)
    names = [r["name"] for r in http]
    assert names.count(EMBED_ROUTE) == 1
    i, ui = names.index(EMBED_ROUTE), names.index("ui-v2")
    assert i == ui - 1, "embed-page sits right before the SPA catch-all, after every deny route"
    embed, spa = http[i], http[ui]
    assert embed["match"] == [{"uri": {"exact": EMBED_PAGE}}]
    assert "rewrite" not in embed and "directResponse" not in embed
    assert embed["route"] == spa["route"]
    assert _route(http, EMBED_PAGE) == (None, UI, EMBED_PAGE)


@pytest.mark.parametrize(
    "path",
    ["//embed-kb-chat.html", "/embed-kb-chat.html/", "/embed-kb-chat.htm", "/x/embed-kb-chat.html",
     "/EMBED-KB-CHAT.HTML", "/", "/kb-chat"],
)
def test_only_the_exact_embed_path_drops_the_frame_headers(path: str) -> None:
    """Every other path (look-alikes included) lands on a route with X-Frame-Options."""
    http = _env_http("values-dev-eks.yaml")
    for r in http:
        if any(_match(m, path) is not None for m in r.get("match") or []):
            assert r["name"] != EMBED_ROUTE, path
            assert "X-Frame-Options" in r["headers"]["response"]["set"], (path, r["name"])
            break
    else:
        raise AssertionError(f"no route matched {path}")
