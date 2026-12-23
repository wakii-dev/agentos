"""Dependency pins in services/requirements.txt (donor skeleton).

Every non-floored pin stays bounded; floors carry a current lower bound.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REQS = ROOT / "services/requirements.txt"


def _spec(name: str) -> str:
    for raw in REQS.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        m = re.match(r"([A-Za-z0-9_.\-]+)(\[[^\]]*\])?\s*(.*)$", line)
        if m and m.group(1).lower().replace("_", "-") == name.lower():
            return m.group(3).replace(" ", "")
    raise AssertionError(f"{name} is not declared in services/requirements.txt")


def test_starlette_is_bounded_to_its_minor() -> None:
    assert _spec("starlette") == ">=0.37.2,<0.39"


def test_prometheus_instrumentator_is_floored_currently() -> None:
    assert _spec("prometheus-fastapi-instrumentator") == ">=7.0"


def test_psycopg_pool_is_floored() -> None:
    assert _spec("psycopg-pool") == ">=3.2"


def test_cryptography_floor_is_current() -> None:
    assert _spec("cryptography") == ">=42"
