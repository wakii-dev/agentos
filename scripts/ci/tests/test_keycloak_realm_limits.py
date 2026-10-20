"""TD-0231: every client `description` in every realm JSON under infra/ fits Keycloak's
CLIENT.DESCRIPTION varchar(255) — a longer one crashes the realm import (`value too long`)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
LIMIT = 255


def _realm_files() -> list[Path]:
    out = []
    for p in sorted((ROOT / "infra").rglob("*.json")):
        if "node_modules" in p.parts or "grafana" in p.parts:
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and isinstance(data.get("clients"), list):
            out.append(p)
    return out


REALMS = _realm_files()


def test_the_realm_files_are_found() -> None:
    names = {p.name for p in REALMS}
    assert {"agentos-realm.template.json", "realm-export.json"} <= names


@pytest.mark.parametrize("path", REALMS, ids=[str(p.relative_to(ROOT)) for p in REALMS])
def test_every_client_description_fits_varchar_255(path: Path) -> None:
    clients = json.loads(path.read_text(encoding="utf-8"))["clients"]
    too_long = {
        c.get("clientId"): len(c["description"])
        for c in clients
        if isinstance(c.get("description"), str) and len(c["description"]) > LIMIT
    }
    assert not too_long, too_long
