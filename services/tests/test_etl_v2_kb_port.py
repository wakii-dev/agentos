"""kb-v2-port T-9 — ETL hardening (R-25…R-29) against real PostgreSQL.

Same fixture shape as ``test_etl_v2_migration.py`` (destination = the migrated v3
``pg_store`` clone; source = the declared v2 shape at ``a51e47ba`` + the synthetic
sample), except that every test here gets its OWN source database: several of them
change the source (add a column, drop a row), which the shared read-only one forbids.

Each test names the requirement it pins; each is red when its mechanism is removed.
Only synthetic data; table/column names reach this file through the plan or the
sample dict, keeping it free of v2 vocabulary (T-20 legacy-name gate).
"""
from __future__ import annotations

import re
import uuid

import psycopg
import pytest
from psycopg.types.json import Jsonb

from services.runtime.etl_v2 import job
from services.runtime.etl_v2 import objects as objects_mod
from services.runtime.etl_v2.config import SourceObjectStore
from services.runtime.etl_v2.coverage import CoverageError
from services.runtime.etl_v2.plan import PLAN, spec_by_entity
from services.runtime.etl_v2.source_sample import SAMPLE
from services.runtime.etl_v2.source_schema import apply_minimal_ddl
from services.runtime.etl_v2.tenant_gate import TenantGateError
from services.runtime.etl_v2.spec import translate_object_key

_DB_IN_DSN = re.compile(r"/[^/?]+(\?|$)")
_STORE = SourceObjectStore(endpoint="http://object-store.test", access_key="k",
                           secret_key="s", bucket="legacy", region="us-east-1")


def _swap_db(dsn: str, database: str) -> str:
    return _DB_IN_DSN.sub("/" + database + r"\1", dsn)


@pytest.fixture
def source(_pg_template):
    """A private, writable v2-shaped source database seeded with the sample."""
    admin, _template = _pg_template
    name = f"agentos_etl_kbsrc_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{name}"')
    dsn = _swap_db(admin, name)
    try:
        with psycopg.connect(dsn) as conn:
            apply_minimal_ddl(conn)
            for table, rows in SAMPLE.items():
                for row in rows:
                    names = ", ".join(f'"{c}"' for c in row)
                    marks = ", ".join(["%s"] * len(row))
                    conn.execute(
                        f'INSERT INTO "{table}" ({names}) VALUES ({marks})',
                        [Jsonb(v) if isinstance(v, (dict, list)) else v for v in row.values()],
                    )
            conn.commit()
        yield dsn
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                      "WHERE datname = %s AND pid <> pg_backend_pid()", (name,))
            c.execute(f'DROP DATABASE IF EXISTS "{name}"')


@pytest.fixture
def env(monkeypatch, tmp_path, source, pg_store):
    monkeypatch.setenv("AGENTOS_ETL_SOURCE_DB_URL", source)
    monkeypatch.setenv("AGENTOS_DB_URL", pg_store.dsn)
    monkeypatch.setenv("AGENTOS_ETL_REPORT_DIR", str(tmp_path / "reports"))
    monkeypatch.delenv("AGENTOS_ETL_SOURCE_S3_ENDPOINT", raising=False)
    monkeypatch.delenv("AGENTOS_ETL_RUN_WINDOW_DAYS", raising=False)
    monkeypatch.setattr(
        "services.runtime.etl_v2.tenant_gate.keycloak_chain_exists", lambda tenant: True
    )
    return {"source": source, "dest": pg_store.dsn}


def _src(env):
    return psycopg.connect(env["source"])


def _dst(env):
    return psycopg.connect(env["dest"])


def _one(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()


def _kb_counts(env) -> dict[str, int]:
    with _dst(env) as conn:
        return {s.dst_table: _one(conn, f'SELECT count(*) FROM "{s.dst_table}"')[0]
                for s in PLAN if s.group == "knowledge"}


def _recon(body, entity):
    return next(r for r in body["reconciliation"] if r["entity"] == entity)


def _dst_id(env, entity, src_id):
    """The v3 id a v2 row became (T-9b: ids go through etl_id_map, never carried)."""
    with _dst(env) as conn:
        row = _one(conn, "SELECT dst_id FROM etl_id_map WHERE entity = %s AND src_id = %s",
                   (entity, str(src_id)))
    assert row, f"{entity} v2 id {src_id} was not mapped"
    return int(row[0]) if row[0].lstrip("-").isdigit() else row[0]


# ── R-25: no silent drops ────────────────────────────────────────────────────


def test_unmapped_source_column_aborts_before_writing(env):
    before = _kb_counts(env)
    table = spec_by_entity("kb_document").src_table
    with _src(env) as conn:
        conn.execute(f'ALTER TABLE "{table}" ADD COLUMN surprise_flag BOOLEAN')
        conn.commit()
    with pytest.raises(CoverageError) as exc:
        job.run(dry_run=True)
    assert f"'{table}'" in str(exc.value) and "surprise_flag" in str(exc.value)
    with pytest.raises(CoverageError):
        job.run()
    assert _kb_counts(env) == before, "a refused pass wrote rows"


def test_unplanned_kb_table_aborts_before_writing(env):
    with _src(env) as conn:
        conn.execute("CREATE TABLE kb_surprise (id BIGINT PRIMARY KEY)")
        conn.commit()
    with pytest.raises(CoverageError, match="kb_surprise"):
        job.run(groups=("knowledge",))


def test_v2_tenant_parent_column_is_explained_and_never_reparents_v3(env):
    """v2 CI gained ``tenants.parent_slug`` (its own ADR-0074 port). R-25 must not stop
    the identity pass on it, and the pass must not re-parent v3's own hierarchy (v3
    seeds and owns it; an admin's v3 decision must not be overwritten)."""
    table = spec_by_entity("tenants").src_table
    with _src(env) as conn:
        conn.execute(f'ALTER TABLE "{table}" ADD COLUMN parent_slug TEXT')
        conn.execute(f"UPDATE \"{table}\" SET parent_slug = 'frt' WHERE slug = 'fptshop'")
        conn.commit()
    with _dst(env) as conn:
        before = _one(conn, "SELECT parent_slug FROM tenants WHERE slug = 'fptshop'")
    # identity alone: the columns of the shared v2 table that the recordings group
    # moves are not "silently dropped" (TD-1203)
    body = job.run(groups=("identity",)).body
    assert "TD-0455" in body["coverage"]["dropped_columns"][f"{table}.parent_slug"]
    with _dst(env) as conn:
        after = _one(conn, "SELECT parent_slug FROM tenants WHERE slug = 'fptshop'")
    assert after == before, "the ETL re-parented a v3 tenant"


def test_report_lists_what_is_dropped_and_not_migrated(env):
    body = job.run().body
    cov = body["coverage"]
    assert cov["dropped_columns"]["kb_chunk.tsv"].startswith("GENERATED")
    assert "kb_shorthand.group_id" in cov["dropped_columns"]
    assert cov["not_migrated"]["kb_ingest_job"]["source_rows"] == 1
    assert "Not moved, by decision" in open(job.run(dry_run=True).markdown_path).read()


# ── R-26 / R-28: the new entities and the carried vectors ────────────────────


def test_new_entities_vectors_and_windows_land(env):
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    with _dst(env) as conn, _src(env) as src:
        for table in ("kb_chunk", "kb_faq", "kb_faq_variant"):
            want = src.execute(f'SELECT id, embedding::text FROM "{table}" ORDER BY id').fetchall()
            for src_id, vector in want:
                got = _one(conn, f'SELECT embedding::text FROM "{table}" WHERE id = %s',
                           (_dst_id(env, table, src_id),))
                assert got == (vector,) and vector, table
        assert _one(conn, "SELECT count(*) FROM kb_message WHERE conversation_id = 'conv-old'")[0] == 0
        # the v2 platform default is not adopted: v3 keeps its seeded '*' row (plus its
        # own per-surface seed rows, e.g. external_publish — none comes from v2)
        assert _one(conn, "SELECT count(*) FROM guard_policy "
                          "WHERE tenant_id IS NULL AND surface = '*'")[0] == 1
        assert _one(conn, "SELECT count(*) FROM guard_policy "
                          "WHERE tenant_id IS NULL AND updated_by <> 'seed'")[0] == 0
        assert _one(conn, "SELECT tenant_id FROM kb_shorthand WHERE term = 'np-etl'")[0] == "frt"
    adopted = {e["entity"]: e["adopted_v3_rows"] for e in body["entities"]}
    assert adopted["kb_category"] == 1 and adopted["kb_approval_stage"] == 1


def test_a_v2_chain_stage_lands_in_the_two_level_chain(env):
    """kb-doc-faq-lifecycle D-3: v2's active ``draft-review`` (hr.operator, ord 10) is Cấp 1
    ``author-review`` (kb.author) in v3 — the ETL never revives the retired 3-step chain,
    and the FAQ waiting there waits at Cấp 1 (red without the ``kb_stage_*`` transforms)."""
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    with _dst(env) as conn:
        stage = _one(conn, "SELECT stage_key, role, status FROM kb_approval_stage WHERE id = %s",
                     (_dst_id(env, "kb_approval_stage", 1),))
        assert stage == ("author-review", "kb.author", "active")
        assert _one(conn, "SELECT count(*) FROM kb_approval_stage WHERE tenant_id IS NULL "
                          "AND category_id IS NULL AND status = 'active' "
                          "AND stage_key = 'draft-review'")[0] == 0
        faq_stage = _one(conn, "SELECT s.stage_key FROM kb_faq f JOIN kb_approval_stage s "
                               "ON s.id = f.approval_stage_id WHERE f.id = %s",
                         (_dst_id(env, "kb_faq", 41),))
        assert faq_stage == ("author-review",)


def test_rows_leaving_the_window_are_not_a_mismatch(env):
    job.run()
    body = job.run(window_days=1).body  # conv-in / guard event / shift now out of window
    assert body["verdict"]["ok"], body["verdict"]
    assert _recon(body, "kb_message")["out_of_window"] == 2
    assert _recon(body, "kb_message")["missing_at_source"] == 0


# ── R-27: KB files ───────────────────────────────────────────────────────────


class _Store:
    def __init__(self, objects=None, etag=None, corrupt=False):
        self.objects, self.meta = dict(objects or {}), {}
        self.etag, self.corrupt, self.puts = etag, corrupt, 0

    def head_object(self, Bucket, Key):  # noqa: N803 — boto3 kwarg names
        if Key not in self.objects:
            raise KeyError(Key)
        head = {"ContentLength": len(self.objects[Key]), "Metadata": self.meta.get(Key, {})}
        if self.etag:
            head["ETag"] = self.etag
        return head

    def get_object(self, Bucket, Key):  # noqa: N803
        data = self.objects[Key]
        return {"Body": type("B", (), {"read": lambda _self: data})()}

    def put_object(self, Bucket, Key, Body, Metadata=None):  # noqa: N803
        self.objects[Key] = Body[:-1] + b"X" if self.corrupt else Body
        self.meta[Key] = dict(Metadata or {})
        self.puts += 1


def _copy(env, source, dest):
    refs = objects_mod.object_refs([spec_by_entity("kb_document")])
    with _src(env) as src, _dst(env) as dst:
        return objects_mod.copy_objects(src, dst, _STORE, refs,
                                        source_client=source, dest_client=dest)


def test_kb_files_copy_to_the_translated_key_verified_and_once(env, monkeypatch):
    job.run()
    monkeypatch.setenv("AGENTOS_S3_BUCKET", "agentos-v3")
    key = next(r["object_key"] for r in SAMPLE["kb_document"])
    source, dest = _Store({key: b"pdf-bytes"}, etag='"e1"'), _Store()
    first = _copy(env, source, dest)
    assert (first.status, first.copied) == ("ok", 1)
    translated = translate_object_key(key, 1)
    assert translated != key and "/frt/" in translated  # legacy 'ho' segment folded
    assert set(dest.objects) == {translated}
    with _dst(env) as conn:  # the row points where the bytes went
        doc = _dst_id(env, "kb_document", 11)
        assert _one(conn, "SELECT object_key FROM kb_document WHERE id = %s", (doc,))[0] == translated
    assert _copy(env, source, dest).already_present == 1 and dest.puts == 1
    source.etag = '"e2"'  # the v2 object changed ⇒ copied again
    assert _copy(env, source, dest).copied == 1


def test_a_corrupted_upload_fails_the_copy(env, monkeypatch):
    job.run()
    monkeypatch.setenv("AGENTOS_S3_BUCKET", "agentos-v3")
    key = next(r["object_key"] for r in SAMPLE["kb_document"])
    result = _copy(env, _Store({key: b"pdf-bytes"}), _Store(corrupt=True))
    assert result.status == "failed" and "kb_document row 11" in result.reason


# ── R-29: tenant gate ────────────────────────────────────────────────────────


def test_tenant_without_chain_group_aborts_before_writing(env):
    before = _kb_counts(env)
    with pytest.raises(TenantGateError, match="/chains/frt"):
        job.run(chain_exists=lambda tenant: tenant != "frt")
    assert _kb_counts(env) == before


def test_tenant_missing_in_v3_aborts_a_knowledge_only_pass(env):
    # A KB tenant v3 does not serve (lane residue, TD-0727) and no identity group in
    # the same pass to create it.
    table = spec_by_entity("kb_collection").src_table
    with _src(env) as conn:
        conn.execute(f"UPDATE \"{table}\" SET tenant_id = 'lane_x'")
        conn.commit()
    with _dst(env) as conn:
        assert _one(conn, "SELECT count(*) FROM tenants WHERE slug = 'lane_x'")[0] == 0
    with pytest.raises(TenantGateError, match="tenants.slug"):
        job.run(groups=("knowledge",), dry_run=True)


def test_unreachable_keycloak_fails_closed(env):
    def boom(tenant):
        raise ConnectionError("down")

    with pytest.raises(TenantGateError, match="fails closed"):
        job.run(dry_run=True, chain_exists=boom)


# ── OQ-10: --retire-missing ──────────────────────────────────────────────────


def test_vanished_rows_block_until_retired_and_are_never_deleted(env):
    job.run()
    with _src(env) as conn:
        conn.execute("DELETE FROM kb_table WHERE id = 61")
        conn.commit()
    from services.runtime.etl_v2.job import EtlFailure

    with pytest.raises(EtlFailure) as exc:
        job.run()
    assert "--retire-missing" in str(_recon(exc.value.body, "kb_table")["problems"])
    body = job.run(retire_missing=True).body
    assert body["verdict"]["ok"], body["verdict"]
    assert _recon(body, "kb_table")["retired"] == 1
    with _dst(env) as conn:
        assert _one(conn, "SELECT status FROM kb_table WHERE id = %s",
                    (_dst_id(env, "kb_table", 61),))[0] == "archived"
    again = job.run(retire_missing=True).body
    assert next(e for e in again["entities"] if e["entity"] == "kb_table")["retired"] == 0


def test_vanished_row_without_soft_delete_is_reported_not_deleted(env):
    job.run()
    # kb_unanswered declares append_only (v2 has no delete path): if a row vanishes
    # anyway, it is a reported blocker, never silently live and never deleted.
    row = _dst_id(env, "kb_unanswered", 51)
    with _src(env) as conn:
        conn.execute("UPDATE kb_faq SET source_unanswered_id = NULL WHERE id = 41")
        conn.execute("DELETE FROM kb_unanswered WHERE id = 51")
        conn.commit()
    from services.runtime.etl_v2.job import EtlFailure

    with pytest.raises(EtlFailure) as exc:
        job.run(retire_missing=True)
    assert "no soft-delete column" in str(_recon(exc.value.body, "kb_unanswered")["problems"])
    with _dst(env) as conn:
        assert _one(conn, "SELECT count(*) FROM kb_unanswered WHERE id = %s", (row,))[0] == 1


def test_vanished_rebuilt_rows_are_archived_and_verify_passes(env, monkeypatch, capsys):
    """AD-S4-5: sections / audience rows v2 dropped are archived, never deleted, and the
    verifier exits 0 (T-20)."""
    job.run()
    section = _dst_id(env, "kb_section", 21)
    doc = _dst_id(env, "kb_document", 11)
    with _src(env) as conn:
        conn.execute("DELETE FROM kb_section WHERE id = 21")
        conn.execute("DELETE FROM kb_document_audience WHERE document_id = 11")
        conn.execute("INSERT INTO kb_document_audience (document_id, tenant_id, kind, value) "
                     "VALUES (11, 'frt', 'group', 'hr')")
        conn.commit()
    body = job.run(retire_missing=True).body
    assert body["verdict"]["ok"], body["verdict"]
    assert _recon(body, "kb_section")["retired"] == 1
    assert _recon(body, "kb_document_audience")["retired"] == 1
    with _dst(env) as conn:
        assert _one(conn, "SELECT status FROM kb_section WHERE id = %s", (section,))[0] \
            == "archived"
        assert conn.execute("SELECT kind, status FROM kb_document_audience "
                            "WHERE document_id = %s ORDER BY kind", (doc,)).fetchall() \
            == [("all", "archived"), ("group", "active")]
    key = next(r["object_key"] for r in SAMPLE["kb_document"])
    code, out = _verify(env, monkeypatch, capsys, source_client=_Store({key: b"x"}),
                        dest_client=_Store({translate_object_key(key, 1): b"x"}))
    assert code == 0, out


# ── verify script ────────────────────────────────────────────────────────────


def _verify(env, monkeypatch, capsys, **stores):
    from scripts.etl.verify_kb_migration import main

    monkeypatch.setenv("AGENTOS_ETL_SOURCE_S3_ENDPOINT", "http://object-store.test")
    monkeypatch.setenv("AGENTOS_ETL_SOURCE_S3_BUCKET", "legacy")
    monkeypatch.setenv("AGENTOS_S3_BUCKET", "agentos-v3")
    code = main([], **stores)
    return code, capsys.readouterr().out


def test_verify_passes_after_a_clean_pass_and_names_a_drifted_column(env, monkeypatch, capsys):
    job.run()
    key = next(r["object_key"] for r in SAMPLE["kb_document"])
    stores = {"source_client": _Store({key: b"x"}),
              "dest_client": _Store({translate_object_key(key, 1): b"x"})}
    code, out = _verify(env, monkeypatch, capsys, **stores)
    assert code == 0, out
    assert "PASS  objects:kb_document" in out and "PASS  samples:kb_message" in out
    faq, chunk = _dst_id(env, "kb_faq", 41), _dst_id(env, "kb_chunk", 31)
    doc = _dst_id(env, "kb_document", 11)
    with _dst(env) as conn:
        conn.execute("UPDATE kb_faq SET answer = 'đã sửa' WHERE id = %s", (faq,))
        conn.execute("UPDATE kb_chunk SET embedding = NULL WHERE id = %s", (chunk,))
        conn.execute("DELETE FROM kb_document_audience WHERE document_id = %s", (doc,))
        conn.commit()
    code, out = _verify(env, monkeypatch, capsys, **stores)
    assert code == 1
    assert "FAIL  samples:kb_faq" in out and "'answer': 1" in out
    assert "FAIL  vectors:kb_chunk" in out and "FAIL  audience:documents" in out
    assert "đã sửa" not in out, "row contents must never be printed"


def test_verify_fails_closed_without_object_stores(env, monkeypatch, capsys):
    from scripts.etl.verify_kb_migration import main

    job.run()
    monkeypatch.delenv("AGENTOS_S3_BUCKET", raising=False)
    assert main([]) == 1
    assert "FAIL  objects" in capsys.readouterr().out
