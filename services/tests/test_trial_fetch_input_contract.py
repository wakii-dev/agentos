from __future__ import annotations

import pytest

from services.runtime.specs.fetch_input_contract import has_tabular_upload_source


def _definition(*specs: dict) -> dict:
    return {
        "steps": [
            {"id": spec["skill_id"], "config": {"skill_spec": spec}}
            for spec in specs
        ]
    }


def _fetch_spec(source: str, *, content_kind: str | None = None) -> dict:
    params = {"source": source}
    if content_kind:
        params["content_kind"] = content_kind
    inputs = []
    if source == "upload":
        inputs = [{
            "name": "source_upload", "source": "upload",
            "type": "document" if content_kind == "document" else "table",
        }]
        params["name"] = "source_upload"
    return {
        "skill_id": f"fetch_{source}_{content_kind or 'table'}",
        "inputs": inputs,
        "operations": [{"id": "fetch", "kind": "fetch", "params": params}],
    }


def test_tabular_preflight_is_derived_from_fetch_not_report_output():
    assert has_tabular_upload_source(_definition(_fetch_spec("upload"))) is True
    assert has_tabular_upload_source(
        _definition(_fetch_spec("upload", content_kind="document"))
    ) is False
    assert has_tabular_upload_source(_definition(_fetch_spec("url"))) is False
    assert has_tabular_upload_source(_definition(_fetch_spec("api"))) is False


def test_mixed_fetch_contract_keeps_tabular_upload_preflight():
    assert has_tabular_upload_source(
        _definition(_fetch_spec("url"), _fetch_spec("upload"))
    ) is True


@pytest.mark.asyncio
async def test_mode_b_resolves_upload_and_url_through_runtime_boundaries(monkeypatch):
    from services.runtime.ai.trial_fetch_inputs import resolve_trial_fetch_inputs

    upload = _fetch_spec("upload", content_kind="document")
    url = _fetch_spec("url", content_kind="document")
    url["operations"][0]["params"]["url"] = "https://example.test/report.pdf"
    document = {"content_kind": "document", "text": "hello", "metadata": {}}
    seen: dict[str, object] = {}

    def fake_materialize(spec, inputs, **kwargs):
        seen["upload_inputs"] = inputs
        return {"source_upload": document}

    async def fake_document(spec, fetch, **kwargs):
        if spec["skill_id"] == url["skill_id"]:
            return {"fetch_data": {"fetch": document}}
        return dict(fetch or {})

    async def passthrough(spec, fetch, **kwargs):
        return dict(fetch or {})

    async def fake_price(spec, fetch, **kwargs):
        seen["price_resolver_called"] = True
        return dict(fetch or {})

    monkeypatch.setattr(
        "services.runtime.specs.upload_data.materialize_upload_inputs", fake_materialize
    )
    monkeypatch.setattr(
        "services.runtime.activities.document_fetch.resolve_document_fetch_data", fake_document
    )
    monkeypatch.setattr(
        "services.runtime.activities.api_fetch.resolve_api_fetch_data", passthrough
    )
    monkeypatch.setattr(
        "services.runtime.activities.price.resolve_price_fetch_data", fake_price
    )
    monkeypatch.setattr(
        "services.runtime.activities.live_resolver.resolve_live_fetch_data", passthrough
    )

    real, fetched = await resolve_trial_fetch_inputs(
        [upload, url],
        upload_bindings={"source_upload": {"key": "tenant/upload/report.pdf"}},
        run_id="trial_1", tenant_id="tenant", store=object(),
    )

    assert seen["upload_inputs"] == {"source_upload": "tenant/upload/report.pdf"}
    assert seen["price_resolver_called"] is True
    assert real[upload["skill_id"]]["source_upload"] == document
    assert fetched[url["skill_id"]]["fetch"] == document


@pytest.mark.asyncio
async def test_single_legacy_binding_is_not_cross_assigned_to_multiple_upload_workers(monkeypatch):
    from services.runtime.ai.trial_fetch_inputs import resolve_trial_fetch_inputs

    left = _fetch_spec("upload", content_kind="document")
    left["skill_id"] = "left"
    left["inputs"][0]["name"] = "left_input"
    left["operations"][0]["params"]["name"] = "left_input"
    right = _fetch_spec("upload", content_kind="document")
    right["skill_id"] = "right"
    right["inputs"][0]["name"] = "right_input"
    right["operations"][0]["params"]["name"] = "right_input"

    async def passthrough(spec, fetch, **kwargs):
        return dict(fetch or {})

    monkeypatch.setattr("services.runtime.activities.document_fetch.resolve_document_fetch_data", passthrough)
    monkeypatch.setattr("services.runtime.activities.price.resolve_price_fetch_data", passthrough)
    monkeypatch.setattr("services.runtime.activities.api_fetch.resolve_api_fetch_data", passthrough)
    monkeypatch.setattr("services.runtime.activities.live_resolver.resolve_live_fetch_data", passthrough)
    real, _ = await resolve_trial_fetch_inputs(
        [left, right], upload_bindings={"old_label": {"key": "tenant/upload/only.pdf"}},
        run_id="trial_1", tenant_id="tenant", store=object(),
    )
    assert real == {}


@pytest.mark.asyncio
async def test_mode_b_refuses_missing_url_as_structured_fetch_input():
    from services.runtime.ai.trial_fetch_inputs import (
        TrialFetchInputMissing, resolve_trial_fetch_inputs,
    )
    spec = _fetch_spec("url", content_kind="document")
    spec["name"] = "Nguồn luật"
    spec["operations"][0]["params"]["url"] = "${source_url}"
    with pytest.raises(TrialFetchInputMissing) as caught:
        await resolve_trial_fetch_inputs(
            [spec], upload_bindings={}, run_id="trial_1",
            tenant_id="tenant", store=object(),
        )
    assert caught.value.input_name == "source_url"
    assert caught.value.skill_name == "Nguồn luật"


@pytest.mark.asyncio
async def test_mode_b_uses_session_url_sample_without_mutating_spec(monkeypatch):
    from services.runtime.ai.trial_fetch_inputs import resolve_trial_fetch_inputs
    spec = _fetch_spec("url", content_kind="document")
    spec["inputs"] = [{
        "name": "source_url", "source": "user", "type": "string",
        "required": True, "format": "uri",
    }]
    spec["operations"][0]["params"]["url"] = "${source_url}"
    seen = {}

    async def document_resolver(skill_spec, fetch, **kwargs):
        seen["inputs"] = kwargs["inputs"]
        return {"fetch_data": {"fetch": {"text": "ok"}}}

    async def passthrough(skill_spec, fetch, **kwargs):
        return dict(fetch or {})

    monkeypatch.setattr("services.runtime.activities.document_fetch.resolve_document_fetch_data", document_resolver)
    monkeypatch.setattr("services.runtime.activities.price.resolve_price_fetch_data", passthrough)
    monkeypatch.setattr("services.runtime.activities.api_fetch.resolve_api_fetch_data", passthrough)
    monkeypatch.setattr("services.runtime.activities.live_resolver.resolve_live_fetch_data", passthrough)
    real, _ = await resolve_trial_fetch_inputs(
        [spec], upload_bindings={}, test_input_bindings={"Nguồn": {
            "input_name": "source_url", "value": "https://example.test/doc",
        }}, run_id="trial", tenant_id="tenant", store=object(),
    )
    assert seen["inputs"] == {"source_url": "https://example.test/doc"}
    assert real[spec["skill_id"]] == seen["inputs"]
    assert spec["operations"][0]["params"]["url"] == "${source_url}"


def test_missing_fetch_input_verdict_is_resolvable_not_ready():
    from services.api._teams_trial_fetch_gate import missing_fetch_input_verdict
    from services.runtime.ai.trial_fetch_inputs import TrialFetchInputMissing
    verdict = missing_fetch_input_verdict(TrialFetchInputMissing(
        skill_id="reader", skill_name="Đọc luật", op_id="fetch", input_name="reader_url",
    ))
    assert verdict["not_ready"] is True
    assert verdict["blocking"][0]["code"] == "FETCH_TEST_INPUT_MISSING"
    assert verdict["blocking"][0]["input_name"] == "reader_url"


def test_real_trial_consumes_fetch_data_resolved_by_fetch_contract():
    import pandas as pd

    from services.runtime.ai.trial_runner import run_real_trial

    spec = {
        "skill_id": "reader", "name": "Reader", "skill_type": "fetch",
        "mission": "Read configured source", "inputs": [],
        "outputs": [{"name": "rows", "type": "table"}],
        "operations": [{
            "id": "fetch", "kind": "fetch",
            "params": {"source": "recording", "recording_id": "rec_test"},
        }],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": ""},
        "version": 1,
    }
    team = {"skills": [{"id": "reader", "name": "Reader", "skill_spec": spec}]}
    result = run_real_trial(
        team, {}, mode="B",
        fetch_data_by_skill={"reader": {"fetch": pd.DataFrame([{"id": 1}])}},
    )
    assert result["data"]["overall_status"] == "pass"
    assert result["data"]["real_pass"] is True
