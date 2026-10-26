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


def test_the_api_image_ships_the_mock_contract_code_the_maintainer_trial_imports():
    """E2E-3 on kind: ``maintainer_cli trial`` of every MCP library pack in the api pod →
    ``AttributeError: module 'tools.mcp_mock' has no attribute 'load_fixture'`` — only the
    fixtures were copied, so ``tools.mcp_mock`` was an empty namespace package."""
    import ast

    text = (ROOT / "infra" / "docker" / "api.Dockerfile").read_text().replace("\\\n", " ")
    copied = set()
    for line in text.splitlines():
        parts = line.split()
        if parts[:1] == ["COPY"] and not parts[1].startswith("--"):
            copied.update(parts[1:-1])
    # Every module the package imports, transitively (E2E-4c: the merge split
    # ``file_refs.py`` out of ``__init__`` and the image did not ship it).
    needed, todo = {"tools/__init__.py"}, ["tools/mcp_mock/__init__.py"]
    while todo:
        rel = todo.pop()
        if rel in needed:
            continue
        needed.add(rel)
        tree = ast.parse((ROOT / rel).read_text())
        todo += [f"tools/mcp_mock/{node.module}.py" for node in ast.walk(tree)
                 if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module]
    assert needed <= copied, sorted(needed - copied)
    assert "tools/mcp_mock/server.py" not in copied  # the MCP SDK never enters the image
