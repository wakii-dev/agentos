"""Focused structural tests for manifest-driven GitLab CI realization."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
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

PROD_INCLUDE_PATH = ROOT / ".gitlab" / "ci" / "prod-cd.yml"
PROD_INCLUDE_BLOCK = "include:\n  - local: .gitlab/ci/prod-cd.yml\n"
PROD_CONDITION = (
    '$PROD_CD_ENABLED == "true" && $CI_PIPELINE_SOURCE == "push" && '
    '$CI_COMMIT_BRANCH == "main" && $CI_COMMIT_REF_PROTECTED == "true"'
)
PROD_WORKFLOW_RULE = f"    - if: '{PROD_CONDITION}'\n      variables:\n        RUN_CI: \"true\"\n"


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
    # #2679: the auto-deploy schedule rule rides on the post-merge exception (directly after it).
    AUTO_DEPLOY_RULE = (
        "    - if: '$CI_PIPELINE_SOURCE == \"schedule\" && $AUTO_DEPLOY_EKS == \"true\""
        " && $CI_COMMIT_BRANCH == \"ci\"'\n"
    )

    def without_auto_deploy(self, text: str) -> str:
        """The workflow without the #2679 schedule rule (job rules keep their copies)."""
        i = text.index("\nworkflow:\n")
        j = text.index(self.AUTO_DEPLOY_RULE, i)
        return text[:j] + text[j + len(self.AUTO_DEPLOY_RULE):]

    def test_workflow_admits_only_the_exact_post_merge_exception(self) -> None:
        # The post-merge push-to-ci rule (#1570/#1572) is the ONE allowed widening.
        self.assertEqual(self.ci_text.count(self.POST_MERGE_RULE), 3)  # workflow + 2 jobs
        widened = self.without_auto_deploy(self.ci_text).replace(
            self.POST_MERGE_RULE,
            "    - if: '$CI_PIPELINE_SOURCE == \"push\"'\n",
            1,
        )
        with self.assertRaisesRegex(assurance_ci.CiRealizationError, "exact RUN_CI"):
            self.validate(widened)

    def test_auto_deploy_rule_only_directly_after_post_merge(self) -> None:
        # #2679: present once, right after the post-merge rule — anywhere else fails closed.
        self.assertEqual(self.validate()["ok"], True)
        self.assertIn(self.POST_MERGE_RULE + self.AUTO_DEPLOY_RULE, self.ci_text)
        self.assertTrue(self.validate()["ok"])
        self.assertTrue(self.validate(self.without_auto_deploy(self.ci_text))["ok"])
        moved = self.without_auto_deploy(self.ci_text).replace(
            "\nworkflow:\n  rules:\n", "\nworkflow:\n  rules:\n" + self.AUTO_DEPLOY_RULE, 1)
        with self.assertRaisesRegex(assurance_ci.CiRealizationError, "exact RUN_CI"):
            self.validate(moved)
        twice = self.ci_text.replace(self.AUTO_DEPLOY_RULE, self.AUTO_DEPLOY_RULE * 2, 1)
        with self.assertRaisesRegex(assurance_ci.CiRealizationError, "exact RUN_CI"):
            self.validate(twice)
        no_post = self.without_auto_deploy(self.legacy_text()).replace(
            self.POST_MERGE_RULE, self.AUTO_DEPLOY_RULE, 1)
        with self.assertRaisesRegex(assurance_ci.CiRealizationError, "exact RUN_CI"):
            self.validate(no_post)

    def legacy_text(self) -> str:
        """The file without the prod CD include + workflow rule (the shapes before prod CD)."""
        legacy = self.ci_text.replace(PROD_INCLUDE_BLOCK, "", 1).replace(PROD_WORKFLOW_RULE, "", 1)
        self.assertNotIn("\ninclude:\n", legacy)
        self.assertNotIn(PROD_CONDITION, legacy)
        return legacy

    def test_workflow_without_post_merge_exception_stays_valid(self) -> None:
        narrowed = self.without_auto_deploy(self.legacy_text()).replace(self.POST_MERGE_RULE, "", 1)
        self.assertNotEqual(narrowed, self.ci_text)
        self.assertTrue(self.validate(narrowed)["ok"])

    def test_post_merge_exception_rejects_a_job_without_rules(self) -> None:
        # With push-to-ci admitted, a rule-less job would run on EVERY merge.
        mutated = self.ci_text + "\nstray-job:\n  stage: test\n  script:\n    - echo hi\n"
        with self.assertRaisesRegex(assurance_ci.CiRealizationError, r"without rules: \['stray-job'\]"):
            self.validate(mutated)
        narrowed = self.without_auto_deploy(
            self.legacy_text() + "\nstray-job:\n  stage: test\n  script:\n    - echo hi\n"
        ).replace(self.POST_MERGE_RULE, "", 1)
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
        mutated = self.ci_text.replace(PROD_INCLUDE_BLOCK, "include:\n  - local: other.yml\n", 1)
        self.assertNotEqual(mutated, self.ci_text)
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


class ProdCdIncludeTests(unittest.TestCase):
    """The ONE owner-approved widening (prod CD): exactly one include + one workflow shape."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = assurance_ci.load_manifest(MANIFEST_PATH)
        cls.ci_text = CI_PATH.read_text(encoding="utf-8")
        cls.include = PROD_INCLUDE_PATH.read_text(encoding="utf-8")

    def validate(self, text: str | None = None, include: str | None = None) -> dict:
        return assurance_ci.validate_ci_realization(
            self.manifest, text or self.ci_text, include_text=include
        )

    def reject(self, pattern: str, text: str | None = None, include: str | None = None) -> None:
        with self.assertRaisesRegex(assurance_ci.CiRealizationError, pattern):
            self.validate(text, include)

    def mutate_include(self, old: str, new: str) -> str:
        mutated = self.include.replace(old, new, 1)
        self.assertNotEqual(mutated, self.include, f"inert mutation: {old!r}")
        return mutated

    def test_real_include_and_workflow_pass(self) -> None:
        self.assertIn(PROD_INCLUDE_BLOCK, self.ci_text)
        self.assertIn(PROD_WORKFLOW_RULE, self.ci_text)
        self.assertTrue(self.validate()["ok"])  # include read from the repository
        self.assertTrue(self.validate(include=self.include)["ok"])  # include given as text

    def test_both_legacy_workflow_shapes_still_pass(self) -> None:
        legacy = self.ci_text.replace(PROD_INCLUDE_BLOCK, "", 1).replace(PROD_WORKFLOW_RULE, "", 1)
        post_merge = "    - if: '$CI_PIPELINE_SOURCE == \"push\" && $CI_COMMIT_BRANCH == \"ci\"'\n"
        auto_deploy = CiRealizationTests.AUTO_DEPLOY_RULE  # #2679: rides on post_merge, goes with it
        opt_in_only = legacy.replace(post_merge + auto_deploy, "", 1)
        self.assertNotEqual(opt_in_only, legacy)
        for label, text in (("opt-in + post-merge", legacy), ("opt-in only", opt_in_only)):
            with self.subTest(label=label):
                self.assertTrue(self.validate(text)["ok"])

    def test_other_or_extra_include_fails(self) -> None:
        other = self.ci_text.replace("- local: .gitlab/ci/prod-cd.yml\n", "- local: .gitlab/ci/x.yml\n", 1)
        extra = self.ci_text.replace(PROD_INCLUDE_BLOCK, PROD_INCLUDE_BLOCK + "  - local: x.yml\n", 1)
        remote = self.ci_text.replace(
            "  - local: .gitlab/ci/prod-cd.yml\n", "  - remote: https://example.invalid/x.yml\n", 1
        )
        for label, text in (("other", other), ("extra", extra), ("remote", remote)):
            with self.subTest(label=label):
                self.assertNotEqual(text, self.ci_text)
                self.reject("includes are unsupported", text)

    def test_include_and_prod_rule_come_together(self) -> None:
        self.reject("come together", self.ci_text.replace(PROD_WORKFLOW_RULE, "", 1))
        self.reject("come together", self.ci_text.replace(PROD_INCLUDE_BLOCK, "", 1))

    def test_prod_workflow_rule_off_by_one_character_fails(self) -> None:
        for old, new in (
            ('$CI_COMMIT_BRANCH == "main"', '$CI_COMMIT_BRANCH == "mainx"'),
            ('RUN_CI: "true"', 'RUN_CI: "True"'),
            ('$CI_COMMIT_REF_PROTECTED == "true"', '$CI_COMMIT_REF_PROTECTED == "trUe"'),
            (" && $CI_PIPELINE_SOURCE", " || $CI_PIPELINE_SOURCE"),
        ):
            with self.subTest(old=old):
                rule = PROD_WORKFLOW_RULE.replace(old, new, 1)
                self.assertNotEqual(rule, PROD_WORKFLOW_RULE)
                self.reject("exact RUN_CI", self.ci_text.replace(PROD_WORKFLOW_RULE, rule, 1))

    def test_include_job_without_rules_fails(self) -> None:
        stray = self.include + "\nprod-stray:\n  stage: deploy\n  script:\n    - echo hi\n"
        self.reject("prod-stray: job without rules", include=stray)

    def test_include_rule_missing_a_condition_fails(self) -> None:
        for old, new in (
            (' && $CI_COMMIT_REF_PROTECTED == "true"\'\n\n', "'\n\n"),  # .prod-on-main
            ('$PROD_CD_ENABLED == "true" && $PROD_CD_APPLY', "$PROD_CD_APPLY"),  # prod-deploy
            ('$CI_COMMIT_BRANCH == "main" && $CI_COMMIT_REF', '$CI_COMMIT_BRANCH == "ci" && $CI_COMMIT_REF'),
            ('$PROD_CD_ENABLED == "true" && $CI_PIPELINE', '$PROD_CD_ENABLED == "true" || $CI_PIPELINE'),
        ):
            with self.subTest(old=old):
                self.reject("every rule must require", include=self.mutate_include(old, new))

    def test_include_rule_without_if_fails(self) -> None:
        mutated = self.mutate_include(
            "      when: manual\n      allow_failure: true ",
            "      when: manual\n    - when: always\n      allow_failure: true ",
        )
        self.reject("every rule must require", include=mutated)

    def test_include_global_keys_fail(self) -> None:
        for key in ("workflow", "variables", "stages", "default", "include", "before_script"):
            with self.subTest(key=key):
                self.reject(f"global {key} is forbidden", include=self.include + f"\n{key}:\n  x: y\n")

    def test_include_may_not_override_gitlab_ci_keys(self) -> None:
        for name in ("fe-checks", ".assurance-required", "deploy-eks", ".pg-test", "assurance-bootstrap"):
            with self.subTest(name=name):
                body = f"\n{name}:\n  extends: .prod-on-main\n  script:\n    - echo x\n"
                self.reject("may not define or override", include=self.include + body)

    def test_include_extends_outside_itself_fails(self) -> None:
        body = "\nprod-x:\n  extends: .assurance-required\n  script:\n    - echo x\n"
        self.reject("extends .assurance-required outside", include=self.include + body)

    def test_include_reference_tag_fails(self) -> None:
        mutated = self.mutate_include("  rules:\n    - if:", "  rules:\n    - !reference [.x, rules]\n    - if:")
        self.reject("!reference is forbidden", include=mutated)

    def test_missing_include_file_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaisesRegex(assurance_ci.CiRealizationError, "cannot read CI include"):
                assurance_ci.validate_ci_realization(
                    self.manifest, self.ci_text, include_root=Path(empty)
                )


if __name__ == "__main__":
    unittest.main()
