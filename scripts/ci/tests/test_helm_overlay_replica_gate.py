"""TD-0356 / TD-0338: every API overlay carries the STEP 5.4 gate shape, none the retired banner.

The "HARD CONSTRAINT: API replicaCount MUST be 1 — in-process SSE bus" banner is RETIRED
(cross-replica fan-out ships via Redis pub/sub). The single-pod pin survives only because the
STEP 5.4 safe-scale gate is still open, so every deployed overlay — the 5 per-env files AND
the 4 region files — must (a) not carry the stale banner, (b) point at STEP 5.4, (c) keep the
gate verdict `hpa.enabled=false` + `replicaCount=1`, and (d) pre-stage hpa min/max at 2/10 so
closing the gate is one flag flip. Reverting any region file to the old shape goes RED here.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
HELM = ROOT / "infra/helm"
OVERLAYS = sorted(
    [*HELM.glob("values-*.yaml"), *(HELM / "regions").glob("values-*.yaml")],
    key=lambda p: str(p),
)


def _ids() -> list[str]:
    return [str(p.relative_to(HELM)) for p in OVERLAYS]


def test_the_overlay_set_includes_the_four_regions() -> None:
    names = set(_ids())
    for code in ("us", "eu", "vn", "jp"):
        assert f"regions/values-{code}.yaml" in names
    assert len(OVERLAYS) >= 9


@pytest.mark.parametrize("path", OVERLAYS, ids=_ids())
def test_no_overlay_carries_the_retired_banner(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert "HARD CONSTRAINT" not in text
    assert "in-process pub-sub bus — multi-replica" not in text


@pytest.mark.parametrize("path", OVERLAYS, ids=_ids())
def test_every_overlay_points_at_the_step_5_4_gate(path: Path) -> None:
    assert "STEP 5.4" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", OVERLAYS, ids=_ids())
def test_the_gate_verdict_and_prestaged_hpa(path: Path) -> None:
    values = yaml.safe_load(path.read_text(encoding="utf-8"))
    # Gate still open (Redis HA / TD-0344 / TD-0320): one api pod, HPA off.
    assert values["replicaCount"] == 1
    hpa = values["hpa"]
    assert hpa["enabled"] is False
    # Pre-staged at the base-chart story so the flip is ONE flag, never a 1/1 HPA.
    assert (hpa["minReplicas"], hpa["maxReplicas"]) == (2, 10)
