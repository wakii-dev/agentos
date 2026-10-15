"""Fetch-source dropdown canonicalization (teams/new non-LLM source switch).

A user picks a fetch op's data source from a dropdown; the chosen source must rewrite
the op params into the canonical shape the schema/runtime expect, in ONE place, with
no stale recording_id/access_method left behind when switching away from recording.
"""
from __future__ import annotations

import pytest

from services.runtime.specs.fetch_sources import (
    BROWSER_ACCESS_METHOD,
    apply_fetch_source,
    canonical_fetch_params,
    is_pending_recording,
)


def test_recording_sets_access_method_and_pending_id():
    p = canonical_fetch_params("recording", skill_id="an_tai_xuat")
    assert p["source"] == "recording"
    assert p["access_method"] == BROWSER_ACCESS_METHOD
    assert is_pending_recording(p["recording_id"]) and p["recording_id"] == "rec_pending_an_tai_xuat"


def test_recording_keeps_a_real_taught_id():
    p = canonical_fetch_params("recording", skill_id="a", prior={"recording_id": "rec_abc123"})
    assert p["recording_id"] == "rec_abc123"  # a taught recording is preserved


def test_recording_replaces_a_pending_id_with_a_fresh_one():
    p = canonical_fetch_params("recording", skill_id="a", prior={"recording_id": "rec_pending_old"})
    assert p["recording_id"] == "rec_pending_a"


def test_upload_drops_recording_fields():
    p = canonical_fetch_params(
        "upload", skill_id="a",
        prior={"source": "recording", "access_method": BROWSER_ACCESS_METHOD,
               "recording_id": "rec_x", "format": "xlsx"})
    assert p == {"source": "upload", "format": "xlsx"}  # recording fields gone, carry-over kept


def test_api_keeps_url_and_params():
    p = canonical_fetch_params("api", skill_id="a", prior={"url": "https://x/y", "params": {"q": 1}})
    # canonical api now also defaults method=GET (the api-fetch feature) + carries config keys.
    assert p == {"source": "api", "url": "https://x/y", "method": "GET", "params": {"q": 1}}


def test_live_is_bare():
    assert canonical_fetch_params("live", skill_id="a") == {"source": "live"}


def test_unknown_source_raises():
    with pytest.raises(ValueError, match="unknown fetch source"):
        canonical_fetch_params("browser", skill_id="a")  # the exact invalid value the LLM emitted


def test_apply_fetch_source_rewrites_only_the_named_fetch_op():
    spec = {"skill_id": "an_tai", "operations": [
        {"id": "op_fetch", "kind": "fetch", "params": {"source": "upload"}},
        {"id": "op_clean", "kind": "transform", "params": {"rules": []}},
    ]}
    out = apply_fetch_source(spec, "op_fetch", "recording")
    assert out["operations"][0]["params"]["source"] == "recording"
    assert out["operations"][0]["params"]["access_method"] == BROWSER_ACCESS_METHOD
    assert out["operations"][1] == spec["operations"][1]  # transform untouched
    assert spec["operations"][0]["params"]["source"] == "upload"  # original not mutated


def test_apply_fetch_source_missing_op_raises():
    spec = {"skill_id": "a", "operations": [{"id": "x", "kind": "transform"}]}
    with pytest.raises(ValueError, match="no fetch operation"):
        apply_fetch_source(spec, "nope", "upload")
