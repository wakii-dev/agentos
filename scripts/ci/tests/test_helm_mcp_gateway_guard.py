"""mcp-enablement R-11 review Pass 2: the gateway chart refuses to render a config that
lets an unintended caller or tool through. Each case is red when its guard is removed
from ``infra/helm/agentos-mcp-gateway/templates/guard.yaml``."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CHART = ROOT / "infra/helm/agentos-mcp-gateway"
POL = "agentgateway-standalone.config.mcp.policies"

pytestmark = pytest.mark.skipif(shutil.which("helm") is None, reason="helm not installed")


def _render(*sets: str) -> subprocess.CompletedProcess:
    args = ["helm", "template", "g", str(CHART), "-f", str(CHART / "values.yaml"),
            "-f", str(CHART / "values-local.yaml")]
    for s in sets:
        args += ["--set-json", s]
    return subprocess.run(args, capture_output=True, text=True)


def test_the_kind_overlay_renders():
    out = _render()
    assert out.returncode == 0, out.stderr
    assert "localRateLimit" in out.stdout and "audiences" in out.stdout


@pytest.mark.parametrize("override,needle", [
    (f'{POL}.jwtAuth.audiences=[]', "audiences is required"),
    (f'{POL}.localRateLimit=[]', "localRateLimit is required"),
    (f'{POL}.mcpAuthorization.rules=["mcp.tool.target == \\"inside\\" && '
     f'mcp.tool.name != \\"onboarding_update\\""]', "never deny-list"),
])
def test_an_unsafe_gateway_config_does_not_render(override, needle):
    out = _render(override)
    assert out.returncode != 0 and needle in out.stderr
