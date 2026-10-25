"""External MCP gateway T-11 — alert rules of the external zone (spec R-9 / R-10):
unusual egress bytes per vendor/tenant vs a baseline, egress-guard block spikes, vendor
token-refresh failures and 429 storms.

* ``promtool check rules`` + ``promtool test rules`` on the rule data
  (``infra/helm/agentos-mcp-external-gateway/files/prometheus-rules{,.test}.yaml``): every
  alert fires on its synthetic series and a quiet neighbour does not;
* every metric a rule reads has a producer in the code (no alert that can never fire);
* the chart wraps exactly that data in a PrometheusRule, only where the CRD is served.

promtool comes from PATH, else from the pinned ``prom/prometheus`` image via docker.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "infra" / "helm" / "agentos-mcp-external-gateway"
RULES = CHART / "files" / "prometheus-rules.yaml"
RULE_TESTS = CHART / "files" / "prometheus-rules.test.yaml"
#: Verified 2026-10-25: Prometheus v3.15.1 = latest stable release (GitHub releases API);
#: ``promtool --version`` in the image prints 3.15.1.
PROMTOOL_IMAGE = "prom/prometheus:v3.15.1"
ALERTS = {"ExternalEgressBytesUnusual", "ExternalEgressBytesNoBaseline",
          "ExternalGuardBlockSpike", "ExternalVendorTokenRefreshFailed",
          "ExternalVendor429Storm"}
#: Metrics the spec assigns to a task not landed yet: name -> owner. Remove when produced.
PENDING_PRODUCERS: dict[str, str] = {}  # T-10 landed the egress-bytes producer
SAMPLE_JWKS = {"keys": [{"kty": "RSA", "kid": "SAMPLE-KID", "use": "sig", "alg": "RS256",
                         "n": "sXchDaQebHnPiGvyDOAT4saGEUetSyo9MKLOoWFsueri23bOdgWp4Dy1Wl",
                         "e": "AQAB"}]}


def _promtool(*args: str) -> subprocess.CompletedProcess[str]:
    files = RULES.parent
    if shutil.which("promtool"):
        cmd = ["promtool", *args]
    elif shutil.which("docker") and subprocess.run(["docker", "info"], capture_output=True,
                                                   timeout=60).returncode == 0:
        cmd = ["docker", "run", "--rm", "-v", f"{files}:/r:ro", "-w", "/r",
               "--entrypoint", "promtool", PROMTOOL_IMAGE, *args]
    else:
        pytest.skip("neither promtool nor a running docker is available")
    return subprocess.run(cmd, capture_output=True, text=True, cwd=files, timeout=600)


def _rules() -> list[dict]:
    doc = yaml.safe_load(RULES.read_text(encoding="utf-8"))
    return [r for g in doc["groups"] for r in g["rules"]]


def test_ext_t11_promtool_checks_the_rules():
    res = _promtool("check", "rules", RULES.name)
    assert res.returncode == 0, res.stdout + res.stderr
    assert f"SUCCESS: {len(ALERTS)} rules found" in res.stdout


def test_ext_t11_promtool_unit_tests_fire_every_alert_and_spare_the_quiet_series():
    res = _promtool("test", "rules", RULE_TESTS.name)
    assert res.returncode == 0, res.stdout + res.stderr
    tests = yaml.safe_load(RULE_TESTS.read_text(encoding="utf-8"))["tests"]
    firing = {a["alertname"] for t in tests for a in t["alert_rule_test"] if a["exp_alerts"]}
    quiet = {a["alertname"] for t in tests for a in t["alert_rule_test"]
             if not a["exp_alerts"]}
    assert firing == ALERTS
    assert quiet >= ALERTS - {"ExternalEgressBytesNoBaseline"}


def test_ext_t11_the_rule_set_is_the_four_signals_of_the_task():
    rules = _rules()
    assert {r["alert"] for r in rules} == ALERTS
    for r in rules:
        assert r["labels"]["zone"] == "external" and r["labels"]["severity"]
        assert r["annotations"]["summary"] and r["annotations"]["description"]


def _produced_names() -> set[str]:
    """Metric names declared by prometheus_client in services/ + connectors/ (non-test)."""
    names: set[str] = set()
    decl = re.compile(r"(?:Counter|Gauge|Histogram|Summary)\(\s*\n?\s*\"(agentos_[a-z0-9_]+)\"")
    for base in ("services", "connectors"):
        for path in (ROOT / base).rglob("*.py"):
            if "/tests/" in str(path) or path.name.startswith("test_"):
                continue
            names.update(decl.findall(path.read_text(encoding="utf-8", errors="ignore")))
    return names


def test_ext_t11_every_metric_an_alert_reads_has_a_producer():
    produced = _produced_names()
    used = {n for r in _rules() for n in re.findall(r"\bagentos_[a-z0-9_]+", r["expr"])}
    assert used, "no metric found in the rules"
    for name in used:
        base = name.removesuffix("_total")
        if name in PENDING_PRODUCERS:
            continue
        assert base in produced or name in produced, f"{name}: no producer in the code"
    assert set(PENDING_PRODUCERS) <= used


def _helm(tmp_path: Path, *extra: str) -> list[dict]:
    jf = tmp_path / "jwks.json"
    jf.write_text(json.dumps(SAMPLE_JWKS), encoding="utf-8")
    res = subprocess.run(["helm", "template", "agentos-mcp-external-gateway", str(CHART),
                          "-n", "agentos-external", "-f", str(CHART / "values.yaml"),
                          "-f", str(CHART / "values-local.yaml"),
                          "--set-file", f"gatewayJwks={jf}", *extra],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    return [d for d in yaml.safe_load_all(res.stdout) if d]


@pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not installed")
def test_ext_t11_the_chart_ships_the_rule_data_as_a_prometheusrule(tmp_path):
    docs = _helm(tmp_path, "--api-versions", "monitoring.coreos.com/v1/PrometheusRule")
    rules = [d for d in docs if d["kind"] == "PrometheusRule"]
    assert len(rules) == 1
    pr = rules[0]
    assert pr["metadata"]["namespace"] == "agentos-external"
    assert pr["metadata"]["labels"]["release"] == "kube-prometheus-stack"
    assert pr["spec"] == yaml.safe_load(RULES.read_text(encoding="utf-8"))


@pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not installed")
def test_ext_t11_no_prometheusrule_where_the_crd_is_not_served(tmp_path):
    assert not [d for d in _helm(tmp_path) if d["kind"] == "PrometheusRule"]
