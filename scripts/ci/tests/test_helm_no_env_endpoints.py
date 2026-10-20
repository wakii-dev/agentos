"""TD-0358: the base api/worker charts name no Redis endpoint; the kind value lives in values-local.

A base default pointing at the kind namespace (redis.agentos-infra…) made a deployer who
applied an env overlay to the api only leave the WORKER publishing run/step events into a
Redis that does not exist — events lost silently. The endpoint now lives only in overlays.

The other kind endpoints still in the base files (Temporal / Keycloak / MinIO / api-internal)
are a RATCHET: the set may shrink, never grow — a new `*.svc.cluster.local` default in a base
values.yaml goes RED here.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
HELM = ROOT / "infra/helm"
CHARTS = ("agentos-api", "agentos-worker")
REDIS_KEYS = ("REDIS_URL", "AGENTOS_REDIS_PUBSUB_URL")
ENV_OVERLAYS = sorted(HELM.glob("values-*.yaml"))

# Residual kind endpoints still defaulted in base values.yaml (ratchet — shrink only).
_RESIDUAL = {
    "agentos-api": {
        "AGENTOS_TEMPORAL_HOST", "AGENTOS_KEYCLOAK_ISSUER", "AGENTOS_KEYCLOAK_INTERNAL_URL",
        "AGENTOS_KEYCLOAK_JWKS_URL", "AGENTOS_S3_ENDPOINT",
    },
    "agentos-worker": {
        "AGENTOS_TEMPORAL_HOST", "AGENTOS_KEYCLOAK_ISSUER", "AGENTOS_KEYCLOAK_INTERNAL_URL",
        "AGENTOS_KEYCLOAK_JWKS_URL", "AGENTOS_S3_ENDPOINT", "AGENTOS_API_INTERNAL_URL",
        "AGENTOS_API_BASE",
    },
}


def _env(path: Path) -> dict:
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("env") or {}


@pytest.mark.parametrize("chart", CHARTS)
def test_base_values_name_no_redis_endpoint(chart: str) -> None:
    env = _env(HELM / chart / "values.yaml")
    for key in REDIS_KEYS:
        assert key not in env, f"{chart}/values.yaml must not default {key} (TD-0358)"
    assert not any("redis" in str(v).lower() and "://" in str(v) for v in env.values())


@pytest.mark.parametrize("chart", CHARTS)
def test_no_new_cluster_endpoint_in_base_values(chart: str) -> None:
    env = _env(HELM / chart / "values.yaml")
    endpoints = {
        k for k, v in env.items()
        if "svc.cluster.local" in str(v) or "agentos-infra" in str(v)
    }
    assert endpoints <= _RESIDUAL[chart], sorted(endpoints - _RESIDUAL[chart])


@pytest.mark.parametrize("chart", CHARTS)
def test_the_local_overlay_carries_the_kind_redis(chart: str) -> None:
    env = _env(HELM / chart / "values-local.yaml")
    for key in REDIS_KEYS:
        assert env.get(key) == "redis://redis.agentos-infra.svc.cluster.local:6379/0"


@pytest.mark.parametrize("path", ENV_OVERLAYS, ids=[p.name for p in ENV_OVERLAYS])
def test_every_env_overlay_sets_its_own_redis(path: Path) -> None:
    env = _env(path)
    for key in REDIS_KEYS:
        assert env.get(key, "").startswith(("redis://", "rediss://")), (path.name, key)


@pytest.mark.skipif(shutil.which("helm") is None, reason="helm CLI not installed")
@pytest.mark.parametrize("chart", CHARTS)
def test_helm_renders_redis_only_with_the_local_overlay(chart: str) -> None:
    def render(*files: str) -> str:
        args = ["helm", "template", "t", str(HELM / chart)]
        for f in files:
            args += ["-f", str(HELM / chart / f)]
        args += ["--set", "secrets.AGENTOS_DB_URL=postgresql://render-only"]
        return subprocess.run(args, check=True, capture_output=True, text=True).stdout

    base = render("values.yaml")
    local = render("values.yaml", "values-local.yaml")
    for key in REDIS_KEYS:
        assert f"  {key}:" not in base
        assert f'  {key}: "redis://redis.agentos-infra.svc.cluster.local:6379/0"' in local
