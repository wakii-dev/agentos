"""A v2 worker crosses with a name the v3 REGISTRY accepts (v3 CI 2026-10-22).

The identity pass used to carry v2 display names ("Report Frt") that fail the persona
naming rule, so the registry skipped 11 migrated workers at every boot. Red when the
plan's ``display_name`` transform is removed.
"""
from __future__ import annotations

import psycopg
import pytest
from psycopg.types.json import Jsonb

from services.runtime.etl_v2 import job
from services.runtime.etl_v2.plan import spec_by_entity
from services.runtime.etl_v2.source_sample import SAMPLE
from services.runtime.etl_v2.transforms import persona_display_name
from services.runtime.workers.registry import WorkerRegistry, _validate_display_name
from services.runtime.store import Store
from services.tests.test_etl_v2_kb_port import env, source  # noqa: F401 — fixtures

_SRC_ID = next(k for k, v in spec_by_entity("workers").column_map.items() if v == "worker_id")


def _v2_worker(env, worker_id: str, name: str) -> None:
    table = spec_by_entity("workers").src_table
    row = dict(SAMPLE[table][0], **{_SRC_ID: worker_id, "display_name": name})
    with psycopg.connect(env["source"]) as conn:
        names = ", ".join(f'"{c}"' for c in row)
        conn.execute(f'INSERT INTO "{table}" ({names}) VALUES ({", ".join(["%s"] * len(row))})',
                     [Jsonb(v) if isinstance(v, (dict, list)) else v for v in row.values()])
        conn.commit()


@pytest.mark.parametrize("name", ["Report Frt", "Cong Bao Cao Noi Bo Report Frt Vn",
                                  "inside portal", "", "An An Thuế"])
def test_every_translated_name_passes_the_registry_rule(name):
    assert _validate_display_name(persona_display_name(name, {_SRC_ID: "x_y"}))


def test_a_valid_v3_name_is_kept_and_distinct_v2_names_stay_distinct():
    assert persona_display_name("An Thuế", {}) == "An Thuế"
    a = persona_display_name("He Thong Bao Cao Frt", {})
    b = persona_display_name("He Thong Bao Cao Noi Bo Report Frt Vn", {})
    assert a != b
    assert persona_display_name("AN TRÙNG TÊN", {}).lower() == "an trùng tên"


def test_migrated_workers_load_into_the_registry_without_a_skip(env, monkeypatch):
    # One word past MAX_WORDS (6 since bfed9a33, #1710), so the ETL still has to glue the rest.
    _v2_worker(env, "report_portal_x", "Report Portal X Y Z W V")
    assert job.run(groups=("identity", "recordings")).body["verdict"]["ok"]
    with psycopg.connect(env["dest"]) as conn:
        name = conn.execute("SELECT display_name FROM workers WHERE worker_id = "
                            "'report_portal_x'").fetchone()[0]
    assert name == "An Report Portal X Y Z WV"
    monkeypatch.setenv("AGENTOS_DB_URL", env["dest"])
    registry = WorkerRegistry()
    registry.set_store(Store())
    registry.load_from_db()
    assert "report_portal_x" in registry._workers, "the registry skipped a migrated worker"


def test_v2_seed_provenance_never_looks_like_a_v3_seed(env):
    """v2 rows stamped 'seed' by v2's seeder must not be claimed by v3's boot seeds."""
    table = spec_by_entity("workflows").src_table
    with psycopg.connect(env["source"]) as conn:
        conn.execute(f"UPDATE \"{table}\" SET created_by = 'seed'")
        conn.execute("UPDATE workflow_versions SET published_by = 'seed'")
        conn.commit()
    assert job.run(groups=("identity", "workflows", "recordings")).body["verdict"]["ok"]
    with psycopg.connect(env["dest"]) as conn:
        assert conn.execute("SELECT count(*) FROM workflows w JOIN etl_id_map m ON "
                            "m.entity = 'workflows' AND m.dst_id = w.id "
                            "WHERE w.created_by = 'seed'").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM workflow_versions v JOIN etl_id_map m ON "
                            "m.entity = 'workflow_versions' AND m.dst_id = v.id "
                            "WHERE v.published_by = 'seed'").fetchone()[0] == 0
