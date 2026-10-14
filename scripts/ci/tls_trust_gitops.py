#!/usr/bin/env python3
"""GitOps repository records for the TLS-trust evidence contract.

Four repositories, each frozen at CA slot ``not_applicable`` and state
``pipeline_not_configured``. Two refusals matter here and they point in opposite
directions:

* **Invented CI** — a pipeline, job or run identifier anywhere in unconfigured evidence
  is a contradiction, so :func:`reject_invented_ci` walks the whole structure, at any
  depth, through lists as well as objects, case-insensitively.
* **A stale freeze** — if CI genuinely appears, the honest record is not "still
  unconfigured". :func:`validate_gitops` with ``allow_configured=True`` freezes the
  ACTUAL native contract instead: the real definition path, source and latest pipeline
  id, with the empty-path and zero-history claims inverted. The bundle verifier never
  passes that flag, so leaving the frozen state is a deliberate, reviewed change.
"""
from __future__ import annotations

from typing import Any

from tls_trust_fields import (
    TlsTrustError,
    boolean,
    exact_int,
    exact_keys,
    exact_str,
    int_at_least,
    mapping,
    nonempty_str,
)

GITOPS_REPOSITORIES = ("api", "ui", "worker", "browser_worker")

PIPELINE_NOT_CONFIGURED = "pipeline_not_configured"
PIPELINE_CONFIGURED = "pipeline_configured"

FORBIDDEN_CI_IDENTIFIER_KEYS = frozenset(
    {
        "build_id",
        "job_id",
        "job_iid",
        "job_name",
        "job_url",
        "pipeline_id",
        "pipeline_iid",
        "pipeline_name",
        "pipeline_ref",
        "pipeline_sha",
        "pipeline_url",
        "run_id",
        "runner_id",
        "workflow_id",
    }
)

_GITOPS_KEYS = (
    "repository",
    "ca_slot",
    "pipeline_state",
    "base_sha",
    "tree_sha",
    "auto_devops_enabled",
    "ci_definition_path_present",
    "external_config_present",
    "pipeline_history_count",
    "env_ci_local_validation",
    "diff_blob_equivalent",
    "security_scan",
)
_GITOPS_CONFIGURED_KEYS = _GITOPS_KEYS + ("native_contract",)
_NATIVE_CONTRACT_KEYS = ("definition_path", "source", "latest_pipeline_iid", "evidence_source")


def validate_gitops(rec: Any, allow_configured: bool = False) -> str:
    """Validate one GitOps repository record and return its repository name."""
    where = "gitops"
    rec = mapping(rec, where)
    state = rec.get("pipeline_state")
    configured = state == PIPELINE_CONFIGURED
    if configured and not allow_configured:
        raise TlsTrustError(
            f"{where}.pipeline_state: frozen at {PIPELINE_NOT_CONFIGURED!r} — pass "
            "allow_configured=True to freeze a genuinely configured repository"
        )
    exact_keys(rec, _GITOPS_CONFIGURED_KEYS if configured else _GITOPS_KEYS, where)
    name = rec["repository"]
    if name not in GITOPS_REPOSITORIES:
        raise TlsTrustError(
            f"{where}.repository: must be one of {list(GITOPS_REPOSITORIES)}, got {name!r}"
        )
    where = f"gitops[{name}]"
    exact_str(rec, "ca_slot", "not_applicable", where, " — the CA slot is frozen")
    nonempty_str(rec, "base_sha", where)
    nonempty_str(rec, "tree_sha", where)
    boolean(rec, "auto_devops_enabled", False, where)
    boolean(rec, "external_config_present", False, where)
    boolean(rec, "diff_blob_equivalent", True, where)
    exact_str(rec, "env_ci_local_validation", "passed", where)
    exact_str(rec, "security_scan", "clean", where)

    if not configured:
        exact_str(rec, "pipeline_state", PIPELINE_NOT_CONFIGURED, where)
        boolean(rec, "ci_definition_path_present", False, where)
        # Zero history is part of "not configured": a run implies a pipeline existed.
        exact_int(rec, "pipeline_history_count", 0, where)
        return name

    # CI appeared: the native facts are mandatory, and claiming an empty CI path while
    # configured is the same contradiction in the other direction. A definition that has
    # never run is a real state, so history 0 is allowed — but then there is no latest
    # pipeline, and the two must agree.
    boolean(rec, "ci_definition_path_present", True, where)
    history = int_at_least(rec, "pipeline_history_count", 0, where)
    native = mapping(rec["native_contract"], f"{where}.native_contract")
    exact_keys(native, _NATIVE_CONTRACT_KEYS, f"{where}.native_contract")
    nonempty_str(native, "definition_path", f"{where}.native_contract")
    nonempty_str(native, "source", f"{where}.native_contract")
    nonempty_str(native, "evidence_source", f"{where}.native_contract")
    latest = native["latest_pipeline_iid"]
    if history == 0:
        if latest is not None:
            raise TlsTrustError(
                f"{where}.native_contract.latest_pipeline_iid: must be null when "
                "pipeline_history_count is 0 — a run implies a history"
            )
    else:
        int_at_least(native, "latest_pipeline_iid", 1, f"{where}.native_contract")
    return name


def reject_invented_ci(rec: Any, where: str = "gitops") -> None:
    """Refuse any pipeline/job/run identifier anywhere inside unconfigured evidence."""
    found: list[str] = []

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(key, str) and key.lower() in FORBIDDEN_CI_IDENTIFIER_KEYS:
                    found.append(f"{path}.{key}")
                walk(value, f"{path}.{key}")
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{path}[{index}]")

    walk(rec, where)
    if found:
        raise TlsTrustError(
            f"{where}: invented CI identifier(s) {sorted(found)} in evidence that declares "
            "itself unconfigured — a record may not both have no pipeline and name one"
        )
