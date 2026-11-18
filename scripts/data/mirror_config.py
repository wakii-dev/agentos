"""The ONE place the data-mirror and relay CLIs read the environment (dev-env-eks R-10,
prod-data-relay R-1).

Every connection string, endpoint and key is passed by the NAME of an environment
variable (``--source-dsn-env NAME`` …), never as a CLI argument (argv lands in shell
history and ``ps``) and never printed. This module only resolves those names; it does
not log values.

It also holds the ZONE table (prod-data-relay R-1): which kube clusters, hosts and
image registries are ``nonprod`` and which are ``prod``. Cluster names are public in this
repo already; hosts and ECR registries are not (rules P7: no internal host / account id in
the repo), so the operator supplies them through the ``AGENTOS_ZONE_*`` variables below.
Anything in neither list is ``unknown`` and the relay refuses it (deny by default).
Loopback is never classified here: it is the end of a ``kubectl port-forward`` and takes
the zone of the context that forward runs on (``_mirror_guard``).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_HERE = Path(__file__).resolve()
#: Repo root on the Mac; inside an extracted relay bundle the importer has no repo.
REPO = _HERE.parents[2] if len(_HERE.parents) > 2 else _HERE.parent
#: Local, gitignored (``tmp/``) progress + report files of the mirror runs.
STATE_DIR = REPO / "tmp" / "dev-eks" / "mirror"

#: kubectl coordinates of the dev EKS cluster (same allowlist as deploy-fast/e2e) — the
#: ONLY target of the CI→EKS mirror tools; prod data goes through relay_export/import.
EKS_CONTEXT = "eks-agentos-dev"
EKS_KUBECONFIG_DEFAULT = Path.home() / ".kube" / "agentos-eks-dev.yaml"

NONPROD, PROD, UNKNOWN = "nonprod", "prod", "unknown"
#: A public upstream registry (docker.io …): the export may READ it; never an import target.
PUBLIC = "public"

#: EKS cluster names (the last segment of the kubeconfig cluster entry / ARN).
NONPROD_CLUSTERS = ("han1a-nonprod-agentos-eks",)
#: Same default as scripts/deploy/preflight.sh; ``PROD_CLUSTER_NAME`` overrides both.
PROD_CLUSTER_DEFAULT = "han1a-prod-agentos"
#: Upstream registries the default image list reads from (no AgentOS data in them).
PUBLIC_REGISTRIES = ("docker.io", "cr.agentgateway.dev")

#: Operator-supplied zone lists: comma-separated hostnames; an entry starting with "."
#: matches that DNS suffix. Registries are ``<host>`` (e.g. the ECR host of an account).
ZONE_ENV = {
    "nonprod_hosts": "AGENTOS_ZONE_NONPROD_HOSTS",
    "prod_hosts": "AGENTOS_ZONE_PROD_HOSTS",
    "nonprod_registries": "AGENTOS_ZONE_NONPROD_REGISTRIES",
    "prod_registries": "AGENTOS_ZONE_PROD_REGISTRIES",
}

#: The images the relay carries (moved from scripts/deploy/promote-images.sh,
#: devops-prod-requirements §7.2). Entry forms:
#:   <name>                 dev ECR <source prefix>/<name>:<image tag>
#:   <name>:<tag>           dev ECR <source prefix>/<name>:<tag> (fixed tag)
#:   <host>/<path>:<tag>[@sha256:<pin>]   upstream; a pin must match the resolved digest
#: Temporal server/admin-tools/ui and the OTel collector are NOT here: their tags come
#: from chart versions not pinned in this repo — pass them with --images once pinned.
DEFAULT_IMAGES = (
    "agentos-api", "agentos-worker", "agentos-bff", "agentos-edge-gateway",
    "agentos-ui-v2", "agentos-mcp-vendor-rest",
    "postgresql-pgvector:17.6-pgvector0.8.7",
    "cr.agentgateway.dev/agentgateway:v1.6.0",
    "docker.io/nginxinc/nginx-unprivileged:1.29-alpine@sha256:"
    "0c79d56aee561a1d81c63f00eee5fb5fe29279560cdc55e91425133104c7fbe6",
    "docker.io/library/redis:7-alpine",
)


class ConfigError(SystemExit):
    """A required environment variable is missing — fail before anything connects."""


def env_value(name: str, *, what: str) -> str:
    """The value of env var ``name`` (non-empty) or :class:`ConfigError` naming it."""
    if not name or not name.replace("_", "").isalnum():
        raise ConfigError(f"{what}: {name!r} is not an environment variable name")
    value = os.environ.get(name, "")
    if not value.strip():
        raise ConfigError(f"{what}: environment variable {name} is not set")
    return value


def dsn_from_env(name: str, *, what: str) -> str:
    """A libpq connection string from env var ``name`` (URI or key=value form)."""
    return env_value(name, what=what).strip()


def eks_kubeconfig() -> str:
    """``KUBECONFIG`` for the dev EKS cluster (``DEV_EKS_KUBECONFIG`` overrides)."""
    return os.environ.get("DEV_EKS_KUBECONFIG", "") or str(EKS_KUBECONFIG_DEFAULT)


def kubectl_env(kubeconfig: str | None = None) -> dict[str, str]:
    """The caller's environment (AWS profile for the exec credential, PATH) with the
    named kubeconfig forced (default: the dev EKS one) — kubectl never falls back to
    the default context file."""
    return {**os.environ, "KUBECONFIG": kubeconfig or eks_kubeconfig()}


def tool_env(**forced: str) -> dict[str, str]:
    """The caller's environment for a child tool (gpg, crane, aws, pip) + ``forced``."""
    return {**os.environ, **forced}


@dataclass(frozen=True)
class ZoneTable:
    clusters: dict[str, frozenset[str]]
    hosts: dict[str, frozenset[str]]
    registries: dict[str, frozenset[str]]


def _entries(raw: str) -> frozenset[str]:
    return frozenset(e.strip().lower().rstrip(".") if not e.strip().startswith(".")
                     else e.strip().lower() for e in raw.split(",") if e.strip())


def zone_table() -> ZoneTable:
    """The zone lists, validated: one name in both zones ⇒ :class:`ConfigError`."""
    lists = {k: _entries(os.environ.get(v, "")) for k, v in ZONE_ENV.items()}
    prod_cluster = os.environ.get("PROD_CLUSTER_NAME", "") or PROD_CLUSTER_DEFAULT
    clusters = {NONPROD: frozenset(NONPROD_CLUSTERS), PROD: frozenset({prod_cluster})}
    hosts = {NONPROD: lists["nonprod_hosts"], PROD: lists["prod_hosts"]}
    registries = {NONPROD: lists["nonprod_registries"], PROD: lists["prod_registries"],
                  PUBLIC: frozenset(PUBLIC_REGISTRIES)}
    for kind, table in (("cluster", clusters), ("host", hosts), ("registry", registries)):
        names = [n for zone in table.values() for n in zone]
        dup = sorted({n for n in names if names.count(n) > 1})
        if dup:
            raise ConfigError(f"{kind} {', '.join(dup)} is listed in more than one zone "
                              f"({', '.join(ZONE_ENV.values())}) — fix the zone lists")
    return ZoneTable(clusters, hosts, registries)
