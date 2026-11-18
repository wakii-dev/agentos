"""Issue #2230: the api and worker Deployments carry a values-driven startupProbe that
fronts liveness (a slow boot is never SIGKILLed at ~75s), on the same /health endpoint
and port as liveness, with ≈5 min of grace; liveness/readiness stay as they were.

Runs ``helm template`` only — no cluster is contacted.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
_DB = "secrets.AGENTOS_DB_URL=postgresql://placeholder"

pytestmark = pytest.mark.skipif(
    shutil.which("helm") is None, reason="helm is not installed in this environment"
)


def _container(chart: str, container: str, *sets: str) -> dict:
    cmd = ["helm", "template", chart, str(ROOT / "infra" / "helm" / chart), "--set-string", _DB]
    for s in sets:
        cmd += ["--set", s]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    deps = [d for d in yaml.safe_load_all(out)
            if d and d.get("kind") == "Deployment" and d["metadata"]["name"] == chart]
    assert len(deps) == 1
    found = [c for c in deps[0]["spec"]["template"]["spec"]["containers"] if c["name"] == container]
    assert len(found) == 1
    return found[0]


CASES = [("agentos-api", "api"), ("agentos-worker", "worker")]


@pytest.mark.parametrize(("chart", "container"), CASES)
def test_startup_probe_fronts_liveness_on_the_same_endpoint(chart: str, container: str) -> None:
    c = _container(chart, container)
    startup, liveness = c["startupProbe"], c["livenessProbe"]
    assert startup["httpGet"] == liveness["httpGet"]
    assert startup["periodSeconds"] == 5
    assert startup["periodSeconds"] * startup["failureThreshold"] >= 300


@pytest.mark.parametrize(("chart", "container"), CASES)
def test_startup_probe_can_be_disabled(chart: str, container: str) -> None:
    c = _container(chart, container, "startupProbe.enabled=false")
    assert "startupProbe" not in c
    assert "livenessProbe" in c and "readinessProbe" in c


def test_api_liveness_and_readiness_unchanged() -> None:
    c = _container("agentos-api", "api")
    live, ready = c["livenessProbe"], c["readinessProbe"]
    assert (live["initialDelaySeconds"], live["periodSeconds"], live["timeoutSeconds"],
            live["failureThreshold"]) == (15, 10, 5, 6)
    assert (ready["initialDelaySeconds"], ready["periodSeconds"], ready["timeoutSeconds"],
            ready["failureThreshold"]) == (5, 5, 3, 3)
