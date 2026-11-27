"""spec dev-env-eks R-10 — CI→EKS data mirror (scripts/data/ci_to_eks_mirror.py + objects).

Runs the REAL mirror between two throwaway databases on the test PG (the source plays
CI, the target plays EKS with its own, newer schema) and pins:

* column INTERSECTION — source-only column dropped loudly, target-only default filled,
  a NOT NULL target column without default missing on the source fails THAT table loud;
* FK order does not matter (``session_replication_role = replica``): the child table
  sorts before its parent and still copies; a resumed ``--only parent`` does not wipe
  the already-copied child (no TRUNCATE … CASCADE);
* vector + jsonb + bytea round-trip byte-exact (binary COPY), a type change goes TEXT;
* sequences ≥ max(id) and a standalone sequence keeps the source position;
* the deploy ledger ``schema_migrations`` keeps the target's own rows;
* ``--verify`` exits 1 on a row-count mismatch; the DSN (and its password) is never
  printed, not even in a connection error.

Objects: key discovery from columns + embedded refs on a real DB, plan/copy/verify
with an in-memory fake S3 client.
"""
from __future__ import annotations

import hashlib
import importlib
import os
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "data"))

mirror = importlib.import_module("ci_to_eks_mirror")
objects = importlib.import_module("ci_to_eks_objects")
okeys = importlib.import_module("_objects_keys")
guard = importlib.import_module("_mirror_guard")
copymod = importlib.import_module("_mirror_copy")

SRC_ENV, DST_ENV = "MIRROR_TEST_SRC_DSN", "MIRROR_TEST_DST_DSN"


def _admin_dsn() -> str:
    base = conninfo_to_dict(os.environ["AGENTOPS_TEST_PG_URL"])
    base["dbname"] = "postgres"
    return make_conninfo(**base)


def _db_dsn(name: str, user: str, password: str) -> str:
    base = conninfo_to_dict(os.environ["AGENTOPS_TEST_PG_URL"])
    return make_conninfo(**{**base, "dbname": name, "user": user, "password": password})


@pytest.fixture(autouse=True)
def _test_pg_counts_as_the_port_forward(monkeypatch):
    """The mirror only writes a LOOPBACK target (the operator's port-forward). The test PG
    stands in for it but sits on a service host in CI (``postgres``); count exactly that
    host as loopback. Any other host (``test_remote_target_*``) is still refused."""
    test_hosts = set(guard.dsn_hosts(os.environ.get("AGENTOPS_TEST_PG_URL", "")))
    real = guard.is_loopback
    monkeypatch.setattr(guard, "is_loopback", lambda host: real(host) or host in test_hosts)


@pytest.fixture
def throwaway_dbs():
    """Two fresh databases (source, target) owned by a throwaway superuser whose
    password is distinctive (so "the password never appears in the output" is a real
    check); everything is dropped afterwards."""
    tag = uuid.uuid4().hex[:10]
    user, password = f"mirror_u_{tag}", f"pw-{uuid.uuid4().hex}"
    names = [f"mirror_src_{tag}", f"mirror_dst_{tag}"]
    with psycopg.connect(_admin_dsn(), autocommit=True) as admin:
        admin.execute(f"CREATE ROLE \"{user}\" LOGIN SUPERUSER PASSWORD '{password}'")
        for name in names:
            admin.execute(f'CREATE DATABASE "{name}" OWNER "{user}"')
    try:
        yield tuple(_db_dsn(n, user, password) for n in names)
    finally:
        with psycopg.connect(_admin_dsn(), autocommit=True) as admin:
            for name in names:
                admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            admin.execute(f'DROP ROLE IF EXISTS "{user}"')


SOURCE_DDL = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA domain;
CREATE TABLE parent (id BIGSERIAL PRIMARY KEY, name TEXT NOT NULL, meta JSONB,
                     blob BYTEA, emb vector(3), legacy_col TEXT);
CREATE TABLE child (id SERIAL PRIMARY KEY, parent_id BIGINT NOT NULL REFERENCES parent(id),
                    note TEXT);
CREATE TABLE domain.facts (k TEXT PRIMARY KEY, v INT);
CREATE TABLE typed (id INT PRIMARY KEY, amount NUMERIC);
CREATE TABLE schema_migrations (id BIGSERIAL PRIMARY KEY, version TEXT NOT NULL);
CREATE TABLE src_only (x INT);
CREATE TABLE strict_new (id INT PRIMARY KEY);
CREATE SEQUENCE display_seq;
SELECT setval('display_seq', 500);
INSERT INTO parent (name, meta, blob, emb, legacy_col) VALUES
  ('a', '{"k": [1, 2], "vi": "Tiếng Việt"}', '\\x00ff10', '[0.5,1,-2]', 'gone'),
  ('b', NULL, NULL, NULL, NULL),
  ('c', '{}', '\\x', '[1,2,3]', 'x');
INSERT INTO child (parent_id, note) VALUES (1, 'one'), (3, 'three');
INSERT INTO domain.facts VALUES ('alpha', 1), ('beta', 2);
INSERT INTO typed VALUES (1, 12.50), (2, NULL);
INSERT INTO schema_migrations (version) VALUES ('ci-image-1'), ('ci-image-2');
INSERT INTO src_only VALUES (1);
INSERT INTO strict_new VALUES (1);
"""

TARGET_DDL = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA domain;
CREATE TABLE parent (id BIGSERIAL PRIMARY KEY, name TEXT NOT NULL, meta JSONB,
                     blob BYTEA, emb vector(3), added_col TEXT NOT NULL DEFAULT 'x');
CREATE TABLE child (id SERIAL PRIMARY KEY, parent_id BIGINT NOT NULL REFERENCES parent(id),
                    note TEXT);
CREATE TABLE domain.facts (k TEXT PRIMARY KEY, v INT);
CREATE TABLE typed (id INT PRIMARY KEY, amount TEXT);
CREATE TABLE schema_migrations (id BIGSERIAL PRIMARY KEY, version TEXT NOT NULL);
CREATE TABLE tgt_only (y INT);
CREATE TABLE strict_new (id INT PRIMARY KEY, required_col TEXT NOT NULL);
CREATE SEQUENCE display_seq;
INSERT INTO parent (id, name) VALUES (1, 'seed-1'), (2, 'seed-2'), (40, 'seed-40');
INSERT INTO child (parent_id, note) VALUES (40, 'seed child');
INSERT INTO schema_migrations (version) VALUES ('eks-image');
INSERT INTO tgt_only VALUES (7);
"""


def _setup(src: str, dst: str) -> None:
    for dsn, ddl in ((src, SOURCE_DDL), (dst, TARGET_DDL)):
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(ddl)


def _run(monkeypatch, src: str, dst: str, *args: str, progress: Path) -> int:
    # --apply resolves the dev context to its cluster (kubectl config view): stand in the
    # dev EKS cluster — the zone guard itself is covered by test_ci_to_eks_mirror_guards.
    monkeypatch.setattr(guard, "resolve_cluster", lambda target, run=None: guard.Cluster(
        target.context, "han1a-nonprod-agentos-eks", "https://dev.invalid"))
    monkeypatch.setenv(SRC_ENV, src)
    monkeypatch.setenv(DST_ENV, dst)
    return mirror.main(["--source-dsn-env", SRC_ENV, "--target-dsn-env", DST_ENV,
                        "--progress-file", str(progress), *args])


def _rows(dsn: str, query: str):
    with psycopg.connect(dsn) as conn:
        return conn.execute(query).fetchall()


def _assert_no_dsn(text: str, *dsns: str) -> None:
    for dsn in dsns:
        assert dsn not in text
        assert conninfo_to_dict(dsn).get("password", "\0") not in text


def test_apply_clones_rows_with_column_intersection_and_replica_fk_order(
        throwaway_dbs, monkeypatch, capsys, tmp_path):
    src, dst = throwaway_dbs
    _setup(src, dst)
    rc = _run(monkeypatch, src, dst, "--apply", progress=tmp_path / "p.json")
    out = capsys.readouterr().out
    # strict_new fails loud (NOT NULL target column without default, absent on source) …
    assert rc == 1
    assert "FAIL      public.strict_new: NOT NULL target column required_col" in out
    # … while every other table copied, children BEFORE their parent (alphabetical).
    assert out.index("] public.child:") < out.index("] public.parent:")
    assert "source-only column legacy_col: its data is NOT copied" in out
    assert "target-only column added_col filled with its default" in out
    assert "EXCLUDED  public.schema_migrations" in out
    assert "public.src_only exists on the SOURCE only" in out
    assert "public.tgt_only exists on the TARGET only" in out
    _assert_no_dsn(out, src, dst)

    assert _rows(src, "SELECT id, name, meta, blob, emb::text FROM parent ORDER BY id") == \
        _rows(dst, "SELECT id, name, meta, blob, emb::text FROM parent ORDER BY id")
    assert _rows(dst, "SELECT DISTINCT added_col FROM parent") == [("x",)]
    assert _rows(dst, "SELECT parent_id, note FROM child ORDER BY id") == [
        (1, "one"), (3, "three")]
    assert _rows(dst, "SELECT k, v FROM domain.facts ORDER BY k") == [("alpha", 1), ("beta", 2)]
    assert _rows(dst, "SELECT id, amount FROM typed ORDER BY id") == [(1, "12.50"), (2, None)]
    assert _rows(dst, "SELECT version FROM schema_migrations") == [("eks-image",)]
    assert _rows(dst, "SELECT y FROM tgt_only") == [(7,)]
    assert _rows(dst, "SELECT count(*) FROM strict_new") == [(0,)]
    # Sequences: owned ⇒ > max(id); standalone ⇒ the source position.
    assert _rows(dst, "SELECT nextval('parent_id_seq')") == [(4,)]
    assert _rows(dst, "SELECT nextval('child_id_seq')") == [(3,)]
    assert _rows(dst, "SELECT nextval('display_seq')") == [(501,)]


def test_resume_only_parent_keeps_the_copied_child_and_verify_detects_drift(
        throwaway_dbs, monkeypatch, capsys, tmp_path):
    src, dst = throwaway_dbs
    _setup(src, dst)
    with psycopg.connect(dst, autocommit=True) as conn:
        conn.execute("DROP TABLE strict_new")
    progress = tmp_path / "p.json"
    assert _run(monkeypatch, src, dst, "--apply", progress=progress) == 0
    capsys.readouterr()
    # A resumed run skips the finished tables …
    assert _run(monkeypatch, src, dst, "--apply", "--skip-done", progress=progress) == 0
    assert "public.parent — done earlier, skipped" in capsys.readouterr().out
    # … and re-copying ONE referenced table never cascades into its children.
    assert _run(monkeypatch, src, dst, "--apply", "--only", "public.parent",
                progress=progress) == 0
    assert _rows(dst, "SELECT count(*) FROM child") == [(2,)]
    capsys.readouterr()
    assert _run(monkeypatch, src, dst, "--verify", progress=progress) == 0
    assert "0 mismatch(es)" in capsys.readouterr().out

    with psycopg.connect(src, autocommit=True) as conn:
        conn.execute("INSERT INTO domain.facts VALUES ('gamma', 3)")
    with psycopg.connect(dst, autocommit=True) as conn:
        conn.execute("SELECT setval('parent_id_seq', 1, false)")
    assert _run(monkeypatch, src, dst, "--verify", progress=progress) == 1
    out = capsys.readouterr().out
    assert "MISMATCH  domain.facts: source 3 rows, target 2" in out
    assert "MISMATCH  public.parent_id_seq: next value 1 ≤ max(3)" in out
    _assert_no_dsn(out, src, dst)


def test_plan_writes_nothing(throwaway_dbs, monkeypatch, capsys, tmp_path):
    src, dst = throwaway_dbs
    _setup(src, dst)
    before = _rows(dst, "SELECT id, name FROM parent ORDER BY id")
    assert _run(monkeypatch, src, dst, "--plan", progress=tmp_path / "p.json") == 1
    out = capsys.readouterr().out
    assert "public.typed" in out and "[text]" in out
    assert "1 table(s) would FAIL" in out
    assert _rows(dst, "SELECT id, name FROM parent ORDER BY id") == before
    assert not (tmp_path / "p.json").exists()


def test_source_session_is_read_only(throwaway_dbs):
    src, _ = throwaway_dbs
    with copymod.connect_source(src) as conn, pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        conn.execute("CREATE TABLE should_not_exist (x INT)")


def test_remote_target_is_refused_before_connecting(monkeypatch, capsys, tmp_path):
    """Swapped env vars must never aim the TRUNCATE side at a remote (CI) server."""
    remote = "postgresql://ci_role:remote-pw-91ab@ci-db.example.invalid:5432/agentos"
    local = make_conninfo(**{**conninfo_to_dict(os.environ["AGENTOPS_TEST_PG_URL"])})
    rc = _run(monkeypatch, local, remote, "--plan", progress=tmp_path / "p.json")
    text = "".join(capsys.readouterr())
    assert rc == 2
    assert "refusing a remote target" in text
    _assert_no_dsn(text, remote)
    assert copymod.assert_local_target("host=/tmp dbname=x") is None
    assert copymod.assert_local_target("postgresql://u:p@localhost:5433/x") is None


def test_rls_hidden_source_rows_fail_loud_not_a_silent_subset(throwaway_dbs, capsys,
                                                              monkeypatch, tmp_path):
    """A source role that RLS filters (FORCE + table owner) must FAIL the table, not
    copy — and then verify — the visible subset (both sides counted by that role)."""
    src, dst = throwaway_dbs
    reader, pw = f"mirror_r_{uuid.uuid4().hex[:10]}", f"pw-{uuid.uuid4().hex}"
    with psycopg.connect(src, autocommit=True) as conn:
        conn.execute(f"CREATE ROLE \"{reader}\" LOGIN PASSWORD '{pw}'")
        conn.execute("CREATE TABLE secretive (id INT PRIMARY KEY)")
        conn.execute("INSERT INTO secretive VALUES (1), (2)")
        conn.execute(f'ALTER TABLE secretive OWNER TO "{reader}"')
        conn.execute("ALTER TABLE secretive ENABLE ROW LEVEL SECURITY")
        conn.execute("ALTER TABLE secretive FORCE ROW LEVEL SECURITY")
        conn.execute("CREATE POLICY hide_all ON secretive USING (false)")
    with psycopg.connect(dst, autocommit=True) as conn:
        conn.execute("CREATE TABLE secretive (id INT PRIMARY KEY)")
    reader_src = make_conninfo(**{**conninfo_to_dict(src), "user": reader, "password": pw})
    try:
        rc = _run(monkeypatch, reader_src, dst, "--apply", "--only", "public.secretive",
                  progress=tmp_path / "p.json")
        out = capsys.readouterr().out
        assert rc == 1
        assert "public.secretive FAILED" in out
        assert _rows(dst, "SELECT count(*) FROM secretive") == [(0,)]
    finally:
        with psycopg.connect(src, autocommit=True) as conn:
            conn.execute("DROP TABLE secretive")
            conn.execute(f'DROP ROLE "{reader}"')


def test_connection_error_never_prints_the_dsn_or_password(monkeypatch, capsys, tmp_path):
    base = conninfo_to_dict(os.environ["AGENTOPS_TEST_PG_URL"])
    bad = make_conninfo(**{**base, "password": "wrong-pw-7f3c9a"})
    rc = _run(monkeypatch, bad, bad + " application_name=x", "--plan",
              progress=tmp_path / "p.json")
    captured = capsys.readouterr()
    assert rc == 2
    text = captured.out + captured.err
    assert "cannot open the connections" in text
    assert "wrong-pw-7f3c9a" not in text and bad not in text


def test_missing_env_var_is_named_not_guessed(monkeypatch, capsys, tmp_path):
    monkeypatch.delenv(SRC_ENV, raising=False)
    rc = mirror.main(["--plan", "--source-dsn-env", SRC_ENV, "--target-dsn-env", DST_ENV,
                      "--progress-file", str(tmp_path / "p.json")])
    assert rc == 2
    assert f"environment variable {SRC_ENV} is not set" in capsys.readouterr().err


def test_retry_backs_off_reconnects_then_gives_up():
    calls, sleeps = [], []

    class FakeLinks:
        secrets = copymod.Secrets("host=h password=p")

        def reopen(self):
            calls.append("reopen")

    def flaky():
        calls.append("try")
        if calls.count("try") < 3:
            raise psycopg.OperationalError("server closed the connection unexpectedly")
        return "ok"

    assert copymod.with_retry(FakeLinks(), "t", flaky, sleep=sleeps.append) == "ok"
    assert calls == ["try", "reopen", "try", "reopen", "try"] and len(sleeps) == 2

    def always():
        raise psycopg.OperationalError("down")

    with pytest.raises(psycopg.OperationalError):
        copymod.with_retry(FakeLinks(), "t", always, attempts=2, sleep=sleeps.append)


# ── objects ──────────────────────────────────────────────────────────────────


# One in-memory S3 fake (managed transfer + list + buckets) shared with the guard tests.
from services.tests.test_ci_to_eks_mirror_guards import FakeS3  # noqa: E402


OBJECTS_DDL = """
CREATE TABLE kb_document (id INT PRIMARY KEY, object_key TEXT);
CREATE TABLE artifacts (id INT PRIMARY KEY, path TEXT NOT NULL, name TEXT);
CREATE TABLE runs (run_id TEXT PRIMARY KEY, outputs JSONB, note TEXT);
INSERT INTO kb_document VALUES (1, 'kb/ho/a.pdf'), (2, 'kb/ho/a.pdf'), (3, '../etc/passwd'),
                               (4, NULL), (5, 's3://ci-bucket/kb/ho/b.pdf');
INSERT INTO artifacts VALUES (1, 'runs/r1/report.xlsx', 'report.xlsx');
INSERT INTO runs VALUES
  ('r1', '{"file_ref": "minio://ci-bucket/tenants/t1/mcp/x.csv", "n": 1}',
   'see s3://other-bucket/k.txt'),
  ('r2', '{"rows_ref": "minio://ci-bucket/tenants/t1/mcp/y.csv"}', NULL);
"""


def test_object_key_discovery_columns_refs_and_rejections(throwaway_dbs):
    src, _ = throwaway_dbs
    with psycopg.connect(src, autocommit=True) as conn:
        conn.execute(OBJECTS_DDL)
        found = okeys.discover(conn, "ci-bucket")
    assert {k for _, k in found.objects} == {
        "kb/ho/a.pdf", "kb/ho/b.pdf", "runs/r1/report.xlsx",
        "tenants/t1/mcp/x.csv", "tenants/t1/mcp/y.csv"}
    assert "public.kb_document.object_key" in found.key_columns
    assert "public.artifacts.path" in found.key_columns
    assert found.rejected["public.kb_document.object_key"] == 1  # ../etc/passwd
    assert found.foreign_bucket["public.runs (refs)"] == 1


def test_object_plan_apply_verify_is_idempotent(throwaway_dbs, monkeypatch, capsys):
    src_db, _ = throwaway_dbs
    with psycopg.connect(src_db, autocommit=True) as conn:
        conn.execute(OBJECTS_DDL)
        found = okeys.discover(conn, "ci-bucket")
    keys = {k for _, k in found.objects}
    source = FakeS3({("ci-bucket", k): f"bytes of {k}".encode() for k in keys
                     if k != "tenants/t1/mcp/y.csv"})  # one row names a lost object
    dest = FakeS3(etag_prefix="dst", buckets={"ci-bucket"})  # no implicit create
    args = SimpleNamespace(plan=False, verify=False, apply=True)

    assert objects.run(args, source, "ci-bucket", dest, "ci-bucket", found) == 0
    assert dest.puts == 4
    assert "missing at source 1" in capsys.readouterr().out
    for (bucket, key), body in source.store.items():
        assert dest.store[(bucket, key)] == body
        assert dest.meta[(bucket, key)]["mirror-sha256"] == hashlib.sha256(body).hexdigest()
    # Second apply: same size + remembered source ETag ⇒ nothing re-uploaded.
    assert objects.run(args, source, "ci-bucket", dest, "ci-bucket", found) == 0
    assert dest.puts == 4
    args.apply, args.verify = False, True
    assert objects.run(args, source, "ci-bucket", dest, "ci-bucket", found) == 0
    # A changed source object is detected by verify.
    source.store[("ci-bucket", "kb/ho/a.pdf")] = b"changed and longer"
    assert objects.run(args, source, "ci-bucket", dest, "ci-bucket", found) == 1


def test_same_object_rule():
    head = {"ContentLength": 3, "ETag": '"e1"'}
    assert not okeys.same_object(head, None)
    assert not okeys.same_object(head, {"ContentLength": 4, "Metadata": {}})
    assert not okeys.same_object(head, {"ContentLength": 3, "ETag": '"x"', "Metadata": {}})
    assert okeys.same_object(head, {"ContentLength": 3, "ETag": '"x"',
                                    "Metadata": {okeys.META_SOURCE_ETAG: '"e1"'}})


def test_port_forward_refuses_reserved_ports():
    from mirror_config import ConfigError

    for port in (443, 8443, 9000):
        with pytest.raises(ConfigError), objects.minio_forward(port):
            pass
