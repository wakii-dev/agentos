"""TD-0355: the local PgBouncer image is pinned at ≥ 1.26 (track_extra_parameters reset fix)."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_pgbouncer_is_pinned_at_or_above_1_26() -> None:
    text = (ROOT / "infra/k8s/local/pgbouncer.yaml").read_text(encoding="utf-8")
    tags = re.findall(r"image:\s*edoburu/pgbouncer:v(\d+)\.(\d+)\.(\d+)-p\d+\s*$", text, re.M)
    assert len(tags) == 1, "exactly one pinned edoburu/pgbouncer:vX.Y.Z-pN image"
    assert tuple(int(x) for x in tags[0]) >= (1, 26, 0)
