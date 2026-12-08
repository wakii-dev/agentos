"""Hermetic tests for the stdlib-only assurance manifest selector."""

from __future__ import annotations

import copy
import importlib.util
import fnmatch
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = ROOT / "scripts" / "ci" / "assurance_manifest.py"
MANIFEST_PATH = ROOT / "scripts" / "ci" / "assurance-manifest.json"
CI_PATH = ROOT / ".gitlab-ci.yml"

SPEC = importlib.util.spec_from_file_location("assurance_manifest", MODULE_PATH)
assert SPEC and SPEC.loader
assurance = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(assurance)

FE_JOBS = ["fe-checks", "conformance-gate", "proto-drift-check", "security-test"]
BE_JOBS = [
    "be-checks",
    "phase4-postgres-contract",
    "fresh-db-migrate-pg",
    "temporal-cancel-e2e",
    "runtime-proof",
    "conformance-gate",
    "security-test",
]
ALL_JOBS = [
    "fe-checks",
    "be-checks",
    "phase4-postgres-contract",
    "fresh-db-migrate-pg",
    "temporal-cancel-e2e",
    "runtime-proof",
    "conformance-gate",
    "proto-drift-check",
    "security-test",
    "domain-pack-check",
    # Added 2026-07-27 (TD-0116): the assurance layer's own tests had no CI job at all —
    # pyproject's testpaths is only services/tests, so nothing collected them.
    "assurance-selftest",
]
# Every job the manifest realizes in .gitlab-ci.yml (validate-ci). ALL_JOBS above is the
# union of the mixed-change selection; mcps-template-tests is required only by connectors/.
MANIFEST_JOBS = [
    *ALL_JOBS[: ALL_JOBS.index("domain-pack-check") + 1],
    # Added 2026-10-30 (#1600): the MCP template's own suite ran in no agentos CI job.
    "mcps-template-tests",
    *ALL_JOBS[ALL_JOBS.index("domain-pack-check") + 1 :],
]


class SelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = assurance.load_manifest(MANIFEST_PATH)

    def select(self, *paths: str, manifest: dict | None = None) -> dict:
        return assurance.select_requirements(paths, manifest or self.manifest)

    def test_frontend_class(self) -> None:
        result = self.select("services/ui-v2/src/App.tsx")
        self.assertEqual(result["selected_path_classes"], ["frontend"])
        self.assertEqual(result["required_jobs"], FE_JOBS)
        self.assertEqual(result["required_evidence"], [])

    def test_backend_runtime_store_class_all_matchers(self) -> None:
        for path in (
            "services/api/app.py",
            "services/runtime/workflow.py",
            "services/tests/test_app.py",
        ):
            with self.subTest(path=path):
                result = self.select(path)
                self.assertEqual(
                    result["selected_path_classes"], ["backend_runtime_store"]
                )
                self.assertEqual(result["required_jobs"], BE_JOBS)

    def test_domain_class_adds_domain_pack(self) -> None:
        result = self.select("services/domain/bank_reconciliation/pack.py")
        self.assertEqual(result["selected_path_classes"], ["domain"])
        self.assertEqual(result["required_jobs"], [*BE_JOBS, "domain-pack-check"])

    def test_external_mcp_template_runs_its_own_suite(self) -> None:
        """#1600: a connectors/ change must require the template's pytest job, not only the
        repo-wide gates (its suite is outside agentos pyproject testpaths)."""
        result = self.select("connectors/agentos-mcps-template/sdk/agentos_mcp_sdk/server.py")
        self.assertEqual(result["selected_path_classes"], ["external_mcp_template"])
        self.assertEqual(
            result["required_jobs"], ["conformance-gate", "security-test", "mcps-template-tests"]
        )

    def test_infra_class_all_matchers(self) -> None:
        """Paths under ``infra/`` and root Dockerfiles select the infra class alone."""
        for path in (
            "infra/helm/app/values.yaml",
            "Dockerfile",
            "Dockerfile.worker",
            "deploy/k8s/mock-portal.yaml",
        ):
            with self.subTest(path=path):
                result = self.select(path)
                self.assertEqual(
                    result["selected_path_classes"], ["infra_browser_deploy"]
                )
                self.assertEqual(result["required_jobs"], BE_JOBS)

    def test_infra_matchers_under_scripts_also_select_repo_tooling(self) -> None:
        """Since 2026-07-27 every ``scripts/`` path also belongs to ``repo_tooling``.

        The union is what matters and it is unchanged for these paths (BE_JOBS already
        contains be-checks, conformance-gate and security-test). The matcher that used to
        name ``scripts/verify-tls-evidence.py`` — a file that never existed — now names the
        real verifier.
        """
        for path in (
            "scripts/deploy/preflight.sh",
            "scripts/ci/tls_trust_contract.py",
            "scripts/verify-postgres-bootstrap-render.sh",
        ):
            with self.subTest(path=path):
                result = self.select(path)
                self.assertIn("infra_browser_deploy", result["selected_path_classes"])
                self.assertIn("repo_tooling", result["selected_path_classes"])
                # repo_tooling adds the assurance self-test; nothing is ever removed.
                self.assertEqual(result["required_jobs"], [*BE_JOBS, "assurance-selftest"])

    def test_ci_definition_class_all_matchers_and_non_job_evidence(self) -> None:
        """CI-definition paths OUTSIDE ``scripts/`` select the CI class alone.

        ``scripts/ci/**`` is covered by the sibling test below: it belongs to both
        ``ci_definition`` and ``repo_tooling`` since the tooling class was added.
        """
        for path in (
            ".gitlab-ci.yml",
            ".gitlab/merge_request_templates/Default.md",
        ):
            with self.subTest(path=path):
                result = self.select(path)
                self.assertEqual(result["selected_path_classes"], ["ci_definition"])
                self.assertEqual(
                    result["required_jobs"],
                    ["conformance-gate", "security-test", "assurance-selftest"],
                )
                self.assertEqual(result["required_evidence"][0]["id"], "gitlab-ci-lint")
                self.assertEqual(result["required_evidence"][0]["type"], "non_job")
                self.assertNotIn("gitlab-ci-lint", result["required_jobs"])

    def test_docs_only_fallback_all_matchers(self) -> None:
        for path in ("docs/runbook/example.md", ".kiro/steering/example.md"):
            with self.subTest(path=path):
                result = self.select(path)
                self.assertTrue(result["docs_fallback_applied"])
                self.assertEqual(result["selected_path_classes"], ["docs_only"])
                self.assertEqual(
                    result["required_jobs"], ["conformance-gate", "security-test"]
                )

    def test_docs_do_not_add_a_fallback_class_to_mixed_primary_diff(self) -> None:
        result = self.select("docs/readme.md", "services/ui-v2/src/App.tsx")
        self.assertFalse(result["docs_fallback_applied"])
        self.assertEqual(result["selected_path_classes"], ["frontend"])
        docs = next(
            item for item in result["path_evaluations"] if item["path"] == "docs/readme.md"
        )
        self.assertTrue(docs["docs_candidate"])
        self.assertFalse(docs["contributes_requirements"])

    def test_mixed_union_is_deduplicated_and_canonical(self) -> None:
        result = self.select(
            "services/ui-v2/src/App.tsx",
            "services/api/app.py",
            "services/domain/bank_reconciliation/pack.py",
            ".gitlab-ci.yml",
            "docs/readme.md",
        )
        self.assertEqual(
            result["selected_path_classes"],
            ["frontend", "backend_runtime_store", "domain", "ci_definition"],
        )
        self.assertEqual(result["required_jobs"], ALL_JOBS)
        self.assertEqual(
            [item["id"] for item in result["required_evidence"]], ["gitlab-ci-lint"]
        )
        self.assertEqual(len(result["required_jobs"]), len(set(result["required_jobs"])))

    def test_input_order_and_duplicates_do_not_change_output(self) -> None:
        first = self.select("services/ui-v2/src/App.tsx", "services/api/app.py")
        second = self.select(
            "services/api/app.py",
            "./services/ui-v2//src/App.tsx",
            "services/api/app.py",
        )
        self.assertEqual(first, second)

    def test_one_path_can_contribute_multiple_primary_classes(self) -> None:
        manifest = copy.deepcopy(self.manifest)
        manifest["path_classes"][1]["matchers"].append(
            {"kind": "prefix", "value": "services/ui-v2/"}
        )
        result = self.select("services/ui-v2/src/App.tsx", manifest=manifest)
        self.assertEqual(
            result["selected_path_classes"], ["frontend", "backend_runtime_store"]
        )
        self.assertEqual(
            result["required_jobs"],
            [
                "fe-checks",
                "be-checks",
                "phase4-postgres-contract",
                "fresh-db-migrate-pg",
                "temporal-cancel-e2e",
                "runtime-proof",
                "conformance-gate",
                "proto-drift-check",
                "security-test",
            ],
        )

    def test_safe_relative_path_normalization(self) -> None:
        result = self.select(r".\services\ui-v2\src\App.tsx")
        self.assertEqual(result["changed_paths"], ["services/ui-v2/src/App.tsx"])

    def test_root_markdown_is_classified_by_the_docs_fallback(self) -> None:
        for path in ("README.md", "CLAUDE.md"):
            with self.subTest(path=path):
                result = self.select(path)
                self.assertTrue(result["docs_fallback_applied"])
                self.assertEqual(result["selected_path_classes"], ["docs_only"])
                self.assertEqual(
                    result["required_jobs"], ["conformance-gate", "security-test"]
                )
                self.assertEqual(result["required_evidence"], [])

    def test_root_markdown_matcher_cannot_match_a_nested_markdown_file(self) -> None:
        # root_glob is root-only by construction ("/" not in path), so a nested
        # Markdown file outside a primary class must still fail closed.
        # NOTE (2026-07-27): ``policies/`` and ``templates/`` became classified areas, so
        # the examples here are paths that belong to NO class — the mechanism is what this
        # pins, not the particular directory.
        for path in ("vendor/deep/notes.md", "third_party/x.md", "unclassified/a/b.md"):
            with self.subTest(path=path):
                with self.assertRaisesRegex(
                    assurance.AssuranceError, "unknown changed path"
                ):
                    self.select(path)

    def test_root_markdown_matcher_is_bounded_to_markdown(self) -> None:
        # Root-level extensions that no class claims stay unclassified. ``*.html`` joined
        # the docs fallback and ``pyproject.toml`` / ``Makefile`` / ``conftest.py`` became
        # classified on 2026-07-27 (TD-0124), so they are no longer valid examples here.
        for path in ("notes.MD", "notes.rst", "banner.png", "VERSION"):
            with self.subTest(path=path):
                with self.assertRaisesRegex(
                    assurance.AssuranceError, "unknown changed path"
                ):
                    self.select(path)

    def test_unknown_path_fails_closed_in_isolation(self) -> None:
        with self.assertRaisesRegex(assurance.AssuranceError, "unknown changed path"):
            self.select("vendor/unclassified/thing.bin")

    def test_unknown_path_fails_closed_even_in_mixed_diff(self) -> None:
        with self.assertRaisesRegex(assurance.AssuranceError, "unknown changed path"):
            self.select("services/ui-v2/src/App.tsx", "vendor/unclassified/thing.bin")
        with self.assertRaisesRegex(assurance.AssuranceError, "unknown changed path"):
            self.select("README.md", "docs/readme.md", "totally/unknown/path.txt")

    def test_empty_input_and_empty_path_fail(self) -> None:
        with self.assertRaisesRegex(assurance.AssuranceError, "at least one"):
            assurance.select_requirements([], self.manifest)
        with self.assertRaisesRegex(assurance.AssuranceError, "must not be empty"):
            self.select("   ")

    def test_manifest_cannot_define_an_empty_success(self) -> None:
        manifest = copy.deepcopy(self.manifest)
        manifest["docs_fallback"]["required_jobs"] = []
        manifest["docs_fallback"]["required_evidence"] = []
        with self.assertRaisesRegex(assurance.AssuranceError, "must require a job or evidence"):
            self.select("docs/readme.md", manifest=manifest)

    def test_path_traversal_fails(self) -> None:
        for path in (
            "../services/ui-v2/App.tsx",
            "services/ui-v2/../api/app.py",
            r"services\ui\..\api\app.py",
        ):
            with self.subTest(path=path):
                with self.assertRaisesRegex(assurance.AssuranceError, "traversal"):
                    self.select(path)

    def test_absolute_paths_fail_on_posix_and_windows(self) -> None:
        for path in (
            "/services/ui-v2/App.tsx",
            r"C:\repo\services\ui\App.tsx",
            r"\\server\share\App.tsx",
        ):
            with self.subTest(path=path):
                with self.assertRaisesRegex(assurance.AssuranceError, "absolute"):
                    self.select(path)

    def test_unicode_format_control_path_fails(self) -> None:
        with self.assertRaisesRegex(
            assurance.AssuranceError, "control or format character"
        ):
            self.select("services/ui-v2/src/safe\u202eevil.tsx")

    def test_root_dockerfile_matcher_does_not_match_nested_file(self) -> None:
        with self.assertRaisesRegex(assurance.AssuranceError, "unknown changed path"):
            self.select("examples/Dockerfile")

    def test_unbounded_root_glob_matchers_are_rejected(self) -> None:
        for value in ("*", "**", "*/*.md", "docs/*.md"):
            with self.subTest(value=value):
                manifest = copy.deepcopy(self.manifest)
                manifest["docs_fallback"]["matchers"] = [
                    {"kind": "root_glob", "value": value}
                ]
                with self.assertRaisesRegex(
                    assurance.AssuranceError, "root_glob must be a bounded root pattern"
                ):
                    assurance.validate_manifest(manifest)


class CiValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = assurance.load_manifest(MANIFEST_PATH)

    def test_every_manifest_job_exists_is_runnable_and_has_script(self) -> None:
        report = assurance.validate_ci_config(self.manifest, CI_PATH)
        self.assertEqual(report["required_job_count"], len(MANIFEST_JOBS))
        self.assertEqual(report["required_jobs_validated"], MANIFEST_JOBS)

    def test_missing_job_is_rejected(self) -> None:
        with self.assertRaisesRegex(assurance.AssuranceError, "missing"):
            assurance.validate_required_jobs(["required-job"], "other-job:\n  script:\n    - ok\n")

    def test_empty_script_is_rejected(self) -> None:
        with self.assertRaisesRegex(assurance.AssuranceError, "empty script"):
            assurance.validate_required_jobs(["required-job"], "required-job:\n  script: []\n")

    def test_universally_skipped_job_is_rejected(self) -> None:
        text = "required-job:\n  script:\n    - echo ok\n  rules:\n    - when: never\n"
        with self.assertRaisesRegex(assurance.AssuranceError, "universally skipped"):
            assurance.validate_required_jobs(["required-job"], text)

    def test_one_runnable_rule_is_accepted(self) -> None:
        text = (
            "required-job:\n"
            "  script:\n"
            "    - echo ok\n"
            "  rules:\n"
            "    - if: $RUN_CI == 'true'\n"
            "    - when: never\n"
        )
        self.assertEqual(
            assurance.validate_required_jobs(["required-job"], text), ["required-job"]
        )


class CliTests(unittest.TestCase):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-S", str(MODULE_PATH), *args],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )

    def test_select_cli_emits_machine_readable_json(self) -> None:
        process = self.run_cli("select", "services/ui-v2/src/App.tsx")
        self.assertEqual(process.returncode, 0, process.stderr)
        payload = json.loads(process.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["required_jobs"], FE_JOBS)

    def test_select_cli_rejects_no_paths_with_json_error(self) -> None:
        process = self.run_cli("select")
        self.assertEqual(process.returncode, 2)
        payload = json.loads(process.stderr)
        self.assertFalse(payload["ok"])
        self.assertIn("at least one", payload["error"])

    def test_select_cli_exits_2_for_unknown_paths_isolated_and_mixed(self) -> None:
        for args in (
            ("select", "vendor/unclassified/thing.bin"),
            ("select", "services/ui-v2/src/App.tsx", "vendor/unclassified/thing.bin"),
            ("select", "README.md", "totally/unknown/path.txt"),
        ):
            with self.subTest(args=args):
                process = self.run_cli(*args)
                self.assertEqual(process.returncode, 2, process.stdout)
                self.assertEqual(process.stdout, "")
                payload = json.loads(process.stderr)
                self.assertFalse(payload["ok"])
                self.assertIn("unknown changed path", payload["error"])

    def test_select_cli_accepts_root_markdown(self) -> None:
        process = self.run_cli("select", "README.md")
        self.assertEqual(process.returncode, 0, process.stderr)
        payload = json.loads(process.stdout)
        self.assertTrue(payload["docs_fallback_applied"])
        self.assertEqual(payload["selected_path_classes"], ["docs_only"])

    def test_validate_ci_cli(self) -> None:
        process = self.run_cli("validate-ci")
        self.assertEqual(process.returncode, 0, process.stderr)
        payload = json.loads(process.stdout)
        self.assertEqual(payload["required_job_count"], len(MANIFEST_JOBS))

    def test_validate_ci_cli_fails_for_empty_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / ".gitlab-ci.yml"
            fixture.write_text("stages: []\n", encoding="utf-8")
            process = self.run_cli("validate-ci", "--ci-config", str(fixture))
        self.assertEqual(process.returncode, 2)
        self.assertFalse(json.loads(process.stderr)["ok"])


class ManifestCoverageGuards(unittest.TestCase):
    """Anti-recurrence guards for the two 2026-07-27 audit findings (TD-0124, TD-0125).

    The manifest is FAIL-CLOSED: an unclassified changed path aborts stage 1 and therefore
    creates no downstream job. Two failure modes were found in production use — coverage so
    narrow that ordinary paths (``Makefile``, ``pyproject.toml``, ``templates/**``,
    ``services/sdk/**``, most of ``scripts/``) were rejected, and a matcher naming a file
    that does not exist. Both are now impossible to reintroduce silently: they fail HERE,
    locally, instead of in a pipeline nobody can start.
    """

    def setUp(self) -> None:
        self.manifest = assurance.load_manifest()

    @staticmethod
    def _matches(path: str, matchers: list) -> bool:
        for matcher in matchers:
            kind, value = matcher["kind"], matcher["value"]
            if kind == "exact" and path == value:
                return True
            if kind == "prefix" and path.startswith(value):
                return True
            if kind == "root_glob" and "/" not in path and fnmatch.fnmatch(path, value):
                return True
        return False

    def _tracked_paths(self) -> list[str]:
        repo_root = Path(assurance.__file__).resolve().parents[2]
        out = subprocess.run(
            ["git", "ls-files", "-z"], cwd=repo_root, capture_output=True, check=True
        ).stdout
        return [chunk.decode("utf-8") for chunk in out.split(b"\0") if chunk]

    def test_every_tracked_path_is_classified(self) -> None:
        """No tracked file may be unknown to the manifest — except the ratchet baseline.

        TD-0415(b): the legacy unclassified paths live in
        ``assurance-unclassified-baseline.txt`` (hold-or-shrink). A NEW unclassified tracked
        path fails, and so does a STALE baseline entry (untracked or now classified).
        """
        baseline = assurance.load_unclassified_baseline()
        result = assurance.check_unclassified_baseline(
            self._tracked_paths(), self.manifest, baseline
        )
        self.assertEqual(
            result["new"],
            [],
            "these tracked paths would abort assurance-bootstrap; add a matcher or a class "
            "(never extend the unclassified baseline)",
        )
        self.assertEqual(
            result["stale"],
            [],
            "stale unclassified-baseline entries (untracked or now classified); delete them",
        )

    def test_test_matcher_agrees_with_module_classifier(self) -> None:
        """The guard's own matcher and the module classifier must not drift apart."""
        classes = self.manifest["path_classes"]
        docs = self.manifest["docs_fallback"]["matchers"]
        for path in self._tracked_paths():
            local = any(self._matches(path, cls["matchers"]) for cls in classes) or (
                self._matches(path, docs)
            )
            self.assertEqual(local, assurance.is_classified(path, self.manifest), path)


    def test_every_exact_matcher_names_a_file_that_exists(self) -> None:
        """An ``exact`` matcher for a non-existent path can never fire (TD-0125)."""
        repo_root = Path(assurance.__file__).resolve().parents[2]
        missing = [
            matcher["value"]
            for cls in self.manifest["path_classes"]
            for matcher in cls["matchers"]
            if matcher["kind"] == "exact" and not (repo_root / matcher["value"]).exists()
        ]
        self.assertEqual(missing, [], "dead exact matcher(s) in the assurance manifest")

    def test_every_required_job_is_declared_in_job_order(self) -> None:
        declared = set(self.manifest["job_order"])
        for cls in self.manifest["path_classes"]:
            with self.subTest(cls=cls["id"]):
                self.assertLessEqual(set(cls["required_jobs"]), declared)


class UnclassifiedBaselineRatchetTests(unittest.TestCase):
    """TD-0415(b): hermetic proofs that the baseline ratchet is hold-or-shrink."""

    CLASSIFIED = "services/ui-v2/src/App.tsx"
    LEGACY = "vendor/unclassified/legacy.bin"
    NEW = "vendor/unclassified/new.bin"

    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = assurance.load_manifest(MANIFEST_PATH)

    def check(self, tracked: list[str], baseline: list[str]) -> dict:
        return assurance.check_unclassified_baseline(tracked, self.manifest, baseline)

    def test_baselined_unclassified_path_passes(self) -> None:
        self.assertEqual(
            self.check([self.CLASSIFIED, self.LEGACY], [self.LEGACY]),
            {"new": [], "stale": []},
        )

    def test_new_unclassified_path_fails(self) -> None:
        result = self.check([self.CLASSIFIED, self.LEGACY, self.NEW], [self.LEGACY])
        self.assertEqual(result["new"], [self.NEW])
        self.assertEqual(result["stale"], [])

    def test_baseline_entry_no_longer_tracked_is_stale(self) -> None:
        result = self.check([self.CLASSIFIED], [self.LEGACY])
        self.assertEqual(result, {"new": [], "stale": [self.LEGACY]})

    def test_baseline_entry_now_classified_is_stale(self) -> None:
        result = self.check([self.CLASSIFIED, self.LEGACY], [self.CLASSIFIED, self.LEGACY])
        self.assertEqual(result, {"new": [], "stale": [self.CLASSIFIED]})

    FAMILY = "vendor/family/"

    def test_family_prefix_covers_new_files_inside_it(self) -> None:
        tracked = [self.CLASSIFIED, "vendor/family/a.rs", "vendor/family/sub/b.rs"]
        self.assertEqual(self.check(tracked, [self.FAMILY]), {"new": [], "stale": []})

    def test_family_prefix_does_not_cover_a_sibling_or_outside_path(self) -> None:
        tracked = ["vendor/family/a.rs", "vendor/family-ext/b.js", self.NEW]
        result = self.check(tracked, [self.FAMILY])
        self.assertEqual(result["new"], ["vendor/family-ext/b.js", self.NEW])

    def test_empty_family_prefix_is_stale(self) -> None:
        result = self.check([self.CLASSIFIED], [self.FAMILY])
        self.assertEqual(result, {"new": [], "stale": [self.FAMILY]})

    def test_family_prefix_of_only_classified_paths_is_stale(self) -> None:
        result = self.check([self.CLASSIFIED], ["services/ui-v2/"])
        self.assertEqual(result["stale"], ["services/ui-v2/"])

    def test_row_under_a_family_prefix_is_stale_as_redundant(self) -> None:
        tracked = ["vendor/family/a.rs"]
        result = self.check(tracked, ["vendor/family/", "vendor/family/a.rs"])
        self.assertEqual(result, {"new": [], "stale": ["vendor/family/a.rs"]})

    def test_repo_baseline_has_no_family_prefix(self) -> None:
        # #2844: a family tree is unclassified, so any release touching it failed
        # assurance-bootstrap and never reached prod-plan. Classify the tree instead.
        families = [e for e in assurance.load_unclassified_baseline() if e.endswith("/")]
        self.assertEqual(families, [], "classify the tree in assurance-manifest.json instead")

    def test_former_family_trees_pass_bootstrap_selection(self) -> None:
        # The 2026-12-07 prod release (pipeline 70628) failed with these paths unknown.
        paths = [
            "apps/cowork/src-tauri/Cargo.toml",
            "apps/cowork-extension/src/sw.ts",
            "services/bff/src/main.ts",
            "services/edge-gateway/src/main.rs",
        ]
        selection = assurance.select_requirements(paths, assurance.load_manifest())
        self.assertIn("security-test", selection["required_jobs"])

    def _write(self, text: str) -> Path:
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".txt", delete=False, encoding="utf-8"
        )
        with handle:
            handle.write(text)
        path = Path(handle.name)
        self.addCleanup(path.unlink)
        return path

    def test_baseline_loader_ignores_comments_and_blank_lines(self) -> None:
        path = self._write("# header\n\na/x.bin\nb/y.bin\n")
        self.assertEqual(assurance.load_unclassified_baseline(path), ["a/x.bin", "b/y.bin"])

    def test_baseline_loader_rejects_unsorted_duplicate_or_unnormalized(self) -> None:
        bad = ("b/y.bin\na/x.bin\n", "a/x.bin\na/x.bin\n", "a/./x.bin\n", "../x\n", "a//\n", "/\n")
        for text in bad:
            with self.subTest(text=text), self.assertRaises(assurance.AssuranceError):
                assurance.load_unclassified_baseline(self._write(text))

    def test_missing_baseline_fails_closed(self) -> None:
        with self.assertRaises(assurance.AssuranceError):
            assurance.load_unclassified_baseline(ROOT / "scripts" / "ci" / "no-such-baseline.txt")

    def test_repo_baseline_is_well_formed(self) -> None:
        entries = assurance.load_unclassified_baseline()
        self.assertEqual(entries, sorted(set(entries)))


if __name__ == "__main__":
    unittest.main()
