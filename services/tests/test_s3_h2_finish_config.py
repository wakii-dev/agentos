"""Factory Stage 3 — an overlay fills an activity step's ``config`` (dataset_source/sink).

The generator leaves ``config.dataset_ref`` / ``config.period`` (dataset steps) as
``TODO_AUTHOR``; the overlay is the only place an author may fill them, merged by key like
``params`` (generated keys the overlay does not name are kept).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from _pack_from_template_finish import FinishError, check_markers, finish  # noqa: E402


def _draft() -> dict:
    return {"pack_id": "p", "worker": {"owner_sub": "TODO_AUTHOR"}, "mcp_servers": [],
            "intent_labels": ["workflow:wf_x"],
            "deployment": {"kind": "tenant", "tenant": "fptshop"},
            "workflows": [{"id": "wf_x", "definition": {"steps": [{
                "id": "s01_dataset_source", "type": "activity", "activity": "dataset_read",
                "config": {"dataset_ref": "TODO_AUTHOR", "period": "TODO_AUTHOR",
                           "timezone": "Asia/Ho_Chi_Minh"}}]}}]}


def _overlay(config: dict) -> dict:
    return {"pack": {"worker": {"owner_sub": "u"}}, "workflows": {"wf_x": {"steps": {
        "s01_dataset_source": {"config": config}}}}}


def test_an_overlay_fills_the_config_markers_of_an_activity_step_merged_by_key():
    ref = {"mode": "catalog", "dataset_id": "pool"}
    pack = finish(_draft(), _overlay({"dataset_ref": ref, "period": "last_30_days"}), [],
                  lambda *_: 0, "p")
    step = pack["workflows"][0]["definition"]["steps"][0]
    assert step["config"] == {"dataset_ref": ref, "period": "last_30_days",
                              "timezone": "Asia/Ho_Chi_Minh"}
    check_markers({"p": pack})  # no marker left


def test_a_config_left_partly_unfilled_is_still_refused():
    pack = finish(_draft(), _overlay({"period": "last_30_days"}), [], lambda *_: 0, "p")
    with pytest.raises(FinishError, match="dataset_ref"):
        check_markers({"p": pack})
