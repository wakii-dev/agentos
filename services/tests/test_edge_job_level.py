"""Every machine job carries `payload.level` (contracts/schemas/edge-job.schema.json
$defs/EdgeJobLevel).

The host denies a job above the policy pack's `max_level` and reads a MISSING level
as 5, so a server that forgets the level makes every machine step fail with
`level_exceeded` on a real workstation (found on the Mac real-machine run,
2026-10-20). These pin the server half: a stated level, the per-kind default, and a
refusal at dispatch time rather than a job the host can only refuse.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.activities import edge_dispatch as dispatch

_SCHEMA = Path(__file__).resolve().parents[2] / "contracts" / "schemas" / "edge-job.schema.json"


def test_every_contract_kind_has_a_default_level():
    kinds = json.loads(_SCHEMA.read_text(encoding="utf-8"))["$defs"]["EdgeJobKind"]["enum"]
    assert set(kinds) == set(dispatch.DEFAULT_LEVEL_BY_KIND)
    bounds = json.loads(_SCHEMA.read_text(encoding="utf-8"))["$defs"]["EdgeJobLevel"]
    for level in dispatch.DEFAULT_LEVEL_BY_KIND.values():
        assert bounds["minimum"] <= level <= bounds["maximum"]


@pytest.mark.parametrize(("kind", "expected"), [("file_read", 1), ("replay_web", 2)])
def test_the_per_kind_default_applies_when_the_step_states_none(kind, expected):
    assert dispatch.job_level({"kind": kind}, kind) == expected


def test_a_level_the_step_states_wins_over_the_default():
    assert dispatch.job_level({"kind": "file_read", "level": 0}, "file_read") == 0
    assert dispatch.job_level({"kind": "file_read", "level": 4}, "file_read") == 4


@pytest.mark.parametrize("bad", [6, -1, "2", 1.0, 2.5, True])
def test_a_malformed_level_is_refused_at_dispatch(bad):
    with pytest.raises(dispatch.EdgeStepGrantMissing):
        dispatch.job_level({"kind": "file_read", "level": bad}, "file_read")


def test_a_kind_without_a_default_is_refused_not_sent_blind(monkeypatch):
    monkeypatch.setattr(dispatch, "DEFAULT_LEVEL_BY_KIND", {})
    with pytest.raises(dispatch.EdgeStepGrantMissing):
        dispatch.job_level({"kind": "file_read"}, "file_read")


def test_the_payload_sent_to_the_machine_carries_the_level(monkeypatch):
    monkeypatch.setattr(dispatch.artifacts, "presign_put", lambda key, content_type=None: "u")
    payload, _ = dispatch._job_payload(
        {"kind": "file_read", "path": "a.csv", "filename": "a.csv"},
        kind="file_read", level=1, tenant_id="fptshop", run_id="run_1", step_id="s1")
    assert payload["level"] == 1
