"""Canonical source identity and phase authority for durable source samples."""
from __future__ import annotations

import pandas as pd
import pytest

from services.api._source_sample_resolver import (
    LoadedSampleFile,
    SourceSampleBundle,
    SourceSampleResolutionError,
    _source_contracts,
    bind_persisted_samples,
    load_persisted_samples,
    trial_scalar_bindings,
)
from services.api._source_sample_storage import (
    SourceSampleStorageError, get_source_sample_bytes, source_sample_prefix,
)


def _step(skill_id: str, input_name: str) -> dict:
    return {
        "id": skill_id,
        "config": {"skill_spec": {
            "inputs": [{"name": input_name, "source": "upload", "type": "table"}],
            "outputs": [{"name": f"{skill_id}_data"}],
        }},
    }


def test_two_sources_bind_by_builder_identity_even_with_same_filename():
    spec = {"intake": {"sources": [
        {"name": "Ngân hàng", "kind": "file", "role": "input"},
        {"name": "Kế toán", "kind": "file", "role": "input"},
    ]}}
    bundle = SourceSampleBundle(_source_contracts(spec))
    bank = pd.DataFrame({"bank_only": [1]})
    ledger = pd.DataFrame({"ledger_only": [2]})
    bundle.source_files = {
        "Ngân hàng": [LoadedSampleFile("sample.csv", b"bank_only\n1", None, bank)],
        "Kế toán": [LoadedSampleFile("sample.csv", b"ledger_only\n2", None, ledger)],
    }
    definition = {"steps": [
        _step("ngan_hang", "ngan_hang_upload"),
        _step("ke_toan", "ke_toan_upload"),
    ]}

    bound = bind_persisted_samples(bundle, definition)

    assert bound.fixtures["ngan_hang"]["inputs"]["ngan_hang_upload"] is bank
    assert bound.fixtures["ke_toan"]["inputs"]["ke_toan_upload"] is ledger
    assert bound.matched_inputs == ["ngan_hang_upload", "ke_toan_upload"]


def test_persisted_two_source_bytes_keep_manifest_identity(monkeypatch):
    spec = {"intake": {"sources": [
        {"name": "A", "kind": "file"}, {"name": "B", "kind": "file"},
    ]}, "source_samples": {
        name: {"kind": "upload", "content_kind": "table", "revision": 1,
               "files": [{"filename": "sample.csv", "object_key": name,
                          "sheet_used": None}]}
        for name in ("A", "B")
    }}
    payloads = {"A": b"a_only\n1\n", "B": b"b_only\n2\n"}
    monkeypatch.setattr(
        "services.api._source_sample_resolver.get_source_sample_bytes",
        lambda _tenant, _session, name, _file: payloads[name],
    )
    bundle = load_persisted_samples(spec, "tenant", "session", row_cap=1)
    bound = bind_persisted_samples(bundle, {"steps": [
        _step("a", "a_upload"), _step("b", "b_upload"),
    ]})
    assert list(bound.fixtures["a"]["inputs"]["a_upload"].columns) == ["a_only"]
    assert list(bound.fixtures["b"]["inputs"]["b_upload"].columns) == ["b_only"]


def test_scalar_source_rejects_ambiguous_file_set():
    spec = {"intake": {"sources": [{"name": "S", "kind": "file"}]}}
    frame = pd.DataFrame({"x": [1]})
    bundle = SourceSampleBundle(_source_contracts(spec))
    bundle.source_files = {"S": [
        LoadedSampleFile("a.csv", b"x\n1", None, frame),
        LoadedSampleFile("b.csv", b"x\n2", None, frame),
    ]}
    with pytest.raises(SourceSampleResolutionError) as err:
        bind_persisted_samples(bundle, {"steps": [_step("s", "s_upload")]})
    assert err.value.code == "AMBIGUOUS_SOURCE_SAMPLE"
    assert err.value.source_name == "S"


def test_filename_does_not_override_wrong_source_identity():
    spec = {"intake": {"sources": [{"name": "Nguồn A", "kind": "file"}]}}
    bundle = SourceSampleBundle(_source_contracts(spec))
    frame = pd.DataFrame({"a": [1]})
    bundle.source_files = {
        "Nguồn A": [LoadedSampleFile("nguon_b_upload.csv", b"a\n1", None, frame)]
    }
    with pytest.raises(SourceSampleResolutionError) as err:
        bind_persisted_samples(bundle, {"steps": [_step("nguon_b", "nguon_b_upload")]})
    assert err.value.code == "MISSING_SOURCE_BINDING"


def test_fetch_standin_binds_exact_output_only_for_dry_run():
    spec = {"intake": {"sources": [{"name": "Cổng dữ liệu", "kind": "portal"}]}}
    frame = pd.DataFrame({"portal_column": [1]})
    bundle = SourceSampleBundle(_source_contracts(spec))
    bundle.source_files = {
        "Cổng dữ liệu": [LoadedSampleFile("unrelated.csv", b"portal_column\n1", None, frame)]
    }
    definition = {"steps": [{"id": "cong_du_lieu", "config": {"skill_spec": {
        "outputs": [{"name": "cong_du_lieu_data"}], "inputs": [],
    }}}]}
    bound = bind_persisted_samples(bundle, definition)
    assert bound.standin_outputs == {"cong_du_lieu_data": frame}
    assert not bound.fixtures

    # The real trial's loader skips the stand-in before it can reach fixtures.
    trial_bundle = load_persisted_samples(spec, "tenant", "session", phase="trial")
    assert not trial_bundle.source_files


def test_fetch_standin_refuses_matching_output_on_wrong_worker():
    spec = {"intake": {"sources": [{"name": "Cổng dữ liệu", "kind": "portal"}]}}
    bundle = SourceSampleBundle(_source_contracts(spec))
    bundle.source_files = {"Cổng dữ liệu": [
        LoadedSampleFile("sample.csv", b"x\n1", None, pd.DataFrame({"x": [1]})),
    ]}
    definition = {"steps": [{"id": "other", "config": {"skill_spec": {
        "outputs": [{"name": "cong_du_lieu_data"}],
    }}}]}
    with pytest.raises(SourceSampleResolutionError) as err:
        bind_persisted_samples(bundle, definition)
    assert err.value.code == "MISSING_SOURCE_BINDING"


def test_document_value_binds_without_tabular_reader():
    spec = {"intake": {"sources": [
        {"name": "Tài liệu", "kind": "file", "content_kind": "document"},
    ]}}
    envelope = {"content_kind": "document", "text": "Nội dung", "metadata": {}}
    bundle = SourceSampleBundle(_source_contracts(spec))
    bundle.source_files = {
        "Tài liệu": [LoadedSampleFile("rules.pdf", b"%PDF-test", None, envelope)]
    }
    bound = bind_persisted_samples(bundle, {"steps": [_step("tai_lieu", "tai_lieu_upload")]})
    assert bound.fixtures["tai_lieu"]["inputs"]["tai_lieu_upload"] is envelope


def test_document_upload_is_file_source_not_api_fetch_standin():
    file_spec = {"intake": {"sources": [
        {"name": "Tài liệu", "kind": "file", "content_kind": "document"},
    ]}}
    api_spec = {"intake": {"sources": [
        {"name": "Tài liệu", "kind": "api", "content_kind": "document"},
    ]}}
    assert _source_contracts(file_spec)["Tài liệu"].input_name == "tai_lieu_upload"
    assert _source_contracts(api_spec)["Tài liệu"].input_name == "tai_lieu_url"


def test_fixed_api_document_url_has_no_generated_url_input():
    spec = {"intake": {"sources": [{
        "name": "Tài liệu", "kind": "api", "content_kind": "document",
        "url": "https://sample.invalid/doc",
    }]}}
    assert _source_contracts(spec)["Tài liệu"].input_name is None
    assert not load_persisted_samples(spec, "tenant", "session", phase="trial").source_files


def test_cross_tenant_locator_refused_before_object_read():
    entry = {
        "object_key": source_sample_prefix("tenant-a", "session", "Source") + "ss_1",
        "size_bytes": 1, "sha256": "a" * 64,
    }
    with pytest.raises(SourceSampleStorageError) as err:
        get_source_sample_bytes("tenant-b", "session", "Source", entry)
    assert err.value.code == "SOURCE_SAMPLE_FORBIDDEN"


def test_legacy_metadata_only_requires_reupload():
    spec = {
        "intake": {"sources": [{"name": "S", "kind": "file"}]},
        "sample_columns": {"intake:S": {"files": [{"row_sample": [{"x": 1}]}]}},
    }
    with pytest.raises(SourceSampleResolutionError) as err:
        load_persisted_samples(spec, "tenant", "session")
    assert err.value.code == "SOURCE_SAMPLE_NOT_DURABLE"


def test_missing_persisted_object_keeps_source_identity(monkeypatch):
    spec = {
        "intake": {"sources": [{"name": "Kho A", "kind": "file"}]},
        "source_samples": {"Kho A": {
            "kind": "upload", "content_kind": "table", "revision": 1,
            "files": [{"filename": "sample.csv"}],
        }},
    }

    def missing(*_args):
        raise SourceSampleStorageError("SOURCE_SAMPLE_NOT_FOUND", 409)

    monkeypatch.setattr("services.api._source_sample_resolver.get_source_sample_bytes", missing)
    with pytest.raises(SourceSampleResolutionError) as err:
        load_persisted_samples(spec, "tenant", "session")
    assert (err.value.code, err.value.source_name, err.value.status_code) == (
        "SOURCE_SAMPLE_NOT_FOUND", "Kho A", 409,
    )


def test_url_sample_normalization_preserves_input_and_trial_override():
    spec = {
        "source_samples": {"Tài liệu": {
            "input_name": "tai_lieu_url", "value": "https://sample.invalid/doc",
            "format": "uri",
        }},
        "test_inputs": {"Tài liệu": {
            "input_name": "tai_lieu_url", "value": "https://trial.invalid/doc",
            "format": "uri",
        }},
    }
    assert trial_scalar_bindings(spec)["Tài liệu"]["value"] == "https://trial.invalid/doc"
    spec.pop("test_inputs")
    assert trial_scalar_bindings(spec)["Tài liệu"]["value"] == "https://sample.invalid/doc"


def test_selected_source_load_does_not_require_other_source_sample():
    spec = {
        "intake": {"sources": [
            {"name": "A", "kind": "api", "content_kind": "document"},
            {"name": "B", "kind": "file"},
        ]},
        "source_samples": {"A": {
            "input_name": "a_url", "value": "https://sample.invalid/doc", "format": "uri",
        }},
    }
    bundle = load_persisted_samples(spec, "tenant", "session", source_names={"A"})
    assert bundle.source_values == {"A": "https://sample.invalid/doc"}
    with pytest.raises(SourceSampleResolutionError) as err:
        load_persisted_samples(spec, "tenant", "session", source_names={"missing"})
    assert err.value.code == "MISSING_SOURCE_BINDING"


def test_duplicate_source_slug_is_ambiguous():
    spec = {"intake": {"sources": [
        {"name": "Ngân hàng", "kind": "file"},
        {"name": "Ngan hang", "kind": "file"},
    ]}}
    with pytest.raises(SourceSampleResolutionError) as err:
        _source_contracts(spec)
    assert err.value.code == "AMBIGUOUS_SOURCE_SAMPLE"
