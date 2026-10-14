"""Shared synthetic bundle builders for TLS-trust contract tests."""
from __future__ import annotations

from tls_trust_contract import (
    CONTRACT_ID,
    GITOPS_REPOSITORIES,
    IMAGE_DOCKERFILES,
    IMAGES,
    TRUST_OVERRIDE_ENV,
)

REPO_ROOT_PARTS_FROM_TEST = 3
MODULES = (
    "scripts/ci/tls_trust_contract.py",
    "scripts/ci/tls_trust_fields.py",
    "scripts/ci/tls_trust_gitops.py",
    "scripts/ci/tls_trust_template.py",
)
ALLOWED_IMPORTS = {
    "__future__",
    "argparse",
    "ast",
    "json",
    "re",
    "sys",
    "pathlib",
    "typing",
    "tls_trust_fields",
    "tls_trust_gitops",
    "tls_trust_template",
}


def image_record(name: str) -> dict:
    return {
        "image": name,
        "dockerfile": IMAGE_DOCKERFILES[name],
        "build_context": ".",
        "digest": "placeholder-digest",
        "runtime_identity": {
            "uid": 10001,
            "gid": 10001,
            "passwd_entry": "app:x:10001:10001::/home/app:/sbin/nologin",
            "home": "/home/app",
        },
        "system_trust": {
            "distro_ca_certificates_present": True,
            "custom_anchor_count": 0,
            "nss_c_flag_anchor_count": 0,
            "duplicate_or_shadow_anchor_count": 0,
            "stock_chain_resolves": True,
        },
        "trust_override_env": {var: "absent" for var in TRUST_OVERRIDE_ENV},
        "profile": {
            "path": "/home/app/.chromium",
            "mode": "700",
            "cache_path": "/home/app/.cache",
            "cache_mode": "700",
        },
        "read_only_root": True,
        "deterministic_rebuild": True,
        "private_key_files": [],
        "copy_only_change": False,
    }


def gitops_record(name: str) -> dict:
    return {
        "repository": name,
        "ca_slot": "not_applicable",
        "pipeline_state": "pipeline_not_configured",
        "base_sha": "frozen-base",
        "tree_sha": "frozen-tree",
        "auto_devops_enabled": False,
        "ci_definition_path_present": False,
        "external_config_present": False,
        "pipeline_history_count": 0,
        "env_ci_local_validation": "passed",
        "diff_blob_equivalent": True,
        "security_scan": "clean",
    }


def bundle() -> dict:
    return {
        "contract_id": CONTRACT_ID,
        "mr396": {
            "disposition": "reject_and_replace",
            "head_sha": "exact-head",
            "leaf": {
                "subject_pattern": "wildcard-leaf",
                "is_ca": False,
                "key_cert_sign": False,
                "days_remaining": 7,
                "private_key_present": False,
            },
            "imported": False,
            "evidence_source": "out-of-band",
        },
        "strategy": {
            "strategy": "zero_custom_ca",
            "stock_webpki_verified": True,
            "custom_anchor_count": 0,
            "added_cert_files": [],
            "evidence_source": "out-of-band",
        },
        "images": [image_record(name) for name in IMAGES],
        "gitops": [gitops_record(name) for name in GITOPS_REPOSITORIES],
    }


def managed_ca_strategy() -> dict:
    proof = {
        "environment": "managed-env",
        "observed_at": "2026-07-27T00:00:00Z",
        "method": "observed-chain",
        "artifact_reference": "out-of-band",
    }
    return {
        "strategy": "managed_private_ca",
        "interception_proof": dict(proof),
        "stock_trust_failure_proof": dict(proof),
        "ca_properties": {
            "is_ca": True,
            "key_cert_sign": True,
            "extended_key_usage": ["serverAuth"],
            "validity_days_remaining": 365,
            "chain_verified": True,
            "private_key_present": False,
        },
        "corroboration": {"second_source": "independent", "documented_chain": "runbook"},
        "evidence_source": "out-of-band",
    }


def managed_bundle() -> dict:
    result = bundle()
    result["strategy"] = managed_ca_strategy()
    for record in result["images"]:
        record["system_trust"]["custom_anchor_count"] = 1
        record["system_trust"]["stock_chain_resolves"] = False
    return result
