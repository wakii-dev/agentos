#!/usr/bin/env python3
"""Tests for the TLS-trust evidence contract (MR !394 Package 4B.0).

The verifier's whole value is that it REFUSES. So the positive path is a handful of tests
and the rest of this file is the refusal matrix the exit gate names: a leaf that claims to
be a CA or to be importable, a private key anywhere, a duplicate or shadow anchor, a
copy-only change dressed up as a verified image, a trust-override environment variable, an
assumed rather than derived runtime identity, an image record carrying another image's
build, a managed private CA without both proofs or mixed with stock-trust image records,
and a GitOps repository that declares itself unconfigured while naming a pipeline. Each
negative case asserts the specific violation, not merely "it raised".

Two properties get behavioural rather than textual tests: the module is non-mutating (no
network, no subprocess, no write, exactly one read) and readiness is derived from the
bundle rather than declared inside it.

Run: python3 -m pytest scripts/ci/tests/test_tls_trust_contract.py -o addopts='' -q
"""
from __future__ import annotations

import ast
import builtins
import copy
import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tls_trust_contract import (  # noqa: E402
    IMAGE_DOCKERFILES,
    IMAGES,
    PIPELINE_CONFIGURED,
    READINESS,
    STRATEGY_MANAGED_PRIVATE_CA,
    STRATEGY_ZERO_CUSTOM_CA,
    TEMPLATE_PATH,
    TRUST_OVERRIDE_ENV,
    TlsTrustError,
    assert_template_unpopulated,
    main,
    reject_invented_ci,
    validate_gitops,
    validate_image,
    validate_strategy,
    verify_bundle,
)
from tls_trust_test_support import (  # noqa: E402
    ALLOWED_IMPORTS as _ALLOWED_IMPORTS,
    MODULES as _MODULES,
    bundle as _bundle,
    gitops_record as _gitops,
    image_record as _image,
    managed_bundle as _managed_bundle,
    managed_ca_strategy as _managed_ca_strategy,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
# The contract reads evidence and nothing else. argparse/json/sys/pathlib are the CLI's
# stdlib surface; anything that could reach the network, a subprocess or another file is
# absent by construction, and this list is the enforced boundary.


class TestStrategyAndImagesAreOneClaim:
    """The union must not be satisfiable by mixing branches across families."""

    def test_a_managed_ca_strategy_with_zero_custom_anchor_images_is_refused(self) -> None:
        bundle = _bundle()
        bundle["strategy"] = _managed_ca_strategy()
        with pytest.raises(TlsTrustError, match=r"custom_anchor_count: must be exactly 1"):
            verify_bundle(bundle)

    def test_a_managed_ca_strategy_with_a_resolving_stock_chain_is_refused(self) -> None:
        """The stock-trust failure proof licensed the branch; the images may not deny it."""
        bundle = _managed_bundle()
        for rec in bundle["images"]:
            rec["system_trust"]["stock_chain_resolves"] = True
        with pytest.raises(TlsTrustError, match=r"stock_chain_resolves: must be False"):
            verify_bundle(bundle)

    def test_a_stock_trust_bundle_with_a_custom_anchor_image_is_refused(self) -> None:
        bundle = _bundle()
        bundle["images"][1]["system_trust"]["custom_anchor_count"] = 1
        with pytest.raises(TlsTrustError, match=r"custom_anchor_count: must be exactly 0"):
            verify_bundle(bundle)

    def test_an_unknown_strategy_argument_is_refused(self) -> None:
        with pytest.raises(TlsTrustError, match=r"unknown strategy"):
            validate_image(_image("api"), "trust_everything")


class TestImageRefusals:
    def test_a_duplicate_or_shadow_anchor_is_refused(self) -> None:
        rec = _image("api")
        rec["system_trust"]["duplicate_or_shadow_anchor_count"] = 1
        with pytest.raises(TlsTrustError, match=r"duplicate_or_shadow_anchor_count"):
            validate_image(rec)

    def test_a_duplicate_or_shadow_anchor_is_refused_under_the_managed_branch_too(self) -> None:
        rec = _image("api")
        rec["system_trust"]["custom_anchor_count"] = 1
        rec["system_trust"]["stock_chain_resolves"] = False
        rec["system_trust"]["duplicate_or_shadow_anchor_count"] = 1
        with pytest.raises(TlsTrustError, match=r"duplicate_or_shadow_anchor_count"):
            validate_image(rec, STRATEGY_MANAGED_PRIVATE_CA)

    def test_an_nss_trust_flag_anchor_is_refused(self) -> None:
        rec = _image("api")
        rec["system_trust"]["nss_c_flag_anchor_count"] = 1
        with pytest.raises(TlsTrustError, match=r"nss_c_flag_anchor_count"):
            validate_image(rec)

    def test_a_custom_anchor_is_refused(self) -> None:
        rec = _image("worker")
        rec["system_trust"]["custom_anchor_count"] = 2
        with pytest.raises(TlsTrustError, match=r"custom_anchor_count"):
            validate_image(rec)

    @pytest.mark.parametrize("var", TRUST_OVERRIDE_ENV)
    def test_a_trust_override_environment_variable_is_refused(self, var: str) -> None:
        rec = _image("browser_worker")
        rec["trust_override_env"][var] = "/etc/ssl/corp.pem"
        with pytest.raises(TlsTrustError, match=rf"{var}: must be 'absent'"):
            validate_image(rec)

    @pytest.mark.parametrize("spelling", ["Absent", " absent", "absent ", "ABSENT", "", None, True])
    def test_a_trust_override_state_that_is_not_exactly_absent_is_refused(
        self, spelling: object
    ) -> None:
        """Case and whitespace variants are not 'absent': the check is exact, fail-closed."""
        rec = _image("api")
        rec["trust_override_env"]["SSL_CERT_FILE"] = spelling
        with pytest.raises(TlsTrustError, match=r"SSL_CERT_FILE: must be 'absent'"):
            validate_image(rec)

    def test_a_fourth_override_variable_is_recordable_when_absent(self) -> None:
        """A closed three-name set would leave a fourth override nowhere to be declared,
        so the evidence may enumerate more names — held to the same rule."""
        rec = _image("api")
        rec["trust_override_env"]["CURL_CA_BUNDLE"] = "absent"
        rec["trust_override_env"]["SSL_CERT_DIR"] = "absent"
        assert validate_image(rec) == "api"

    def test_a_fourth_override_variable_that_is_present_is_refused(self) -> None:
        rec = _image("api")
        rec["trust_override_env"]["CURL_CA_BUNDLE"] = "/etc/ssl/corp.pem"
        with pytest.raises(TlsTrustError, match=r"CURL_CA_BUNDLE: must be 'absent'"):
            validate_image(rec)

    @pytest.mark.parametrize("name", ["ssl_cert_file", "Ssl_Cert_File", " SSL_CERT_FILE"])
    def test_a_misspelled_override_variable_name_is_refused(self, name: str) -> None:
        rec = _image("api")
        rec["trust_override_env"] = {var: "absent" for var in TRUST_OVERRIDE_ENV}
        del rec["trust_override_env"]["SSL_CERT_FILE"]
        rec["trust_override_env"][name] = "absent"
        with pytest.raises(TlsTrustError, match=r"missing required field|not an environment"):
            validate_image(rec)

    def test_a_private_key_file_in_the_image_is_refused(self) -> None:
        rec = _image("api")
        rec["private_key_files"] = ["/etc/ssl/private/corp.key"]
        with pytest.raises(TlsTrustError, match=r"private_key_files: must be empty"):
            validate_image(rec)

    def test_a_private_key_list_that_is_not_a_list_is_refused(self) -> None:
        rec = _image("api")
        rec["private_key_files"] = {}
        with pytest.raises(TlsTrustError, match=r"private_key_files: expected a list"):
            validate_image(rec)

    def test_a_copy_only_change_is_refused(self) -> None:
        """A cosmetic edit must not be recordable as a verified trust change."""
        rec = _image("api")
        rec["copy_only_change"] = True
        with pytest.raises(TlsTrustError, match=r"copy_only_change: must be False"):
            validate_image(rec)

    def test_a_writable_root_filesystem_is_refused(self) -> None:
        rec = _image("api")
        rec["read_only_root"] = False
        with pytest.raises(TlsTrustError, match=r"read_only_root: must be True"):
            validate_image(rec)

    def test_a_non_deterministic_rebuild_is_refused(self) -> None:
        rec = _image("api")
        rec["deterministic_rebuild"] = False
        with pytest.raises(TlsTrustError, match=r"deterministic_rebuild: must be True"):
            validate_image(rec)

    def test_a_stock_chain_that_does_not_resolve_is_refused(self) -> None:
        rec = _image("api")
        rec["system_trust"]["stock_chain_resolves"] = False
        with pytest.raises(TlsTrustError, match=r"stock_chain_resolves: must be True"):
            validate_image(rec)

    def test_a_missing_distro_trust_store_is_refused(self) -> None:
        rec = _image("api")
        rec["system_trust"]["distro_ca_certificates_present"] = False
        with pytest.raises(TlsTrustError, match=r"distro_ca_certificates_present: must be True"):
            validate_image(rec)


class TestImageRecordIsBoundToItsImage:
    """Without the binding an api record could carry the worker's build and still pass."""

    @pytest.mark.parametrize("name", IMAGES)
    def test_each_image_declares_its_own_dockerfile(self, name: str) -> None:
        assert validate_image(_image(name)) == name

    def test_a_record_carrying_another_images_dockerfile_is_refused(self) -> None:
        rec = _image("api")
        rec["dockerfile"] = IMAGE_DOCKERFILES["worker"]
        with pytest.raises(TlsTrustError, match=r"dockerfile: must be .*api\.Dockerfile"):
            validate_image(rec)

    def test_the_expected_dockerfiles_exist_in_the_repository(self) -> None:
        """The mapping is only worth anything while it matches the real build files."""
        for name, rel in IMAGE_DOCKERFILES.items():
            assert (_REPO_ROOT / rel).is_file(), f"{name}: {rel} is missing"

    def test_an_unknown_image_name_is_refused(self) -> None:
        rec = _image("api")
        rec["image"] = "ui"
        with pytest.raises(TlsTrustError, match=r"image: must be one of"):
            validate_image(rec)

    @pytest.mark.parametrize(
        "context", ["/abs/context", "../escape", "infra/browser-worker", "services", "./"]
    )
    def test_a_build_context_other_than_the_repository_root_is_refused(self, context: str) -> None:
        """Every image is built from the repository root; a record that claims a narrower or
        outside context is describing a different image."""
        rec = _image("api")
        rec["build_context"] = context
        with pytest.raises(TlsTrustError, match=r"built from the repository root"):
            validate_image(rec)


class TestRuntimeIdentityIsDerived:
    def test_running_as_root_is_refused(self) -> None:
        rec = _image("api")
        rec["runtime_identity"]["uid"] = 0
        with pytest.raises(TlsTrustError, match=r"uid: must be >= 1"):
            validate_image(rec)

    def test_a_root_group_is_refused(self) -> None:
        rec = _image("api")
        rec["runtime_identity"]["gid"] = 0
        with pytest.raises(TlsTrustError, match=r"gid: must be >= 1"):
            validate_image(rec)

    def test_an_identity_that_was_assumed_rather_than_derived_is_refused(self) -> None:
        """The plan says derive the identity, never assume uid 1000: a passwd entry that
        does not contain the recorded uid means the two came from different places."""
        rec = _image("api")
        rec["runtime_identity"]["uid"] = 1000  # passwd entry still says 10001
        with pytest.raises(TlsTrustError, match=r"assumed rather than derived"):
            validate_image(rec)

    def test_a_uid_matching_the_passwd_gid_field_is_refused(self) -> None:
        """A substring test accepts this: ':100:' appears in the line as the GID."""
        rec = _image("api")
        rec["runtime_identity"]["uid"] = 100
        rec["runtime_identity"]["gid"] = 100
        rec["runtime_identity"]["passwd_entry"] = "app:x:10001:100::/home/app:/sbin/nologin"
        with pytest.raises(TlsTrustError, match=r"field 3 is '10001', not the recorded uid 100"):
            validate_image(rec)

    def test_a_gid_that_contradicts_the_passwd_entry_is_refused(self) -> None:
        rec = _image("api")
        rec["runtime_identity"]["gid"] = 65534
        with pytest.raises(TlsTrustError, match=r"field 4 is '10001', not the recorded gid 65534"):
            validate_image(rec)

    def test_a_home_that_contradicts_the_passwd_entry_is_refused(self) -> None:
        rec = _image("api")
        rec["runtime_identity"]["home"] = "/root"
        with pytest.raises(TlsTrustError, match=r"passwd entry home '/home/app' does not match"):
            validate_image(rec)

    def test_a_malformed_passwd_entry_is_refused(self) -> None:
        rec = _image("api")
        rec["runtime_identity"]["passwd_entry"] = "app:x:10001:10001"
        with pytest.raises(TlsTrustError, match=r"expected 7 colon-separated fields"):
            validate_image(rec)

    def test_a_legitimate_passwd_entry_with_a_gecos_field_is_accepted(self) -> None:
        """A false refusal is a defect too: the standard 7-field line must pass."""
        rec = _image("worker")
        rec["runtime_identity"] = {
            "uid": 65532,
            "gid": 65532,
            "passwd_entry": "nonroot:x:65532:65532:nonroot user:/home/nonroot:/usr/sbin/nologin",
            "home": "/home/nonroot",
        }
        rec["profile"] = {
            "path": "/home/nonroot/.chromium",
            "mode": "0700",
            "cache_path": "/home/nonroot/.cache",
            "cache_mode": "0750",
        }
        assert validate_image(rec) == "worker"

    def test_a_relative_home_is_refused(self) -> None:
        rec = _image("api")
        rec["runtime_identity"]["home"] = "home/app"
        with pytest.raises(TlsTrustError, match=r"home: expected an absolute path"):
            validate_image(rec)


class TestProfileAndCacheModes:
    @pytest.mark.parametrize("mode", ["700", "0700", "0750", "2750", "755", "1755"])
    def test_a_legitimate_octal_mode_is_accepted(self, mode: str) -> None:
        """Sticky and setgid modes are real; refusing 4-digit modes outright would refuse a
        real cache directory."""
        rec = _image("api")
        rec["profile"]["cache_mode"] = mode
        assert validate_image(rec) == "api"

    @pytest.mark.parametrize("mode", ["rwx", "0o700", "800", "70", "07000", "-700", "700 "])
    def test_a_non_octal_profile_mode_is_refused(self, mode: str) -> None:
        rec = _image("api")
        rec["profile"]["mode"] = mode
        with pytest.raises(TlsTrustError, match=r"octal mode"):
            validate_image(rec)

    @pytest.mark.parametrize("mode", ["777", "0707", "0666", "2732"])
    def test_a_world_writable_profile_is_refused(self, mode: str) -> None:
        """A world-writable profile or cache path is never legitimate."""
        rec = _image("api")
        rec["profile"]["mode"] = mode
        with pytest.raises(TlsTrustError, match=r"writable by other"):
            validate_image(rec)

    @pytest.mark.parametrize("key", ["path", "cache_path"])
    def test_a_relative_profile_path_is_refused(self, key: str) -> None:
        rec = _image("api")
        rec["profile"][key] = "home/app/.cache"
        with pytest.raises(TlsTrustError, match=rf"profile\.{key}: expected an absolute path"):
            validate_image(rec)


class TestGitOpsRefusals:
    def test_a_named_pipeline_in_an_unconfigured_repository_is_refused(self) -> None:
        rec = _gitops("api")
        rec["pipeline_id"] = 42
        with pytest.raises(TlsTrustError, match=r"invented CI identifier"):
            reject_invented_ci([rec])

    @pytest.mark.parametrize(
        "key",
        [
            "job_id",
            "job_name",
            "job_url",
            "run_id",
            "pipeline_url",
            "pipeline_iid",
            "build_id",
            "workflow_id",
            "runner_id",
            "pipeline_sha",
            "Pipeline_ID",
        ],
    )
    def test_every_forbidden_identifier_is_caught_at_any_depth(self, key: str) -> None:
        rec = _gitops("ui")
        rec["security_scan"] = {"status": "clean", key: "invented"}
        with pytest.raises(TlsTrustError, match=r"invented CI identifier"):
            reject_invented_ci([rec])

    def test_an_identifier_nested_inside_a_list_is_caught(self) -> None:
        rec = _gitops("api")
        rec["security_scan"] = ["clean", {"pipeline_id": 9}]
        with pytest.raises(TlsTrustError, match=r"security_scan\[1\]\.pipeline_id"):
            reject_invented_ci([rec])

    @pytest.mark.parametrize(
        "mutate",
        [
            pytest.param(lambda b: b["images"][0].update(job_id="invented"), id="image-record"),
            pytest.param(lambda b: b["mr396"].update(pipeline_id=7), id="mr396-record"),
            pytest.param(lambda b: b["strategy"].update(run_id="r1"), id="strategy-record"),
            pytest.param(lambda b: b.update(pipeline_url="https://ci.invalid/1"), id="bundle-root"),
        ],
    )
    def test_an_identifier_smuggled_into_another_family_is_caught(self, mutate) -> None:
        """The walker covers the whole bundle, not only the GitOps records."""
        bundle = _bundle()
        mutate(bundle)
        with pytest.raises(TlsTrustError, match=r"invented CI identifier"):
            verify_bundle(bundle)

    def test_a_non_zero_pipeline_history_is_refused(self) -> None:
        rec = _gitops("worker")
        rec["pipeline_history_count"] = 1
        with pytest.raises(TlsTrustError, match=r"pipeline_history_count: must be exactly 0"):
            validate_gitops(rec)

    def test_auto_devops_on_is_refused(self) -> None:
        rec = _gitops("worker")
        rec["auto_devops_enabled"] = True
        with pytest.raises(TlsTrustError, match=r"auto_devops_enabled: must be False"):
            validate_gitops(rec)

    def test_a_present_ci_definition_is_refused(self) -> None:
        rec = _gitops("api")
        rec["ci_definition_path_present"] = True
        with pytest.raises(TlsTrustError, match=r"ci_definition_path_present: must be False"):
            validate_gitops(rec)

    def test_an_external_config_is_refused(self) -> None:
        rec = _gitops("api")
        rec["external_config_present"] = True
        with pytest.raises(TlsTrustError, match=r"external_config_present: must be False"):
            validate_gitops(rec)

    def test_a_ca_slot_other_than_not_applicable_is_refused(self) -> None:
        rec = _gitops("api")
        rec["ca_slot"] = "corp_ca"
        with pytest.raises(TlsTrustError, match=r"the CA slot is frozen"):
            validate_gitops(rec)

    def test_a_failed_local_env_validation_is_refused(self) -> None:
        rec = _gitops("api")
        rec["env_ci_local_validation"] = "failed"
        with pytest.raises(TlsTrustError, match=r"env_ci_local_validation"):
            validate_gitops(rec)

    def test_a_non_clean_security_scan_is_refused(self) -> None:
        rec = _gitops("api")
        rec["security_scan"] = "warn"
        with pytest.raises(TlsTrustError, match=r"security_scan: must be 'clean'"):
            validate_gitops(rec)

    def test_a_non_equivalent_diff_blob_is_refused(self) -> None:
        rec = _gitops("api")
        rec["diff_blob_equivalent"] = False
        with pytest.raises(TlsTrustError, match=r"diff_blob_equivalent: must be True"):
            validate_gitops(rec)


class TestIfCiAppearsTheNativeContractIsFrozen:
    """A stale freeze is its own defect: a configured repository must be recordable, but
    only deliberately and only with the real native facts."""

    def _configured(self) -> dict:
        rec = _gitops("api")
        rec["pipeline_state"] = PIPELINE_CONFIGURED
        rec["ci_definition_path_present"] = True
        rec["pipeline_history_count"] = 3
        rec["native_contract"] = {
            "definition_path": ".gitlab-ci.yml",
            "source": "repository",
            "latest_pipeline_iid": 1,
            "evidence_source": "out-of-band",
        }
        return rec

    def test_a_configured_repository_is_recordable_only_when_explicitly_allowed(self) -> None:
        assert validate_gitops(self._configured(), allow_configured=True) == "api"

    def test_a_configured_repository_is_refused_by_default(self) -> None:
        with pytest.raises(TlsTrustError, match=r"pass allow_configured=True"):
            validate_gitops(self._configured())

    def test_a_configured_repository_is_refused_inside_a_frozen_bundle(self) -> None:
        bundle = _bundle()
        bundle["gitops"][0] = self._configured()
        with pytest.raises(TlsTrustError, match=r"pipeline_state|invented CI identifier"):
            verify_bundle(bundle)

    def test_a_configured_repository_without_the_native_contract_is_refused(self) -> None:
        rec = self._configured()
        del rec["native_contract"]
        with pytest.raises(TlsTrustError, match=r"missing required field"):
            validate_gitops(rec, allow_configured=True)

    @pytest.mark.parametrize(
        "field,value",
        [
            ("definition_path", ""),
            ("source", "  "),
            ("evidence_source", ""),
            ("latest_pipeline_iid", 0),
            ("latest_pipeline_iid", None),
        ],
    )
    def test_an_incomplete_native_contract_is_refused(self, field: str, value: object) -> None:
        rec = self._configured()
        rec["native_contract"][field] = value
        with pytest.raises(TlsTrustError, match=rf"native_contract\.{field}"):
            validate_gitops(rec, allow_configured=True)

    def test_a_configured_definition_that_never_ran_is_recordable(self) -> None:
        """CI configured but never run is a real state; refusing it would push the author
        back to a false 'unconfigured' claim."""
        rec = self._configured()
        rec["pipeline_history_count"] = 0
        rec["native_contract"]["latest_pipeline_iid"] = None
        assert validate_gitops(rec, allow_configured=True) == "api"

    def test_a_latest_pipeline_without_a_history_is_refused(self) -> None:
        rec = self._configured()
        rec["pipeline_history_count"] = 0
        with pytest.raises(TlsTrustError, match=r"must be null when pipeline_history_count is 0"):
            validate_gitops(rec, allow_configured=True)

    def test_a_negative_history_is_refused(self) -> None:
        rec = self._configured()
        rec["pipeline_history_count"] = -1
        with pytest.raises(TlsTrustError, match=r"pipeline_history_count: must be >= 0"):
            validate_gitops(rec, allow_configured=True)

    def test_a_configured_repository_claiming_no_ci_path_is_refused(self) -> None:
        rec = self._configured()
        rec["ci_definition_path_present"] = False
        with pytest.raises(TlsTrustError, match=r"ci_definition_path_present: must be True"):
            validate_gitops(rec, allow_configured=True)


class TestBundleCompleteness:
    def test_a_missing_image_is_refused(self) -> None:
        bundle = _bundle()
        bundle["images"] = bundle["images"][:-1]
        with pytest.raises(TlsTrustError, match=r"images: expected exactly"):
            verify_bundle(bundle)

    def test_a_missing_gitops_repository_is_refused(self) -> None:
        bundle = _bundle()
        bundle["gitops"] = bundle["gitops"][:-1]
        with pytest.raises(TlsTrustError, match=r"gitops: expected exactly"):
            verify_bundle(bundle)

    def test_a_duplicate_image_record_is_refused(self) -> None:
        bundle = _bundle()
        bundle["images"].append(copy.deepcopy(bundle["images"][0]))
        with pytest.raises(TlsTrustError, match=r"images: expected exactly"):
            verify_bundle(bundle)

    def test_a_duplicate_gitops_record_is_refused(self) -> None:
        bundle = _bundle()
        bundle["gitops"].append(copy.deepcopy(bundle["gitops"][0]))
        with pytest.raises(TlsTrustError, match=r"gitops: expected exactly"):
            verify_bundle(bundle)

    def test_a_wrong_contract_id_is_refused(self) -> None:
        bundle = _bundle()
        bundle["contract_id"] = "something-else"
        with pytest.raises(TlsTrustError, match=r"contract_id"):
            verify_bundle(bundle)

    @pytest.mark.parametrize("family", ["images", "gitops"])
    def test_a_family_that_is_not_a_list_is_refused(self, family: str) -> None:
        bundle = _bundle()
        bundle[family] = {}
        with pytest.raises(TlsTrustError, match=rf"{family}: expected a list"):
            verify_bundle(bundle)


class TestRuntimeValuesStayOutOfBand:
    def test_the_committed_template_is_unpopulated(self) -> None:
        assert_template_unpopulated(_REPO_ROOT / TEMPLATE_PATH)

    def test_the_committed_template_verifies_as_a_bundle_shape(self) -> None:
        """The template is not just placeholder text: strip the annotations and it must
        satisfy the contract, so a filled copy cannot drift from the schema."""
        raw = json.loads((_REPO_ROOT / TEMPLATE_PATH).read_text(encoding="utf-8"))
        bundle = {k: v for k, v in raw.items() if not k.startswith("_")}
        summary = verify_bundle(bundle)
        assert summary["strategy"] == "zero_custom_ca"

    def test_the_templates_dormant_alternative_also_matches_the_schema(self) -> None:
        """An unvalidated annotation block would drift out of sync with the contract."""
        raw = json.loads((_REPO_ROOT / TEMPLATE_PATH).read_text(encoding="utf-8"))
        dormant = {
            k: v
            for k, v in raw["_strategy_dormant_alternative"].items()
            if not k.startswith("_")
        }
        assert validate_strategy(dormant) == STRATEGY_MANAGED_PRIVATE_CA

    @pytest.mark.parametrize(
        "value",
        [
            "sha256:" + "a" * 64,
            "b" * 40,
            "C" * 40,
            "d41d8cd98f00b204e9800998ecf8427e",
            "0d7a5f46",
            "0d7a5f468ab8",
            "SHA256:47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU=",
            "sha256:47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU=",
            "digestX" + "e" * 40,
            "ref-" + "0123456789abcdef" * 2 + "-suffix",
        ],
    )
    def test_a_populated_runtime_value_in_a_tracked_template_is_refused(
        self, tmp_path: Path, value: str
    ) -> None:
        """Uppercase, abbreviated, md5-length and base64 forms are all real values."""
        populated = tmp_path / "evidence.json"
        populated.write_text(json.dumps({"digest": value}), encoding="utf-8")
        with pytest.raises(TlsTrustError, match=r"look like real digests"):
            assert_template_unpopulated(populated)

    @pytest.mark.parametrize(
        "value",
        [
            "<image-digest-placeholder>",
            "<frozen-tree-ref>",
            "placeholder-digest",
            "700",
            "2026-07-27T00:00:00Z",
            "not_applicable",
            "10001",
        ],
    )
    def test_placeholder_text_is_not_mistaken_for_a_real_value(
        self, tmp_path: Path, value: str
    ) -> None:
        """A false refusal would push the author to stop running the guard at all."""
        candidate = tmp_path / "evidence.json"
        candidate.write_text(json.dumps({"digest": value}), encoding="utf-8")
        assert_template_unpopulated(candidate)


class TestNonMutating:
    def test_every_module_imports_only_the_allowed_stdlib_surface(self) -> None:
        """Structural, not a substring scan: an added import of socket, subprocess, urllib,
        shutil or os would fail here even if the name never appeared in a comment."""
        for rel in _MODULES:
            tree = ast.parse((_REPO_ROOT / rel).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = {alias.name.split(".")[0] for alias in node.names}
                elif isinstance(node, ast.ImportFrom):
                    names = {(node.module or "").split(".")[0]}
                else:
                    continue
                unexpected = names - _ALLOWED_IMPORTS
                assert not unexpected, f"{rel} imports {sorted(unexpected)}"

    def test_no_module_calls_a_dynamic_import_or_eval(self) -> None:
        """An allowlist of imports is worthless if the module can import by name at runtime."""
        for rel in _MODULES:
            tree = ast.parse((_REPO_ROOT / rel).read_text(encoding="utf-8"))
            called = {
                node.func.id
                for node in ast.walk(tree)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            assert not called & {"__import__", "eval", "exec", "compile", "open"}

    def test_verification_performs_no_io_at_all(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Behavioural, not decorative: any file, socket or subprocess use fails the test.

        Both hooks matter — ``pathlib`` reads through ``io.open``, so patching only
        ``builtins.open`` would make this assertion vacuous.
        """
        opened: list[str] = []

        def _guarded_open(file, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003
            opened.append(str(file))
            raise AssertionError(f"verification opened {file!r}")

        monkeypatch.setattr(builtins, "open", _guarded_open)
        monkeypatch.setattr(io, "open", _guarded_open)
        summary = verify_bundle(_bundle())
        assert summary["readiness"] == READINESS[STRATEGY_ZERO_CUSTOM_CA]
        assert opened == []

    def test_the_template_check_reads_exactly_the_path_it_is_given(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        target = tmp_path / "evidence.json"
        target.write_text(json.dumps({"digest": "<placeholder>"}), encoding="utf-8")
        real_open = io.open
        opened: list[str] = []

        def _recording_open(file, mode="r", *args, **kwargs):  # noqa: ANN001, ANN002, ANN003
            opened.append(str(file))
            assert "w" not in mode and "a" not in mode and "x" not in mode and "+" not in mode, (
                f"the contract must never write: {file!r} mode {mode!r}"
            )
            return real_open(file, mode, *args, **kwargs)

        monkeypatch.setattr(builtins, "open", _recording_open)
        monkeypatch.setattr(io, "open", _recording_open)
        assert_template_unpopulated(target)
        assert opened == [str(target)]

    def test_verification_does_not_mutate_the_bundle_it_is_given(self) -> None:
        bundle = _bundle()
        before = json.dumps(bundle, sort_keys=True)
        verify_bundle(bundle)
        assert json.dumps(bundle, sort_keys=True) == before

    def test_every_module_stays_within_the_repository_size_budget(self) -> None:
        """scripts/lint-guardrails.sh hard-BLOCKS a new .py over 500 LOC."""
        for rel in _MODULES:
            lines = len((_REPO_ROOT / rel).read_text(encoding="utf-8").splitlines())
            assert lines <= 500, f"{rel} is {lines} LOC"


class TestCli:
    def test_verify_prints_the_summary_and_exits_zero(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = tmp_path / "bundle.json"
        path.write_text(json.dumps(_bundle()), encoding="utf-8")
        assert main(["verify", str(path)]) == 0
        assert json.loads(capsys.readouterr().out)["readiness"] == "ready_stock_trust"

    def test_verify_reports_a_violation_on_stderr_and_exits_two(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        bundle = _bundle()
        bundle["images"][0]["copy_only_change"] = True
        path = tmp_path / "bundle.json"
        path.write_text(json.dumps(bundle), encoding="utf-8")
        assert main(["verify", str(path)]) == 2
        assert "copy_only_change" in capsys.readouterr().err

    def test_malformed_json_exits_two_rather_than_raising(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = tmp_path / "bundle.json"
        path.write_text("{not json", encoding="utf-8")
        assert main(["verify", str(path)]) == 2
        assert "not valid JSON" in capsys.readouterr().err

    def test_a_missing_file_exits_two_rather_than_raising(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["verify", str(tmp_path / "absent.json")]) == 2
        assert "unreadable" in capsys.readouterr().err

    def test_check_template_defaults_to_the_committed_template(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(_REPO_ROOT)
        assert main(["check-template"]) == 0
        assert "unpopulated" in capsys.readouterr().out

    def test_check_template_exits_two_on_a_populated_template(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = tmp_path / "evidence.json"
        path.write_text(json.dumps({"digest": "sha256:" + "a" * 64}), encoding="utf-8")
        assert main(["check-template", str(path)]) == 2
        assert "out-of-band" in capsys.readouterr().err

    def test_no_subcommand_is_a_usage_error(self) -> None:
        with pytest.raises(SystemExit) as excinfo:
            main([])
        assert excinfo.value.code == 2


class TestEvidenceDirectorySweep:
    """The single-path guard protected one file; the sweep protects the directory."""

    def test_every_tracked_evidence_template_is_unpopulated(self) -> None:
        from tls_trust_template import assert_evidence_directory_unpopulated

        checked = assert_evidence_directory_unpopulated(_REPO_ROOT / "docs/evidence")
        assert checked, "the sweep must find at least one template"
        assert any("tls-trust" in path for path in checked)

    def test_a_populated_sibling_is_caught_by_the_sweep(self, tmp_path: Path) -> None:
        from tls_trust_template import assert_evidence_directory_unpopulated

        root = tmp_path / "evidence"
        (root / "tls-trust" / "2026-07-27").mkdir(parents=True)
        (root / "tls-trust" / "2026-07-27" / "evidence-template.json").write_text(
            '{"digest": "<placeholder>"}', encoding="utf-8"
        )
        (root / "tls-trust" / "2026-07-27" / "filled-by-mistake.json").write_text(
            '{"digest": "sha256:' + "c" * 64 + '"}', encoding="utf-8"
        )
        with pytest.raises(TlsTrustError, match=r"look like real digests"):
            assert_evidence_directory_unpopulated(root)

    def test_an_empty_evidence_root_is_refused_as_vacuous(self, tmp_path: Path) -> None:
        from tls_trust_template import assert_evidence_directory_unpopulated

        empty = tmp_path / "evidence"
        empty.mkdir()
        with pytest.raises(TlsTrustError, match=r"would be vacuous"):
            assert_evidence_directory_unpopulated(empty)
