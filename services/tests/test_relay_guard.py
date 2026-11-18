"""prod-data-relay R-1 — zone guards of relay_export (non-prod only) and relay_import
(prod only). Pure: kubectl is a fake ``run``, no DB/S3/registry is reached.

Each refusal runs through the tool's own ``check_zones`` so removing the guard call (or
``_mirror_guard.require_zone``) turns these red.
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

guard = importlib.import_module("_mirror_guard")
export = importlib.import_module("relay_export")
imp = importlib.import_module("relay_import")
mcfg = importlib.import_module("mirror_config")

DEV_ECR = "111111111111.dkr.ecr.ap-southeast-1.amazonaws.com"
PROD_ECR = "222222222222.dkr.ecr.ap-southeast-1.amazonaws.com"
DEV_CLUSTER = "arn:aws:eks:ap-southeast-1:1:cluster/han1a-nonprod-agentos-eks"
PROD_CLUSTER = "arn:aws:eks:ap-southeast-1:2:cluster/han1a-prod-agentos"


@pytest.fixture(autouse=True)
def zones(monkeypatch):
    monkeypatch.setenv("AGENTOS_ZONE_NONPROD_HOSTS", "ci-db.example.invalid,.ci-s3.invalid")
    monkeypatch.setenv("AGENTOS_ZONE_PROD_HOSTS", "pg.prod.invalid,.fci-prod.invalid")
    monkeypatch.setenv("AGENTOS_ZONE_NONPROD_REGISTRIES", DEV_ECR)
    monkeypatch.setenv("AGENTOS_ZONE_PROD_REGISTRIES", PROD_ECR)
    monkeypatch.delenv("PROD_CLUSTER_NAME", raising=False)
    monkeypatch.setenv("R_DSN", "host=127.0.0.1 port=15432 dbname=agentos")
    monkeypatch.setenv("R_S3", "http://127.0.0.1:19000")
    for name in ("R_BUCKET", "R_AK", "R_SK"):
        monkeypatch.setenv(name, "x")


def kubectl(cluster: str, context: str = "ctx"):
    def run(cmd, **_):
        view = {"contexts": [{"name": context, "context": {"cluster": cluster}}],
                "clusters": [{"name": cluster, "cluster": {"server": "https://k.invalid"}}]}
        return SimpleNamespace(returncode=0, stdout=json.dumps(view))
    return run


def export_args(*extra: str):
    return export._parse(["--plan", "--source-context", "ctx", "--kubeconfig", "/k/c.yaml",
                          "--source-dsn-env", "R_DSN", "--source-endpoint-env", "R_S3",
                          "--source-bucket-env", "R_BUCKET", "--source-access-key-env", "R_AK",
                          "--source-secret-key-env", "R_SK", "--image-tag", "dev-abc",
                          "--source-ecr-prefix", f"{DEV_ECR}/frt/agentos", *extra])


def import_args(*extra: str):
    return imp._parse(["--plan", "--target-context", "ctx", "--kubeconfig", "/k/p.yaml",
                       "--target-dsn-env", "R_DSN", "--target-endpoint-env", "R_S3",
                       "--target-access-key-env", "R_AK", "--target-secret-key-env", "R_SK",
                       "--target-ecr-prefix", f"{PROD_ECR}/frt/agentos", *extra])


MANIFEST = {"parts": ["db", "objects", "images"]}


# ── classification ───────────────────────────────────────────────────────────

def test_classification_and_loopback_takes_the_context_zone():
    t = mcfg.zone_table()
    assert guard.host_zone("ci-db.example.invalid", table=t) == "nonprod"
    assert guard.host_zone("bucket.fci-prod.invalid", table=t) == "prod"
    assert guard.host_zone("elsewhere.invalid", table=t) == "unknown"
    for loop in ("127.0.0.1", "127.9.9.9", "::1", "localhost", "/var/run/pg"):
        assert guard.host_zone(loop, "prod", t) == "prod"
        assert guard.host_zone(loop, table=t) == "unknown"
    assert guard.dsn_zone("host=127.0.0.1,ci-db.example.invalid", "prod", t) == "unknown"
    assert guard.dsn_zone("dbname=x", "nonprod", t) == "nonprod"  # default socket
    assert guard.endpoint_zone("https://x.fci-prod.invalid:443/b", table=t) == "prod"
    assert guard.registry_zone(f"{PROD_ECR}/frt/agentos", t) == "prod"
    assert guard.registry_zone("docker.io/library/redis", t) == "public"
    assert guard.registry_zone("ghcr.io/x", t) == "unknown"
    assert guard.cluster_zone(guard.Cluster("c", PROD_CLUSTER, "s"), t) == "prod"
    assert guard.cluster_zone(guard.Cluster("c", DEV_CLUSTER, "s"), t) == "nonprod"


def test_a_name_in_both_zones_is_a_config_error(monkeypatch):
    monkeypatch.setenv("AGENTOS_ZONE_PROD_HOSTS", "ci-db.example.invalid")
    with pytest.raises(mcfg.ConfigError, match="more than one zone"):
        mcfg.zone_table()


# ── relay_export: non-prod only ──────────────────────────────────────────────

def test_export_accepts_an_all_nonprod_run():
    zones = export.check_zones(export_args(), run=kubectl(DEV_CLUSTER))
    assert zones["cluster"] == DEV_CLUSTER and len(zones["images"]) == 10


def test_export_refuses_a_prod_context():
    with pytest.raises(guard.GuardError, match="is prod.*relay"):
        export.check_zones(export_args(), run=kubectl(PROD_CLUSTER))


def test_export_refuses_an_unknown_cluster():
    with pytest.raises(guard.GuardError, match="is unknown"):
        export.check_zones(export_args(), run=kubectl("some-other-cluster"))


def test_export_refuses_a_prod_db_host(monkeypatch):
    monkeypatch.setenv("R_DSN", "host=pg.prod.invalid dbname=agentos")
    with pytest.raises(guard.GuardError, match="source DB is prod"):
        export.check_zones(export_args(), run=kubectl(DEV_CLUSTER))


def test_export_refuses_a_prod_object_store(monkeypatch):
    monkeypatch.setenv("R_S3", "https://s3.fci-prod.invalid")
    with pytest.raises(guard.GuardError, match="source object store is prod"):
        export.check_zones(export_args(), run=kubectl(DEV_CLUSTER))


def test_export_refuses_a_prod_or_unknown_registry():
    with pytest.raises(guard.GuardError, match="is prod"):
        export.check_zones(export_args("--source-ecr-prefix", f"{PROD_ECR}/frt/agentos"),
                           run=kubectl(DEV_CLUSTER))
    with pytest.raises(guard.GuardError, match="image ghcr.io/x/y:1 is unknown"):
        export.check_zones(export_args("--image-list", "agentos-api ghcr.io/x/y:1"),
                           run=kubectl(DEV_CLUSTER))


def test_export_main_refuses_before_any_connection(monkeypatch, capsys):
    monkeypatch.setattr(guard.subprocess, "run", kubectl(PROD_CLUSTER))
    monkeypatch.setattr(export.cp, "Link", lambda *a, **k: pytest.fail("connected"))
    rc = export.main(["--plan", "--db", "--source-context", "ctx", "--kubeconfig", "/k",
                      "--source-dsn-env", "R_DSN"])
    assert rc == 2 and "is prod" in capsys.readouterr().err


# ── relay_import: prod only ──────────────────────────────────────────────────

def test_import_accepts_an_all_prod_run():
    zones = imp.check_zones(import_args(), MANIFEST, run=kubectl(PROD_CLUSTER))
    assert zones["cluster"].cluster == PROD_CLUSTER and zones["dsn"]


def test_import_refuses_a_nonprod_context():
    with pytest.raises(guard.GuardError, match="is nonprod"):
        imp.check_zones(import_args(), MANIFEST, run=kubectl(DEV_CLUSTER))


def test_import_refuses_a_nonprod_object_store(monkeypatch):
    monkeypatch.setenv("R_S3", "https://minio.ci-s3.invalid")
    with pytest.raises(guard.GuardError, match="target object store is nonprod"):
        imp.check_zones(import_args(), MANIFEST, run=kubectl(PROD_CLUSTER))


def test_import_refuses_a_remote_or_nonprod_db(monkeypatch):
    monkeypatch.setenv("R_DSN", "host=ci-db.example.invalid dbname=agentos")
    with pytest.raises(Exception, match="refusing a remote target"):
        imp.check_zones(import_args(), MANIFEST, run=kubectl(PROD_CLUSTER))


def test_import_refuses_a_nonprod_registry():
    with pytest.raises(guard.GuardError, match="is nonprod"):
        imp.check_zones(import_args("--target-ecr-prefix", f"{DEV_ECR}/frt/agentos"),
                        MANIFEST, run=kubectl(PROD_CLUSTER))


def test_import_requires_an_explicit_context_and_kubeconfig():
    args = imp._parse(["--plan"])
    with pytest.raises(mcfg.ConfigError, match="--target-context, --kubeconfig"):
        imp.check_zones(args, MANIFEST, run=kubectl(PROD_CLUSTER))


def test_import_checks_only_the_parts_the_bundle_carries():
    args = imp._parse(["--plan", "--target-context", "ctx", "--kubeconfig", "/k"])
    zones = imp.check_zones(args, {"parts": []}, run=kubectl(PROD_CLUSTER))
    assert "dsn" not in zones and "endpoint" not in zones


# ── review pass 1 ────────────────────────────────────────────────────────────

def test_export_objects_alone_classifies_and_sets_the_dsn(monkeypatch):
    """Item 2: --objects without --db still zone-checks the discovery DSN."""
    args = export._parse(["--plan", "--objects", "--source-context", "ctx", "--kubeconfig",
                          "/k", "--source-dsn-env", "R_DSN", "--source-endpoint-env", "R_S3",
                          "--source-bucket-env", "R_BUCKET", "--source-access-key-env", "R_AK",
                          "--source-secret-key-env", "R_SK"])
    zones = export.check_zones(args, run=kubectl(DEV_CLUSTER))
    assert zones["dsn"] == "host=127.0.0.1 port=15432 dbname=agentos"
    monkeypatch.setenv("R_DSN", "host=pg.prod.invalid dbname=agentos")
    with pytest.raises(guard.GuardError, match="source DB is prod"):
        export.check_zones(args, run=kubectl(DEV_CLUSTER))


def test_hostaddr_of_a_target_dsn_is_checked():
    """Item 4: libpq connects to hostaddr — a remote hostaddr is a remote target."""
    cp = importlib.import_module("_mirror_copy")
    with pytest.raises(cp.MirrorError, match="refusing a remote target"):
        cp.assert_local_target("host=localhost hostaddr=10.1.2.3 dbname=x")
    assert cp.assert_local_target("host=localhost hostaddr=127.0.0.1 dbname=x") is None
    assert cp.assert_local_target("host=/tmp dbname=x") is None
    with pytest.raises(cp.MirrorError, match="does not parse"):
        cp.assert_local_target("host='unterminated")
