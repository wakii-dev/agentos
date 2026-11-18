"""prod-data-relay R-1 — the CI→EKS mirror CLIs write ONLY into dev EKS; + streaming copy.

Pure tests (no cluster, DB or S3): kubectl is a fake ``run``, S3 an in-memory fake with the
managed-transfer methods. Pins:

* a non-dev target context, a prod OR unknown source DSN / endpoint host, and a dev
  context whose cluster is not non-prod are refused BEFORE anything connects, in every
  mode (--plan included) (the prod-target path of prod-readiness
  R-9 is gone — prod goes through relay_export/relay_import);
* the removed flags (--confirm-target, --allow-nonempty-target) are rejected by argparse;
* missing bucket fails loud unless --create-bucket (no implicit create);
* a resumed run skips objects already copied; copy streams (download/upload_fileobj).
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
mcfg = importlib.import_module("mirror_config")

DEV = guard.target_from_args(None, None)
PROD_HOST = "pg.prod.example.invalid"


@pytest.fixture(autouse=True)
def zones(monkeypatch):
    monkeypatch.setenv("AGENTOS_ZONE_PROD_HOSTS", f"{PROD_HOST},.prod-s3.example.invalid")
    monkeypatch.setenv("AGENTOS_ZONE_NONPROD_HOSTS", "ci-db.example.invalid")
    monkeypatch.delenv("PROD_CLUSTER_NAME", raising=False)


def _kubectl(context="eks-agentos-dev", cluster="han1a-nonprod-agentos-eks",
             server="https://dev.example.invalid", rc=0):
    calls = []

    def run(cmd, **_):
        calls.append(cmd)
        view = {"contexts": [{"name": context, "context": {"cluster": cluster}}],
                "clusters": [{"name": cluster, "cluster": {"server": server}}]}
        return SimpleNamespace(returncode=rc, stdout=json.dumps(view) if rc == 0 else "")
    run.calls = calls
    return run


# ── ci_to_eks_mirror ─────────────────────────────────────────────────────────


def test_defaults_are_the_dev_target_and_todays_state_dir(tmp_path):
    assert DEV.context == "eks-agentos-dev" and DEV.is_dev
    args = mirror._parse(["--plan", "--source-dsn-env", "A", "--target-dsn-env", "B"])
    assert args.state_dir == mcfg.STATE_DIR == mcfg.REPO / "tmp" / "dev-eks" / "mirror"
    assert args.progress_file == mcfg.STATE_DIR / "progress.json"
    custom = mirror._parse(["--plan", "--source-dsn-env", "A", "--target-dsn-env", "B",
                            "--state-dir", str(tmp_path)])
    assert custom.progress_file == tmp_path / "progress.json"


@pytest.mark.parametrize("flag", [["--confirm-target", "x"], ["--allow-nonempty-target"]])
def test_prod_target_flags_are_gone(flag, capsys):
    with pytest.raises(SystemExit):
        mirror._parse(["--apply", "--source-dsn-env", "A", "--target-dsn-env", "B", *flag])


def _no_connect(*_a, **_k):
    raise AssertionError("must not connect")


def test_mirror_refuses_a_prod_target_context_before_connecting(monkeypatch, capsys):
    monkeypatch.setenv("MG_SRC", "host=ci-db.example.invalid dbname=a")
    monkeypatch.setenv("MG_DST", "host=127.0.0.1 dbname=b")
    monkeypatch.setattr(mirror.cp, "Links", _no_connect)
    rc = mirror.main(["--apply", "--source-dsn-env", "MG_SRC", "--target-dsn-env", "MG_DST",
                      "--target-context", "eks-agentos-prod", "--kubeconfig", "/k/prod.yaml"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "not the dev EKS cluster" in err and "relay" in err


def test_mirror_refuses_a_dev_context_that_resolves_to_a_prod_cluster(monkeypatch):
    with pytest.raises(guard.GuardError, match="is prod"):
        mirror.check_zones(DEV, "host=127.0.0.1",
                           run=_kubectl(cluster="arn:aws:eks:x:1:cluster/han1a-prod-agentos"))
    with pytest.raises(guard.GuardError, match="is unknown"):
        mirror.check_zones(DEV, "host=127.0.0.1", run=_kubectl(cluster="other"))
    run = _kubectl()
    assert mirror.check_zones(DEV, "host=127.0.0.1", run=run) is None
    assert mirror.check_zones(DEV, "host=ci-db.example.invalid", run=run) is None
    assert run.calls[0][:5] == ["kubectl", "--kubeconfig", DEV.kubeconfig, "--context",
                                "eks-agentos-dev"]


@pytest.mark.parametrize(("host", "zone"), [(PROD_HOST, "prod"),
                                            ("db.somewhere.invalid", "unknown")])
def test_mirror_plan_refuses_a_non_nonprod_source_host(monkeypatch, capsys, host, zone):
    monkeypatch.setenv("MG_SRC", f"host={host} dbname=a")
    monkeypatch.setenv("MG_DST", "host=127.0.0.1 dbname=b")
    monkeypatch.setattr(mirror.cp, "Links", _no_connect)
    monkeypatch.setattr(guard.subprocess, "run", _kubectl())
    rc = mirror.main(["--plan", "--source-dsn-env", "MG_SRC", "--target-dsn-env", "MG_DST"])
    assert rc == 2
    assert f"the source DB is {zone}" in capsys.readouterr().err


def test_mirror_plan_runs_the_context_check(monkeypatch, capsys):
    monkeypatch.setenv("MG_SRC", "host=ci-db.example.invalid dbname=a")
    monkeypatch.setenv("MG_DST", "host=127.0.0.1 dbname=b")
    monkeypatch.setattr(mirror.cp, "Links", _no_connect)
    monkeypatch.setattr(guard.subprocess, "run",
                        _kubectl(cluster="arn:aws:eks:x:1:cluster/han1a-prod-agentos"))
    rc = mirror.main(["--plan", "--source-dsn-env", "MG_SRC", "--target-dsn-env", "MG_DST"])
    assert rc == 2
    assert "context eks-agentos-dev (cluster arn:aws:eks:x:1:cluster/han1a-prod-agentos) is prod" \
        in capsys.readouterr().err


# ── ci_to_eks_objects ────────────────────────────────────────────────────────


def _obj_env(monkeypatch, endpoint="http://ci-db.example.invalid:9000"):
    for name in ("K", "SB", "SA", "SS", "TA", "TS"):
        monkeypatch.setenv(f"MG_{name}", "x" if name != "K" else "host=127.0.0.1")
    monkeypatch.setenv("MG_TE", endpoint)


OBJ_ARGS = ["--keys-dsn-env", "MG_K", "--source-bucket-env", "MG_SB",
            "--source-access-key-env", "MG_SA", "--source-secret-key-env", "MG_SS",
            "--target-access-key-env", "MG_TA", "--target-secret-key-env", "MG_TS"]


@pytest.mark.parametrize(("endpoint", "zone"), [
    ("https://bucket.prod-s3.example.invalid", "prod"),
    ("https://s3.somewhere.invalid", "unknown")])
@pytest.mark.parametrize("mode", ["--plan", "--apply"])
def test_objects_refuses_a_non_nonprod_endpoint_before_anything_connects(
        monkeypatch, capsys, endpoint, zone, mode):
    _obj_env(monkeypatch, endpoint)
    monkeypatch.setattr(guard.subprocess, "run", _kubectl())
    monkeypatch.setattr(objects, "_endpoint", _no_connect)
    rc = objects.main([mode, *OBJ_ARGS, "--target-endpoint-env", "MG_TE"])
    assert rc == 2
    assert f"--target-endpoint-env MG_TE is {zone}" in capsys.readouterr().err


def test_objects_refuses_a_non_nonprod_keys_dsn(monkeypatch, capsys):
    _obj_env(monkeypatch)
    monkeypatch.setenv("MG_K", "host=db.somewhere.invalid")
    monkeypatch.setattr(guard.subprocess, "run", _kubectl())
    rc = objects.main(["--plan", *OBJ_ARGS, "--target-endpoint-env", "MG_TE"])
    assert rc == 2 and "--keys-dsn-env is unknown" in capsys.readouterr().err


def test_objects_plan_runs_the_context_check(monkeypatch, capsys):
    _obj_env(monkeypatch)
    monkeypatch.setattr(guard.subprocess, "run", _kubectl(cluster="other"))
    rc = objects.main(["--plan", *OBJ_ARGS, "--target-endpoint-env", "MG_TE"])
    assert rc == 2
    assert "context eks-agentos-dev (cluster other) is unknown" in capsys.readouterr().err


def test_objects_refuses_a_non_dev_target_context(monkeypatch, capsys):
    _obj_env(monkeypatch)
    rc = objects.main(["--apply", *OBJ_ARGS, "--target-endpoint-env", "MG_TE",
                       "--target-context", "eks-agentos-prod", "--kubeconfig", "/k/p.yaml"])
    assert rc == 2
    assert "not the dev EKS cluster" in capsys.readouterr().err


def test_source_and_target_both_dev_minio_is_refused(monkeypatch, capsys):
    _obj_env(monkeypatch)
    rc = objects.main(["--plan", *OBJ_ARGS])
    assert rc == 2
    assert "both be the dev EKS MinIO" in capsys.readouterr().err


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
    return SimpleNamespace(**{**dict(plan=False, verify=False, apply=True,
                                     create_bucket=False), **kw})


def _source():
    return FakeS3({("b", k): f"bytes of {k}".encode() * 3 for k in KEYS})


def test_missing_bucket_fails_loud_without_create_bucket(capsys):
    src, dst = _source(), FakeS3(buckets=set(), etag_prefix="dst")
    with pytest.raises(guard.GuardError, match="--create-bucket"):
        objects.run(_args(), src, "b", dst, "b", _found())
    assert dst.created == [] and dst.puts == 0
    assert objects.run(_args(plan=True, apply=False), src, "b", dst, "b", _found()) == 0
    assert "MISSING" in capsys.readouterr().out and dst.created == []
    assert objects.run(_args(create_bucket=True), src, "b", dst, "b", _found()) == 0
    assert dst.created == ["b"] and dst.puts == 3


def test_bucket_probe_error_other_than_absent_is_not_a_create():
    class Denied(FakeS3):
        def head_bucket(self, Bucket):  # noqa: N803
            raise NotFound("AccessDenied")
    with pytest.raises(NotFound):
        objects.ensure_bucket(Denied(), "b", create=True)


def test_resume_skips_objects_already_copied_and_streams_with_sha(capsys):
    src, dst = _source(), FakeS3(buckets={"b"}, etag_prefix="dst")
    objects.copy_one(src, "b", dst, "b", KEYS[0])  # a first run dropped after one object
    assert dst.puts == 1
    body = src.store[("b", KEYS[0])]
    assert dst.meta[("b", KEYS[0])][objects.META_SHA256] == hashlib.sha256(body).hexdigest()
    assert objects.run(_args(), src, "b", dst, "b", _found()) == 0
    assert dst.puts == 3  # only the two missing ones
    assert "present 1 · to copy 2" in capsys.readouterr().out
    assert objects.run(_args(), src, "b", dst, "b", _found()) == 0
    assert dst.puts == 3
    for key in KEYS:
        assert dst.store[("b", key)] == src.store[("b", key)]


def test_corrupted_upload_is_detected():
    class Corrupting(FakeS3):
        def download_fileobj(self, Bucket, Key, Fileobj):  # noqa: N803
            Fileobj.write(b"garbage")
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        objects.copy_one(_source(), "b", Corrupting(buckets={"b"}), "b", KEYS[0])
