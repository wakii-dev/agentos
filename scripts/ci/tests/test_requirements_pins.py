"""TD-0171 / TD-0273 / TD-0293 / TD-0525: the dependency pins in services/requirements.txt.

The verified versions are recorded next to each pin in the requirements file.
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


def test_pyyaml_is_a_direct_dependency() -> None:
    assert _spec("PyYAML") == ">=6.0.3,<7"


def test_httpx_is_bounded_to_its_minor() -> None:
    assert _spec("httpx") == ">=0.28.1,<0.29"


def test_temporalio_pinned_to_verified_release() -> None:
    assert _spec("temporalio") == "==1.36.1"


def test_cryptography_floor_is_current() -> None:
    assert _spec("cryptography") == ">=50.0.2,<51"
