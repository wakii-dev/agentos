"""prod-data-relay R-2/R-6/R-11 — real-PG round trip: relay_export → bundle → relay_import.

Needs the test PG (AGENTOPS_TEST_PG_URL, ``scripts/test-eks.sh``): two throwaway databases
play CI (source) and prod (target, same schema + same migration ledger). Pins: rows of
every table byte-equal after the import (binary + TEXT format, vector, jsonb, bytea, FK
order), sequences = max(manifest position, max(id)+1), ``--verify`` exit 0, a catalog
difference stops before any row changes, a manifest row count the COPY does not match
rolls that table back.
"""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "data"))

from services.tests.test_ci_to_eks_mirror import (  # noqa: E402,F401 — fixtures
    _test_pg_counts_as_the_port_forward, throwaway_dbs)

export = importlib.import_module("relay_export")
imp = importlib.import_module("relay_import")
cp = importlib.import_module("_mirror_copy")
guard = importlib.import_module("_mirror_guard")
rb = importlib.import_module("_relay_bundle")

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TYPE mood AS (label TEXT, score INT);
CREATE TABLE parent (id BIGSERIAL PRIMARY KEY, name TEXT NOT NULL, meta JSONB,
                     blob BYTEA, emb vector(3), feel mood);
CREATE TABLE child (id SERIAL PRIMARY KEY, parent_id BIGINT NOT NULL REFERENCES parent(id),
                    note TEXT);
CREATE TABLE schema_migrations (id BIGSERIAL PRIMARY KEY, version TEXT NOT NULL,
                                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                                applied_by TEXT NOT NULL DEFAULT '');
CREATE SEQUENCE display_seq;
INSERT INTO schema_migrations (version) VALUES ('dev-abc123');
"""
SOURCE_ROWS = """
SELECT setval('display_seq', 500);
INSERT INTO parent (name, meta, blob, emb, feel) VALUES
  ('a', '{"vi": "Tiếng Việt"}', '\\x00ff10', '[0.5,1,-2]', ROW('ok', 3)),
  ('b', NULL, NULL, NULL, NULL), ('c', '{}', '\\x', '[1,2,3]', ROW('hi', 1));
INSERT INTO child (parent_id, note) VALUES (1, 'one'), (3, 'three');
"""
TARGET_ROWS = "INSERT INTO parent (id, name) VALUES (40, 'smoke');"
ROW_QUERIES = ("SELECT id, name, meta, blob, emb::text, feel::text FROM parent ORDER BY id",
               "SELECT id, parent_id, note FROM child ORDER BY id")


def _exec(dsn: str, sql: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(sql)


def _rows(dsn: str, query: str):
    with psycopg.connect(dsn) as conn:
        return conn.execute(query).fetchall()


def _bundle(src: str, tmp_path: Path, bucket: str | None = None) -> Path:
    root = rb.private_dir(tmp_path / "agentos-relay-20261118T000000")
    link = cp.Link(src, target=False)
    try:
        db = export.export_db(link, root, None, bucket)
    finally:
        link.close()
    rb.copy_importer(root, ROOT / "scripts" / "data")
    rb.write_manifest(root, {"format": rb.FORMAT, "created_at": "t", "parts": ["db"],
                             "source": {"context": "eks-agentos-dev", "cluster": "c",
                                        "git_sha": "0" * 40}, "db": db})
    rb.write_sums(root)
    return root


def _import(root: Path, dst: str, mode: str = "--apply", *extra: str) -> int:
    args = imp._parse([mode, "--db", "--bundle", str(root), "--target-context", "ctx",
                       "--kubeconfig", "/k", "--confirm-target", "ctx", *extra])
    zones = {"target": guard.Target("ctx", "/k"), "dsn": dst,
             "cluster": guard.Cluster("ctx", "han1a-prod-agentos", "https://p.invalid")}
    return imp.run(args, rb.verify(root), zones, interactive=False)


@pytest.fixture
def pair(throwaway_dbs):  # noqa: F811
    src, dst = throwaway_dbs
    for dsn in (src, dst):
        _exec(dsn, SCHEMA)
    _exec(src, SOURCE_ROWS)
    _exec(dst, TARGET_ROWS)
    return src, dst


def test_round_trip_rows_sequences_and_verify(pair, tmp_path, capsys):
    src, dst = pair
    root = _bundle(src, tmp_path)
    manifest = json.loads((root / rb.MANIFEST).read_text())
    formats = {t["table"]: t["format"] for t in manifest["db"]["tables"]}
    assert formats == {"public.child": "binary", "public.parent": "text"}  # composite ⇒ TEXT
    assert "public.schema_migrations" in manifest["db"]["excluded"]
    assert manifest["db"]["ledger_version"] == "dev-abc123"

    assert _import(root, dst) == 0
    for query in ROW_QUERIES:
        assert _rows(src, query) == _rows(dst, query)
    assert _rows(dst, "SELECT nextval('parent_id_seq')") == [(4,)]
    assert _rows(dst, "SELECT nextval('child_id_seq')") == [(3,)]
    assert _rows(dst, "SELECT nextval('display_seq')") == [(501,)]
    assert _rows(dst, "SELECT version FROM schema_migrations") == [("dev-abc123",)]
    capsys.readouterr()
    assert _import(root, dst, "--verify") == 0
    assert "verify db: 0 mismatch(es)" in capsys.readouterr().out
    _exec(dst, "DELETE FROM child WHERE id = 2")
    assert _import(root, dst, "--verify") == 1


def test_catalog_difference_stops_before_any_row_changes(pair, tmp_path, capsys):
    src, dst = pair
    root = _bundle(src, tmp_path)
    _exec(dst, "ALTER TABLE child ADD COLUMN extra TEXT NOT NULL")  # no default: not additive
    with pytest.raises(cp.MirrorError, match="nothing written"):
        _import(root, dst)
    assert "public.child: column extra (text) exists on the target only" in \
        capsys.readouterr().out
    assert _rows(dst, "SELECT id, name FROM parent") == [(40, "smoke")]


def test_row_count_other_than_the_manifest_rolls_the_table_back(pair, tmp_path):
    src, dst = pair
    root = _bundle(src, tmp_path)
    manifest = json.loads((root / rb.MANIFEST).read_text())
    manifest["db"]["tables"][1]["rows"] += 1  # public.parent
    rb.write_manifest(root, manifest)
    rb.write_sums(root)
    with pytest.raises(cp.MirrorError, match="rolled back"):
        _import(root, dst)
    assert _rows(dst, "SELECT id, name FROM parent") == [(40, "smoke")]


# ── object-store refs into another bucket (prod-devops-alignment R-4) ─────────

REFS_SCHEMA = """
CREATE TABLE docs (id INT PRIMARY KEY, path TEXT, meta JSONB, tags TEXT[],
                   label VARCHAR(64), raw JSON, note TEXT);
CREATE FUNCTION docs_no_update() RETURNS trigger LANGUAGE plpgsql AS
  $$ BEGIN RAISE EXCEPTION 'user trigger fired during the import'; END $$;
CREATE TRIGGER docs_no_update BEFORE UPDATE ON docs FOR EACH ROW
  EXECUTE FUNCTION docs_no_update();
"""
REFS_ROWS = """
INSERT INTO docs VALUES
  (1, 'minio://agentos-ci/tenants/t1/a.pdf', '{"uri": "s3://agentos-ci/k/b.xlsx", "n": 1}',
   ARRAY['minio://agentos-ci/x', 'plain'], 'minio://agentos-ci/l',
   '{"u":  "minio://agentos-ci/r"}', 'bucket agentos-ci archived'),
  (2, 'minio://agentos-ci-old/k', NULL, NULL, 'agentos-ci-old', NULL, NULL),
  (3, NULL, NULL, NULL, NULL, NULL, NULL),
  (4, 's3://agentos-ci/z', NULL, NULL, NULL, NULL, NULL);
"""
DOCS = "SELECT id, path, meta, tags, label, raw::text, note FROM docs ORDER BY id"
OLD_REFS = ("SELECT count(*) FROM docs WHERE concat_ws(' ', path, meta::text, tags::text, "
            "label, raw::text) ~ '(minio|s3)://agentos-ci/'")


@pytest.fixture
def refs_pair(pair):
    src, dst = pair
    for dsn in (src, dst):
        _exec(dsn, REFS_SCHEMA)
    _exec(src, REFS_ROWS)
    _exec(dst, "INSERT INTO docs (id, note) VALUES (90, 'smoke')")
    return src, dst


def test_export_counts_the_refs_per_text_like_column(refs_pair, tmp_path):
    src, _ = refs_pair
    refs = json.loads((_bundle(src, tmp_path, "agentos-ci") / rb.MANIFEST).read_text()
                      )["db"]["refs"]
    assert refs["bucket"] == "agentos-ci"
    assert {(r["column"], r["type"], r["rows"]) for r in refs["columns"]} == {
        ("path", "text", 2), ("meta", "jsonb", 1), ("tags", "text[]", 1),
        ("label", "character varying(64)", 1), ("raw", "json", 1)}
    assert {r["table"] for r in refs["columns"]} == {"public.docs"}
    assert sorted((n["column"], n["rows"]) for n in refs["notes"]) == [
        ("label", 1), ("note", 1), ("path", 1)]


def test_import_into_another_bucket_rewrites_every_counted_ref(refs_pair, tmp_path, capsys):
    src, dst = refs_pair
    root = _bundle(src, tmp_path, "agentos-ci")
    assert _import(root, dst, "--apply", "--target-bucket", "agentos-prod",
                   "--allow-nonempty-target") == 0
    assert "refs → agentos-prod in 5 column(s)" in capsys.readouterr().out
    assert _rows(dst, OLD_REFS) == [(0,)]
    rows = _rows(dst, DOCS)
    assert rows[0] == (1, "minio://agentos-prod/tenants/t1/a.pdf",
                       {"uri": "s3://agentos-prod/k/b.xlsx", "n": 1},
                       ["minio://agentos-prod/x", "plain"], "minio://agentos-prod/l",
                       '{"u":  "minio://agentos-prod/r"}', "bucket agentos-ci archived")
    assert rows[1:] == _rows(src, DOCS)[1:3] + [(4, "s3://agentos-prod/z", None, None, None,
                                                 None, None)]
    for query in ROW_QUERIES:
        assert _rows(src, query) == _rows(dst, query)
    capsys.readouterr()
    assert _import(root, dst, "--verify", "--target-bucket", "agentos-prod") == 0
    _exec(dst, "ALTER TABLE docs DISABLE TRIGGER docs_no_update; "
               "UPDATE docs SET tags = ARRAY['s3://agentos-ci/back'] WHERE id = 3")
    assert _import(root, dst, "--verify", "--target-bucket", "agentos-prod") == 1
    assert "public.docs.tags: 1 row(s) still reference bucket agentos-ci" in \
        capsys.readouterr().out


def test_same_target_bucket_imports_the_rows_unchanged(refs_pair, tmp_path):
    src, dst = refs_pair
    root = _bundle(src, tmp_path, "agentos-ci")
    assert _import(root, dst, "--apply", "--target-bucket", "agentos-ci",
                   "--allow-nonempty-target") == 0
    assert _rows(dst, DOCS) == _rows(src, DOCS)


def test_a_ref_count_other_than_the_manifest_rolls_the_table_back(refs_pair, tmp_path):
    src, dst = refs_pair
    root = _bundle(src, tmp_path, "agentos-ci")
    manifest = json.loads((root / rb.MANIFEST).read_text())
    path = next(r for r in manifest["db"]["refs"]["columns"] if r["column"] == "path")
    path["rows"] += 1
    rb.write_manifest(root, manifest)
    rb.write_sums(root)
    with pytest.raises(cp.MirrorError, match=r"public\.docs\.path: 2 ref row\(s\) rewritten, "
                       "bundle counted 3 — table rolled back"):
        _import(root, dst, "--apply", "--target-bucket", "agentos-prod",
                "--allow-nonempty-target")
    assert _rows(dst, "SELECT id, note FROM docs") == [(90, "smoke")]
