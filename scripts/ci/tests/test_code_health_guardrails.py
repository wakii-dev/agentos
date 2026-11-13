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
        or name.endswith("_tests.rs")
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


def _code_loc(target: Path) -> int:
    """Same LOC the guardrail measures: .rs excludes its #[cfg(test)] item (TD-0518)."""
    if target.suffix == ".rs":
        out = subprocess.run(
            ["awk", "-f", str(ROOT / "scripts/rs-code-loc.awk"), str(target)],
            check=True, capture_output=True, text=True,
        )
        return int(out.stdout.strip())
    return len(target.read_text(encoding="utf-8").splitlines())


def test_size_baseline_is_unique_current_and_non_stale() -> None:
    rows = _baseline_rows()
    paths = [path for path, _, _ in rows]
    assert len(paths) == len(set(paths)), "baseline paths must be unique"
    for path, budget, ceiling in rows:
        target = ROOT / path
        assert target.is_file(), f"stale missing baseline path: {path}"
        assert budget == _budget(path), f"wrong classified budget: {path}"
        current = _code_loc(target)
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
    assert "\\.(py|ts|tsx|rs)$" in hook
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


# ── TD-0274 / TD-0518 / TD-0560 / TD-0410 ─────────────────────────────────────

RAW_PG_BASELINE = ROOT / "scripts/.raw-psycopg-baseline.tsv"
GUARD_FILES = ("scripts/lint-guardrails.sh", "scripts/rs-code-loc.awk")


def _raw_pg_calls(path: Path) -> int:
    count = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if "psycopg.connect(" not in line:
            continue
        if line.lstrip().startswith("#") or "`psycopg.connect" in line:
            continue
        if "# guardrail-ignore" in line:
            continue
        count += 1
    return count


def test_raw_psycopg_baseline_is_current_and_non_stale() -> None:
    """Hold-or-shrink: a row must equal the file's real count. When a site moves
    to db_pool the count drops and this goes red until the row is lowered."""
    seen = set()
    for raw in RAW_PG_BASELINE.read_text(encoding="utf-8").splitlines():
        if not raw or raw.startswith("#"):
            continue
        path, count = raw.split("\t")
        assert path not in seen, f"duplicate raw-psycopg row: {path}"
        seen.add(path)
        target = ROOT / path
        assert target.is_file(), f"stale raw-psycopg row (file gone): {path}"
        current = _raw_pg_calls(target)
        assert current <= int(count), f"{path} grew raw psycopg.connect( {count} -> {current}"
        assert current == int(count), f"ratchet down {path}: {count} -> {current}"


def _guard_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    for rel in GUARD_FILES:
        (repo / rel).write_text((ROOT / rel).read_text(encoding="utf-8"), encoding="utf-8")
    (repo / "scripts/.code-health-size-baseline.tsv").write_text("# empty\n", encoding="utf-8")
    (repo / "scripts/.raw-psycopg-baseline.tsv").write_text(
        "# empty\nservices/runtime/legacy.py\t1\n", encoding="utf-8"
    )
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    return repo


def _run_guard(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["bash", "scripts/lint-guardrails.sh", *args],
        cwd=repo, capture_output=True, text=True, check=False,
    )
    return out.stdout + out.stderr


def _write(repo: Path, rel: str, text: str) -> None:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def test_staged_guard_blocks_new_raw_psycopg_connect(tmp_path: Path) -> None:
    repo = _guard_repo(tmp_path)
    _write(repo, "services/runtime/legacy.py", "import psycopg\nc = psycopg.connect(dsn)\n")
    _write(repo, "services/runtime/fresh.py", "import psycopg\nc = psycopg.connect(dsn)\n")
    _write(repo, "services/runtime/db_pool.py", "import psycopg\nc = psycopg.connect(dsn)\n")
    _write(repo, "services/runtime/doc.py", '"""Replaces ``psycopg.connect()``."""\n# psycopg.connect(x)\n')
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    out = _run_guard(repo, "--staged")
    assert "raw psycopg.connect( outside db_pool: services/runtime/fresh.py has 1 (baseline 0)" in out
    assert "legacy.py has" not in out  # at its baseline
    assert "db_pool.py has" not in out  # the pool itself
    assert "doc.py has" not in out  # docstring / comment mentions are not calls


def test_staged_guard_sizes_rust_without_cfg_test(tmp_path: Path) -> None:
    repo = _guard_repo(tmp_path)
    code = "".join(f"fn f{i}() {{}}\n" for i in range(450))
    tests = "#[cfg(test)]\nmod tests {\n" + "".join(f"    fn t{i}() {{}}\n" for i in range(400)) + "}\n"
    _write(repo, "apps/x/src/ok.rs", code + tests)  # 850 lines, 450 code
    _write(repo, "apps/x/src/big.rs", code + code[:1200] + tests)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    out = _run_guard(repo, "--staged")
    assert "apps/x/src/ok.rs" not in out
    assert "apps/x/src/big.rs (" in out and "no legacy baseline" in out


def test_repo_guard_reports_exact_bare_except_total(tmp_path: Path) -> None:
    repo = _guard_repo(tmp_path)
    body = "".join(f"try:\n    f{i}()\nexcept Exception:\n    raise\n" for i in range(13))
    _write(repo, "services/runtime/many.py", body)
    out = _run_guard(repo)
    assert "bare except Exception: 13 total (first 10 listed)" in out
    assert "13 warning(s)" in out or "13 warning" in out


def test_precommit_runs_fe_token_ratchet() -> None:
    hook = (ROOT / ".githooks/pre-commit").read_text(encoding="utf-8")
    assert "node scripts/check-fe-tokens.mjs --staged" in hook
