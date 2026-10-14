"""Positive, readiness, and MR396 tests split from the TLS refusal matrix."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tls_trust_contract import (  # noqa: E402
    GITOPS_REPOSITORIES,
    IMAGES,
    READINESS,
    STRATEGY_MANAGED_PRIVATE_CA,
    STRATEGY_ZERO_CUSTOM_CA,
    TlsTrustError,
    validate_mr396,
    validate_strategy,
    verify_bundle,
)
from tls_trust_test_support import (  # noqa: E402
    bundle,
    managed_bundle,
    managed_ca_strategy,
)


class TestPositivePath:
    def test_a_complete_zero_custom_ca_bundle_verifies(self) -> None:
        summary = verify_bundle(bundle())
        assert summary["strategy"] == "zero_custom_ca"
        assert summary["images_verified"] == sorted(IMAGES)
        assert summary["gitops_verified"] == sorted(GITOPS_REPOSITORIES)

    def test_the_dormant_managed_ca_branch_verifies_with_both_proofs(self) -> None:
        assert validate_strategy(managed_ca_strategy()) == "managed_private_ca"

    def test_the_dormant_branch_is_usable_end_to_end_when_the_images_agree(self) -> None:
        summary = verify_bundle(managed_bundle())
        assert summary["readiness"] == READINESS[STRATEGY_MANAGED_PRIVATE_CA]


class TestReadinessIsDerived:
    def test_readiness_follows_the_verified_strategy(self) -> None:
        assert verify_bundle(bundle())["readiness"] == READINESS[STRATEGY_ZERO_CUSTOM_CA]
        assert (
            verify_bundle(managed_bundle())["readiness"]
            == READINESS[STRATEGY_MANAGED_PRIVATE_CA]
        )

    def test_readiness_cannot_be_asserted_by_the_author(self) -> None:
        payload = bundle()
        payload["readiness"] = "ready_stock_trust"
        with pytest.raises(TlsTrustError, match=r"unknown field\(s\) \['readiness'\]"):
            verify_bundle(payload)


class TestMr396Refusals:
    @pytest.mark.parametrize(
        ("field", "value", "message"),
        [
            ("imported", True, r"imported: must be False"),
            ("disposition", "accept", r"the disposition is frozen"),
            ("approved_by", "someone", r"unknown field"),
        ],
    )
    def test_top_level_mr396_refusals(self, field: str, value: object, message: str) -> None:
        record = bundle()["mr396"]
        record[field] = value
        with pytest.raises(TlsTrustError, match=message):
            validate_mr396(record)

    @pytest.mark.parametrize(
        ("field", "message"),
        [
            ("is_ca", r"leaf\.is_ca: must be False"),
            ("key_cert_sign", r"leaf\.key_cert_sign: must be False"),
            ("private_key_present", r"leaf\.private_key_present: must be False"),
        ],
    )
    def test_leaf_mr396_refusals(self, field: str, message: str) -> None:
        record = bundle()["mr396"]
        record["leaf"][field] = True
        with pytest.raises(TlsTrustError, match=message):
            validate_mr396(record)


class TestStrategyRefusals:
    @pytest.mark.parametrize("missing", ["interception_proof", "stock_trust_failure_proof"])
    def test_a_managed_private_ca_without_both_proofs_is_refused(self, missing: str) -> None:
        record = managed_ca_strategy()
        del record[missing]
        with pytest.raises(TlsTrustError, match=r"missing required field"):
            validate_strategy(record)

    @pytest.mark.parametrize(
        ("mutate", "message"),
        [
            (lambda r: r["interception_proof"].update(artifact_reference="   "), "artifact_reference"),
            (lambda r: r["ca_properties"].update(private_key_present=True), "private_key_present"),
            (lambda r: r["ca_properties"].update(is_ca=False), r"ca_properties\.is_ca"),
        ],
    )
    def test_managed_ca_field_refusals(self, mutate, message: str) -> None:
        record = managed_ca_strategy()
        mutate(record)
        with pytest.raises(TlsTrustError, match=message):
            validate_strategy(record)

    @pytest.mark.parametrize("eku", [[""], ["   "], [None], [123], [{"job_id": "invented"}], [[]]])
    def test_invalid_extended_key_usage_is_refused(self, eku: list) -> None:
        record = managed_ca_strategy()
        record["ca_properties"]["extended_key_usage"] = eku
        with pytest.raises(TlsTrustError, match=r"extended_key_usage\[0\]|non-empty list"):
            validate_strategy(record)

    @pytest.mark.parametrize(
        ("field", "value", "message"),
        [
            ("added_cert_files", ["infra/certs/corp.crt"], "added_cert_files"),
            ("custom_anchor_count", 1, "custom_anchor_count"),
        ],
    )
    def test_zero_custom_ca_field_refusals(self, field: str, value: object, message: str) -> None:
        record = bundle()["strategy"]
        record[field] = value
        with pytest.raises(TlsTrustError, match=message):
            validate_strategy(record)

    def test_unknown_or_mixed_strategy_is_refused(self) -> None:
        with pytest.raises(TlsTrustError, match=r"must be one of"):
            validate_strategy({"strategy": "trust_everything"})
        record = bundle()["strategy"]
        record["ca_properties"] = managed_ca_strategy()["ca_properties"]
        with pytest.raises(TlsTrustError, match=r"unknown field"):
            validate_strategy(record)
