"""The api/worker images ship the MCP tool contracts the pack loader reads.

Found on the kind E2E (digital-worker-factory E2E-1): `workforce_seed.pack_tools`
validates a v2 pack's `allow_tools` against `tools/mcp_mock/fixtures/<server>.json`
(`CONTRACT_DIR`), but neither Dockerfile copied that directory, so EVERY in-cluster
install of a v2 worker pack was refused ("unknown to the platform contract") even when
the tenant catalog had the row.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from services.runtime.workforce_seed.pack_tools import CONTRACT_DIR

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("image", ["api", "worker"])
def test_the_image_copies_the_contract_dir_to_where_the_loader_reads_it(image):
    rel = CONTRACT_DIR.relative_to(ROOT).as_posix()
    dockerfile = (ROOT / "infra" / "docker" / f"{image}.Dockerfile").read_text()
    assert f"COPY {rel} /app/{rel}" in dockerfile.splitlines()
    assert any(CONTRACT_DIR.glob("*.json"))
