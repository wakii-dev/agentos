"""Support for the S2b tests — NO tests here (``test_s2b_*`` = the slice glob).

* :func:`object_store` — the platform object store as the in-memory S3 double of
  ``_object_store_fixture`` bound to the ONE gateway every read goes through
  (``services.infra.s3_client.get_s3_client`` + ``services.api.config.get_s3_bucket``), with
  the platform bucket named ``mock`` — the bucket the MCP mock contract writes its refs into
  (``tools/mcp_mock/fixtures/*.json``: ``minio://mock/…``). No real MinIO (rules §5: the
  real store is covered on kind).
* :func:`library_db` — PG store with the factory libraries installed the canonical way
  (seed as owner → maintainer CLI ``trial`` → publish), like ``test_s1c_data_pilot``.
* :func:`run_definition` — run a PUBLISHED workflow definition on the real in-process
  ``Executor``.
Synthetic, PII-free data only (rules §9).
"""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
DRAFTS = PACKS / "drafts"
BUCKET = "mock"
MAINTAINER = "maint.sub-s2b"
LIBRARIES = ("library-payroll", "library-ssc", "library-inside", "library-table",
             "library-text", "library-reconcile")


@pytest.fixture
def object_store(monkeypatch) -> dict[str, bytes]:
    from services.api import config
    from services.infra import s3_client
    from services.tests._object_store_fixture import InMemoryS3

    objects: dict[str, bytes] = {}
    double = InMemoryS3(objects)
    monkeypatch.setattr(s3_client, "get_s3_client", lambda: double)
    monkeypatch.setattr(config, "get_s3_bucket", lambda: BUCKET)
    return objects


def put(objects: dict[str, bytes], ref: str, body: bytes) -> None:
    """Store ``body`` under ``ref`` (``minio://<bucket>/<key>``) in the double."""
    objects[ref.split("://", 1)[1]] = body


@pytest.fixture
def library_db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod
    from services.runtime.migrations.mcp_credentials import apply_postgres as apply_cred
    from services.runtime.migrations.pack_tables import apply_postgres as apply_tables
    from services.runtime.migrations.trigger_cursor import apply_postgres as apply_cursor
    from services.runtime.skills.maintainer_cli import main as maintainer_cli
    from services.runtime.tools import mcp_policy
    from services.runtime.tools.mcp_schema_ddl import apply_to
    from services.runtime.workforce_seed import seed_worker_pack
    from services.tests._dwf_lib_support import GATEWAY_URL

    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GATEWAY_URL)
    monkeypatch.setattr(config, "get_db_url", lambda: pg_store.dsn)
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    with pg_store._conn() as conn:
        apply_to(conn)
        apply_cred(conn)
        apply_cursor(conn)
        apply_tables(conn)
    mcp_policy.invalidate_policy_cache()
    for pack_id in LIBRARIES:
        seed_worker_pack(pg_store, pack_id, owner_sub=MAINTAINER)
        assert maintainer_cli(["trial", "--pack", pack_id, "--maintainer-sub",
                               MAINTAINER]) == 0
        seed_worker_pack(pg_store, pack_id, maintainer_sub=MAINTAINER)
    return pg_store


def draft_workflow(stem: str, wf_id: str, steps: dict[str, dict], inputs: list[dict],
                   owner: str = "hr.lead") -> dict:
    """The CHECKED-IN generated draft ``stem`` reduced to workflow ``wf_id`` and the listed
    generated steps, each completed with what an author fills (``params`` / extra
    ``inputs``) — the structure (ids, order, generated bindings) stays the generator's."""
    pack = json.loads((DRAFTS / f"{stem}.json").read_text(encoding="utf-8"))
    wf = copy.deepcopy(next(w for w in pack["workflows"] if w["id"] == wf_id))
    by_id = {s["id"]: s for s in wf["definition"]["steps"]}
    kept, prev = [], None
    for sid, authored in steps.items():
        step = copy.deepcopy(by_id[sid])
        step["depends_on"] = [prev] if prev else []
        step["params"] = authored.get("params", step.get("params") or {})
        step["inputs"] = {**(step.get("inputs") or {}), **(authored.get("inputs") or {})}
        if not step["inputs"]:
            step.pop("inputs")
        kept.append(step)
        prev = sid
    wf["definition"]["steps"] = kept
    wf["definition"]["inputs"] = inputs
    wf["data_purpose"] = "Kiểm thử tổng hợp (dữ liệu mẫu, không có dữ liệu thật)."
    pack.update(workflows=[wf], intent_labels=[], requested_by="KhoiPD@fpt.com")
    pack["worker"]["owner_sub"] = owner
    pack.pop("_comment", None)
    return pack


def run_definition(db, tmp_path, wf_id: str, inputs: dict, tenant: str):
    from services.runtime.dsl import parse_workflow
    from services.runtime.executor import Executor

    with db._conn() as conn:
        row = db._fetchone(conn, "SELECT v.definition_json FROM workflows w JOIN "
                                 "workflow_versions v ON v.id = w.current_version_id "
                                 "WHERE w.id = %s", (wf_id,))
    definition = row["definition_json"]
    definition = json.loads(definition) if isinstance(definition, str) else definition
    wf = parse_workflow({"name": wf_id, **definition, "id": wf_id})
    run_id = asyncio.run(Executor(db, tmp_path).run_sync(wf, {"chain": tenant, **inputs}))
    steps = {s["step_id"]: s for s in db.list_steps(run_id)}
    return db.get_run(run_id), steps


def outputs(step: dict) -> dict:
    out = step.get("outputs") or step.get("outputs_json") or {}
    out = json.loads(out) if isinstance(out, str) else out
    return {k: (v["records"] if isinstance(v, dict) and "records" in v and "__kind__" in v
                else v) for k, v in out.items()}
