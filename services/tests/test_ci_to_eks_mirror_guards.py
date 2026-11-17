"""prod-readiness R-9 — write guards + streaming copy of the CI→EKS mirror CLIs.

Pure tests (no cluster, DB or S3): kubectl is a fake ``run``, the DB a fake connection,
S3 an in-memory fake with the managed-transfer methods. Pins:

* wrong / unknown context refused; non-dev context without typed confirmation refused;
* target DB / bucket that already holds user data refused unless --allow-nonempty-target;
* missing bucket fails loud unless --create-bucket (no implicit create);
* a resumed run skips objects already copied; copy streams (download/upload_fileobj);
* defaults (no new flags) = dev EKS context, no guards, today's state dir.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "data"))

guard = importlib.import_module("_mirror_guard")
mirror = importlib.import_module("ci_to_eks_mirror")
objects = importlib.import_module("ci_to_eks_objects")
okeys = importlib.import_module("_objects_keys")
mcfg = importlib.import_module("mirror_config")

PROD = guard.Target("eks-agentos-prod", "/k/prod.yaml")
DEV = guard.target_from_args(None, None)


def _kubectl(context="eks-agentos-prod", cluster="prod-cluster",
             server="https://prod.example.invalid", rc=0):
    calls = []

    def run(cmd, **_):
        calls.append(cmd)
        view = {"contexts": [{"name": context, "context": {"cluster": cluster}}],
                "clusters": [{"name": cluster, "cluster": {"server": server}}]}
        return SimpleNamespace(returncode=rc, stdout=json.dumps(view) if rc == 0 else "")
    run.calls = calls
    return run


# ── cluster guard ────────────────────────────────────────────────────────────


def test_defaults_are_the_dev_target_with_no_guard_and_todays_state_dir(tmp_path):
    assert DEV.context == "eks-agentos-dev" and DEV.is_dev
    assert DEV.kubeconfig == mcfg.eks_kubeconfig()
    run = _kubectl()
    assert guard.cluster_guard(DEV, None, run=run, interactive=False) is None
    assert run.calls == []  # dev default: no kubectl, no prompt (today's behaviour)
    args = mirror._parse(["--plan", "--source-dsn-env", "A", "--target-dsn-env", "B"])
    assert args.state_dir == mcfg.STATE_DIR == mcfg.REPO / "tmp" / "dev-eks" / "mirror"
    assert args.progress_file == mcfg.STATE_DIR / "progress.json"
    assert args.target_context is None and not args.allow_nonempty_target
    custom = mirror._parse(["--plan", "--source-dsn-env", "A", "--target-dsn-env", "B",
                            "--state-dir", str(tmp_path)])
    assert custom.progress_file == tmp_path / "progress.json"


def test_dev_context_in_another_kubeconfig_is_not_dev():
    assert not guard.Target("eks-agentos-dev", "/k/other.yaml").is_dev


def test_unknown_context_is_refused():
    with pytest.raises(guard.GuardError, match="not in kubeconfig"):
        guard.cluster_guard(PROD, "eks-agentos-prod", run=_kubectl(rc=1))


def test_kubeconfig_resolving_another_context_is_refused():
    with pytest.raises(guard.GuardError, match="not 'eks-agentos-prod'"):
        guard.cluster_guard(PROD, "eks-agentos-prod", run=_kubectl(context="eks-agentos-dev"))
    with pytest.raises(guard.GuardError, match="no cluster with a server"):
        guard.cluster_guard(PROD, "eks-agentos-prod", run=_kubectl(server=""))


def test_non_dev_context_needs_the_typed_name():
    run = _kubectl()
    with pytest.raises(guard.GuardError, match="needs --confirm-target"):
        guard.cluster_guard(PROD, None, run=run, interactive=False)
    with pytest.raises(guard.GuardError, match="does not match"):
        guard.cluster_guard(PROD, "eks-agentos-dev", run=run)
    with pytest.raises(guard.GuardError, match="did not match"):
        guard.cluster_guard(PROD, None, run=run, interactive=True, ask=lambda _: "yes")
    prompts = []
    cluster = guard.cluster_guard(PROD, None, run=run, interactive=True,
                                  ask=lambda p: prompts.append(p) or "eks-agentos-prod")
    assert cluster.server == "https://prod.example.invalid"
    assert "prod-cluster" in prompts[0]
    assert guard.cluster_guard(PROD, "eks-agentos-prod", run=run).cluster == "prod-cluster"
    assert run.calls[0][:5] == ["kubectl", "--kubeconfig", "/k/prod.yaml", "--context",
                                "eks-agentos-prod"]


def test_mirror_apply_refuses_before_connecting(monkeypatch, capsys):
    monkeypatch.setenv("MIRROR_G_SRC", "host=ci.example.invalid dbname=a")
    monkeypatch.setenv("MIRROR_G_DST", "host=127.0.0.1 dbname=b")

    def no_connect(*_a, **_k):
        raise AssertionError("must not connect")
    monkeypatch.setattr(mirror.cp, "Links", no_connect)
    monkeypatch.setattr(guard.subprocess, "run", _kubectl())
    monkeypatch.setattr(guard.sys.stdin, "isatty", lambda: False, raising=False)
    rc = mirror.main(["--apply", "--source-dsn-env", "MIRROR_G_SRC", "--target-dsn-env",
                      "MIRROR_G_DST", "--target-context", "eks-agentos-prod",
                      "--kubeconfig", "/k/prod.yaml"])
    assert rc == 2
    assert "--confirm-target" in capsys.readouterr().err


# ── overwrite guard: DB ──────────────────────────────────────────────────────


class FakeConn:
    def __init__(self, rows: dict[str, bool]):
        self.rows, self._next = rows, None

    def execute(self, query, params=None):
        text = query if isinstance(query, str) else repr(query)
        if "to_regclass" in text:
            self._next = (params[0] if params[0] in self.rows else None,)
        else:
            name = next(n for n in self.rows if n.split(".")[1] in text)
            self._next = (self.rows[name],)
        return self

    def fetchone(self):
        return self._next


def test_nonempty_target_db_is_refused_unless_allowed():
    conn = FakeConn({"public.runs": True, "public.audit_events": False})
    with pytest.raises(guard.GuardError, match=r"user data \(public\.runs\).*TRUNCATE"):
        guard.check_db_target(PROD, conn, allow_nonempty=False)
    assert guard.check_db_target(PROD, conn, allow_nonempty=True) == ["public.runs"]
    # Fresh (migrated, unused) target: tables exist, no rows ⇒ allowed.
    empty = FakeConn({t: False for t in guard.USER_DATA_TABLES})
    assert guard.check_db_target(PROD, empty, allow_nonempty=False) == []
    # Dev default keeps today's behaviour: overwritten, only reported.
    assert guard.check_db_target(DEV, conn, allow_nonempty=False) == ["public.runs"]


# ── objects ──────────────────────────────────────────────────────────────────


class NotFound(Exception):
    def __init__(self, code="404"):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeS3:
    """In-memory S3: head/get/put + managed transfer + list + buckets."""

    def __init__(self, objects=None, etag_prefix="src", buckets=None):
        self.store = dict(objects or {})
        self.meta: dict = {}
        self.puts = 0
        self.etag_prefix = etag_prefix
        self.buckets = set(buckets if buckets is not None else {b for b, _ in self.store})
        self.created: list[str] = []

    def head_object(self, Bucket, Key):  # noqa: N803 — boto3 signature
        if (Bucket, Key) not in self.store:
            raise NotFound()
        body = self.store[(Bucket, Key)]
        return {"ContentLength": len(body), "Metadata": self.meta.get((Bucket, Key), {}),
                "ETag": f'"{self.etag_prefix}-{hashlib.md5(body).hexdigest()}"'}

    def get_object(self, Bucket, Key):  # noqa: N803
        raise AssertionError("copy must stream (download_fileobj), not get_object().read()")

    def download_fileobj(self, Bucket, Key, Fileobj):  # noqa: N803
        body = self.store[(Bucket, Key)]
        for i in range(0, max(len(body), 1), 4):
            Fileobj.write(body[i:i + 4])

    def upload_fileobj(self, Fileobj, Bucket, Key, ExtraArgs=None):  # noqa: N803
        self.store[(Bucket, Key)] = Fileobj.read()
        self.meta[(Bucket, Key)] = (ExtraArgs or {}).get("Metadata") or {}
        self.buckets.add(Bucket)
        self.puts += 1

    def put_object(self, Bucket, Key, Body, Metadata=None, **_):  # noqa: N803
        self.store[(Bucket, Key)] = Body
        self.meta[(Bucket, Key)] = Metadata or {}
        self.buckets.add(Bucket)

    def list_objects_v2(self, Bucket, Prefix="", ContinuationToken=None):  # noqa: N803
        keys = sorted(k for b, k in self.store if b == Bucket and k.startswith(Prefix))
        return {"Contents": [{"Key": k} for k in keys], "IsTruncated": False}

    def head_bucket(self, Bucket):  # noqa: N803
        if Bucket not in self.buckets:
            raise NotFound("404")
        return {}

    def create_bucket(self, Bucket):  # noqa: N803
        self.buckets.add(Bucket)
        self.created.append(Bucket)


KEYS = ("kb/a.pdf", "kb/b.pdf", "runs/r1.xlsx")


def _found(keys=KEYS):
    return SimpleNamespace(objects={("b", k) for k in keys})


def _args(**kw):
    base = dict(plan=False, verify=False, apply=True, create_bucket=False,
                allow_nonempty_target=False, target_prefix="")
    return SimpleNamespace(**{**base, **kw})


def _source():
    return FakeS3({("b", k): f"bytes of {k}".encode() * 3 for k in KEYS})


def test_missing_bucket_fails_loud_without_create_bucket(capsys):
    src, dst = _source(), FakeS3(buckets=set(), etag_prefix="dst")
    with pytest.raises(guard.GuardError, match="--create-bucket"):
        objects.run(_args(), src, "b", dst, "b", _found(), PROD)
    assert dst.created == [] and dst.puts == 0
    assert objects.run(_args(plan=True, apply=False), src, "b", dst, "b", _found(), PROD) == 0
    assert "MISSING" in capsys.readouterr().out and dst.created == []
    assert objects.run(_args(create_bucket=True), src, "b", dst, "b", _found(), PROD) == 0
    assert dst.created == ["b"] and dst.puts == 3


def test_bucket_probe_error_other_than_absent_is_not_a_create():
    class Denied(FakeS3):
        def head_bucket(self, Bucket):  # noqa: N803
            raise NotFound("AccessDenied")
    with pytest.raises(NotFound):
        objects.ensure_bucket(Denied(), "b", create=True)


def test_nonempty_target_bucket_is_refused_unless_allowed():
    src = _source()
    dst = FakeS3({("b", "someone/else.pdf"): b"user upload"}, etag_prefix="dst")
    with pytest.raises(guard.GuardError, match="did not write"):
        objects.run(_args(), src, "b", dst, "b", _found(), PROD)
    assert dst.puts == 0
    assert objects.run(_args(allow_nonempty_target=True), src, "b", dst, "b",
                       _found(), PROD) == 0
    assert dst.puts == 3
    # Dev default: today's behaviour (no overwrite guard).
    dev_dst = FakeS3({("b", "someone/else.pdf"): b"x"}, etag_prefix="dst")
    assert objects.run(_args(), src, "b", dev_dst, "b", _found(), DEV) == 0


def test_resume_skips_objects_already_copied_and_streams_with_sha(capsys):
    src, dst = _source(), FakeS3(buckets={"b"}, etag_prefix="dst")
    # A first run dropped after one object (port-forward died).
    objects.copy_one(src, "b", dst, "b", KEYS[0])
    assert dst.puts == 1
    body = src.store[("b", KEYS[0])]
    assert dst.meta[("b", KEYS[0])][objects.META_SHA256] == hashlib.sha256(body).hexdigest()
    # Re-run against a NON-dev target: the mirror's own object is not "user data".
    assert objects.run(_args(), src, "b", dst, "b", _found(), PROD) == 0
    assert dst.puts == 3  # only the two missing ones
    assert "present 1 · to copy 2" in capsys.readouterr().out
    assert objects.run(_args(), src, "b", dst, "b", _found(), PROD) == 0
    assert dst.puts == 3
    for key in KEYS:
        assert dst.store[("b", key)] == src.store[("b", key)]


def test_corrupted_upload_is_detected():
    class Corrupting(FakeS3):
        def download_fileobj(self, Bucket, Key, Fileobj):  # noqa: N803
            Fileobj.write(b"garbage")
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        objects.copy_one(_source(), "b", Corrupting(buckets={"b"}), "b", KEYS[0])


def test_objects_apply_cluster_guard_runs_before_anything_connects(monkeypatch, capsys):
    for name in ("K", "SB", "SA", "SS", "TA", "TS", "TE"):
        monkeypatch.setenv(f"MG_{name}", "x" if name != "K" else "host=127.0.0.1")
    monkeypatch.setattr(guard.subprocess, "run", _kubectl(rc=1))
    rc = objects.main(["--apply", "--keys-dsn-env", "MG_K", "--source-endpoint-env", "MG_TE",
                       "--source-bucket-env", "MG_SB", "--source-access-key-env", "MG_SA",
                       "--source-secret-key-env", "MG_SS", "--target-access-key-env", "MG_TA",
                       "--target-secret-key-env", "MG_TS", "--target-endpoint-env", "MG_TE",
                       "--target-context", "eks-agentos-prod", "--kubeconfig", "/k/p.yaml",
                       "--confirm-target", "eks-agentos-prod"])
    assert rc == 2
    assert "not in kubeconfig" in capsys.readouterr().err


def test_source_and_target_both_dev_minio_is_refused(monkeypatch, capsys):
    for name in ("K", "SB", "SA", "SS", "TA", "TS"):
        monkeypatch.setenv(f"MG_{name}", "x")
    rc = objects.main(["--plan", "--keys-dsn-env", "MG_K", "--source-bucket-env", "MG_SB",
                       "--source-access-key-env", "MG_SA", "--source-secret-key-env", "MG_SS",
                       "--target-access-key-env", "MG_TA", "--target-secret-key-env", "MG_TS"])
    assert rc == 2
    assert "both be the dev EKS MinIO" in capsys.readouterr().err


def test_plan_describes_target_and_guards():
    assert "dev default" in guard.describe(DEV)
    line = guard.describe(PROD, run=_kubectl())
    assert "prod-cluster" in line and "https://prod.example.invalid" in line
    assert "WOULD REFUSE" in guard.describe(PROD, run=_kubectl(rc=1))
