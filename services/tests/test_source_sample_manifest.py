"""Boundary tests for safe source-sample restore and locator isolation."""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from services.api._source_sample_manifest import (
    normalize_source_samples, public_source_samples, source_sample_fingerprint,
)
from services.api._source_sample_storage import (
    SourceSampleStorageError, get_source_sample_bytes, source_sample_prefix,
)
from services.api._source_sample_writer import _source_name
from services.api._intake_sampling import merge_sample_columns


def test_legacy_url_entry_keeps_input_identity_on_restore():
    spec = {"source_samples": {
        "Quy định": {"input_name": "quy_dinh_url", "value": "https://example.invalid/rules", "format": "uri"},
    }}
    normalized = normalize_source_samples(spec)
    assert normalized["Quy định"] == {
        "input_name": "quy_dinh_url", "value": "https://example.invalid/rules",
        "format": "uri", "kind": "url", "content_kind": "document", "revision": 0,
    }
    assert "kind" not in spec["source_samples"]["Quy định"]


def test_public_manifest_never_returns_object_locator():
    spec = {"source_samples": {"Sổ cái": {
        "kind": "upload", "content_kind": "table", "revision": 2,
        "files": [{
            "sample_id": "ss_1", "filename": "ledger.csv", "size_bytes": 4,
            "sha256": "a" * 64, "sheet_used": None,
            "object_key": "tenants/private/team-sessions/secret",
        }],
    }}}
    projected = public_source_samples(spec)
    assert projected["Sổ cái"]["files"] == [{
        "sample_id": "ss_1", "filename": "ledger.csv", "size_bytes": 4,
        "sha256": "a" * 64, "sheet_used": None,
    }]
    assert "object_key" not in str(projected)


def test_content_fingerprint_ignores_locator_but_changes_with_sheet():
    entry = {
        "kind": "upload", "revision": 1,
        "files": [{"sha256": "a" * 64, "sheet_used": "Data", "object_key": "locator/1"}],
    }
    first = source_sample_fingerprint({"source_samples": {"A": entry}})
    second = source_sample_fingerprint({"source_samples": {
        "A": {**entry, "files": [{**entry["files"][0], "object_key": "locator/2"}]},
    }})
    third = source_sample_fingerprint({"source_samples": {
        "A": {**entry, "files": [{**entry["files"][0], "sheet_used": "Other"}]},
    }})
    assert first == second
    assert first != third


def test_cross_tenant_locator_refused_before_object_store_read():
    file_entry = {
        "object_key": f"{source_sample_prefix('tenant-a', 'session-1', 'Sổ cái')}ss_1",
        "size_bytes": 4, "sha256": "a" * 64,
    }
    with pytest.raises(SourceSampleStorageError) as exc:
        get_source_sample_bytes("tenant-b", "session-1", "Sổ cái", file_entry)
    assert (exc.value.code, exc.value.status_code) == ("SOURCE_SAMPLE_FORBIDDEN", 403)


def test_intake_slot_cannot_be_bound_to_another_source():
    spec = {"intake": {"sources": [
        {"name": "Source A", "kind": "file"},
        {"name": "Source B", "kind": "file"},
    ]}}
    with pytest.raises(HTTPException) as exc:
        _source_name(spec, "Source B", "intake:Source A")
    assert exc.value.status_code == 422
    assert exc.value.detail["error"] == "SOURCE_SAMPLE_SOURCE_MISMATCH"


def test_plain_slot_projection_retains_source_identity_for_delete():
    spec = merge_sample_columns(None, "bcbh", {
        "filename": "rows.csv", "columns": ["id"], "source_name": "Nguồn báo cáo",
    })
    assert _source_name(spec, "", "bcbh") == "Nguồn báo cáo"
