#!/usr/bin/env python3
"""Strict, non-mutating TLS-trust evidence contract for the MR !394 4B packages.

One schema and one verifier for the four record families the TLS block must prove. It
reads evidence and says yes or no; it never touches an image, a certificate store, a
GitOps repository or a cluster, and it never invents a value.

Families
--------
``mr396``      the exact MR !396 disposition, frozen at ``reject_and_replace``: the
               proposed leaf is not a CA, cannot sign certificates, and is never
               imported.
``strategy``   a closed union. ``zero_custom_ca`` requires verified stock WebPKI and the
               absence of every custom anchor. ``managed_private_ca`` is DORMANT: valid
               only with BOTH an exact interception proof AND a stock-trust failure
               proof from a real managed environment, plus full CA properties and
               second-source corroboration. Absence of a private CA is not a failure
               while stock trust passes.
``image``      one record per built image (api, worker, browser_worker): its own
               Dockerfile, build context, digest, the FINAL runtime identity
               (uid/gid/passwd/home — derived, never assumed), system and NSS trust,
               cache and profile paths, read-only root, deterministic rebuild, and the
               absence of private keys.
``gitops``     four repository records — see :mod:`tls_trust_gitops`.

Two properties are cross-family, and a per-family verifier would miss both:

* **Readiness is derived, never declared.** :func:`verify_bundle` computes it from the
  four families, so no author can assert "ready" as a field.
* **The strategy constrains the image family**, because the two are one claim. Under
  ``zero_custom_ca`` every image must carry zero custom anchors and a resolving stock
  chain; under the dormant ``managed_private_ca`` branch exactly one anchor is expected
  and the stock chain must be recorded as failing — the very fact that licensed the
  branch. Mixing the halves is refused in both directions.

Runtime values stay out-of-band: the committed template carries placeholders only
(:mod:`tls_trust_template`).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Sequence

from tls_trust_fields import (
    TlsTrustError,
    absolute_path,
    boolean,
    empty_list,
    exact_int,
    exact_keys,
    exact_str,
    int_at_least,
    mapping,
    nonempty_str,
    nonempty_str_list,
    octal_mode,
)
from tls_trust_gitops import (
    FORBIDDEN_CI_IDENTIFIER_KEYS,
    GITOPS_REPOSITORIES,
    PIPELINE_CONFIGURED,
    PIPELINE_NOT_CONFIGURED,
    reject_invented_ci,
    validate_gitops,
)
from tls_trust_template import TEMPLATE_PATH, assert_template_unpopulated

TOOL_VERSION = "1.1.0"
CONTRACT_ID = "tls-trust-evidence-v1"

IMAGES = ("api", "worker", "browser_worker")
# Each record is bound to its own Dockerfile AND to the real build context, so an api
# record cannot carry the worker's build and still pass. browser_worker currently runs the
# worker image but is built and proven through its own Dockerfile, so it keeps its own
# record. The root context is a frozen fact, not a guess: scripts/deploy.sh and
# scripts/deploy-fast.sh build with "$REPO_ROOT" and .github/workflows/ci.yml builds the
# browser worker with ".". A different context means a different image than this contract
# describes, so it is refused until the contract is deliberately extended.
IMAGE_DOCKERFILES = {
    "api": "infra/docker/api.Dockerfile",
    "worker": "infra/docker/worker.Dockerfile",
    "browser_worker": "infra/browser-worker/Dockerfile",
}
IMAGE_BUILD_CONTEXT = "."

STRATEGY_ZERO_CUSTOM_CA = "zero_custom_ca"
STRATEGY_MANAGED_PRIVATE_CA = "managed_private_ca"
STRATEGIES = (STRATEGY_ZERO_CUSTOM_CA, STRATEGY_MANAGED_PRIVATE_CA)
READINESS = {
    STRATEGY_ZERO_CUSTOM_CA: "ready_stock_trust",
    STRATEGY_MANAGED_PRIVATE_CA: "ready_managed_private_ca",
}

TRUST_OVERRIDE_ENV = ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS")
ENV_ABSENT = "absent"
_ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]*")

__all__ = [
    "CONTRACT_ID",
    "FORBIDDEN_CI_IDENTIFIER_KEYS",
    "GITOPS_REPOSITORIES",
    "IMAGES",
    "IMAGE_BUILD_CONTEXT",
    "IMAGE_DOCKERFILES",
    "PIPELINE_CONFIGURED",
    "PIPELINE_NOT_CONFIGURED",
    "READINESS",
    "STRATEGIES",
    "STRATEGY_MANAGED_PRIVATE_CA",
    "STRATEGY_ZERO_CUSTOM_CA",
    "TEMPLATE_PATH",
    "TOOL_VERSION",
    "TRUST_OVERRIDE_ENV",
    "TlsTrustError",
    "assert_template_unpopulated",
    "main",
    "reject_invented_ci",
    "validate_gitops",
    "validate_image",
    "validate_mr396",
    "validate_strategy",
    "verify_bundle",
]


# ── family: MR !396 disposition ────────────────────────────────────────────────

_MR396_KEYS = ("disposition", "head_sha", "leaf", "imported", "evidence_source")
_LEAF_KEYS = ("subject_pattern", "is_ca", "key_cert_sign", "days_remaining", "private_key_present")


def validate_mr396(rec: Any) -> None:
    """The disposition is frozen: the leaf is rejected and replaced, never imported."""
    where = "mr396"
    rec = mapping(rec, where)
    exact_keys(rec, _MR396_KEYS, where)
    exact_str(rec, "disposition", "reject_and_replace", where, " — the disposition is frozen")
    nonempty_str(rec, "head_sha", where)
    nonempty_str(rec, "evidence_source", where)
    boolean(rec, "imported", False, where)

    leaf = mapping(rec["leaf"], f"{where}.leaf")
    exact_keys(leaf, _LEAF_KEYS, f"{where}.leaf")
    nonempty_str(leaf, "subject_pattern", f"{where}.leaf")
    # A leaf that claims to be a CA, or to be allowed to sign certificates, is not the
    # artefact this disposition describes — refuse rather than silently accept.
    boolean(leaf, "is_ca", False, f"{where}.leaf")
    boolean(leaf, "key_cert_sign", False, f"{where}.leaf")
    boolean(leaf, "private_key_present", False, f"{where}.leaf")
    int_at_least(leaf, "days_remaining", 0, f"{where}.leaf")


# ── family: replacement strategy (closed union) ────────────────────────────────

_ZERO_CA_KEYS = (
    "strategy",
    "stock_webpki_verified",
    "custom_anchor_count",
    "added_cert_files",
    "evidence_source",
)
_MANAGED_CA_KEYS = (
    "strategy",
    "interception_proof",
    "stock_trust_failure_proof",
    "ca_properties",
    "corroboration",
    "evidence_source",
)
_PROOF_KEYS = ("environment", "observed_at", "method", "artifact_reference")
_CA_PROPERTY_KEYS = (
    "is_ca",
    "key_cert_sign",
    "extended_key_usage",
    "validity_days_remaining",
    "chain_verified",
    "private_key_present",
)
_CORROBORATION_KEYS = ("second_source", "documented_chain")


def validate_strategy(rec: Any) -> str:
    """Validate the replacement strategy and return the selected one."""
    where = "strategy"
    rec = mapping(rec, where)
    selected = rec.get("strategy")
    if selected not in STRATEGIES:
        raise TlsTrustError(f"{where}.strategy: must be one of {list(STRATEGIES)}, got {selected!r}")

    if selected == STRATEGY_ZERO_CUSTOM_CA:
        exact_keys(rec, _ZERO_CA_KEYS, where)
        boolean(rec, "stock_webpki_verified", True, where)
        exact_int(rec, "custom_anchor_count", 0, where)
        empty_list(rec, "added_cert_files", where)
        nonempty_str(rec, "evidence_source", where)
        return selected

    # Dormant branch: a private CA is admissible ONLY on proof that stock trust fails in
    # a real managed environment. Both proofs are required; one alone is not enough.
    exact_keys(rec, _MANAGED_CA_KEYS, where)
    nonempty_str(rec, "evidence_source", where)
    for proof_key in ("interception_proof", "stock_trust_failure_proof"):
        proof = mapping(rec[proof_key], f"{where}.{proof_key}")
        exact_keys(proof, _PROOF_KEYS, f"{where}.{proof_key}")
        for field in _PROOF_KEYS:
            nonempty_str(proof, field, f"{where}.{proof_key}")

    props = mapping(rec["ca_properties"], f"{where}.ca_properties")
    exact_keys(props, _CA_PROPERTY_KEYS, f"{where}.ca_properties")
    boolean(props, "is_ca", True, f"{where}.ca_properties")
    boolean(props, "key_cert_sign", True, f"{where}.ca_properties")
    boolean(props, "chain_verified", True, f"{where}.ca_properties")
    # A trust anchor is a public certificate. A private key in the evidence means the
    # wrong artefact was collected, which is worse than missing evidence.
    boolean(props, "private_key_present", False, f"{where}.ca_properties")
    int_at_least(props, "validity_days_remaining", 1, f"{where}.ca_properties")
    nonempty_str_list(props, "extended_key_usage", f"{where}.ca_properties")

    corr = mapping(rec["corroboration"], f"{where}.corroboration")
    exact_keys(corr, _CORROBORATION_KEYS, f"{where}.corroboration")
    nonempty_str(corr, "second_source", f"{where}.corroboration")
    nonempty_str(corr, "documented_chain", f"{where}.corroboration")
    return selected


# ── family: image record ───────────────────────────────────────────────────────

_IMAGE_KEYS = (
    "image",
    "dockerfile",
    "build_context",
    "digest",
    "runtime_identity",
    "system_trust",
    "trust_override_env",
    "profile",
    "read_only_root",
    "deterministic_rebuild",
    "private_key_files",
    "copy_only_change",
)
_IDENTITY_KEYS = ("uid", "gid", "passwd_entry", "home")
_SYSTEM_TRUST_KEYS = (
    "distro_ca_certificates_present",
    "custom_anchor_count",
    "nss_c_flag_anchor_count",
    "duplicate_or_shadow_anchor_count",
    "stock_chain_resolves",
)
_PROFILE_KEYS = ("path", "mode", "cache_path", "cache_mode")
_PASSWD_FIELDS = 7
_PASSWD_UID_INDEX = 2
_PASSWD_HOME_INDEX = 5


def _validate_identity(rec: dict[str, Any], where: str) -> None:
    """uid, gid and home must be DERIVED from the passwd entry, not asserted beside it."""
    identity = mapping(rec["runtime_identity"], f"{where}.runtime_identity")
    where = f"{where}.runtime_identity"
    exact_keys(identity, _IDENTITY_KEYS, where)
    # uid/gid 0 would mean the image runs as root.
    uid = int_at_least(identity, "uid", 1, where)
    gid = int_at_least(identity, "gid", 1, where)
    passwd = nonempty_str(identity, "passwd_entry", where)
    home = absolute_path(identity, "home", where)
    fields = passwd.split(":")
    if len(fields) != _PASSWD_FIELDS:
        raise TlsTrustError(
            f"{where}.passwd_entry: expected {_PASSWD_FIELDS} colon-separated fields, "
            f"got {len(fields)} in {passwd!r}"
        )
    # Field positions, not substrings: ":100:" also matches a GID, so a substring test
    # accepts an identity stitched together from two different sources.
    for offset, (label, expected) in enumerate((("uid", uid), ("gid", gid))):
        index = _PASSWD_UID_INDEX + offset
        if fields[index] != str(expected):
            raise TlsTrustError(
                f"{where}: passwd entry {passwd!r} field {index + 1} is {fields[index]!r}, not "
                f"the recorded {label} {expected} — the identity was assumed rather than derived"
            )
    if fields[_PASSWD_HOME_INDEX] != home:
        raise TlsTrustError(
            f"{where}: passwd entry home {fields[_PASSWD_HOME_INDEX]!r} does not match the "
            f"recorded home {home!r} — the identity was assumed rather than derived"
        )


def _validate_system_trust(rec: dict[str, Any], where: str, strategy: str) -> None:
    """System and NSS trust, read against the selected strategy rather than in isolation."""
    trust = mapping(rec["system_trust"], f"{where}.system_trust")
    where = f"{where}.system_trust"
    exact_keys(trust, _SYSTEM_TRUST_KEYS, where)
    boolean(trust, "distro_ca_certificates_present", True, where)
    exact_int(trust, "nss_c_flag_anchor_count", 0, where)
    exact_int(trust, "duplicate_or_shadow_anchor_count", 0, where)
    if strategy == STRATEGY_ZERO_CUSTOM_CA:
        exact_int(trust, "custom_anchor_count", 0, where)
        boolean(trust, "stock_chain_resolves", True, where)
        return
    # Dormant managed branch: exactly the one managed anchor, and a stock chain recorded
    # as failing — that failure is what licensed the branch in the first place.
    exact_int(trust, "custom_anchor_count", 1, where)
    boolean(trust, "stock_chain_resolves", False, where)


def _validate_trust_override_env(rec: dict[str, Any], where: str) -> None:
    """Every trust-override variable named in the evidence must be absent.

    The three policy variables are mandatory, and any further variable the evidence
    enumerates is held to the same rule, so an honest fourth name is recordable while a
    present override — whatever it is called — is refused.
    """
    env = mapping(rec["trust_override_env"], f"{where}.trust_override_env")
    where = f"{where}.trust_override_env"
    missing = sorted(set(TRUST_OVERRIDE_ENV) - set(env))
    if missing:
        raise TlsTrustError(f"{where}: missing required field(s) {missing}")
    for var in sorted(env):
        if not isinstance(var, str) or not _ENV_NAME.fullmatch(var):
            raise TlsTrustError(f"{where}: {var!r} is not an environment variable name")
        if env[var] != ENV_ABSENT:
            raise TlsTrustError(
                f"{where}.{var}: must be {ENV_ABSENT!r}, got {env[var]!r} — a trust override "
                "outside the policy is exactly what this contract forbids"
            )


def validate_image(rec: Any, strategy: str = STRATEGY_ZERO_CUSTOM_CA) -> str:
    """Validate one image record against the selected strategy and return its name."""
    where = "image"
    rec = mapping(rec, where)
    exact_keys(rec, _IMAGE_KEYS, where)
    name = rec["image"]
    if name not in IMAGES:
        raise TlsTrustError(f"{where}.image: must be one of {list(IMAGES)}, got {name!r}")
    if strategy not in STRATEGIES:
        raise TlsTrustError(f"{where}: unknown strategy {strategy!r}")
    where = f"image[{name}]"
    exact_str(rec, "dockerfile", IMAGE_DOCKERFILES[name], where, f" — not the {name} Dockerfile")
    exact_str(
        rec,
        "build_context",
        IMAGE_BUILD_CONTEXT,
        where,
        " — every image is built from the repository root",
    )
    nonempty_str(rec, "digest", where)
    boolean(rec, "read_only_root", True, where)
    boolean(rec, "deterministic_rebuild", True, where)
    # A copy-only change is not a trust change; recording one as evidence would let a
    # cosmetic edit masquerade as a verified image.
    boolean(rec, "copy_only_change", False, where)
    empty_list(rec, "private_key_files", where)

    _validate_identity(rec, where)
    _validate_system_trust(rec, where, strategy)
    _validate_trust_override_env(rec, where)

    profile = mapping(rec["profile"], f"{where}.profile")
    exact_keys(profile, _PROFILE_KEYS, f"{where}.profile")
    absolute_path(profile, "path", f"{where}.profile")
    absolute_path(profile, "cache_path", f"{where}.profile")
    octal_mode(profile, "mode", f"{where}.profile")
    octal_mode(profile, "cache_mode", f"{where}.profile")
    return name


# ── bundle ────────────────────────────────────────────────────────────────────

_BUNDLE_KEYS = ("contract_id", "mr396", "strategy", "images", "gitops")


def verify_bundle(bundle: Any) -> dict[str, Any]:
    """Verify a complete evidence bundle. Returns a small summary; raises on any failure."""
    where = "bundle"
    bundle = mapping(bundle, where)
    # The whole bundle is unconfigured evidence, so an identifier smuggled into any
    # family — not only the GitOps records — is a contradiction. This runs before the key
    # check so the diagnosis names the invention rather than "unknown field".
    reject_invented_ci(bundle, where)
    exact_keys(bundle, _BUNDLE_KEYS, where)
    exact_str(bundle, "contract_id", CONTRACT_ID, where)

    validate_mr396(bundle["mr396"])
    strategy = validate_strategy(bundle["strategy"])

    images = bundle["images"]
    if not isinstance(images, list):
        raise TlsTrustError(f"{where}.images: expected a list")
    seen_images = [validate_image(rec, strategy) for rec in images]
    if sorted(seen_images) != sorted(IMAGES):
        raise TlsTrustError(
            f"{where}.images: expected exactly {list(IMAGES)}, got {sorted(seen_images)}"
        )

    repos = bundle["gitops"]
    if not isinstance(repos, list):
        raise TlsTrustError(f"{where}.gitops: expected a list")
    seen_repos = [validate_gitops(rec) for rec in repos]
    if sorted(seen_repos) != sorted(GITOPS_REPOSITORIES):
        raise TlsTrustError(
            f"{where}.gitops: expected exactly {list(GITOPS_REPOSITORIES)}, got {sorted(seen_repos)}"
        )

    return {
        "contract_id": CONTRACT_ID,
        "tool_version": TOOL_VERSION,
        "strategy": strategy,
        # Derived from the four families above, never read from the bundle: readiness is
        # a conclusion, not a claim an author can make.
        "readiness": READINESS[strategy],
        "images_verified": sorted(seen_images),
        "gitops_verified": sorted(seen_repos),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TLS-trust evidence contract verifier.")
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify", help="verify an evidence bundle (JSON file)")
    verify.add_argument("bundle", type=Path)
    template = sub.add_parser("check-template", help="assert a tracked template is unpopulated")
    template.add_argument("path", type=Path, nargs="?", default=Path(TEMPLATE_PATH))
    args = parser.parse_args(argv)
    try:
        if args.command == "verify":
            summary = verify_bundle(json.loads(args.bundle.read_text(encoding="utf-8")))
            print(json.dumps(summary, indent=2, sort_keys=True))
        else:
            assert_template_unpopulated(args.path)
            print(f"template is unpopulated: {args.path}")
    except TlsTrustError as exc:
        print(f"tls-trust contract violation: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"tls-trust evidence is not valid JSON: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"tls-trust evidence is unreadable: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry
    raise SystemExit(main())
