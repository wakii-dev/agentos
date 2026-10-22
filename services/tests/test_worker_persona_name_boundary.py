"""``workers.display_name`` — the writer and the registry reader share ONE rule.

v3 CI 2026-10-22: ``POST /workers`` stored "[DIEP TEST] An Sắp ca nhân viên không gán
chức danh" (and two more), which the registry reader then SKIPPED at every boot. Each
writer path below is RED when it stops going through ``workers.persona_name``; the
repair migration is RED when removed / non-idempotent / lossy.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from services.runtime.migrations import worker_persona_name_repair as repair
from services.runtime.workers import org_seed, roster_store
from services.runtime.workers.persona_name import (
    PersonaNameError,
    is_valid_persona_name,
    normalise_persona_name,
    validate_persona_name,
)
from services.runtime.workers.registry import Worker, WorkerRegistry

_CI_NAMES = ("[DIEP TEST] An Sắp ca nhân viên không gán chức danh",
             "[DIEP TEST] An Sắp ca có gán chức danh", "nhân viên thử")


# ── the rule ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", _CI_NAMES + ("Report 2024", "An", "  ", "An Bao"))
def test_the_reader_refuses_what_the_rule_refuses(name):
    assert not is_valid_persona_name(name.strip())
    with pytest.raises(ValueError):
        Worker(worker_id="w", display_name=name.strip() or "x")


@pytest.mark.parametrize("name", _CI_NAMES + ("Report 2024", "x" * 200))
def test_normalised_names_pass_the_reader_and_are_deterministic(name):
    out = normalise_persona_name(name, fallback="wk_850e9f9c291b")
    assert Worker(worker_id="w", display_name=out).display_name == out
    assert out == normalise_persona_name(name, fallback="wk_850e9f9c291b")
    assert len(out) <= 128


def test_a_valid_name_is_never_rewritten_and_a_banned_one_fails_loud():
    assert normalise_persona_name("An Sắp Ca") == "An Sắp Ca"
    with pytest.raises(PersonaNameError):
        normalise_persona_name("Bao")  # → "An Bao", banned by naming review


# ── writers: roster store + route ───────────────────────────────────────────

@pytest.fixture
def client(pg_store):
    from fastapi.testclient import TestClient

    from services.api.auth import make_dev_token

    org_seed.seed_organisation(pg_store)
    with patch("services.api.app._store", pg_store):
        from services.api.app import app

        yield (TestClient(app, raise_server_exceptions=False),
               {"Authorization": f"Bearer {make_dev_token('finance.lead')}"}, pg_store)


def _registry(store) -> WorkerRegistry:
    reg = WorkerRegistry()
    reg.set_store(store)
    reg.load_from_db()
    return reg


def test_post_workers_refuses_a_name_the_registry_would_skip(client):
    c, headers, _ = client
    r = c.post("/workers", json={"display_name": _CI_NAMES[0]}, headers=headers)
    assert r.status_code == 422, r.text
    assert "WORKER_INVALID" in r.text and "persona naming rule" in r.text


def test_patch_workers_refuses_a_name_the_registry_would_skip(client):
    c, headers, _ = client
    wid = c.post("/workers", json={"display_name": "An Sắp Ca"}, headers=headers).json()
    r = c.patch(f"/workers/{wid['worker_id']}", json={"display_name": _CI_NAMES[1]},
                headers=headers)
    assert r.status_code == 422, r.text


def test_every_name_the_roster_writer_accepts_the_reader_loads(client):
    c, headers, store = client
    r = c.post("/workers", json={"display_name": "  An Sắp Ca Nhânviên  "}, headers=headers)
    assert r.status_code == 201, r.text
    wid = r.json()["worker_id"]
    loaded = _registry(store).lookup(wid)
    assert loaded is not None and loaded.display_name == "An Sắp Ca Nhânviên"


def test_roster_store_writer_raises_the_named_validation_error(pg_store):
    org_seed.seed_organisation(pg_store)
    with pytest.raises(roster_store.RosterValidationError, match="persona naming rule"):
        roster_store.create_worker(pg_store, tenant_id="fptshop", owner_sub="u",
                                   display_name=_CI_NAMES[2])


# ── repair migration ────────────────────────────────────────────────────────

def _insert(store, wid: str, name: str, config: str = "{}") -> None:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workers (worker_id, display_name, status, owner_role, "
                       "tenant_id, config_json) VALUES (%s, %s, 'active', '', 'fptshop', "
                       "%s::jsonb)", (wid, name, config))


def _row(store, wid: str) -> dict:
    with store._conn() as c:
        return dict(store._fetchone(
            c, "SELECT display_name, config_json FROM workers WHERE worker_id = %s", (wid,)))


def test_repair_migration_makes_every_skipped_row_load_and_keeps_the_original(pg_store):
    for i, name in enumerate(_CI_NAMES):
        _insert(pg_store, f"wk_ci_{i}", name, '{"keep": 1}')
    # A collision: another worker already holds the normalised name.
    _insert(pg_store, "wk_holder", repair.repaired_name("ca thử", "wk_clash"))
    _insert(pg_store, "wk_clash", "ca thử")
    _insert(pg_store, "wk_banned", "Bao")
    _insert(pg_store, "wk_ok", "An Hợp Lệ")
    _insert(pg_store, "wk_blank", "")

    with pg_store._conn() as c:
        assert repair.apply_postgres(c) == len(_CI_NAMES) + 2
    with pg_store._conn() as c:
        assert repair.apply_postgres(c) == 0  # idempotent

    loaded = {w.worker_id for w in _registry(pg_store).list_all()}
    for wid in [f"wk_ci_{i}" for i in range(len(_CI_NAMES))] + ["wk_clash", "wk_banned"]:
        assert wid in loaded, f"{wid} still skipped by the registry"
        assert validate_persona_name(_row(pg_store, wid)["display_name"])
    first = _row(pg_store, "wk_ci_0")
    assert first["config_json"]["persona_name_repair"]["from"] == _CI_NAMES[0]
    assert first["config_json"]["keep"] == 1
    assert _row(pg_store, "wk_clash")["display_name"] != _row(pg_store, "wk_holder")[
        "display_name"]
    assert _row(pg_store, "wk_ok") == {"display_name": "An Hợp Lệ", "config_json": {}}
    assert _row(pg_store, "wk_blank")["display_name"] == ""


def test_repair_migration_is_registered_after_the_worker_seeds():
    import inspect

    from services.runtime import migrations

    src = inspect.getsource(migrations._apply_all)
    assert src.index("_apply_worker_persona_name_repair(conn)") > src.index(
        "_apply_tenant_id_not_blank_postgres(conn)")
