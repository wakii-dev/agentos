"""prod-data-relay R-2/R-4 — relay_export writes one COPY file per table + manifest entries.

Pure: the CI DB is a fake connection behind monkeypatched catalog helpers and a fake
``dump_table``; crane is a fake. Every table comes from ONE REPEATABLE READ snapshot; a
dropped connection fails the export loud (no per-table retry — it would read a new snapshot).
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "data"))

from services.tests.test_relay_import import TARGET_TABLES  # noqa: E402

export = importlib.import_module("relay_export")
cat = importlib.import_module("_mirror_catalog")
cp = importlib.import_module("_mirror_copy")
rb = importlib.import_module("_relay_bundle")
rr = importlib.import_module("_relay_refs")


@pytest.fixture
def source(monkeypatch):
    calls = []
    calls_fail = {"child": False}
    monkeypatch.setattr(cat, "load_tables", lambda conn: TARGET_TABLES)
    monkeypatch.setattr(cat, "load_sequences", lambda conn: {})
    monkeypatch.setattr(cat, "server_major", lambda conn: 17)
    monkeypatch.setattr(cat, "ledger_version", lambda conn: "dev-abc123")
    monkeypatch.setattr(cp, "sequence_positions", lambda conn, seqs: {("public", "s"): 7})

    def dump(conn, key, cols, binary, sink):
        calls.append(key)
        if key == ("public", "child") and calls_fail["child"]:
            sink.write(b"partial")
            raise psycopg.OperationalError("server closed the connection unexpectedly")
        data = f"{key[1]}:{','.join(cols)}".encode()
        sink.write(data)
        return 2, len(data)
    monkeypatch.setattr(cp, "dump_table", dump)
    return SimpleNamespace(calls=calls, fail=calls_fail)


class FakeConn:
    def __init__(self):
        self.log = []

    def transaction(self):
        conn = self

        class Tx:
            def __enter__(self):
                conn.log.append("BEGIN")

            def __exit__(self, exc_type, *_):
                conn.log.append("ROLLBACK" if exc_type else "COMMIT")
                return False
        return Tx()

    def execute(self, query):
        self.log.append(query)


class FakeLink:
    def __init__(self):
        self.conn = FakeConn()
        self.secrets = cp.Secrets()

    def reopen(self):
        raise AssertionError("export must not reopen: a new connection is a new snapshot")


def test_export_db_writes_files_and_manifest_from_one_snapshot(tmp_path, source):
    link = FakeLink()
    db = export.export_db(link, tmp_path, None)
    assert link.conn.log == ["BEGIN", "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, "
                             "READ ONLY", "COMMIT"]
    by = {t["table"]: t for t in db["tables"]}
    assert list(by) == ["public.child", "public.parent"]
    child = by["public.child"]
    assert (tmp_path / child["file"]).read_bytes() == b"child:id,parent_id"
    assert child["sha256"] == rb.sha256_file(tmp_path / child["file"])
    assert child["columns"] == [["id", "integer"], ["parent_id", "bigint"]]
    assert child["format"] == "binary" and child["rows"] == 2
    assert source.calls.count(("public", "child")) == 1
    assert db["sequences"] == [{"sequence": "public.s", "next": 7}]
    assert db["ledger_version"] == "dev-abc123" and db["pg_major"] == 17 and db["only"] is None


def test_a_dropped_connection_fails_the_export_instead_of_retrying(tmp_path, source):
    source.fail["child"] = True
    link = FakeLink()
    with pytest.raises(psycopg.OperationalError):
        export.export_db(link, tmp_path, None)
    assert link.conn.log[-1] == "ROLLBACK"
    assert source.calls.count(("public", "child")) == 1


def test_export_images_pulls_by_digest_without_platform(tmp_path):
    pulls, logins = [], []

    class Crane:
        def version(self):
            return "v0.22.1"

        def digest(self, ref):
            return "sha256:" + "a" * 64

        def pull(self, ref, layout):
            pulls.append((ref, layout))

    args = SimpleNamespace(source_ecr_prefix="111111111111.dkr.ecr.ap-southeast-1."
                           "amazonaws.com/frt/agentos", source_profile="agentos-dev",
                           image_tag="dev-abc", image_list="agentos-api docker.io/library/redis:7")
    images = export.image_list(args)
    out = export.export_images(images, tmp_path, args, crane=Crane(),
                               login=lambda *a: logins.append(a[:2]))
    assert logins == [("111111111111.dkr.ecr.ap-southeast-1.amazonaws.com", "agentos-dev")]
    assert pulls[0][0].endswith("/frt/agentos/agentos-api@sha256:" + "a" * 64)
    assert pulls[1][0] == "docker.io/library/redis@sha256:" + "a" * 64
    assert [i["layout"] for i in out] == ["images/agentos-api", "images/redis"]


def test_crane_pull_argv_has_no_platform():
    seen = []
    crane = rb.Crane("/tmp/cfg", run=lambda cmd, **kw: seen.append((cmd, kw["env"]))
                     or SimpleNamespace(returncode=0, stdout="", stderr=""))
    crane.pull("r@sha256:" + "a" * 64, "/l")
    assert seen[0][0] == ["crane", "pull", "--format", "oci", "r@sha256:" + "a" * 64, "/l"]
    assert seen[0][1]["DOCKER_CONFIG"] == "/tmp/cfg"


def test_duplicate_image_names_are_refused():
    args = SimpleNamespace(source_ecr_prefix="h/p", image_tag="t",
                           image_list="redis:1 docker.io/library/redis:7")
    with pytest.raises(rb.ImageError, match="same name: redis"):
        export.image_list(args)


# ── object-store refs (prod-devops-alignment R-4) ────────────────────────────

@pytest.mark.parametrize(("counts", "columns", "notes"), [
    ((2, 1), [{"table": "public.parent", "column": "name", "type": "text", "rows": 2}],
     [{"table": "public.parent", "column": "name", "rows": 1}]),
    ((0, 0), [], []),
])
def test_export_counts_refs_inside_the_snapshot(tmp_path, source, monkeypatch, counts,
                                                columns, notes):
    link, seen = FakeLink(), []

    def count(conn, key, cols, bucket):
        conn.log.append(f"COUNT {cat.label(key)}")
        seen.append((key, cols, bucket))
        return {c: counts for c, _ in cols}
    monkeypatch.setattr(rr, "count_refs", count)
    db = export.export_db(link, tmp_path, None, "agentos-ci")
    assert link.conn.log == ["BEGIN", "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, "
                             "READ ONLY", "COUNT public.parent", "COMMIT"]
    assert seen == [(("public", "parent"), [["name", "text"]], "agentos-ci")]  # child: none
    assert db["refs"] == {"bucket": "agentos-ci", "columns": columns, "notes": notes}


def test_export_without_a_source_bucket_records_no_ref_counts(tmp_path, source, monkeypatch,
                                                              capsys):
    monkeypatch.setattr(rr, "count_refs", lambda *a: pytest.fail("counted"))
    assert "refs" not in export.export_db(FakeLink(), tmp_path, None)
    assert "refs: not counted (no --source-bucket-env)" in capsys.readouterr().out


def test_count_refs_is_one_parameterized_scan_per_table():
    seen = {}

    class Conn:
        def execute(self, query, params):
            seen["sql"], seen["params"] = query.as_string(None), params
            return SimpleNamespace(fetchone=lambda: (3, 0, 0, 2))

    out = rr.count_refs(Conn(), ("public", "doc s"), [["path", "text"],
                                                      ["meta", "jsonb"]], "agentos-ci")
    assert out == {"path": (3, 0), "meta": (0, 2)}
    assert seen["sql"].count("count(*) FILTER") == 4 and 'FROM ONLY "public"."doc s"' in seen["sql"]
    assert "agentos-ci" not in seen["sql"]  # values are parameters only
    p = ["minio://agentos-ci/", "s3://agentos-ci/"]
    assert seen["params"] == [*p, *p, "agentos-ci"] * 2


@pytest.mark.parametrize(("typ", "ok"), [
    ("text", True), ("character varying", True), ("character varying(64)", True),
    ("character(10)", True), ("json", True), ("jsonb", True), ("text[]", True),
    ("character varying(20)[]", True), ("jsonb[]", False), ("bytea", False),
    ("integer", False), ("\"char\"", False), ("vector(3)", False), ("mood", False),
])
def test_text_like_types(typ, ok):
    assert cat.is_text_like(typ) is ok
    assert cat.text_like_columns([["c", typ]]) == ([["c", typ]] if ok else [])
