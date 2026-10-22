"""TD-1202 (B 2026-10-22) — home tenant of v2 rows that carry no tenant.

workers/skills take the tenant of the v2 workflows that use them; unused → head
office ``frt``; used by several tenants → ``frt`` AND named in the report. Same
private writable source fixture as ``test_etl_v2_kb_port`` (the source is changed).
Each test is red when ``EntitySpec.tenant_from_usage`` is removed from the plan.
"""
from __future__ import annotations

import json

import psycopg
from psycopg.types.json import Jsonb

from services.runtime.etl_v2 import job
from services.runtime.etl_v2.plan import spec_by_entity
from services.runtime.etl_v2.source_sample import SAMPLE
from services.tests.test_etl_v2_kb_port import env, source  # noqa: F401 — fixtures

_GROUPS = ("identity", "workflows", "recordings")
#: v2 vocabulary reaches this file only through the plan and the sample (T-20 gate).
_WORKER_SRC_ID = next(k for k, v in spec_by_entity("workers").column_map.items()
                      if v == "worker_id")
#: the sample workflow whose definition uses wk-2 (source_sample.py)
_USING_WORKFLOW = next(w for w in SAMPLE["workflows"] if '"wk-2"' in json.dumps(
    w["definition_json"]))


def _definition_using(worker: str) -> dict:
    return json.loads(json.dumps(_USING_WORKFLOW["definition_json"]).replace('"wk-2"',
                                                                              f'"{worker}"'))


def _add_unused_worker(env, worker: str) -> None:
    """A v2 worker no workflow mentions — its home is the head office."""
    table = spec_by_entity("workers").src_table
    row = dict(SAMPLE[table][0], **{_WORKER_SRC_ID: worker, "display_name": f"Rảnh {worker}"})
    with psycopg.connect(env["source"]) as conn:
        names = ", ".join(f'"{c}"' for c in row)
        conn.execute(f'INSERT INTO "{table}" ({names}) VALUES ({", ".join(["%s"] * len(row))})',
                     [Jsonb(v) if isinstance(v, (dict, list)) else v for v in row.values()])
        conn.commit()


def _add_workflow(env, wf_id: str, tenant: str, worker: str) -> None:
    """A v2 workflow of ``tenant`` whose definition uses ``worker``."""
    row = dict(SAMPLE["workflows"][0], id=wf_id, name=wf_id, tenant_id=tenant,
               definition_json=_definition_using(worker))
    table = spec_by_entity("workflows").src_table
    with psycopg.connect(env["source"]) as conn:
        names = ", ".join(f'"{c}"' for c in row)
        marks = ", ".join(["%s"] * len(row))
        conn.execute(f'INSERT INTO "{table}" ({names}) VALUES ({marks})',
                     [Jsonb(v) if isinstance(v, (dict, list)) else v for v in row.values()])
        conn.commit()


def _tenants(env, table: str, key: str) -> dict[str, str]:
    with psycopg.connect(env["dest"]) as conn:
        return dict(conn.execute(
            f"SELECT {key}, tenant_id FROM {table} WHERE {key} IN ('wk-1', 'wk-2', 'wk-free')"
        ).fetchall())


def test_worker_and_skill_take_the_tenant_of_the_workflows_that_use_them(env):
    _add_unused_worker(env, "wk-free")
    body = job.run(groups=_GROUPS).body
    assert _tenants(env, "workers", "worker_id") == {
        "wk-1": "fptshop", "wk-2": "fptshop", "wk-free": "frt"}
    assert _tenants(env, "skills", "id") == {"wk-1": "fptshop", "wk-2": "fptshop"}
    homes = body["tenant_homes"]["entities"]["workers"]
    assert (homes["from_usage"], homes["head_office_unused"], homes["ambiguous"]) == (2, 1, {})


def test_used_by_several_tenants_goes_to_head_office_and_is_named(env):
    _add_workflow(env, "wf-lc", "long_chau", "wk-2")
    outcome = job.run(groups=_GROUPS)
    assert _tenants(env, "workers", "worker_id")["wk-2"] == "frt"
    homes = outcome.body["tenant_homes"]["entities"]
    assert homes["workers"]["ambiguous"] == {"wk-2": ["fptshop", "long_chau"]}
    assert homes["skills"]["ambiguous"] == {"wk-2": ["fptshop", "long_chau"]}
    md = open(outcome.markdown_path, encoding="utf-8").read()
    assert "workers `wk-2` is used by `fptshop, long_chau` → `frt`" in md


def test_legacy_ho_spelling_is_the_same_head_office_not_a_second_tenant(env):
    _add_unused_worker(env, "wk-free")
    _add_workflow(env, "wf-ho", "ho", "wk-free")
    _add_workflow(env, "wf-frt", "frt", "wk-free")
    body = job.run(groups=_GROUPS).body
    assert _tenants(env, "workers", "worker_id")["wk-free"] == "frt"
    assert body["tenant_homes"]["entities"]["workers"]["ambiguous"] == {}
    with psycopg.connect(env["dest"]) as conn:
        assert conn.execute("SELECT count(*) FROM workflows WHERE tenant_id = 'ho'"
                            ).fetchone()[0] == 0


def test_a_worker_id_v3_renamed_lands_on_the_v3_row_not_a_duplicate(env):
    """v3 renamed two built-in worker ids (naming-map enum_values). Without the map the
    v2 row arrives as a second worker with the same display name and the write pass
    dies on uq_workers_display_name_ci (v3 CI 2026-10-22)."""
    from services.runtime.etl_v2.naming import value_map

    old, new = sorted(value_map("workers", "worker_id").items())[0]
    row = dict(SAMPLE[spec_by_entity("workers").src_table][0],
               **{_WORKER_SRC_ID: old, "display_name": "Tên Trùng ETL"})
    table = spec_by_entity("workers").src_table
    with psycopg.connect(env["source"]) as conn:
        names = ", ".join(f'"{c}"' for c in row)
        conn.execute(f'INSERT INTO "{table}" ({names}) VALUES ({", ".join(["%s"] * len(row))})',
                     [Jsonb(v) if isinstance(v, (dict, list)) else v for v in row.values()])
        conn.commit()
    with psycopg.connect(env["dest"]) as conn:
        conn.execute("INSERT INTO workers (worker_id, tenant_id, display_name) "
                     "VALUES (%s, 'fptshop', 'Tên Trùng ETL') ON CONFLICT (worker_id) DO UPDATE "
                     "SET display_name = EXCLUDED.display_name", (new,))
        conn.commit()
    assert job.run(groups=_GROUPS).body["verdict"]["ok"]
    with psycopg.connect(env["dest"]) as conn:
        assert conn.execute("SELECT count(*) FROM workers WHERE worker_id = %s",
                            (old,)).fetchone()[0] == 0
        assert conn.execute("SELECT dst_id FROM etl_id_map WHERE entity = 'workers' "
                            "AND src_id = %s", (old,)).fetchone() == (new,)
