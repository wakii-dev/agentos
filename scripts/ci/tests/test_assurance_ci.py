"""Focused structural tests for manifest-driven GitLab CI realization."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = ROOT / "scripts" / "ci" / "assurance_ci.py"
MANIFEST_PATH = ROOT / "scripts" / "ci" / "assurance-manifest.json"
CI_PATH = ROOT / ".gitlab-ci.yml"

sys.path.insert(0, str(MODULE_PATH.parent))
SPEC = importlib.util.spec_from_file_location("assurance_ci", MODULE_PATH)
assert SPEC and SPEC.loader
assurance_ci = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(assurance_ci)


class CiRealizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = assurance_ci.load_manifest(MANIFEST_PATH)
        cls.ci_text = CI_PATH.read_text(encoding="utf-8")

    def validate(self, text: str | None = None) -> dict:
        return assurance_ci.validate_ci_realization(
            self.manifest, text or self.ci_text
        )

    def test_all_manifest_jobs_share_one_unconditional_opt_in_policy(self) -> None:
        report = self.validate()
        self.assertEqual(report["required_job_count"], len(report["all_manifest_jobs_validated"]))
        self.assertEqual(
            report["execution_policy"],
            "all_manifest_jobs_run_when_RUN_CI_true",
        )
        self.assertEqual(report["bootstrap_job"], "assurance-bootstrap")
        self.assertEqual(report["bootstrap_stage"], "assurance-bootstrap")

    def test_missing_shared_parent_fails_closed(self) -> None:
        mutated = self.ci_text.replace(
            "fe-checks:\n  stage: test\n  extends: .assurance-required",
            "fe-checks:\n  stage: test",
            1,
        )
        with self.assertRaisesRegex(
            assurance_ci.CiRealizationError, "must extend"
        ):
            self.validate(mutated)

    def test_job_local_rules_cannot_override_manifest_policy(self) -> None:
        mutated = self.ci_text.replace(
            "fe-checks:\n  stage: test\n  extends: .assurance-required",
            "fe-checks:\n  stage: test\n  extends: .assurance-required\n"
            "  rules:\n    - when: never",
            1,
        )
        with self.assertRaisesRegex(
            assurance_ci.CiRealizationError, "local rules"
        ):
            self.validate(mutated)

    def test_allow_failure_cannot_create_false_green(self) -> None:
        mutated = self.ci_text.replace(
            "domain-pack-check:\n  stage: test",
            "domain-pack-check:\n  stage: test\n  allow_failure: true",
            1,
        )
        with self.assertRaisesRegex(
            assurance_ci.CiRealizationError, "allow_failure"
        ):
            self.validate(mutated)

    def test_workflow_cannot_become_automatic(self) -> None:
        # `- when: never` occurs exactly once (the workflow gate); anchor on it
        # directly so the mutation cannot silently no-op if comments move.
        self.assertEqual(self.ci_text.count("    - when: never\n"), 1)
        mutated = self.ci_text.replace(
            "    - when: never\n", "    - when: always\n", 1
        )
        self.assertNotEqual(mutated, self.ci_text)
        with self.assertRaisesRegex(
            assurance_ci.CiRealizationError, "exact RUN_CI"
        ):
            self.validate(mutated)

    POST_MERGE_RULE = (
        "    - if: '$CI_PIPELINE_SOURCE == \"push\" && $CI_COMMIT_BRANCH == \"ci\"'\n"
    )

    def test_workflow_admits_only_the_exact_post_merge_exception(self) -> None:
        # The post-merge push-to-ci rule (#1570/#1572) is the ONE allowed widening.
        self.assertEqual(self.ci_text.count(self.POST_MERGE_RULE), 3)  # workflow + 2 jobs
        widened = self.ci_text.replace(
            self.POST_MERGE_RULE,
            "    - if: '$CI_PIPELINE_SOURCE == \"push\"'\n",
            1,
        )
        with self.assertRaisesRegex(assurance_ci.CiRealizationError, "exact RUN_CI"):
            self.validate(widened)

    def test_workflow_without_post_merge_exception_stays_valid(self) -> None:
        narrowed = self.ci_text.replace(self.POST_MERGE_RULE, "", 1)
        self.assertNotEqual(narrowed, self.ci_text)
        self.assertTrue(self.validate(narrowed)["ok"])

    def test_post_merge_exception_rejects_a_job_without_rules(self) -> None:
        # With push-to-ci admitted, a rule-less job would run on EVERY merge.
        mutated = self.ci_text + "\nstray-job:\n  stage: test\n  script:\n    - echo hi\n"
        with self.assertRaisesRegex(assurance_ci.CiRealizationError, r"without rules: \['stray-job'\]"):
            self.validate(mutated)
        narrowed = mutated.replace(self.POST_MERGE_RULE, "", 1)
        self.assertTrue(self.validate(narrowed)["ok"])  # RUN_CI alone still gates it

    def test_inherited_allow_failure_cannot_create_false_green(self) -> None:
        mutated = self.ci_text.replace(
            ".pg-test:\n  services:",
            ".pg-test:\n  allow_failure: true\n  services:",
            1,
        )
        with self.assertRaisesRegex(
            assurance_ci.CiRealizationError, "inherited allow_failure"
        ):
            self.validate(mutated)

    def test_required_job_cannot_bypass_bootstrap_stage(self) -> None:
        mutated = self.ci_text.replace(
            "fe-checks:\n  stage: test\n  extends: .assurance-required",
            "fe-checks:\n  stage: test\n  extends: .assurance-required\n  needs: []",
            1,
        )
        with self.assertRaisesRegex(
            assurance_ci.CiRealizationError, "needs must include"
        ):
            self.validate(mutated)

    def test_needs_comment_cannot_impersonate_bootstrap_dependency(self) -> None:
        mutated = self.ci_text.replace(
            "fe-checks:\n  stage: test\n  extends: .assurance-required",
            "fe-checks:\n  stage: test\n  extends: .assurance-required\n"
            "  needs: [] # assurance-bootstrap",
            1,
        )
        with self.assertRaisesRegex(
            assurance_ci.CiRealizationError, "needs must include"
        ):
            self.validate(mutated)

    def test_duplicate_policy_field_is_rejected(self) -> None:
        mutated = self.ci_text.replace(
            "domain-pack-check:\n  stage: test",
            "domain-pack-check:\n  stage: test\n  allow_failure: false\n"
            "  allow_failure: true",
            1,
        )
        with self.assertRaisesRegex(
            assurance_ci.CiRealizationError, "duplicate direct field"
        ):
            self.validate(mutated)

    def test_quoted_policy_field_is_rejected(self) -> None:
        mutated = self.ci_text.replace(
            "domain-pack-check:\n  stage: test",
            "domain-pack-check:\n  stage: test\n  \"allow_failure\": true",
            1,
        )
        with self.assertRaisesRegex(
            assurance_ci.CiRealizationError, "unsupported direct field syntax"
        ):
            self.validate(mutated)

    def test_inherited_stage_is_rejected(self) -> None:
        mutated = self.ci_text.replace(
            ".pg-test:\n  services:",
            ".pg-test:\n  stage: assurance-bootstrap\n  services:",
            1,
        )
        with self.assertRaisesRegex(
            assurance_ci.CiRealizationError, "inherited stage is forbidden"
        ):
            self.validate(mutated)

    def test_simple_bootstrap_need_is_accepted(self) -> None:
        mutated = self.ci_text.replace(
            "fe-checks:\n  stage: test\n  extends: .assurance-required",
            "fe-checks:\n  stage: test\n  extends: .assurance-required\n"
            "  needs:\n    - assurance-bootstrap",
            1,
        )
        self.validate(mutated)

    def test_unresolved_ci_include_is_rejected(self) -> None:
        mutated = "include:\n  - local: other.yml\n" + self.ci_text
        with self.assertRaisesRegex(
            assurance_ci.CiRealizationError, "includes are unsupported"
        ):
            self.validate(mutated)

    def test_run_ci_cannot_have_a_yaml_default(self) -> None:
        mutated = 'variables:\n  RUN_CI: "true"\n\n' + self.ci_text
        with self.assertRaisesRegex(
            assurance_ci.CiRealizationError, "may not have a YAML default"
        ):
            self.validate(mutated)

    def test_bootstrap_script_checkout_and_failure_artifact_are_exact(self) -> None:
        inert_script = self.ci_text.replace(
            "  script:\n    - >-\n      python3 -S scripts/ci/assurance_bootstrap.py run\n"
            "      --pipeline-source \"${CI_PIPELINE_SOURCE:-}\"\n"
            "      --mr-base \"${CI_MERGE_REQUEST_DIFF_BASE_SHA:-}\"\n"
            "      --push-base \"${CI_COMMIT_BEFORE_SHA:-}\"\n"
            "      --manual-base \"${ASSURANCE_BASE_SHA:-}\"\n"
            # --default-branch joined the canonical command on 2026-07-27 (TD-0123); the
            # replacement below must still match the real file or the mutation is inert and
            # this adversarial case would silently stop testing anything.
            "      --default-branch \"${CI_DEFAULT_BRANCH:-}\"\n"
            "      --head \"${CI_COMMIT_SHA:-}\"\n"
            "      --output ci-bootstrap-evidence.json",
            "  script:\n    - echo bootstrap-skipped\n"
            "    # scripts/ci/assurance_bootstrap.py CI_PIPELINE_SOURCE "
            "CI_MERGE_REQUEST_DIFF_BASE_SHA CI_COMMIT_BEFORE_SHA "
            "ASSURANCE_BASE_SHA CI_DEFAULT_BRANCH CI_COMMIT_SHA "
            "ci-bootstrap-evidence.json",
            1,
        )
        shallow = self.ci_text.replace('    GIT_DEPTH: "0"', '    GIT_DEPTH: "1"', 1)
        no_failure_artifact = self.ci_text.replace(
            "  artifacts:\n    when: always",
            "  artifacts:\n    when: on_success",
            1,
        )
        for label, mutated in (
            ("inert script", inert_script),
            ("shallow checkout", shallow),
            ("failure artifact", no_failure_artifact),
        ):
            with self.subTest(label=label), self.assertRaisesRegex(
                assurance_ci.CiRealizationError, "exact bootstrap contract"
            ):
                self.validate(mutated)


if __name__ == "__main__":
    unittest.main()
