"""#1939 — a changed published workflow / library skill must bump its version (pure)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from check_pack_versions import unbumped  # noqa: E402


def _wf(version: str, inputs: list) -> dict:
    return {"workflows": [{"id": "wf_a", "version": version, "definition": {"inputs": inputs}}]}


def test_changed_workflow_without_bump_is_flagged():
    assert unbumped(_wf("1.0.0", []), _wf("1.0.0", [{"name": "x"}])) == ["workflow wf_a v1.0.0"]


def test_bumped_or_unchanged_workflow_passes():
    assert unbumped(_wf("1.0.0", []), _wf("1.0.1", [{"name": "x"}])) == []
    assert unbumped(_wf("1.0.0", []), _wf("1.0.0", [])) == []


def test_library_skill_edited_in_place_is_flagged_but_a_new_version_passes():
    old = {"skills": [{"skill_id": "s", "version": "1.0.1", "outputs": ["a"]}]}
    edited = {"skills": [{"skill_id": "s", "version": "1.0.1", "outputs": ["a", "b"]}]}
    bumped = {"skills": [{"skill_id": "s", "version": "1.0.2", "outputs": ["a", "b"]}]}
    assert unbumped(old, edited) == ["skill s v1.0.1"]
    assert unbumped(old, bumped) == []
