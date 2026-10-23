"""Review CW-3: the E2E lanes' mock sites (fixture accounts, captcha codes, the FPT Chat
stub) never reach a service image — the API/worker Dockerfiles ``COPY scripts``, so the
build context must exclude ``scripts/e2e``. Red when the ``.dockerignore`` line goes."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_e2e_lanes_are_outside_every_image_build_context():
    lines = {ln.strip() for ln in (ROOT / ".dockerignore").read_text().splitlines()}
    assert "scripts/e2e" in lines
    assert "COPY scripts" in (ROOT / "infra/docker/api.Dockerfile").read_text()
