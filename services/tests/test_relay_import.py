"""prod-data-relay R-6..R-9 — relay_import: nothing is written before every check passed.

Pure: the target DB is a fake connection behind monkeypatched catalog helpers, S3 the
in-memory fake of the mirror tests, crane a fake. Pins: checksum tamper ⇒ exit before any
zone check or connection; catalog / ledger difference ⇒ stop naming table/column, no
``load_table``; resume skips done tables; objects idempotent + read-back; image digest
rules (skip / immutable / mismatch); --purge.
"""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "data"))

from services.tests.test_ci_to_eks_mirror_guards import FakeS3  # noqa: E402
from services.tests.test_relay_bundle import make_bundle  # noqa: E402

imp = importlib.import_module("relay_import")
cat = importlib.import_module("_mirror_catalog")
cp = importlib.import_module("_mirror_copy")
guard = importlib.import_module("_mirror_guard")
rb = importlib.import_module("_relay_bundle")
rr = importlib.import_module("_relay_refs")
tf = importlib.import_module("_relay_transform")

CLUSTER = guard.Cluster("ctx", "han1a-prod-agentos", "https://prod.invalid")
TARGET = guard.Target("ctx", "/k/prod.yaml")


def _table(name: str, cols) -> cat.Table:
    schema, _, table = name.partition(".")
    t = cat.Table(schema, table)
    for col, typ in cols:
        t.columns[col] = cat.Column(col, typ, False, False, False, False)
    return t


TARGET_TABLES = {("public", "parent"): _table("public.parent", [["id", "bigint"],
                                                                 ["name", "text"]]),
                 ("public", "child"): _table("public.child", [["id", "integer"],
                                                               ["parent_id", "bigint"]])}


@pytest.fixture
def db(monkeypatch):
    """A fake prod DB: catalog = bundle, ledger = bundle, no user data; loads recorded."""
    state = SimpleNamespace(tables=dict(TARGET_TABLES), ledger="dev-abc123", loads=[],
                            user_rows=False)
    monkeypatch.setattr(cat, "load_tables", lambda conn: state.tables)
    monkeypatch.setattr(cat, "ledger_version", lambda conn: state.ledger)
    monkeypatch.setattr(cat, "server_major", lambda conn: 17)
    monkeypatch.setattr(cat, "inbound_fk_tables", lambda conn: {("public", "parent")})
    monkeypatch.setattr(cat, "load_sequences", lambda conn: {})
    monkeypatch.setattr(cp, "analyze", lambda conn, keys: None)
    monkeypatch.setattr(cat, "fk_into_excluded", lambda conn: [])  # catalog read (PG tests)
    monkeypatch.setattr(rr, "scan_refs", lambda conn, db, rewrite: [])  # full scan, idem
    monkeypatch.setattr(guard, "db_user_data",
                        lambda conn: {"public.runs": state.user_rows})

    def load(conn, key, cols, binary, referenced, chunks, expected):
        state.loads.append((key, cols, referenced, b"".join(chunks), expected))
        return expected
    monkeypatch.setattr(cp, "load_table", load)

    class FakeLink:
        def __init__(self, dsn, *, target):
            assert target is True and dsn == "host=127.0.0.1"
            self.conn, self.secrets = object(), cp.Secrets(dsn)

        def close(self):
            pass

        def reopen(self):
            pass
    monkeypatch.setattr(cp, "Link", FakeLink)
    return state


def _args(root: Path, mode="--apply", *extra):
    return imp._parse([mode, "--db", "--bundle", str(root), "--target-context", "ctx",
                       "--kubeconfig", "/k/prod.yaml", "--confirm-target", "ctx", *extra])


ZONES = {"target": TARGET, "cluster": CLUSTER, "dsn": "host=127.0.0.1"}


def _run(root, *extra, mode="--apply"):
    args = _args(root, mode, *extra)
    return imp.run(args, rb.verify(root), ZONES, interactive=False)


# ── order of checks ──────────────────────────────────────────────────────────

def test_tampered_bundle_stops_before_any_zone_check_or_connection(tmp_path, monkeypatch,
                                                                   capsys):
    root = make_bundle(tmp_path)
    (root / "db" / "0002.copy").write_bytes(b"tampered")
    monkeypatch.setattr(imp, "check_zones", lambda *a, **k: pytest.fail("zones checked"))
    monkeypatch.setattr(cp, "Link", lambda *a, **k: pytest.fail("connected"))
    rc = imp.main(["--apply", "--bundle", str(root), "--target-context", "ctx",
                   "--kubeconfig", "/k"])
    err = capsys.readouterr().err
    assert rc == 2 and "db/0002.copy: checksum mismatch" in err and "nothing written" in err


def test_apply_loads_every_table_then_sequences(tmp_path, db, capsys):
    root = make_bundle(tmp_path)
    assert _run(root) == 0
    assert [(k, c, r, n) for k, c, r, _, n in db.loads] == [
        (("public", "parent"), ["id", "name"], True, 3),
        (("public", "child"), ["id", "parent_id"], False, 2)]
    assert db.loads[0][3] == (root / "db" / "0001.copy").read_bytes()
    assert "db: catalog = bundle; 2 tables" in capsys.readouterr().out


@pytest.mark.parametrize(("change", "needle"), [
    (lambda s: s.tables[("public", "parent")].columns.pop("name"),
     "public.parent: column name (text) missing on the target"),
    (lambda s: s.tables[("public", "child")].columns.__setitem__(
        "extra", cat.Column("extra", "text", True, False, False, False)),  # NOT NULL, no default
     "public.child: column extra (text) exists on the target only"),
    (lambda s: s.tables[("public", "child")].columns.__setitem__(
        "parent_id", cat.Column("parent_id", "integer", False, False, False, False)),
     "public.child: column parent_id type differs — bundle bigint, target integer"),
    (lambda s: s.tables.pop(("public", "child")), "public.child: table missing on the target"),
    (lambda s: s.tables.__setitem__(("public", "new_t"), _table("public.new_t", [["x", "int"]])),
     "public.new_t: table exists on the target only"),
])
def test_schema_mismatch_stops_before_any_write(tmp_path, db, capsys, change,
                                                           needle):
    db.tables = {k: _table(cat.label(k), [[c.name, c.type] for c in t.columns.values()])
                 for k, t in db.tables.items()}
    change(db)
    with pytest.raises(cp.MirrorError, match="nothing written"):
        _run(make_bundle(tmp_path))
    assert db.loads == []
    assert needle in capsys.readouterr().out


@pytest.mark.parametrize(("bundle", "target", "line"), [
    ("ci-45164", "dev-abc123", "NOTE ledger: source ci-45164 / target dev-abc123 — catalog "
                               "comparison is the gate"),
    (None, "dev-abc123", "NOTE ledger: source empty / target dev-abc123 — catalog"),
    ("ci-45164", None, "NOTE ledger: source ci-45164 / target empty — catalog"),
])
def test_a_differing_or_empty_ledger_is_a_note_never_a_refusal(tmp_path, db, capsys, bundle,
                                                               target, line):
    """Owner decision 2026-11-18: the catalog comparison is the gate, not the image tag."""
    db.ledger = target
    root = make_bundle(tmp_path, ledger=bundle)
    for mode in ("--plan", "--apply"):
        assert _run(root, mode=mode) == 0
        out = capsys.readouterr().out
        assert line in out and "MISMATCH" not in out
    assert len(db.loads) == 2


def test_only_bundle_tolerates_other_target_tables(tmp_path, db):
    db.tables[("public", "new_t")] = _table("public.new_t", [["x", "int"]])
    assert _run(make_bundle(tmp_path, only=["public.child", "public.parent"])) == 0


def test_nonempty_target_is_refused_unless_allowed(tmp_path, db, capsys):
    db.user_rows = True
    root = make_bundle(tmp_path)
    with pytest.raises(guard.GuardError, match="already holds user data"):
        _run(root)
    assert db.loads == []
    assert _run(root, mode="--plan") == 1
    assert "WOULD REFUSE" in capsys.readouterr().out and db.loads == []
    assert _run(root, "--allow-nonempty-target") == 0 and len(db.loads) == 2


def test_plan_writes_nothing(tmp_path, db):
    assert _run(make_bundle(tmp_path), mode="--plan") == 0 and db.loads == []


def test_apply_needs_the_typed_context(tmp_path, db):
    root = make_bundle(tmp_path)
    args = imp._parse(["--apply", "--db", "--bundle", str(root), "--target-context", "ctx",
                       "--kubeconfig", "/k"])
    with pytest.raises(guard.GuardError, match="needs --confirm-target"):
        imp.run(args, rb.verify(root), ZONES, interactive=False)
    assert db.loads == []


def test_resume_skips_tables_marked_done(tmp_path, db, capsys):
    root = make_bundle(tmp_path)
    args = _args(root)
    args.progress_file.write_text(json.dumps({"tables": {"public.parent": {"done": True}}}))
    assert _run(root, "--skip-done", "--allow-nonempty-target") == 0
    assert [k for k, *_ in db.loads] == [("public", "child")]
    assert "public.parent — done earlier, skipped" in capsys.readouterr().out
    progress = json.loads(args.progress_file.read_text())
    assert progress["tables"]["public.child"] == {"done": True, "rows": 2}


def test_sequence_positions_come_from_the_manifest(tmp_path, db, monkeypatch):
    seen = {}
    monkeypatch.setattr(cp, "apply_sequences",
                        lambda conn, positions, seqs: seen.update(positions) or [])
    assert _run(make_bundle(tmp_path)) == 0
    assert seen == {("public", "parent_id_seq"): 500}


# ── objects ──────────────────────────────────────────────────────────────────

def _objects_bundle(tmp_path):
    root = make_bundle(tmp_path)
    items = []
    for key, body in (("kb/a.pdf", b"alpha"), ("runs/r.xlsx", b"beta")):
        sha = rb.HashingWriter()
        sha.write(body)
        with rb.open_private(root / "objects" / sha.hexdigest) as fh:
            fh.write(body)
        items.append({"key": key, "size": len(body), "sha256": sha.hexdigest,
                      "file": f"objects/{sha.hexdigest}"})
    return root, {"bucket": "agentos-ci", "items": items, "missing_at_source": 0}


def test_objects_upload_read_back_and_are_idempotent(tmp_path):
    root, objects = _objects_bundle(tmp_path)
    s3 = FakeS3(buckets={"agentos-ci"})
    assert imp.import_objects(s3, "agentos-ci", root, objects, apply=False) == 2
    assert s3.puts == 0
    assert imp.import_objects(s3, "agentos-ci", root, objects, apply=True) == 2
    assert s3.store[("agentos-ci", "kb/a.pdf")] == b"alpha" and s3.puts == 2
    assert imp.import_objects(s3, "agentos-ci", root, objects, apply=True) == 0
    assert s3.puts == 2
    assert imp.verify_objects(s3, "agentos-ci", objects) == 0
    s3.store[("agentos-ci", "kb/a.pdf")] = b"alphX"
    assert imp.verify_objects(s3, "agentos-ci", objects) == 1
    del s3.store[("agentos-ci", "runs/r.xlsx")]
    assert imp.verify_objects(s3, "agentos-ci", objects) == 2


REFS = {"bucket": "agentos-ci",
        "columns": [{"table": "public.parent", "column": "name", "type": "text", "rows": 3}],
        "notes": [{"table": "public.child", "column": "id", "rows": 1}]}


def _manifest(objects=None, refs=REFS, parts=("db", "objects")):
    db = {"tables": [{"table": "public.parent", "columns": [["id", "bigint"],
                                                             ["name", "text"]]}]}
    if refs is not None:
        db["refs"] = refs
    return {"parts": list(parts), "objects": objects, "db": db}


def _bucket_args(target, *parts):
    args = imp._parse(["--plan", *parts, "--target-bucket", target] if target else
                      ["--plan", *parts])
    imp.resolve_parts(args, {"parts": ["db", "objects"]})
    return args


def test_a_target_bucket_other_than_the_bundles_is_a_rewrite_of_the_counted_refs():
    objects = {"bucket": "agentos-ci", "items": []}
    rw = rr.check_target_bucket(_bucket_args("agentos-prod"), _manifest(objects))
    assert (rw.source, rw.target, rw.rows) == ("agentos-ci", "agentos-prod", 3)
    assert rw.columns == {"public.parent": [{"column": "name", "type": "text", "rows": 3}]}
    for same in ("agentos-ci", ""):  # same name or none ⇒ no rewrite, as before
        assert rr.check_target_bucket(_bucket_args(same), _manifest(objects)) is None
    # db-only bundle: the bucket comes from the ref counts
    rw = rr.check_target_bucket(_bucket_args("agentos-prod"), _manifest(parts=("db",)))
    assert rw.source == "agentos-ci" and rw.rows == 3
    # objects only in this run: objects go to the target, no row is touched
    rw = rr.check_target_bucket(_bucket_args("agentos-prod", "--objects"), _manifest(objects))
    assert rw.columns == {}


@pytest.mark.parametrize("objects", [{"bucket": "agentos-ci", "items": []}, None])
def test_a_db_import_into_another_bucket_needs_the_ref_counts(objects):
    with pytest.raises(imp.ConfigError, match="carries no ref counts"):
        rr.check_target_bucket(_bucket_args("agentos-prod"), _manifest(objects, refs=None))


@pytest.mark.parametrize(("change", "error"), [
    (lambda r: r["columns"][0].update(column="nope"), "public.parent.nope does not match"),
    (lambda r: r["columns"][0].update(type="jsonb"), "public.parent.name does not match"),
    (lambda r: r["columns"][0].update(table="public.child"), "public.child.name does not"),
    (lambda r: r["columns"][0].update(rows=0), "does not match"),
    (lambda r: r["columns"][0].update(rows=True), "does not match"),
    (lambda r: r["columns"].append({"table": "public.parent", "column": "id",
                                    "type": "bigint", "rows": 1}), "public.parent.id"),
    (lambda r: r.update(bucket="other-b"), "two source buckets"),
])
def test_a_malformed_refs_block_is_refused(change, error):
    refs = json.loads(json.dumps(REFS))
    change(refs)
    with pytest.raises(rb.BundleError, match=error):
        rr.check_target_bucket(_bucket_args("agentos-prod"),
                               _manifest({"bucket": "agentos-ci", "items": []}, refs))


def test_an_invalid_target_bucket_name_is_refused():
    with pytest.raises(rb.BundleError, match="not a valid bucket name"):
        rr.check_target_bucket(_bucket_args("Prod'; --"), _manifest())


def test_plan_shows_the_rewrite_and_the_notes_and_writes_nothing(tmp_path, db, capsys):
    root = make_bundle(tmp_path, refs=REFS)
    assert _run(root, "--target-bucket", "agentos-prod", mode="--plan") == 0
    out = capsys.readouterr().out
    assert db.loads == []
    assert ("refs: rewrite minio://agentos-ci/ s3://agentos-ci/ → bucket agentos-prod on "
            "1 column(s), 3 row(s)") in out
    assert "REWRITE public.parent.name (text): 3 row(s)" in out
    assert "NOTE public.child.id: 1 row(s) name 'agentos-ci' outside" in out
    assert _run(root, "--target-bucket", "agentos-ci", mode="--plan") == 0
    out = capsys.readouterr().out
    assert "REWRITE" not in out and "NOTE public.child.id" in out


class TxConn:
    """Records BEGIN/COMMIT/ROLLBACK and each UPDATE; ``rowcount`` = ``changed``."""

    def __init__(self, changed):
        self.log, self.changed = [], changed

    def transaction(self):
        conn = self

        class Tx:
            def __enter__(self):
                conn.log.append("BEGIN")

            def __exit__(self, exc_type, *_):
                conn.log.append("ROLLBACK" if exc_type else "COMMIT")
                return False
        return Tx()

    def execute(self, query, params):
        self.log.append(("UPDATE", query.as_string(None), params))
        return SimpleNamespace(rowcount=self.changed)


@pytest.mark.parametrize(("changed", "ok"), [(3, True), (2, False), (4, False)])
def test_the_rewrite_shares_the_tables_transaction_and_must_match_the_count(
        tmp_path, monkeypatch, changed, ok):
    root = make_bundle(tmp_path)
    t = rb.verify(root)["db"]["tables"][0]  # public.parent
    monkeypatch.setattr(cp, "load_table", lambda conn, *a: conn.log.append("COPY") or 3)
    conn = TxConn(changed)
    rw = rr.Rewrite("agentos-ci", "agentos-prod", {})
    refs = [{"column": "name", "type": "jsonb", "rows": 3}]
    call = lambda: imp._load_one(conn, root, t, ("public", "parent"), ["id", "name"],  # noqa: E731
                                 True, True, rw, refs)
    if ok:
        assert call() == 3
    else:
        with pytest.raises(cp.MirrorError, match=f"public.parent.name: {changed} ref row"
                           r"\(s\) rewritten, bundle counted 3 — table rolled back"):
            call()
    assert [e if isinstance(e, str) else e[0] for e in conn.log] == \
        ["BEGIN", "COPY", "UPDATE", "COMMIT" if ok else "ROLLBACK"]
    _, query, params = conn.log[2]
    assert query.startswith('UPDATE ONLY "public"."parent" SET "name" = (replace(replace(')
    assert ")::jsonb WHERE" in query and "agentos" not in query
    assert params == ["minio://agentos-ci/", "minio://agentos-prod/", "s3://agentos-ci/",
                      "s3://agentos-prod/", "minio://agentos-ci/", "s3://agentos-ci/"]


def test_no_refs_to_rewrite_keeps_the_single_load_table_transaction(tmp_path, monkeypatch):
    root = make_bundle(tmp_path)
    t = rb.verify(root)["db"]["tables"][0]
    monkeypatch.setattr(cp, "load_table", lambda conn, *a: 3)
    assert imp._load_one(object(), root, t, ("public", "parent"), ["id"], True, True,
                         None, []) == 3  # object(): no transaction() would be opened


@pytest.mark.parametrize(("typ", "cast"), [
    ("text", ")) WHERE"), ("character varying(64)", ")) WHERE"), ("json", ")::json WHERE"),
    ("jsonb", ")::jsonb WHERE"), ("text[]", ")::text[] WHERE"),
    ("character varying(20)[]", ")::text[] WHERE")])
def test_rewrite_casts_back_by_column_type(typ, cast):
    conn = TxConn(1)
    rr.rewrite_refs(conn, ("public", "t"), "c", typ, "agentos-ci", "agentos-prod")
    assert cast in conn.log[0][1]


def test_resume_refuses_tables_done_with_refs_to_another_bucket(tmp_path, db):
    root = make_bundle(tmp_path, refs=REFS)
    args = _args(root)
    args.progress_file.write_text(json.dumps({"tables": {"public.parent": {"done": True}}}))
    with pytest.raises(imp.ConfigError, match="public.parent was imported earlier with refs "
                       "to the bundle bucket, this run points them at agentos-prod"):
        _run(root, "--skip-done", "--allow-nonempty-target", "--target-bucket", "agentos-prod")
    assert db.loads == []
    args.progress_file.write_text(json.dumps(
        {"tables": {"public.parent": {"done": True, "bucket": "agentos-prod"}}}))
    with pytest.raises(imp.ConfigError, match="refs to agentos-prod, this run points them "
                       "at the bundle bucket"):
        _run(root, "--skip-done", "--allow-nonempty-target")
    assert db.loads == []


def test_resume_with_the_same_target_bucket_skips_and_records_it(tmp_path, db, monkeypatch):
    monkeypatch.setattr(imp, "_load_one", lambda conn, root, t, *a: db.loads.append(t) or
                        t["rows"])
    root = make_bundle(tmp_path, refs=REFS)
    args = _args(root)
    args.progress_file.write_text(json.dumps(
        {"tables": {"public.parent": {"done": True, "bucket": "agentos-prod"}}}))
    assert _run(root, "--skip-done", "--allow-nonempty-target",
                "--target-bucket", "agentos-prod") == 0
    assert [t["table"] for t in db.loads] == ["public.child"]
    progress = json.loads(args.progress_file.read_text())
    assert progress["tables"]["public.child"] == {"done": True, "rows": 2,
                                                  "bucket": "agentos-prod"}


def test_objects_go_to_the_target_bucket_with_keys_unchanged(tmp_path, monkeypatch, capsys):
    root, objects = _objects_bundle(tmp_path)
    s3 = FakeS3(buckets={"agentos-prod"})
    monkeypatch.setattr(imp, "s3_client", lambda args, endpoint: s3)
    manifest = {"parts": ["objects"], "objects": objects}
    zones = {"target": TARGET, "cluster": CLUSTER, "endpoint": "https://s3.invalid"}
    args = imp._parse(["--apply", "--bundle", str(root), "--target-bucket", "agentos-prod",
                       "--confirm-target", "ctx"])
    assert imp.run(args, manifest, zones, interactive=False) == 0
    assert sorted(s3.store) == [("agentos-prod", "kb/a.pdf"), ("agentos-prod", "runs/r.xlsx")]
    args = imp._parse(["--verify", "--bundle", str(root), "--target-bucket", "agentos-prod"])
    assert imp.run(args, manifest, zones, interactive=False) == 0
    s3.buckets.discard("agentos-prod")
    with pytest.raises(guard.GuardError, match="target bucket 'agentos-prod' does not exist"):
        imp.run(args, manifest, zones, interactive=False)


def test_object_corrupted_on_upload_fails(tmp_path):
    class Corrupting(FakeS3):
        def download_fileobj(self, Bucket, Key, Fileobj):  # noqa: N803
            Fileobj.write(b"garbage")
    root, objects = _objects_bundle(tmp_path)
    with pytest.raises(rb.BundleError, match="checksum mismatch after upload"):
        imp.import_objects(Corrupting(buckets={"agentos-ci"}), "agentos-ci", root, objects,
                           apply=True)


# ── images ───────────────────────────────────────────────────────────────────

D1, D2 = "sha256:" + "1" * 64, "sha256:" + "2" * 64


class FakeCrane:
    def __init__(self, before=None, after=D1):
        self.before, self.after, self.pushed = before, after, []

    def digest(self, ref):
        return self.after if self.pushed else self.before

    def push(self, layout, ref):
        self.pushed.append((layout, ref))


def test_image_digest_rules():
    assert rb.push_verified("/l", "r:t", D1, FakeCrane(before=D1), apply=True) == "SKIP"
    with pytest.raises(rb.ImageError, match="IMMUTABLE"):
        rb.push_verified("/l", "r:t", D1, FakeCrane(before=D2), apply=True)
    assert rb.push_verified("/l", "r:t", D1, FakeCrane(), apply=False) == "WOULD PUSH"
    crane = FakeCrane()
    assert rb.push_verified("/l", "r:t", D1, crane, apply=True) == "PUSHED"
    assert crane.pushed == [("/l", "r:t")]
    with pytest.raises(rb.ImageError, match="digest after push"):
        rb.push_verified("/l", "r:t", D1, FakeCrane(after=D2), apply=True)


def test_import_images_logs_in_to_the_prod_registry_only(tmp_path):
    logins, crane = [], FakeCrane()
    args = SimpleNamespace(target_ecr_prefix="222222222222.dkr.ecr.ap-southeast-1."
                           "amazonaws.com/frt/agentos", target_profile="agentos-prod")
    bad = imp.import_images(args, tmp_path, [{"name": "agentos-api", "tag": "dev-abc",
                                              "digest": D1, "layout": "images/agentos-api"}],
                            apply=True, crane=crane,
                            login=lambda host, profile, cfg: logins.append((host, profile)))
    assert logins == [("222222222222.dkr.ecr.ap-southeast-1.amazonaws.com", "agentos-prod")]
    assert crane.pushed[0][1].endswith("/frt/agentos/agentos-api:dev-abc")
    assert bad == 0


def test_parse_entry_keeps_the_promote_list_rules():
    img = rb.parse_entry("docker.io/nginxinc/nginx-unprivileged:1.29-alpine@" + D1, "t", "p")
    assert (img.kind, img.name, img.tag, img.pin) == ("upstream", "nginx-unprivileged",
                                                      "1.29-alpine", D1)
    assert rb.parse_entry("agentos-api", "dev-x", "h/frt").source_ref == "h/frt/agentos-api:dev-x"
    assert rb.parse_entry("postgresql-pgvector:17.6", "dev-x", "h").tag == "17.6"
    for bad in ("../x", "cr.io/x", "docker.io/x:1@sha256:zz"):
        with pytest.raises(rb.ImageError):
            rb.parse_entry(bad, "t", "p")


# ── purge ────────────────────────────────────────────────────────────────────

def test_purge_removes_the_bundle_its_file_and_progress(tmp_path, capsys):
    root = make_bundle(tmp_path)
    gpg = root.with_name(root.name + ".tar.gpg")
    gpg.write_bytes(b"x")
    args = imp._parse(["--purge", "--bundle", str(root)])
    args.progress_file.write_text("{}")
    assert imp.purge(args) == 0
    assert not root.exists() and not gpg.exists() and not args.progress_file.exists()
    assert "purged" in capsys.readouterr().out


def test_purge_refuses_a_directory_that_is_not_a_bundle(tmp_path):
    other = tmp_path / "agentos-relay-x"
    other.mkdir()
    with pytest.raises(imp.ConfigError, match="nothing deleted"):
        imp.purge(imp._parse(["--purge", "--bundle", str(other)]))
    assert other.exists()


# ── review pass 1 ────────────────────────────────────────────────────────────

def test_verify_images_fails_unless_every_tag_is_at_the_manifest_digest(tmp_path, capsys):
    """Item 1: --verify --images passes only when every tag is at the manifest digest."""
    args = SimpleNamespace(target_ecr_prefix="222222222222.dkr.ecr.ap-southeast-1."
                           "amazonaws.com/frt/agentos", target_profile="agentos-prod")
    img = [{"name": "agentos-api", "tag": "t", "digest": D1, "layout": "images/agentos-api"}]
    login = lambda *a: None  # noqa: E731
    assert imp.import_images(args, tmp_path, img, apply=False, verify=True,
                             crane=FakeCrane(before=D1), login=login) == 0
    for before in (None, D2):
        crane = FakeCrane(before=before)
        assert imp.import_images(args, tmp_path, img, apply=False, verify=True,
                                 crane=crane, login=login) == 1
        assert crane.pushed == []
    out = capsys.readouterr().out
    assert "absent" in out and "at " + D2 in out
    assert rb.verify_image("r:t", D1, FakeCrane(before=D1)) == "OK"


def test_run_verify_images_returns_rc_1(tmp_path, monkeypatch):
    root = make_bundle(tmp_path)
    manifest = rb.verify(root)
    manifest["parts"], manifest["images"] = ["images"], [
        {"name": "agentos-api", "tag": "t", "digest": D1, "layout": "images/agentos-api"}]
    monkeypatch.setattr(rb, "ecr_login", lambda *a: None)
    monkeypatch.setattr(rb, "Crane", lambda cfg: FakeCrane(before=None))
    args = imp._parse(["--verify", "--bundle", str(root), "--target-context", "ctx",
                       "--kubeconfig", "/k", "--target-ecr-prefix", "h/frt/agentos"])
    assert imp.run(args, manifest, ZONES, interactive=False) == 1


def test_named_part_absent_from_the_bundle_exits_2(tmp_path, capsys, monkeypatch):
    """Item 3: an explicit part the bundle does not carry is a ConfigError."""
    root = make_bundle(tmp_path)  # parts = ["db"]
    monkeypatch.setattr(cp, "Link", lambda *a, **k: pytest.fail("connected"))
    rc = imp.main(["--plan", "--images", "--bundle", str(root), "--target-context", "ctx",
                   "--kubeconfig", "/k"])
    assert rc == 2 and "--images named but the bundle carries only db" in capsys.readouterr().err


def test_no_part_flag_defaults_to_the_manifest_parts():
    args = imp._parse(["--plan"])
    imp.resolve_parts(args, {"parts": ["db", "images"]})
    assert (args.db, args.objects, args.images) == (True, False, True)
    imp.resolve_parts(args, {"parts": ["db", "images"]})  # idempotent
    assert (args.db, args.objects, args.images) == (True, False, True)


def test_plan_prints_the_ledger_of_bundle_and_target(tmp_path, db, capsys):
    """Item 6: the rehearsal can read both ledger values."""
    db.ledger = "dev-abc123"
    assert _run(make_bundle(tmp_path), mode="--plan") == 0
    assert "ledger (latest schema_migrations.version): bundle dev-abc123, target dev-abc123" \
        in capsys.readouterr().out


def test_verify_prints_catalog_notes_once(tmp_path, db, monkeypatch, capsys):
    db.ledger = "prod-def456"
    monkeypatch.setattr(cat, "additive_fills", lambda *args: {"public.parent.extra": "a default"})
    monkeypatch.setattr(cat, "table_stats", lambda conn, key: (
        {("public", "parent"): 3, ("public", "child"): 2}[key], 0))
    monkeypatch.setattr(cp, "sequence_positions",
                        lambda conn, seqs: {("public", "parent_id_seq"): 500})

    assert _run(make_bundle(tmp_path), mode="--verify") == 0

    output = capsys.readouterr().out
    assert output.count("ADDITIVE public.parent.extra") == 1
    assert output.count("NOTE ledger:") == 1
    assert "verify db: 0 mismatch(es)" in output


def test_verify_fails_when_a_sequence_is_behind_the_manifest(tmp_path, db, monkeypatch, capsys):
    """Item 9: a target sequence next < manifest next is a mismatch."""
    monkeypatch.setattr(cat, "table_stats", lambda conn, key: (
        {("public", "parent"): 3, ("public", "child"): 2}[key], 0))
    monkeypatch.setattr(cp, "check_sequences", lambda conn, seqs: [])
    root = make_bundle(tmp_path)  # manifest: public.parent_id_seq next 500
    for have, rc in ((500, 0), (501, 0), (499, 1)):
        monkeypatch.setattr(cp, "sequence_positions",
                            lambda conn, seqs, have=have: {("public", "parent_id_seq"): have})
        assert _run(root, mode="--verify") == rc
    assert "public.parent_id_seq: next value 499 < bundle 500" in capsys.readouterr().out
    monkeypatch.setattr(cp, "sequence_positions", lambda conn, seqs: {})
    assert _run(root, mode="--verify") == 1


@pytest.mark.parametrize("where", ["db", "objects", "images"])
def test_manifest_path_outside_the_bundle_is_refused(tmp_path, db, where):
    """Item 10: a ../ path in the (checksum-covered) manifest is refused before writes."""
    root = make_bundle(tmp_path)
    manifest = rb.verify(root)
    if where == "db":
        manifest["db"]["tables"][0]["file"] = "../x"
    elif where == "objects":
        manifest["objects"] = {"bucket": "b", "items": [{"key": "k", "size": 1, "sha256": "0",
                                                         "file": "../../etc/passwd"}]}
    else:
        manifest["images"] = [{"name": "n", "tag": "t", "digest": D1, "layout": "/abs"}]
    with pytest.raises(rb.BundleError, match="not inside the bundle"):
        imp.run(_args(root), manifest, ZONES, interactive=False)
    assert db.loads == []
    with pytest.raises(rb.BundleError):
        rb.bundle_path(root, "a/../../x")
    assert rb.bundle_path(root, "db/0001.copy") == root / "db" / "0001.copy"
