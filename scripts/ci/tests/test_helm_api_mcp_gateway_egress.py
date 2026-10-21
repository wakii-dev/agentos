"""mcp-enablement S3: the api may reach the MCP gateway through its NetworkPolicy.

The admin catalog refresh (POST /admin/mcp/refresh) calls the gateway from the api
pod. The api policy allowed only agentos-infra, the browser pool and DNS, so once
kindnet enforced it the refresh died on a connect timeout (503 DEPENDENCY_UNAVAILABLE,
lane mcp_onboarding A-1, 2026-10-21). Red when the gateway egress rule is removed.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
CHART = ROOT / "infra/helm/agentos-api"


def _api_policy(*sets: str) -> dict:
    # A placeholder DSN without a password: the chart refuses its own placeholder.
    args = ["helm", "template", "agentos-api", str(CHART),
            "--set", "secrets.AGENTOS_DB_URL=postgresql://u@h/db",
            "-s", "templates/networkpolicy.yaml"]
    for s in sets:
        args += ["--set", s]
    out = subprocess.run(args, check=True, capture_output=True, text=True).stdout
    return next(d for d in yaml.safe_load_all(out) if d and d.get("kind") == "NetworkPolicy")


def _gateway_rules(policy: dict) -> list[dict]:
    return [rule for rule in policy["spec"]["egress"]
            if any((peer.get("podSelector") or {}).get("matchLabels", {})
                   .get("app.kubernetes.io/instance") for peer in rule.get("to", []))]


@pytest.mark.skipif(shutil.which("helm") is None, reason="helm CLI not installed")
def test_the_api_policy_allows_the_mcp_gateway_port_only() -> None:
    rules = _gateway_rules(_api_policy())
    assert len(rules) == 1
    peer = rules[0]["to"][0]["podSelector"]["matchLabels"]
    assert peer == {"app.kubernetes.io/instance": "agentos-mcp-gateway"}
    assert rules[0]["ports"] == [{"protocol": "TCP", "port": 4000}]


@pytest.mark.skipif(shutil.which("helm") is None, reason="helm CLI not installed")
def test_the_gateway_release_and_port_are_overridable() -> None:
    rules = _gateway_rules(_api_policy("mcpGateway.release=gw-ci", "mcpGateway.port=8080"))
    assert rules[0]["to"][0]["podSelector"]["matchLabels"] == {"app.kubernetes.io/instance": "gw-ci"}
    assert rules[0]["ports"][0]["port"] == 8080
