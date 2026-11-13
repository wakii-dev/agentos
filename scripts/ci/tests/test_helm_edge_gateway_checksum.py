"""TD-0523: a Secret change rolls the edge-gateway pods (checksum/secret pod annotation)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
CHART = ROOT / "infra/helm/agentos-edge-gateway"


def test_the_template_declares_the_secret_checksum() -> None:
    text = (CHART / "templates/deployment.yaml").read_text(encoding="utf-8")
    assert 'checksum/secret: {{ include (print $.Template.BasePath "/secret.yaml") . | sha256sum }}' in text
    # No ConfigMap in this chart → a checksum/config would hash a missing template.
    assert not (CHART / "templates/configmap.yaml").exists()


def _pod_annotations(*sets: str) -> dict:
    args = ["helm", "template", "t", str(CHART)]
    for s in sets:
        args += ["--set", s]
    out = subprocess.run(args, check=True, capture_output=True, text=True).stdout
    for doc in yaml.safe_load_all(out):
        if doc and doc.get("kind") == "Deployment":
            return doc["spec"]["template"]["metadata"].get("annotations") or {}
    raise AssertionError("no Deployment rendered")


@pytest.mark.skipif(shutil.which("helm") is None, reason="helm CLI not installed")
def test_a_secret_change_changes_the_pod_template() -> None:
    a = _pod_annotations()
    b = _pod_annotations("secrets.TD0523_PROBE=changed")
    assert len(a["checksum/secret"]) == 64
    assert a["checksum/secret"] != b["checksum/secret"]
