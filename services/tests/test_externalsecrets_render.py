"""T-2 / R-3 of spec ``prod-readiness``: production secrets come from ExternalSecrets only.

Renders the five app charts with ``helm template`` (no cluster contacted):

* ESO on — every key DevOps §7.1 lists is mapped exactly once, to the Vault path/property
  documented in each ``templates/externalsecret.yaml``; the ExternalSecret target is the
  Secret name the pods consume; no plain ``Secret`` of the same name renders beside it (one
  source); no ``cnpg-rw`` host and no dead ``AGENTOS_KEYCLOAK_CLIENT_SECRET``; unknown
  environment facts (DB host/name) fail loud.
* ESO off (default) — the render is the one at ``HEAD`` (dev EKS unchanged), modulo values
  the chart generates randomly and the worker's dropped dead placeholder.

Removing one mapping from a template turns ``test_each_key_is_mapped_exactly_once`` red.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tarfile
from io import BytesIO
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
HELM = ROOT / "infra" / "helm"

pytestmark = pytest.mark.skipif(
    shutil.which("helm") is None, reason="helm is not installed in this environment"
)

ESO = ("--set", "externalSecrets.useExternalSecrets=true")
DB = ("--set-string", "externalSecrets.db.host=pg-pooler.example",
      "--set-string", "externalSecrets.db.name=agentos")
JWKS = '{"keys":[{"kty":"RSA","kid":"t","n":"x","e":"AQAB"}]}'

# ENV key → (Vault path relative to kv/agentos, property). The one expected table.
_SHARED = {
    "REDIS_URL": ("redis", "url"),
    "AGENTOS_REDIS_PUBSUB_URL": ("redis", "pubsub_url"),
    "AGENTOPS_VAULT_KEY": ("vault", "transit_key"),
    "BROWSER_WORKER_INTERNAL_TOKEN": ("browser-worker", "internal_token"),
    "AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET": ("keycloak", "admin_client_secret"),
    "AGENTOS_FPTCHAT_BOT_TOKEN": ("fptchat", "bot_token"),
    "AGENTOS_EDGE_SIGNING_KEY": ("edge-signing", "private_key"),
    "AGENTOS_S3_ACCESS_KEY": ("s3", "access_key"),
    "AGENTOS_S3_SECRET_KEY": ("s3", "secret_key"),
    "ANTHROPIC_API_KEY": ("llm", "anthropic_api_key"),
    "AGENTOS_RERANK_API_KEY": ("llm", "rerank_api_key"),
    "AGENTOS_LOG_CENTER_AUTH": ("log-center", "auth"),
}
EXPECTED: dict[str, dict[str, tuple[str, str] | None]] = {
    # None = templated DSN (built from db username/password, asserted separately).
    "agentos-api": {**_SHARED, "AGENTOS_DB_URL": None, "AGENTOS_DB_MIGRATE_URL": None},
    "agentos-worker": {
        **_SHARED,
        "AGENTOS_DB_URL": None,
        "AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP": ("keycloak", "client_secret_fptshop"),
        "AGENTOS_KEYCLOAK_CLIENT_SECRET_LONG_CHAU": ("keycloak", "client_secret_long_chau"),
    },
    "agentos-bff": {
        "AGENTOS_BFF_COOKIE_SECRET": ("bff", "cookie_secret"),
        "AGENTOS_BFF_INTERNAL_TOKEN": ("bff", "internal_token"),
        "AGENTOS_BFF_OIDC_CLIENT_SECRET": ("bff", "oidc_client_secret"),
        "AGENTOS_BFF_REDIS_URL": ("bff", "redis_url"),
    },
    "agentos-edge-gateway": {
        "AGENTOS_EDGE_INTERNAL_TOKEN": ("edge-gateway", "internal_token"),
        "AGENTOS_EDGE_SIGNING_PUBKEY": ("edge-signing", "public_key"),
    },
}
ESO_ARGS = {
    "agentos-api": (*ESO, *DB, "--set-string", "externalSecrets.db.directHost=pg-rw.example"),
    "agentos-worker": (*ESO, *DB),
    # The BFF inlines .Values.env as literals (they would beat envFrom): prod drops it.
    "agentos-bff": (*ESO, "--set", "env.AGENTOS_BFF_REDIS_URL=null"),
    "agentos-edge-gateway": ESO,
}
MCP = "agentos-mcp-external-gateway"


def _helm(chart_dir: Path, release: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["helm", "template", release, str(chart_dir), *args], capture_output=True, text=True
    )


def _mcp_args(tmp_path: Path, chart_dir: Path, *extra: str) -> tuple[str, ...]:
    jwks = tmp_path / "jwks.json"
    jwks.write_text(JWKS)
    return ("-n", "agentos-external", "-f", str(chart_dir / "values-local.yaml"),
            "--set-file", f"gatewayJwks={jwks}", *extra)


def _docs(out: str) -> list[dict]:
    return [d for d in yaml.safe_load_all(out) if isinstance(d, dict)]


def _render_ok(chart: str, *args: str) -> list[dict]:
    res = _helm(HELM / chart, chart, *args)
    assert res.returncode == 0, res.stderr
    return _docs(res.stdout)


def _external_secrets(docs: list[dict]) -> list[dict]:
    return [d for d in docs if d.get("kind") == "ExternalSecret"]


def _consumed_secret_names(docs: list[dict]) -> set[str]:
    """Secret names pods envFrom / secretKeyRef / mount, across Deployments and Jobs."""
    names: set[str] = set()

    def walk(node: object) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("secretRef"), dict):
                names.add(node["secretRef"]["name"])
            if isinstance(node.get("secretKeyRef"), dict):
                names.add(node["secretKeyRef"]["name"])
            if isinstance(node.get("secret"), dict) and "secretName" in node["secret"]:
                names.add(node["secret"]["secretName"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for d in docs:
        if d.get("kind") in {"Deployment", "Job", "StatefulSet"}:
            walk(d.get("spec"))
    return names


@pytest.mark.parametrize("chart", sorted(EXPECTED))
def test_each_key_is_mapped_exactly_once(chart: str) -> None:
    docs = _render_ok(chart, *ESO_ARGS[chart])
    (es,) = _external_secrets(docs)
    tmpl = es["spec"]["target"]["template"]
    assert tmpl["engineVersion"] == "v2"
    assert tmpl.get("mergePolicy", "Replace") == "Replace"  # raw remote keys never leak as env
    keys = list(tmpl["data"])
    assert sorted(keys) == sorted(EXPECTED[chart]), "key set drifted from DevOps §7.1"
    assert len(keys) == len(set(keys))
    remote = {d["secretKey"]: d["remoteRef"] for d in es["spec"]["data"]}
    assert len(remote) == len(es["spec"]["data"]), "duplicate secretKey"
    for env, ref in EXPECTED[chart].items():
        refs = re.findall(r"\{\{\s*\.(\w+)", tmpl["data"][env])
        assert refs and all(r in remote for r in refs), f"{env}: template uses unmapped {refs}"
        if ref is None:
            assert refs == ["db_username", "db_password"]
            continue
        assert len(refs) == 1
        assert remote[refs[0]] == {"key": f"kv/agentos/{ref[0]}", "property": ref[1]}, env
    # Every fetched remote value is used (no stray fetch that must exist in Vault for nothing).
    used = {r for v in tmpl["data"].values() for r in re.findall(r"\{\{\s*\.(\w+)", v)}
    assert used == set(remote)


def test_dsns_come_from_values_not_a_hardcoded_host() -> None:
    (es,) = _external_secrets(_render_ok("agentos-api", *ESO_ARGS["agentos-api"]))
    data = es["spec"]["target"]["template"]["data"]
    assert data["AGENTOS_DB_URL"].endswith("@pg-pooler.example:5432/agentos")
    assert data["AGENTOS_DB_MIGRATE_URL"].endswith("@pg-rw.example:5432/agentos")


@pytest.mark.parametrize("chart", sorted(EXPECTED))
def test_one_source_per_secret_and_target_is_consumed(chart: str) -> None:
    res = _helm(HELM / chart, chart, *ESO_ARGS[chart])
    assert res.returncode == 0, res.stderr
    docs = _docs(res.stdout)
    targets = {es["spec"]["target"]["name"] for es in _external_secrets(docs)}
    plain = {d["metadata"]["name"] for d in docs if d.get("kind") == "Secret"}
    assert not targets & plain, f"plain Secret and ExternalSecret share {targets & plain}"
    assert targets <= _consumed_secret_names(docs) | {f"{chart}-secret"}
    assert f"{chart}-secret" in _consumed_secret_names(docs)
    assert "cnpg-rw" not in res.stdout
    assert "AGENTOS_KEYCLOAK_CLIENT_SECRET:" not in res.stdout  # dead key (no suffix)
    assert "REPLACE-ME" not in res.stdout and "randAlphaNum" not in res.stdout


def test_api_has_no_second_s3_source() -> None:
    docs = _render_ok("agentos-api", *ESO_ARGS["agentos-api"])
    assert len(_external_secrets(docs)) == 1  # the former agentos-api-minio CRD is gone
    assert "agentos-api-minio" not in yaml.safe_dump_all(docs)


@pytest.mark.parametrize(
    ("chart", "args", "message"),
    [
        ("agentos-api", (*ESO, *DB), "externalSecrets.db.directHost"),
        ("agentos-api", (*ESO, "--set-string", "externalSecrets.db.name=agentos",
                         "--set-string", "externalSecrets.db.directHost=x"),
         "externalSecrets.db.host"),
        ("agentos-worker", (*ESO, "--set-string", "externalSecrets.db.host=x"),
         "externalSecrets.db.name"),
        ("agentos-bff", ESO, "env.AGENTOS_BFF_REDIS_URL"),
        ("agentos-worker", (*ESO, *DB, "--set-string", "env.REDIS_URL=redis://x"),
         "env.REDIS_URL"),
    ],
)
def test_unknown_or_double_sourced_values_fail_loud(
    chart: str, args: tuple[str, ...], message: str
) -> None:
    res = _helm(HELM / chart, chart, *args)
    assert res.returncode != 0
    assert message in res.stderr


def test_external_gateway_secrets_come_from_vault(tmp_path: Path) -> None:
    chart = HELM / MCP
    args = _mcp_args(tmp_path, chart, *ESO, "--set", "adapter.appCredentials.sampleValues=null",
                     "--set-string", "adapter.appCredentials.existingSecret=ext-app-creds")
    res = _helm(chart, MCP, *args)
    assert res.returncode == 0, res.stderr
    docs = _docs(res.stdout)
    by_target = {es["spec"]["target"]["name"]: es for es in _external_secrets(docs)}
    assert set(by_target) == {"agentos-mcp-ext-adapter-key", "ext-app-creds"}
    plain = {d["metadata"]["name"] for d in docs if d.get("kind") == "Secret"}
    assert not plain & set(by_target)
    assert set(by_target) <= _consumed_secret_names(docs) | {"agentos-mcp-ext-adapter-key"}
    key = by_target["agentos-mcp-ext-adapter-key"]["spec"]["data"]
    assert key == [{"secretKey": "key", "remoteRef": {"key": "kv/agentos/mcp-external",
                                                     "property": "adapter_key"}}]
    servers = yaml.safe_load((chart / "values-local.yaml").read_text())["adapter"][
        "appCredentials"]["servers"]
    app = {d["secretKey"]: d["remoteRef"] for d in by_target["ext-app-creds"]["spec"]["data"]}
    assert app == {
        f"{s}.{p}": {"key": f"kv/agentos/mcp-external/{s}", "property": p}
        for s in servers for p in ("app_key", "app_secret")
    }


def test_external_gateway_refuses_sample_values_under_eso(tmp_path: Path) -> None:
    chart = HELM / MCP
    res = _helm(chart, MCP, *_mcp_args(tmp_path, chart, *ESO))
    assert res.returncode != 0
    assert "sampleValues must be empty" in res.stderr


def test_minio_exposure_is_a_flag_defaulting_to_today() -> None:
    def kinds(*args: str) -> set[tuple[str, str]]:
        docs = _render_ok("agentos-api", "--set-string",
                          "secrets.AGENTOS_DB_URL=postgresql://u:p@h:5432/agentos", *args)
        return {(d["kind"], d["metadata"]["name"]) for d in docs}

    minio = {("Ingress", "agentos-minio"), ("Service", "minio-external")}
    assert minio <= kinds()
    assert not minio & kinds("--set", "minio.ingress.enabled=false")


# ── ESO off (default): identical to HEAD ────────────────────────────────────────

_RANDOM = re.compile(
    r"^(\s*(AGENTOS_BFF_COOKIE_SECRET|AGENTOS_BFF_INTERNAL_TOKEN|checksum/secret)|  key):.*$"
)
# The one intended default-render change: the worker's dead, unread placeholder.
_DROPPED = re.compile(r"^\s*AGENTOS_KEYCLOAK_CLIENT_SECRET:.*$")


def _normalise(out: str) -> list[str]:
    return [ln for ln in out.splitlines() if not _RANDOM.match(ln) and not _DROPPED.match(ln)]


def _head_chart(tmp_path: Path, chart: str) -> Path:
    blob = subprocess.run(
        ["git", "-C", str(ROOT), "archive", "HEAD", f"infra/helm/{chart}"],
        capture_output=True, check=True,
    ).stdout
    with tarfile.open(fileobj=BytesIO(blob)) as tar:
        tar.extractall(tmp_path / "head", filter="data")
    return tmp_path / "head" / "infra" / "helm" / chart


@pytest.mark.parametrize("chart", [*sorted(EXPECTED), MCP])
def test_default_render_is_unchanged_from_head(tmp_path: Path, chart: str) -> None:
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("needs the git checkout to read HEAD")
    head = _head_chart(tmp_path, chart)

    def args(chart_dir: Path) -> tuple[str, ...]:
        if chart == MCP:
            return _mcp_args(tmp_path, chart_dir)
        return ("--set-string", "secrets.AGENTOS_DB_URL=postgresql://u:p@h:5432/agentos")

    before = _helm(head, chart, *args(head))
    after = _helm(HELM / chart, chart, *args(HELM / chart))
    assert before.returncode == 0, before.stderr
    assert after.returncode == 0, after.stderr
    assert _normalise(after.stdout) == _normalise(before.stdout)
