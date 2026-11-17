"""spec prod-readiness R-11 / T-3: ui-v2 probes + PodDisruptionBudget for ui-v2, bff, edge-gateway.

Runs ``helm template`` only — no cluster is contacted.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CHARTS = ("agentos-ui-v2", "agentos-bff", "agentos-edge-gateway")

pytestmark = pytest.mark.skipif(
    shutil.which("helm") is None, reason="helm is not installed in this environment"
)


def _render(chart: str, *sets: str) -> list[dict]:
    cmd = ["helm", "template", chart, str(ROOT / "infra" / "helm" / chart)]
    for s in sets:
        cmd += ["--set", s]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    return [d for d in yaml.safe_load_all(out) if d]


def _one(docs: list[dict], kind: str) -> dict:
    found = [d for d in docs if d.get("kind") == kind]
    assert len(found) == 1, f"expected exactly one {kind}, got {len(found)}"
    return found[0]


def test_ui_v2_has_readiness_and_liveness_probes() -> None:
    dep = _one(_render("agentos-ui-v2"), "Deployment")
    container = dep["spec"]["template"]["spec"]["containers"][0]
    port = container["ports"][0]["containerPort"]
    for probe in ("readinessProbe", "livenessProbe"):
        get = container[probe]["httpGet"]
        assert get["path"] == "/config.js"
        assert get["port"] == port


def test_ui_v2_probes_can_be_disabled() -> None:
    dep = _one(_render("agentos-ui-v2", "probes.enabled=false"), "Deployment")
    container = dep["spec"]["template"]["spec"]["containers"][0]
    assert "readinessProbe" not in container and "livenessProbe" not in container


@pytest.mark.parametrize("chart", CHARTS)
def test_default_render_has_no_pdb(chart: str) -> None:
    assert not [d for d in _render(chart) if d.get("kind") == "PodDisruptionBudget"]


@pytest.mark.parametrize("chart", CHARTS)
def test_pdb_selector_matches_deployment_pods(chart: str) -> None:
    docs = _render(chart, "pdb.enabled=true", "pdb.minAvailable=2", "replicaCount=3")
    pdb = _one(docs, "PodDisruptionBudget")
    dep = _one(docs, "Deployment")
    assert pdb["apiVersion"] == "policy/v1"
    assert pdb["spec"]["minAvailable"] == 2
    selector = pdb["spec"]["selector"]["matchLabels"]
    assert selector == dep["spec"]["selector"]["matchLabels"]
    pod_labels = dep["spec"]["template"]["metadata"]["labels"]
    assert selector.items() <= pod_labels.items()


@pytest.mark.parametrize("chart", CHARTS)
def test_pdb_min_available_defaults_to_one(chart: str) -> None:
    pdb = _one(_render(chart, "pdb.enabled=true", "replicaCount=2"), "PodDisruptionBudget")
    assert pdb["spec"]["minAvailable"] == 1


@pytest.mark.parametrize("chart", CHARTS)
def test_pdb_refuses_a_budget_that_blocks_every_drain(chart: str) -> None:
    cmd = ["helm", "template", chart, str(ROOT / "infra" / "helm" / chart),
           "--set", "pdb.enabled=true", "--set", "replicaCount=1"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    assert res.returncode != 0 and "would block every node drain" in res.stderr
