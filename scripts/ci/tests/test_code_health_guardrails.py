"""Contracts for the B6 code-health ratchet and evidence ignore boundary."""
from __future__ import annotations

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
BASELINE = ROOT / "scripts/.code-health-size-baseline.tsv"
CI_DIR = ROOT / "scripts/ci"


def _budget(path: str) -> int:
    name = Path(path).name
    is_test = (
        "/tests/" in f"/{path}"
        or "/e2e/" in f"/{path}"
        or name.startswith("test_")
        or ".test." in name
        or ".spec." in name
    )
    if is_test:
        return 800
    if name.startswith("routes_") and name.endswith(".py"):
        return 400
    if name.endswith(".tsx"):
        return 300
    return 500


def _baseline_rows() -> list[tuple[str, int, int]]:
    rows = []
    for raw in BASELINE.read_text(encoding="utf-8").splitlines():
        if not raw or raw.startswith("#"):
            continue
        path, budget, ceiling = raw.split("\t")
        rows.append((path, int(budget), int(ceiling)))
    return rows


def test_size_baseline_is_unique_current_and_non_stale() -> None:
    rows = _baseline_rows()
    paths = [path for path, _, _ in rows]
    assert len(paths) == len(set(paths)), "baseline paths must be unique"
    for path, budget, ceiling in rows:
        target = ROOT / path
        assert target.is_file(), f"stale missing baseline path: {path}"
        assert budget == _budget(path), f"wrong classified budget: {path}"
        current = len(target.read_text(encoding="utf-8").splitlines())
        assert current <= ceiling, f"{path} grew from {ceiling} to {current} LOC"
        assert current > budget, f"remove stale baseline after {path} reached budget"


@pytest.mark.parametrize(
    ("path", "ignored"),
    [
        ("docs/evidence/demo/README.md", False),
        ("docs/evidence/demo/operator-guide.md", False),
        ("docs/evidence/demo/security-report.md", True),
        ("docs/evidence/demo/evidence.json", True),
        ("docs/evidence/demo/evidence-template.json", False),
        ("docs/evidence/demo/evidence-schema.json", False),
    ],
)
def test_evidence_ignore_contract(path: str, ignored: bool) -> None:
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "-q", path], cwd=ROOT, check=False
    )
    assert (result.returncode == 0) is ignored


def test_guardrail_has_no_counter_mutation_in_pipeline_subshell() -> None:
    script = (ROOT / "scripts/lint-guardrails.sh").read_text(encoding="utf-8")
    for variable in ("scatter", "cors_wild", "bare_except", "path_risk", "sqlite_use", "secrets"):
        assert f'echo "${variable}" | while' not in script
    assert "*/migrations/*) continue" not in script
    assert "find services/ scripts/" in script
    assert "-name \"*.ts\"" in script and "-name \"*.tsx\"" in script


def test_gitlab_runs_guardrail_and_ruff_on_scripts() -> None:
    ci = (ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8")
    assert "ruff check services/ scripts/" in ci
    assert "bash scripts/lint-guardrails.sh" in ci


def test_precommit_invokes_size_guard_for_typescript_too() -> None:
    hook = (ROOT / ".githooks/pre-commit").read_text(encoding="utf-8")
    assert "STAGED_GUARDED=" in hook
    assert "\\.(py|ts|tsx)$" in hook
    assert "--diff-filter=ACMR" in hook


def test_ci_tooling_modules_import_cleanly() -> None:
    """Every scripts/ci tooling module must import without raising.

    Guards the re-export/import class TD-0115's ruff F401 cleanup hit: a symbol
    consumed by one module but only re-exported (pass-through) by another looks
    "unused" to ruff and gets auto-removed, breaking the consumer's import. ruff
    cannot see cross-module re-export; only an actual import proves it resolves.
    """
    added = str(CI_DIR)
    sys.path.insert(0, added)
    try:
        for module_path in sorted(CI_DIR.glob("*.py")):
            if module_path.stem == "__init__":
                continue
            importlib.import_module(module_path.stem)
    finally:
        if added in sys.path:
            sys.path.remove(added)


def test_repo_mode_sqlite_check_excludes_config_via_shared_predicate() -> None:
    """Config dialect detection (get_db_url().startswith("sqlite://")) is excluded
    STRUCTURALLY via the shared is_config_file allowlist — not via a per-file
    "# guardrail-ignore" scattered into config.py. One predicate, one place to
    register a config module (TD-0108 DRY, same pattern as config-scatter)."""
    script = (ROOT / "scripts/lint-guardrails.sh").read_text(encoding="utf-8")
    repo_sqlite_block = script.split("── No SQLite ──")[-1].split("── Secrets ──")[0]
    assert "is_config_file" in repo_sqlite_block
    config_py = (ROOT / "services/api/config.py").read_text(encoding="utf-8")
    assert 'startswith("sqlite://")  # guardrail-ignore' not in config_py
