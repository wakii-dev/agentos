"""TD-0412 / TD-0420: no dead references to the deleted v1 FE tree (services/ui).

`services/ui` was removed with TD-0407; `services/ui-v2` is the only FE tree. The
leftovers below pointed at it (and ui-nginx.conf still proxied to v2 coordinates).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
V1 = re.compile(r"services/ui(?![-\w])")


def test_gitignore_has_no_v1_fe_rules() -> None:
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert [ln for ln in lines if V1.search(ln)] == []


def test_naming_map_has_no_v1_fe_glob() -> None:
    blob = json.dumps(json.loads((ROOT / "contracts/naming-map.json").read_text(encoding="utf-8")))
    assert not V1.search(blob)


def test_orphan_v1_files_are_gone() -> None:
    assert not (ROOT / "infra/docker/ui-nginx.conf").exists()
    assert not (ROOT / "scripts/check-prototype-coverage.mjs").exists()
