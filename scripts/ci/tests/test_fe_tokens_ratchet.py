"""Contracts for the ui-v2 raw-palette hold-or-shrink ratchet (TD-0410, rules §3.7)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/check-fe-tokens.mjs"
SRC = "services/ui-v2/src"
BASELINE = "scripts/.fe-tokens-baseline.tsv"

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is required for the FE token gate")


def _run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [NODE, str(SCRIPT), "--root", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    _write(tmp_path, f"{SRC}/components/Clean.tsx", 'export const A = () => <div className="bg-surface text-ink" />;\n')
    _write(
        tmp_path,
        f"{SRC}/components/Legacy.tsx",
        'export const B = () => <div className="bg-green-500 hover:text-blue-700" />;\n',
    )
    _write(tmp_path, BASELINE, f"# header\n{SRC}/components/Legacy.tsx\t2\n")
    return tmp_path


def test_clean_tree_at_baseline_passes(tree: Path) -> None:
    result = _run(tree)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "violations=2 in 1 file(s)" in result.stdout


def test_growth_in_baselined_file_fails(tree: Path) -> None:
    _write(
        tree,
        f"{SRC}/components/Legacy.tsx",
        'export const B = () => <div className="bg-green-500 text-blue-700 border-t-gray-200/50" />;\n',
    )
    result = _run(tree)
    assert result.returncode == 1
    assert "GREW 2 -> 3" in result.stdout


def test_new_file_with_violation_fails(tree: Path) -> None:
    _write(tree, f"{SRC}/pages/New.tsx", 'const c = "dark:from-sky-50 via-rose-950 to-zinc-400";\n')
    result = _run(tree)
    assert result.returncode == 1
    assert f"{SRC}/pages/New.tsx: NEW  3" in result.stdout


def test_stale_row_shrunk_fails(tree: Path) -> None:
    _write(tree, f"{SRC}/components/Legacy.tsx", 'export const B = () => <div className="bg-green-500" />;\n')
    result = _run(tree)
    assert result.returncode == 1
    assert "STALE baseline 2 -> 1" in result.stdout


def test_stale_row_file_gone_fails(tree: Path) -> None:
    (tree / SRC / "components/Legacy.tsx").unlink()
    result = _run(tree)
    assert result.returncode == 1
    assert "file gone" in result.stdout


def test_tests_and_non_palette_lookalikes_are_ignored(tree: Path) -> None:
    _write(tree, f"{SRC}/components/Legacy.test.tsx", 'expect(cls).toContain("bg-red-500");\n')
    _write(tree, f"{SRC}/lib/ok.ts", 'const s = "bg-status-ok-bg text-ink-700 x-bg-red-500 bg-red-5000";\n')
    result = _run(tree)
    assert result.returncode == 0, result.stdout


def test_update_baseline_ratchets_down(tree: Path) -> None:
    _write(tree, f"{SRC}/components/Legacy.tsx", 'export const B = () => <div className="bg-green-500" />;\n')
    assert _run(tree, "--update-baseline").returncode == 0
    assert f"{SRC}/components/Legacy.tsx\t1" in (tree / BASELINE).read_text(encoding="utf-8")
    assert _run(tree).returncode == 0


def test_real_repo_tree_holds_its_baseline() -> None:
    result = _run(ROOT)
    assert result.returncode == 0, result.stdout + result.stderr
