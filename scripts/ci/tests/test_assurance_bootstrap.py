"""Hermetic integration tests for CI assurance bootstrap and evidence recomputation."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BOOTSTRAP = ROOT / "scripts" / "ci" / "assurance_bootstrap.py"
IMMUTABLE_INPUTS = (
    ".gitlab-ci.yml",
    "scripts/ci/assurance-manifest.json",
    "scripts/ci/assurance_manifest.py",
    "scripts/ci/assurance_ci.py",
    "scripts/ci/assurance_git.py",
    "scripts/ci/assurance_evidence.py",
    "scripts/ci/assurance_evidence_contract.py",
    "scripts/ci/assurance_bootstrap.py",
    "docs/evidence/ci-bootstrap/2026-07-25/evidence-schema.json",
    "docs/evidence/ci-bootstrap/2026-07-25/evidence-template.json",
)


# Read by the CI realization check (scripts/ci/assurance_ci.py PROD_CD_INCLUDE), not an
# immutable input of the evidence contract.
CI_INCLUDES = (".gitlab/ci/prod-cd.yml",)


def _prepare_assurance_repo(repo: Path, *, object_format: str | None = None) -> None:
    """Copy the immutable contract into a throwaway repo and git-init it with
    byte-stable, hermetic EOL config.

    The tool recomputes sha256/size from the working tree and cross-checks it
    against the committed git blob. If the runner's global ``core.autocrlf``
    rewrites line endings on commit (the Windows dev default), the blob (LF) and
    the working tree (CRLF) diverge and every recompute fails. Pinning
    ``core.autocrlf=false`` HERE — the single place every lane bootstraps a repo —
    keeps the suite hermetic and stops the config drifting between lanes (the
    sha256 lane once hand-rolled its own setup and silently missed the pin).
    """
    for relative in (*IMMUTABLE_INPUTS, *CI_INCLUDES):
        destination = repo / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, destination)
    initial = repo / "services" / "ui-v2" / "src" / "App.tsx"
    initial.parent.mkdir(parents=True, exist_ok=True)
    initial.write_text("export const value = 1;\n", encoding="utf-8")
    init_command = ["git", "init", "-q"]
    if object_format is not None:
        init_command += ["--object-format", object_format]
    subprocess.run([*init_command, str(repo)], check=True, capture_output=True, text=True)
    for name, value in (
        ("user.name", "CI Test"),
        ("user.email", "ci@example.invalid"),
        ("core.autocrlf", "false"),
        ("core.eol", "lf"),
    ):
        subprocess.run(
            ["git", "-C", str(repo), "config", name, value],
            check=True,
            capture_output=True,
            text=True,
        )


def _git_supports_sha256() -> bool:
    with tempfile.TemporaryDirectory() as probe:
        return (
            subprocess.run(
                ["git", "init", "-q", "--object-format=sha256", str(Path(probe) / "r")],
                check=False,
                capture_output=True,
                text=True,
            ).returncode
            == 0
        )


class BootstrapIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.repo = Path(self.temporary.name)
        _prepare_assurance_repo(self.repo)
        self.commit("initial assurance contract")
        self.base = self.rev_parse("HEAD")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=self.repo,
            check=check,
            capture_output=True,
            text=True,
        )

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def rev_parse(self, value: str) -> str:
        return self.git("rev-parse", value).stdout.strip()

    def change_and_commit(self, relative: str, content: str = "changed\n") -> str:
        target = self.repo / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        self.commit(f"change {relative}")
        return self.rev_parse("HEAD")

    def run_bootstrap(
        self,
        *,
        source: str = "web",
        base: str | None = None,
        head: str | None = None,
        output: str = "ci-bootstrap-evidence.json",
    ) -> subprocess.CompletedProcess[str]:
        selected_base = self.base if base is None else base
        selected_head = self.rev_parse("HEAD") if head is None else head
        base_flag = {
            "merge_request_event": "--mr-base",
            "push": "--push-base",
        }.get(source, "--manual-base")
        return subprocess.run(
            [
                sys.executable,
                "-S",
                str(self.repo / "scripts" / "ci" / "assurance_bootstrap.py"),
                "run",
                "--pipeline-source",
                source,
                base_flag,
                selected_base,
                "--head",
                selected_head,
                "--output",
                output,
            ],
            cwd=self.repo,
            check=False,
            capture_output=True,
            text=True,
        )

    def verify(self, output: str = "ci-bootstrap-evidence.json") -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                "-S",
                str(self.repo / "scripts" / "ci" / "assurance_bootstrap.py"),
                "verify",
                "--evidence",
                output,
            ],
            cwd=self.repo,
            check=False,
            capture_output=True,
            text=True,
        )

    def evidence(self, output: str = "ci-bootstrap-evidence.json") -> dict:
        return json.loads((self.repo / output).read_text(encoding="utf-8"))

    def commit_path_via_object_db(self, path: bytes, *, content: bytes = b"export {};\n") -> str:
        """Commit a tree containing ``path`` straight through Git's object store,
        never touching the working tree. Pathological names the tool must reject
        (a control character such as newline, or non-UTF-8 bytes) are illegal on
        NTFS/Win32, so writing them to disk is impossible — injecting the tree
        keeps the refusal tests hermetic and cross-platform (both refusal lanes
        share this one path so neither drifts back to a filesystem write)."""
        blob = subprocess.run(
            ["git", "hash-object", "-w", "--stdin"],
            cwd=self.repo,
            input=content,
            check=True,
            capture_output=True,
        ).stdout.strip()
        entry = b"100644 blob " + blob + b"\t" + path + b"\0"
        subprocess.run(
            ["git", "update-index", "-z", "--index-info"],
            cwd=self.repo,
            input=entry,
            check=True,
            capture_output=True,
        )
        tree = self.git("write-tree").stdout.strip()
        commit = subprocess.run(
            ["git", "commit-tree", tree, "-p", self.base],
            cwd=self.repo,
            input="pathological path\n",
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        self.git("update-ref", "HEAD", commit)
        return commit

    def test_known_range_emits_recomputable_hash_and_blob_evidence(self) -> None:
        self.change_and_commit("services/ui-v2/src/App.tsx", "export const value = 2;\n")
        process = self.run_bootstrap()
        self.assertEqual(process.returncode, 0, process.stderr)
        payload = self.evidence()
        self.assertEqual(payload["status"], "passed")
        self.assertEqual(payload["selection"]["selected_path_classes"], ["frontend"])
        self.assertEqual(len(payload["immutable_inputs"]), len(IMMUTABLE_INPUTS))
        for identity in payload["immutable_inputs"]:
            self.assertRegex(identity["sha256"], r"^[0-9a-f]{64}$")
            self.assertRegex(identity["git_blob_oid"], r"^[0-9a-f]{40,64}$")
        verification = self.verify()
        self.assertEqual(verification.returncode, 0, verification.stderr)
        self.assertTrue(json.loads(verification.stdout)["ok"])

    def test_mr_push_and_manual_sources_select_their_explicit_base(self) -> None:
        self.change_and_commit("services/ui-v2/src/App.tsx", "export const value = 3;\n")
        for source in ("merge_request_event", "push", "web"):
            output = f"evidence-{source}.json"
            with self.subTest(source=source):
                process = self.run_bootstrap(source=source, output=output)
                self.assertEqual(process.returncode, 0, process.stderr)
                resolved = self.evidence(output)["range"]["resolved"]
                expected = {
                    "merge_request_event": "CI_MERGE_REQUEST_DIFF_BASE_SHA",
                    "push": "CI_COMMIT_BEFORE_SHA",
                    "web": "ASSURANCE_BASE_SHA",
                }[source]
                self.assertEqual(resolved["base_source"], expected)

    def test_zero_base_is_rejected_and_sanitized_failure_is_written(self) -> None:
        self.change_and_commit("services/ui-v2/src/App.tsx")
        process = self.run_bootstrap(base="0" * 40)
        self.assertEqual(process.returncode, 2)
        payload = self.evidence()
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["execution"]["exit_code"], 2)
        self.assertEqual(payload["error"]["code"], "git_range_contract")
        self.assertNotIn("0" * 40, json.dumps(payload))

    def test_unknown_path_fails_before_job_realization_and_is_recomputable(self) -> None:
        self.change_and_commit("README.unknown")
        process = self.run_bootstrap()
        self.assertEqual(process.returncode, 2)
        payload = self.evidence()
        self.assertEqual(payload["status"], "failed")
        self.assertIsNone(payload["selection"])
        self.assertIsNone(payload["ci_realization"])
        self.assertIn("unknown changed path", payload["error"]["message"])
        verification = self.verify()
        self.assertEqual(verification.returncode, 0, verification.stderr)
        self.assertEqual(json.loads(verification.stdout)["status"], "failed")

    def test_rename_is_deterministic_delete_add_and_unions_both_classes(self) -> None:
        destination = self.repo / "services" / "api" / "app.py"
        destination.parent.mkdir(parents=True, exist_ok=True)
        (self.repo / "services" / "ui-v2" / "src" / "App.tsx").rename(destination)
        self.commit("rename across canonical classes")
        process = self.run_bootstrap()
        self.assertEqual(process.returncode, 0, process.stderr)
        payload = self.evidence()
        self.assertEqual(
            payload["range"]["diff"]["changed_paths"],
            ["services/api/app.py", "services/ui-v2/src/App.tsx"],
        )
        self.assertEqual(
            payload["selection"]["selected_path_classes"],
            ["frontend", "backend_runtime_store"],
        )

    def test_deleted_known_path_remains_classified(self) -> None:
        (self.repo / "services" / "ui-v2" / "src" / "App.tsx").unlink()
        self.commit("delete known path")
        process = self.run_bootstrap()
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(
            self.evidence()["range"]["diff"]["changed_paths"],
            ["services/ui-v2/src/App.tsx"],
        )

    @unittest.skipIf(
        sys.platform == "win32",
        "git-on-Windows (core.protectNTFS) refuses to stage a path containing a "
        "control character — both via the working tree and via update-index "
        '("Ignoring path …") — so the malformed input this test rejects cannot be '
        "constructed in a repo on Windows at all. The tool's control-character "
        "refusal is exercised on POSIX/Linux CI (the gating environment).",
    )
    def test_control_character_filename_fails_safely(self) -> None:
        self.commit_path_via_object_db(b"services/ui-v2/src/odd\nname.tsx")
        process = self.run_bootstrap()
        self.assertEqual(process.returncode, 2)
        payload = self.evidence()
        self.assertEqual(payload["error"]["code"], "git_range_contract")
        self.assertIn("control or format character", payload["error"]["message"])

    def test_non_utf8_filename_fails_safely(self) -> None:
        self.commit_path_via_object_db(b"services/ui-v2/src/invalid-\xff.tsx")
        process = self.run_bootstrap()
        self.assertEqual(process.returncode, 2)
        payload = self.evidence()
        self.assertEqual(payload["error"]["code"], "git_range_contract")
        self.assertIn("not valid UTF-8", payload["error"]["message"])

    def test_symlinked_immutable_input_fails_before_range_selection(self) -> None:
        self.change_and_commit("services/ui-v2/src/App.tsx", "export const value = 4;\n")
        manifest = self.repo / "scripts/ci/assurance-manifest.json"
        target = self.repo / "manifest-copy.json"
        target.write_bytes(manifest.read_bytes())
        manifest.unlink()
        try:
            manifest.symlink_to(target)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"symlink unavailable: {exc}")
        process = self.run_bootstrap()
        self.assertEqual(process.returncode, 2)
        payload = self.evidence()
        self.assertEqual(payload["error"]["code"], "git_range_contract")
        self.assertEqual(payload["immutable_inputs"], [])
        self.assertIn("regular file", payload["error"]["message"])

    def test_tampered_immutable_input_breaks_evidence_verification(self) -> None:
        self.change_and_commit("services/ui-v2/src/App.tsx", "export const value = 4;\n")
        self.assertEqual(self.run_bootstrap().returncode, 0)
        manifest = self.repo / "scripts" / "ci" / "assurance-manifest.json"
        manifest.write_text(manifest.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        verification = self.verify()
        self.assertEqual(verification.returncode, 2)
        self.assertIn("does not match recomputed", verification.stderr)

    def test_schema_and_template_are_strict_contract_only(self) -> None:
        schema = json.loads((self.repo / IMMUTABLE_INPUTS[-2]).read_text(encoding="utf-8"))
        template = json.loads((self.repo / IMMUTABLE_INPUTS[-1]).read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["contract_id"]["const"], template["contract_id"])
        self.assertEqual(schema["properties"]["tool"]["properties"]["version"]["const"], "1.0.0")
        self.assertEqual(
            schema["properties"]["error"]["oneOf"][1]["$ref"],
            "#/$defs/error",
        )
        self.assertEqual(
            schema["properties"]["selection"]["oneOf"][1]["$ref"],
            "#/$defs/selection",
        )
        self.assertEqual(
            schema["properties"]["ci_realization"]["oneOf"][1]["$ref"],
            "#/$defs/ciRealization",
        )
        self.assertEqual(
            schema["properties"]["immutable_inputs"]["oneOf"][1]["minItems"],
            len(IMMUTABLE_INPUTS),
        )
        self.assertGreaterEqual(len(schema["allOf"]), 5)
        self.assertIn("Never replace placeholders", template["$comment"])
        self.assertIn("--no-ext-diff", template["range"]["diff"]["command"])
        self.assertIn("--no-textconv", template["range"]["diff"]["command"])

    def test_symlinked_immutable_input_parent_fails_before_range_selection(self) -> None:
        self.change_and_commit("services/ui-v2/src/App.tsx", "export const value = 4;\n")
        contract_directory = self.repo / "scripts" / "ci"
        target = self.repo / "ci-contract-real"
        contract_directory.rename(target)
        try:
            contract_directory.symlink_to(target, target_is_directory=True)
        except (NotImplementedError, OSError) as exc:
            target.rename(contract_directory)
            self.skipTest(f"directory symlink unavailable: {exc}")
        process = self.run_bootstrap()
        self.assertEqual(process.returncode, 2)
        payload = self.evidence()
        self.assertEqual(payload["error"]["code"], "git_range_contract")
        self.assertEqual(payload["immutable_inputs"], [])
        self.assertIn("traverses a symlink", payload["error"]["message"])

    def test_artifact_leaf_symlink_is_rejected_without_touching_target(self) -> None:
        self.change_and_commit("services/ui-v2/src/App.tsx", "export const value = 5;\n")
        target = self.repo / "outside-target.json"
        target.write_text("sentinel\n", encoding="utf-8")
        link = self.repo / "ci-bootstrap-evidence.json"
        try:
            link.symlink_to(target)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"symlink unavailable: {exc}")
        process = self.run_bootstrap()
        self.assertEqual(process.returncode, 2)
        self.assertIn("must not be a symlink", process.stderr)
        self.assertEqual(target.read_text(encoding="utf-8"), "sentinel\n")

    def test_artifact_directory_and_contract_output_paths_fail_cleanly(self) -> None:
        self.change_and_commit("services/ui-v2/src/App.tsx", "export const value = 6;\n")
        directory = self.repo / "blocked-output.json"
        directory.mkdir()
        directory_result = self.run_bootstrap(output="blocked-output.json")
        self.assertEqual(directory_result.returncode, 2)
        self.assertIn("regular file", directory_result.stderr)
        manifest = self.repo / "scripts/ci/assurance-manifest.json"
        before = manifest.read_bytes()
        contract_result = self.run_bootstrap(output="scripts/ci/assurance-manifest.json")
        self.assertEqual(contract_result.returncode, 2)
        self.assertIn("immutable contract", contract_result.stderr)
        self.assertEqual(manifest.read_bytes(), before)
        windows_result = self.run_bootstrap(output=r"C:\temp\evidence.json")
        self.assertEqual(windows_result.returncode, 2)
        self.assertIn("repository-relative", windows_result.stderr)

    def test_shallow_clone_with_missing_base_fails_closed_without_fetch(self) -> None:
        self.change_and_commit("services/ui-v2/src/App.tsx", "export const value = 7;\n")
        with tempfile.TemporaryDirectory() as directory:
            clone = Path(directory) / "shallow"
            cloned = subprocess.run(
                ["git", "clone", "-q", "--depth=1", self.repo.resolve().as_uri(), str(clone)],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(cloned.returncode, 0, cloned.stderr)
            self.assertEqual(
                subprocess.run(
                    ["git", "rev-parse", "--is-shallow-repository"],
                    cwd=clone,
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout.strip(),
                "true",
            )
            process = subprocess.run(
                [
                    sys.executable,
                    "-S",
                    str(clone / "scripts/ci/assurance_bootstrap.py"),
                    "run",
                    "--pipeline-source",
                    "web",
                    "--manual-base",
                    self.base,
                    "--head",
                    subprocess.run(
                        ["git", "rev-parse", "HEAD"],
                        cwd=clone,
                        check=True,
                        capture_output=True,
                        text=True,
                    ).stdout.strip(),
                ],
                cwd=clone,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(process.returncode, 2)
            payload = json.loads((clone / "ci-bootstrap-evidence.json").read_text())
            self.assertEqual(payload["status"], "failed")
            self.assertEqual(payload["error"]["code"], "git_range_contract")

    def test_sha256_repository_emits_64_character_commit_and_blob_ids(self) -> None:
        if not _git_supports_sha256():
            self.skipTest("installed Git does not support SHA-256 repositories")
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            _prepare_assurance_repo(repo, object_format="sha256")

            def git(*args: str) -> str:
                result = subprocess.run(
                    ["git", *args], cwd=repo, check=True, capture_output=True, text=True
                )
                return result.stdout.strip()

            git("add", "-A")
            git("commit", "-q", "-m", "initial")
            base = git("rev-parse", "HEAD")
            changed = repo / "services/ui-v2/src/App.tsx"
            changed.write_text("export const value = 2;\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-q", "-m", "sha256 change")
            head = git("rev-parse", "HEAD")
            process = subprocess.run(
                [
                    sys.executable,
                    "-S",
                    str(repo / "scripts/ci/assurance_bootstrap.py"),
                    "run",
                    "--pipeline-source",
                    "web",
                    "--manual-base",
                    base,
                    "--head",
                    head,
                ],
                cwd=repo,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(process.returncode, 0, process.stderr)
            payload = json.loads((repo / "ci-bootstrap-evidence.json").read_text())
            self.assertEqual(payload["range"]["resolved"]["object_format"], "sha256")
            self.assertEqual(len(payload["range"]["resolved"]["head_sha"]), 64)
            self.assertTrue(
                all(len(item["git_blob_oid"]) == 64 for item in payload["immutable_inputs"])
            )
            verification = subprocess.run(
                [
                    sys.executable,
                    "-S",
                    str(repo / "scripts/ci/assurance_bootstrap.py"),
                    "verify",
                ],
                cwd=repo,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(verification.returncode, 0, verification.stderr)


if __name__ == "__main__":
    unittest.main()
