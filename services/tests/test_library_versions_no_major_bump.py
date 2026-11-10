"""R-20 guard: no ``packs/library-*.json`` skill may ship a MAJOR change between versions.

``skill_library.seed_library_entries`` refuses a version whose ``infer_bump`` against the
previous one is ``major`` ("a breaking change is a NEW skill_id") and the whole pack is then
refused at deploy (hr-16 / #1930: ``template_report_fill@1.3.0`` turned the required input
``sheet`` optional). That check runs only at DB install, so a local run never saw it; this test
runs the same ``infer_bump`` over the pack files with no database.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.skills.versioning import infer_bump, parse_semver

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
LIBRARY_PACKS = sorted(PACKS.glob("library-*.json"))


def _consecutive_pairs(pack: Path):
    skills = json.loads(pack.read_text(encoding="utf-8"))["skills"]
    by_id: dict[str, list[dict]] = {}
    for entry in skills:
        by_id.setdefault(entry["skill_id"], []).append(entry)
    for skill_id, versions in sorted(by_id.items()):
        versions.sort(key=lambda e: parse_semver(e["version"]))
        for old, new in zip(versions, versions[1:]):
            yield skill_id, old, new


def test_library_packs_are_found():
    assert LIBRARY_PACKS, "no packs/library-*.json found — the guard would pass vacuously"


@pytest.mark.parametrize("pack", LIBRARY_PACKS, ids=lambda p: p.name)
def test_no_library_skill_has_a_major_bump_between_versions(pack: Path):
    majors = [
        f"{skill_id} {old['version']} -> {new['version']}"
        for skill_id, old, new in _consecutive_pairs(pack)
        if infer_bump(old["spec"], new["spec"]) == "major"
    ]
    assert not majors, (
        f"{pack.name}: input/output contract changed between versions (R-20 — a breaking "
        f"change is a NEW skill_id; seed_library_entries refuses it): {majors}"
    )
