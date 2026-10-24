"""TD-1209 — the dry run sees EVERY v3 unique index, not only the plan's natural keys.

v3 CI 2026-10-22: dry run PASS, write pass dead on ``uq_workers_display_name_ci`` (since OQ-1b
``uq_workers_tenant_display_name_ci``; an expression + partial index the plan never declared). Red when
``engine`` stops calling ``unique_guard.guard_unique_indexes``.
"""
from __future__ import annotations

import psycopg
import pytest
from psycopg.types.json import Jsonb

from services.runtime.etl_v2 import job
from services.runtime.etl_v2.ownership import IdCollisionError
from services.runtime.etl_v2.plan import spec_by_entity
from services.runtime.etl_v2.source_sample import SAMPLE
from services.runtime.etl_v2.spec import DEFAULT_TENANT
from services.runtime.etl_v2.unique_guard import unique_indexes
from services.tests.test_etl_v2_kb_port import env, source  # noqa: F401 — fixtures

_GROUPS = ("identity", "workflows", "recordings")
_WORKER_SRC_ID = next(k for k, v in spec_by_entity("workers").column_map.items()
                      if v == "worker_id")


def _v3_worker_with_name(env, worker_id: str, name: str) -> None:
    # Persona names are unique per tenant (OQ-1b), so the v3 row sits in the tenant the
    # ETL homes an unused v2 worker in (head office, ``tenant_from_usage``, TD-1202).
    with psycopg.connect(env["dest"]) as conn:
        conn.execute("INSERT INTO workers (worker_id, tenant_id, display_name) "
                      "VALUES (%s, %s, %s)", (worker_id, DEFAULT_TENANT, name))
        conn.commit()


def _v2_worker(env, worker_id: str, name: str) -> None:
    table = spec_by_entity("workers").src_table
    row = dict(SAMPLE[table][0], **{_WORKER_SRC_ID: worker_id, "display_name": name})
    with psycopg.connect(env["source"]) as conn:
        names = ", ".join(f'"{c}"' for c in row)
        conn.execute(f'INSERT INTO "{table}" ({names}) VALUES ({", ".join(["%s"] * len(row))})',
                     [Jsonb(v) if isinstance(v, (dict, list)) else v for v in row.values()])
        conn.commit()


def test_index_introspection_sees_expression_and_partial_indexes(env):
    with psycopg.connect(env["dest"]) as conn:
        found = {name: (keys, pred) for name, keys, pred in unique_indexes(conn, "workers")}
    # OQ-1b: persona names are unique per tenant (was the global uq_workers_display_name_ci)
    keys, pred = found["uq_workers_tenant_display_name_ci"]
    assert len(keys) == 2 and keys[0] == "tenant_id"
    assert keys[1].startswith("lower(display_name") and pred


def test_dry_run_fails_on_an_undeclared_unique_index_and_writes_nothing(env):
    # Both names are valid v3 personas (the identity pass keeps a valid name as is), so
    # they collide on lower(display_name) — the index the plan never declares.
    _v3_worker_with_name(env, "v3-native", "An Trùng Tên")
    _v2_worker(env, "v2-other", "AN TRÙNG TÊN")  # same name, case-folded
    with pytest.raises(IdCollisionError, match="uq_workers_tenant_display_name_ci"):
        job.run(groups=_GROUPS, dry_run=True)
    with psycopg.connect(env["dest"]) as conn:
        assert conn.execute("SELECT count(*) FROM workers WHERE worker_id = 'v2-other'"
                            ).fetchone()[0] == 0
        assert conn.execute("SELECT to_regclass('_etl_unique_probe')").fetchone()[0] is None


def test_write_pass_stops_before_the_database_does(env):
    _v3_worker_with_name(env, "v3-native", "An Trùng Tên")
    _v2_worker(env, "v2-other", "An Trùng Tên")
    with pytest.raises(IdCollisionError, match="uq_workers_tenant_display_name_ci"):
        job.run(groups=_GROUPS)
