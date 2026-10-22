"""TD-1206 — v2 workflows cross ONLY through the shared v2_import converter.

Private writable source per test (fixtures of ``test_etl_v2_kb_port``). Red when the
plan's ``transforms`` / ``where`` scope is removed, or when the scope fails open.
"""
from __future__ import annotations

import datetime as _dt
import json

import psycopg
import pytest

from services.runtime.etl_v2 import job
from services.runtime.etl_v2.plan import spec_by_entity
from services.runtime.etl_v2.reconcile import reconcile_entity
from services.runtime.etl_v2.source_sample import SAMPLE
from services.runtime.etl_v2.workflow_scope import ScopeUnboundError
from services.runtime.workforce_seed import v2_import as v2
from services.tests.test_etl_v2_kb_port import env, source  # noqa: F401 — fixtures

_GROUPS = ("identity", "workflows", "recordings", "runs")


def _src_exec(env, sql: str, params=()) -> None:
    with psycopg.connect(env["source"]) as conn:
        conn.execute(sql, params)
        conn.commit()


def test_workflows_cross_only_through_the_v2_import_converter(env):
    _src_exec(env, "INSERT INTO workflows (id, name, domain, status, tenant_id, "
              "definition_json) VALUES ('wf-bad', 'Không chạy được', 'finance', 'active', "
              "'fptshop', %s)",
              (json.dumps({"steps": [{"id": "x", "activity": "no_such_activity"}]}),))
    body = job.run(groups=_GROUPS).body
    with psycopg.connect(env["dest"]) as conn:
        stored = conn.execute("SELECT definition_json FROM workflows WHERE id = 'wf-2'"
                              ).fetchone()[0]
        assert conn.execute("SELECT count(*) FROM workflows WHERE id = 'wf-bad'"
                            ).fetchone()[0] == 0, "a rejected workflow must not land"
    row = next(w for w in SAMPLE["workflows"] if w["id"] == "wf-2")
    outcome = next(o for o in v2.classify_workflows([row]) if o.workflow_id == "wf-2")
    assert stored == outcome.pack["workflow"]["definition"]
    legacy_key = next(iter(row["definition_json"]["steps"][1]["config"]))  # v2 spec key
    assert "skill_spec" in json.dumps(stored) and legacy_key not in json.dumps(stored)
    assert body["workflow_scope"]["dropped"]["wf-bad"]["status"] == "rejected"


def test_a_taken_version_label_is_appended_not_overwritten(env):
    version = next(v for v in SAMPLE["workflow_versions"] if v["workflow_id"] == "wf-1")
    with psycopg.connect(env["dest"]) as conn:  # v3 already published that label
        conn.execute("INSERT INTO workflows (id, name, tenant_id, definition_json) "
                     "VALUES ('wf-1', 'seed', 'fptshop', '{}') ON CONFLICT DO NOTHING")
        conn.execute("INSERT INTO workflow_versions (id, workflow_id, version, "
                      "definition_json, tenant_id) VALUES ('v3-seed', 'wf-1', %s, "
                      "'{\"steps\": []}', 'fptshop')", (version["version"],))
        conn.commit()
    body = job.run(groups=_GROUPS).body
    new = body["workflow_scope"]["renumbered_versions"][version["id"]]
    assert new == v2.next_patch([version["version"]])
    with psycopg.connect(env["dest"]) as conn:
        assert conn.execute("SELECT version FROM workflow_versions WHERE id = 'v3-seed'"
                            ).fetchone()[0] == version["version"], "v3's version overwritten"
        assert conn.execute("SELECT version FROM workflow_versions WHERE id = %s",
                            (version["id"],)).fetchone()[0] == new
    assert job.run(groups=_GROUPS).body["verdict"]["ok"]  # idempotent: same label again


def test_a_scoped_entity_fails_loud_without_the_scope(env):
    now = _dt.datetime.now(_dt.timezone.utc)
    with psycopg.connect(env["source"]) as src, psycopg.connect(env["dest"]) as dst:
        with pytest.raises(ScopeUnboundError):
            reconcile_entity(src, dst, spec_by_entity("workflows"),
                             cutoff=now - _dt.timedelta(days=90), now=now)
