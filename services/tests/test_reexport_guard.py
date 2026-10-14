"""Non-vacuity + behaviour for the shared re-export monkeypatch guard.

A guard nobody can fail is not a guard: this suite proves the detector flags every
wrong-owner monkeypatch shape (string dotted-path, module-object attribute, and — for a
``forbid_direct`` owner — the SoT itself), while leaving a genuine consumer patch and a
correct owner patch alone. It also proves facade DISCOVERY distinguishes a pure
re-export from a consumer that calls the import.
"""
from __future__ import annotations

from pathlib import Path

from services.tests._reexport_guard import (
    ReexportOwner,
    discover_facades,
    wrong_owner_monkeypatch_offenders,
)

_CLOCK = "def clk():\n    return 'now'\n"
_FACADE = "from ownerpkg.clock import clk  # noqa: F401 re-export\n"  # imported, never called
_CONSUMER = "from ownerpkg.clock import clk\n\n\ndef f():\n    return clk()\n"  # called → consumer


def _make_tree(root: Path) -> None:
    pkg = root / "ownerpkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "clock.py").write_text(_CLOCK, encoding="utf-8")
    (pkg / "facade.py").write_text(_FACADE, encoding="utf-8")
    (pkg / "consumer.py").write_text(_CONSUMER, encoding="utf-8")
    (root / "tests").mkdir()


def _owner(forbid_direct: bool = False) -> ReexportOwner:
    return ReexportOwner(
        owner_dotted="ownerpkg.clock",
        public_names=frozenset({"clk"}),
        guidance="patch ownerpkg.clock",
        forbid_direct=forbid_direct,
    )


def test_discovery_finds_the_pure_reexport_and_skips_the_consumer(tmp_path: Path) -> None:
    _make_tree(tmp_path)
    facades = discover_facades(_owner(), search_root=tmp_path, repo_root=tmp_path)
    assert facades == {"ownerpkg.facade": {"clk": "clk"}}


def test_guard_flags_both_wrong_owner_patch_shapes(tmp_path: Path) -> None:
    _make_tree(tmp_path)
    (tmp_path / "tests" / "test_bad.py").write_text(
        "from ownerpkg import facade\n\n\n"
        "def test_a(monkeypatch):\n"
        "    monkeypatch.setattr('ownerpkg.facade.clk', lambda: 'x')\n"
        "    monkeypatch.setattr(facade, 'clk', lambda: 'y')\n",
        encoding="utf-8",
    )
    offenders = wrong_owner_monkeypatch_offenders(
        [_owner()], test_root=tmp_path / "tests", repo_root=tmp_path, search_root=tmp_path
    )
    assert len(offenders) == 2, offenders
    assert all("ownerpkg.facade.clk" in o for o in offenders)


def test_guard_leaves_the_owner_patch_and_a_consumer_patch_alone(tmp_path: Path) -> None:
    _make_tree(tmp_path)
    (tmp_path / "tests" / "test_ok.py").write_text(
        "def test_a(monkeypatch):\n"
        "    monkeypatch.setattr('ownerpkg.clock.clk', lambda: 'x')\n"
        "    monkeypatch.setattr('ownerpkg.consumer.clk', lambda: 'y')\n",
        encoding="utf-8",
    )
    offenders = wrong_owner_monkeypatch_offenders(
        [_owner()], test_root=tmp_path / "tests", repo_root=tmp_path, search_root=tmp_path
    )
    assert offenders == [], offenders


def test_forbid_direct_owner_also_flags_patching_the_sot(tmp_path: Path) -> None:
    _make_tree(tmp_path)
    (tmp_path / "tests" / "test_direct.py").write_text(
        "def test_a(monkeypatch):\n"
        "    monkeypatch.setattr('ownerpkg.clock.clk', lambda: 'x')\n",
        encoding="utf-8",
    )
    offenders = wrong_owner_monkeypatch_offenders(
        [_owner(forbid_direct=True)],
        test_root=tmp_path / "tests",
        repo_root=tmp_path,
        search_root=tmp_path,
    )
    assert len(offenders) == 1 and "ownerpkg.clock.clk" in offenders[0], offenders
