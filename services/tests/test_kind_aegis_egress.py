"""The kind api may dial every ``transport='aegis'`` MCP server a pack seeds.

Found on kind (digital-worker-factory E2E-4c, after merging ``ci``): the catalog refresh
(``mcp_catalog_sync.refresh_catalog``) lists an aegis server's tools DIRECTLY from the api
pod, not through the gateway. The api NetworkPolicy only allowed the gateway, so the
refresh of every tenant with an aegis server waited for the dial timeout (~90 s) and the
Portal/BFF call behind it failed (``mcp_admin`` + ``mcp_onboarding`` lanes).

Boundary checked: pack ``servers[].base_url`` (transport aegis) → the kind mock Service of
that host (``infra/kind/mcp-mocks.yaml``) → its pods' labels + port → an egress rule of the
rendered api NetworkPolicy (``values.yaml`` + ``values-local.yaml``).
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
CHART = ROOT / "infra" / "helm" / "agentos-api"
MOCKS = ROOT / "infra" / "kind" / "mcp-mocks.yaml"

pytestmark = pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not installed")


def _aegis_servers() -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []

    def walk(node: object, pack: str) -> None:
        if isinstance(node, dict):
            if node.get("transport") == "aegis" and node.get("base_url"):
                found.append((f"{pack}:{node.get('server_key')}", str(node["base_url"])))
            for value in node.values():
                walk(value, pack)
        elif isinstance(node, list):
            for value in node:
                walk(value, pack)

    for path in sorted(PACKS.glob("*.json")):
        walk(json.loads(path.read_text()), path.stem)
    return found


def _egress_rules() -> list[dict]:
    out = subprocess.run(
        ["helm", "template", "agentos-api", str(CHART), "-f", str(CHART / "values.yaml"),
         "-f", str(CHART / "values-local.yaml"), "--show-only", "templates/networkpolicy.yaml",
         # render only: the chart refuses its DB placeholder (the real one is secret.yaml)
         "--set", "secrets.AGENTOS_DB_URL=postgresql://render-only"],
        capture_output=True, text=True, check=True, timeout=120)
    (policy,) = [d for d in yaml.safe_load_all(out.stdout) if d]
    return policy["spec"]["egress"]


def _allows(rules: list[dict], labels: dict[str, str], port: int) -> bool:
    for rule in rules:
        ports = {p.get("port") for p in rule.get("ports") or []}
        if ports and port not in ports:
            continue
        for peer in rule.get("to") or []:
            want = (peer.get("podSelector") or {}).get("matchLabels")
            if want is not None and "namespaceSelector" not in peer \
                    and all(labels.get(k) == v for k, v in want.items()):
                return True
    return False


def test_the_kind_api_may_dial_every_aegis_server_a_pack_seeds():
    servers = _aegis_servers()
    assert servers, "no transport='aegis' server in any pack — drop this test"
    docs = [d for d in yaml.safe_load_all(MOCKS.read_text()) if d]
    services = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Service"}
    pods = [d["spec"]["template"]["metadata"]["labels"] for d in docs if d["kind"] == "Deployment"]
    rules = _egress_rules()
    for name, url in servers:
        host = urlsplit(url).hostname or ""
        service = services.get(host.split(".")[0])
        assert service is not None, f"{name}: no kind mock Service for {host}"
        selector = service["spec"]["selector"]
        (labels,) = [p for p in pods if all(p.get(k) == v for k, v in selector.items())]
        port = service["spec"]["ports"][0]["targetPort"]
        assert _allows(rules, labels, port), f"{name}: api egress blocks {labels}:{port}"
