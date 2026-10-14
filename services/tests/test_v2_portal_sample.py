"""Portal-as-sample bridge: a portal test-run download materializes into the SAME slot
shape an upload uses, so describe/build (sample_columns) + full-validate (upload_bindings)
consume it unforked (spec §portal-as-sample)."""
from __future__ import annotations

from services.api._v2_portal_sample import portal_slot_patch
from services.api._intake_routes_helpers import _INTAKE_SPEC_KEY


def _files():
    return [{"filename": "portal.xlsx", "columns": ["Ma", "So tien"],
             "row_sample": [{"Ma": "A1", "So tien": 10}]}]


def test_materializes_sample_columns_and_full_binding():
    sess = {}
    patch = portal_slot_patch(
        sess, source_key="src1", files=_files(),
        download_refs=[{"key": "tenants/t1/test-runs/rec1/portal.xlsx", "filename": "portal.xlsx"}],
    )
    slot = patch[_INTAKE_SPEC_KEY]["sample_columns"]["src1"]
    assert slot["columns"] == ["Ma", "So tien"]
    assert slot["files"][0]["row_sample"] == [{"Ma": "A1", "So tien": 10}]
    binding = patch["upload_bindings"]["src1"]
    assert binding["key"] == "tenants/t1/test-runs/rec1/portal.xlsx"
    assert binding["backend"] == "minio" and binding["content_kind"] == "table"


def test_empty_inputs_yield_no_patch():
    assert portal_slot_patch({}, source_key="src1", files=[], download_refs=[]) == {}


def test_multiple_downloads_bind_first_by_slot_rest_by_filename():
    patch = portal_slot_patch(
        {}, source_key="src1", files=_files(),
        download_refs=[
            {"key": "tenants/t1/test-runs/rec1/a.xlsx", "filename": "a.xlsx"},
            {"key": "tenants/t1/test-runs/rec1/b.xlsx", "filename": "b.xlsx"},
        ],
    )
    bindings = patch["upload_bindings"]
    assert bindings["src1"]["key"].endswith("a.xlsx")
    assert bindings["b.xlsx"]["key"].endswith("b.xlsx")


def test_refs_without_key_are_ignored():
    patch = portal_slot_patch(
        {}, source_key="src1", files=[], download_refs=[{"filename": "x.xlsx"}],
    )
    assert patch == {}
