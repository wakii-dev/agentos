"""The ONE place the CI→EKS data-mirror CLIs read the environment (spec dev-env-eks R-10).

Every connection string, endpoint and key is passed by the NAME of an environment
variable (``--source-dsn-env NAME`` …), never as a CLI argument (argv lands in shell
history and ``ps``) and never printed. This module only resolves those names; it does
not log values.
"""
from __future__ import annotations

import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
#: Local, gitignored (``tmp/``) progress + report files of the mirror runs.
STATE_DIR = REPO / "tmp" / "dev-eks" / "mirror"

#: kubectl coordinates of the dev EKS cluster (same allowlist as deploy-fast/e2e) — the
#: DEFAULT target; ``--target-context`` / ``--kubeconfig`` / ``--state-dir`` override
#: them, and a non-default target turns on the write guards (``_mirror_guard``).
EKS_CONTEXT = "eks-agentos-dev"
EKS_KUBECONFIG_DEFAULT = Path.home() / ".kube" / "agentos-eks-dev.yaml"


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
