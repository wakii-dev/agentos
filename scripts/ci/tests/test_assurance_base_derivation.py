"""Range resolution for the pipeline shapes that could not supply a base (TD-0123).

`assurance-bootstrap` is stage 1 and fail-closed: when it aborts, no downstream job is
created at all. A 2026-07-27 audit found two shapes that could never get past it —

* a **manual / `web`** run (the documented `RUN_CI=true` path) has no
  ``CI_COMMIT_BEFORE_SHA`` and, unless an operator remembered to set a full 40-character
  ``ASSURANCE_BASE_SHA``, aborted with "ASSURANCE_BASE_SHA is required";
* the **first push** of a branch reports the all-zero object ID and aborted with
  "CI_COMMIT_BEFORE_SHA must not be the all-zero object ID".

An abbreviated SHA was also rejected outright, which is how operators naturally type one.

The fix derives the base from the default branch and RECORDS the derivation in
``base_source``, so evidence never claims a base was supplied explicitly when it was
derived. Everything else stays strict: the derived or expanded value goes through the same
full-object-ID validation, must resolve to a commit and must be an ancestor of head; a
merge-request pipeline still refuses to guess, because GitLab always supplies its diff base
and guessing there would compare a different range than the MR displays.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
# The assurance modules import each other flatly, exactly as CI runs them.
sys.path.insert(0, str(ROOT / "scripts" / "ci"))

SPEC = importlib.util.spec_from_file_location(
    "assurance_git_td0123", ROOT / "scripts" / "ci" / "assurance_git.py"
)
assert SPEC and SPEC.loader
assurance_git = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(assurance_git)

ZERO_SHA = "0" * 40


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def _default_branch_present() -> str | None:
    for candidate in ("main", "master"):
        probe = subprocess.run(
            ["git", "rev-parse", "--verify", f"refs/remotes/origin/{candidate}^{{commit}}"],
            cwd=ROOT,
            capture_output=True,
        )
        if probe.returncode == 0:
            return candidate
    return None


class BaseDerivationTests(unittest.TestCase):
    """Every case is resolved against the REAL repository, never a fixture."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.head = _git("rev-parse", "HEAD")
        cls.previous = _git("rev-parse", "HEAD~1")
        cls.branch = _default_branch_present()
        # A pipeline ON the default branch has HEAD == origin/<default>: the merge-base is HEAD
        # itself, so a DERIVED range is empty and the gate rightly refuses it. Those cases only
        # make sense on a feature branch; say so instead of failing the default branch (#2445).
        cls.on_default_branch = bool(cls.branch) and (
            _git("rev-parse", f"refs/remotes/origin/{cls.branch}") == cls.head
        )

    def skip_if_on_default_branch(self) -> None:
        if self.on_default_branch:
            self.skipTest("HEAD is the default branch tip: a derived range is empty by design")

    def resolve(self, **overrides: object) -> dict[str, str]:
        kwargs: dict[str, object] = {
            "pipeline_source": "web",
            "mr_base": None,
            "push_base": None,
            "manual_base": None,
            "head": self.head,
            "default_branch": self.branch,
        }
        kwargs.update(overrides)
        return assurance_git.resolve_range(ROOT, **kwargs)  # type: ignore[arg-type]

    # ── the two shapes that used to abort ────────────────────────────────────

    def test_manual_run_without_a_base_derives_one_and_records_it(self) -> None:
        if not self.branch:
            self.skipTest("no origin default branch in this checkout")
        self.skip_if_on_default_branch()
        result = self.resolve()
        self.assertTrue(result["base_source"].startswith("merge-base("))
        self.assertIn(self.branch, result["base_source"])
        self.assertEqual(len(result["base_sha"]), 40)
        self.assertNotEqual(result["base_sha"], ZERO_SHA)
        self.assertEqual(result["head_sha"], self.head)

    def test_first_push_all_zero_before_sha_derives_instead_of_aborting(self) -> None:
        if not self.branch:
            self.skipTest("no origin default branch in this checkout")
        self.skip_if_on_default_branch()
        result = self.resolve(pipeline_source="push", push_base=ZERO_SHA)
        self.assertTrue(result["base_source"].startswith("merge-base("))
        self.assertEqual(len(result["base_sha"]), 40)

    def test_abbreviated_manual_base_is_expanded_and_marked(self) -> None:
        short = _git("rev-parse", "--short", self.previous)
        result = self.resolve(manual_base=short)
        self.assertEqual(result["base_source"], "ASSURANCE_BASE_SHA(expanded)")
        self.assertEqual(result["base_sha"], self.previous)

    # ── what must STILL fail ─────────────────────────────────────────────────

    def test_merge_request_pipeline_never_derives_a_base(self) -> None:
        with self.assertRaises(assurance_git.GitContractError) as err:
            self.resolve(pipeline_source="merge_request_event")
        self.assertIn("CI_MERGE_REQUEST_DIFF_BASE_SHA", str(err.exception))

    def test_missing_default_branch_fails_loud_rather_than_guessing(self) -> None:
        with self.assertRaises(assurance_git.GitContractError) as err:
            self.resolve(default_branch=None)
        self.assertIn("CI_DEFAULT_BRANCH", str(err.exception))

    def test_unknown_default_branch_fails_loud(self) -> None:
        with self.assertRaises(assurance_git.GitContractError) as err:
            self.resolve(default_branch="definitely-not-a-branch")
        self.assertIn("not present in this checkout", str(err.exception))

    def test_a_non_hex_manual_base_is_still_refused(self) -> None:
        with self.assertRaises(assurance_git.GitContractError):
            self.resolve(manual_base="zzzz")

    def test_an_unresolvable_abbreviation_is_refused(self) -> None:
        with self.assertRaises(assurance_git.GitContractError):
            self.resolve(manual_base="dead1234")

    def test_a_supplied_full_base_is_used_verbatim(self) -> None:
        """Derivation must not disturb the ordinary push path."""
        result = self.resolve(pipeline_source="push", push_base=self.previous)
        self.assertEqual(result["base_source"], "CI_COMMIT_BEFORE_SHA")
        self.assertEqual(result["base_sha"], self.previous)

    def test_derived_base_is_an_ancestor_of_head(self) -> None:
        if not self.branch:
            self.skipTest("no origin default branch in this checkout")
        self.skip_if_on_default_branch()
        base = self.resolve()["base_sha"]
        ancestry = subprocess.run(
            ["git", "merge-base", "--is-ancestor", base, self.head],
            cwd=ROOT,
            capture_output=True,
        )
        self.assertEqual(ancestry.returncode, 0)

    def test_a_derived_range_is_not_empty(self) -> None:
        if not self.branch:
            self.skipTest("no origin default branch in this checkout")
        self.skip_if_on_default_branch()
        result = self.resolve()
        self.assertNotEqual(result["base_sha"], result["head_sha"])


class ManualRunEvidenceMessageTests(unittest.TestCase):
    """The evidence contract still accepts only an explicit full ``ASSURANCE_BASE_SHA`` for a
    manual source (#2436, pipeline 61913). The gate stays fail-closed; the refusal must name
    the variable so an operator can fix the run instead of reading a bare "disagree"."""

    def setUp(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "assurance_evidence_contract_2436",
            ROOT / "scripts" / "ci" / "assurance_evidence_contract.py",
        )
        assert spec and spec.loader
        self.contract = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.contract)

    def _range(self, source: str, base_source: str) -> dict[str, object]:
        resolved = {
            "pipeline_source": source,
            "base_source": base_source,
            "base_sha": "a" * 40,
            "head_sha": "b" * 40,
            "object_format": "sha1",
        }
        request = {k: resolved[k] for k in ("pipeline_source", "base_source", "base_sha", "head_sha")}
        return {"request": request, "resolved": resolved}

    def test_manual_run_without_explicit_base_names_the_variable(self) -> None:
        for base_source in ("merge-base(refs/remotes/origin/main)", "ASSURANCE_BASE_SHA(expanded)"):
            with self.subTest(base_source=base_source):
                with self.assertRaisesRegex(
                    self.contract.EvidenceError,
                    r"resolved source and base source disagree: a web pipeline needs ASSURANCE_BASE_SHA",
                ):
                    self.contract._validate_resolved_range(self._range("web", base_source))

    def test_explicit_full_manual_base_is_still_accepted(self) -> None:
        resolved = self.contract._validate_resolved_range(self._range("web", "ASSURANCE_BASE_SHA"))
        self.assertEqual(resolved["base_source"], "ASSURANCE_BASE_SHA")

    def test_push_mismatch_keeps_the_plain_message(self) -> None:
        with self.assertRaisesRegex(
            self.contract.EvidenceError, r"^resolved source and base source disagree$"
        ):
            self.contract._validate_resolved_range(
                self._range("push", "merge-base(refs/remotes/origin/main)")
            )


class CanonicalCommandTests(unittest.TestCase):
    """A derived or expanded base must be REPLAYABLE, pinned to the resolved SHA."""

    def setUp(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "assurance_bootstrap_td0123", ROOT / "scripts" / "ci" / "assurance_bootstrap.py"
        )
        assert spec and spec.loader
        self.bootstrap = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.bootstrap)

    def _command(self, base_source: str) -> list[str]:
        return self.bootstrap._canonical_command(
            {
                "pipeline_source": "web",
                "base_source": base_source,
                "base_sha": "a" * 40,
                "head_sha": "b" * 40,
            }
        )

    def test_derived_base_replays_as_an_explicit_manual_base(self) -> None:
        command = self._command("merge-base(refs/remotes/origin/main)")
        self.assertIn("--manual-base", command)
        # The SHA is pinned, so replaying does not re-derive against a moved branch.
        self.assertIn("a" * 40, command)

    def test_a_derived_base_replays_under_its_own_pipeline_source(self) -> None:
        """The recorded command must actually reproduce the range, not just name a flag.

        Reviewed 2026-07-27: a derived base on a ``push`` pipeline was recorded as
        ``--pipeline-source push --manual-base <sha>``, but ``_base_candidate`` reads only
        ``--push-base`` for that source, so the command aborted with "no base was supplied".
        """
        for source, expected in (
            ("push", "--push-base"),
            ("merge_request_event", "--mr-base"),
            ("web", "--manual-base"),
            ("schedule", "--manual-base"),
        ):
            with self.subTest(source=source):
                command = self.bootstrap._canonical_command(
                    {
                        "pipeline_source": source,
                        "base_source": "merge-base(refs/remotes/origin/main)",
                        "base_sha": "a" * 40,
                        "head_sha": "b" * 40,
                    }
                )
                self.assertIn(expected, command)
                # The flag the command emits must be the one this source actually reads.
                flags = dict(zip(command[4::2], command[5::2]))
                candidate, _label = assurance_git._base_candidate(
                    source,
                    flags.get("--mr-base"),
                    flags.get("--push-base"),
                    flags.get("--manual-base"),
                )
                self.assertEqual(candidate, "a" * 40)

    def test_expanded_base_replays_as_an_explicit_manual_base(self) -> None:
        self.assertIn("--manual-base", self._command("ASSURANCE_BASE_SHA(expanded)"))

    def test_supplied_sources_keep_their_own_flag(self) -> None:
        self.assertIn("--push-base", self._command("CI_COMMIT_BEFORE_SHA"))
        self.assertIn("--mr-base", self._command("CI_MERGE_REQUEST_DIFF_BASE_SHA"))
        self.assertIn("--manual-base", self._command("ASSURANCE_BASE_SHA"))


class CiWiringTests(unittest.TestCase):
    def test_ci_passes_the_default_branch_to_the_bootstrap(self) -> None:
        """Without this flag the derivation can never fire in the pipeline."""
        ci = (ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8")
        self.assertIn("--default-branch", ci)
        self.assertIn("CI_DEFAULT_BRANCH", ci)

    def test_the_assurance_suite_itself_runs_in_ci(self) -> None:
        """TD-0116 anti-recurrence: these tests must be reachable in a pipeline.

        Until 2026-07-27 nothing collected them — ``testpaths`` in pyproject is only
        ``services/tests``, so ~1,900 lines of gate scripts were protected by ~2,500 lines of
        tests that CI never ran. A fail-closed gate that is itself untested in CI is a gate on
        trust, not on evidence.
        """
        ci = (ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8")
        self.assertIn("assurance-selftest:", ci)
        self.assertIn("scripts/ci/tests", ci)
        # It must be a REQUIRED manifest job, not an optional extra.
        manifest = json.loads(
            (ROOT / "scripts" / "ci" / "assurance-manifest.json").read_text(encoding="utf-8")
        )
        self.assertIn("assurance-selftest", manifest["job_order"])
        owners = [
            cls["id"]
            for cls in manifest["path_classes"]
            if "assurance-selftest" in cls["required_jobs"]
        ]
        self.assertIn("ci_definition", owners, "a CI-definition change must run these tests")

    def test_ruff_is_pinned_in_be_checks(self) -> None:
        """An unpinned linter can red the job with no code change (TD-0136c)."""
        ci = (ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8")
        self.assertRegex(ci, r"ruff==\d+\.\d+\.\d+")
        self.assertNotRegex(ci, r"install[^\n]*\bruff\b(?!==)[^\n]*pytest")


if __name__ == "__main__":
    unittest.main()
