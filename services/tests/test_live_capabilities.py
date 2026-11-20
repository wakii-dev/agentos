"""Live-fetch capability registry + per-source fetch-config (teams/new model A).

Covers the GENERIC live-capability registry (price registered + clean; tax registered
needs_session; no per-usecase hardcode), ``canonical_fetch_params`` for all four sources
(live carries a registered access_method + its declared params; switching clears stale
keys), and ``apply_fetch_config`` opened to live/recording/upload (api unchanged) with
fail-loud validation. Pure functions — no I/O.
"""
from __future__ import annotations

import pytest

from services.runtime.specs.fetch_sources import (
    FetchConfigError,
    apply_fetch_config,
    canonical_fetch_params,
)
from services.runtime.specs.live_capabilities import (
    LIVE_CAPABILITIES,
    LIVE_CAPABILITY_BY_METHOD,
    list_live_capabilities,
    live_capability,
    validate_live_config,
)

_PRICE = "fetch_competitor_prices"
_TAX = ("fetch_cqt_sources", "fetch_bi_source", "fetch_einvoice_sources")


# ── 1. Registry shape ─────────────────────────────────────────────────────────


class TestRegistryShape:
    def test_every_capability_has_required_fields(self):
        assert LIVE_CAPABILITIES, "registry must not be empty"
        for cap in LIVE_CAPABILITIES:
            assert isinstance(cap.access_method, str) and cap.access_method
            assert isinstance(cap.label, str) and cap.label
            assert isinstance(cap.description, str) and cap.description
            assert isinstance(cap.needs_session, bool)
            for p in cap.params:
                assert p.type in ("string", "number", "date", "boolean", "array", "object")
                assert p.name and p.label

    def test_price_registered_no_session_with_dedicated_resolver(self):
        cap = live_capability(_PRICE)
        assert cap is not None
        assert cap.needs_session is False
        # Price keeps its DEDICATED resolver → the generic resolver skips it.
        assert cap.generic_resolvable is False
        assert cap.dedicated_resolver == "resolve_price_fetch_data"
        # It carries the price-target param (an array of {sku,url,competitor}).
        targets = next(p for p in cap.params if p.name == "targets")
        assert targets.type == "array"
        assert {f.name for f in targets.item_fields} == {"sku", "url", "competitor"}

    def test_tax_capabilities_need_session_and_are_not_generic_yet(self):
        for am in _TAX:
            cap = live_capability(am)
            assert cap is not None, f"{am} must be registered"
            assert cap.needs_session is True
            assert cap.session_role  # an FE hint for which login session binds it
            # Tax resolver wiring is a documented follow-up (file-based output).
            assert cap.generic_resolvable is False

    def test_list_live_capabilities_public_view_hides_internal_wiring(self):
        items = list_live_capabilities()
        assert len(items) == len(LIVE_CAPABILITIES)
        for it in items:
            assert set(it) == {
                "id", "access_method", "label", "description",
                "params", "needs_session", "session_role",
            }
            # internal resolution wiring must NOT leak to the FE
            assert "generic_resolvable" not in it
            assert "dedicated_resolver" not in it
            assert "activity" not in it

    def test_lookup_unknown_is_none(self):
        assert live_capability("nope") is None
        assert live_capability(None) is None
        assert live_capability(123) is None


# ── 2. canonical_fetch_params — all four sources ──────────────────────────────


class TestCanonicalAllSources:
    def test_live_carries_registered_access_method_and_params(self):
        out = canonical_fetch_params("live", skill_id="ag", prior={
            "access_method": _PRICE,
            "params": {"targets": [{"sku": "S1", "url": "https://x/y", "competitor": "tiki"}]},
        })
        assert out["source"] == "live"
        assert out["access_method"] == _PRICE
        assert out["params"]["targets"][0]["sku"] == "S1"

    def test_live_drops_unknown_access_method(self):
        # An access_method NOT in the registry is dropped (bare live — user must pick).
        out = canonical_fetch_params("live", skill_id="ag", prior={"access_method": "bogus"})
        assert out == {"source": "live"}

    def test_live_bare_when_no_access_method(self):
        assert canonical_fetch_params("live", skill_id="ag") == {"source": "live"}

    def test_live_filters_unknown_params(self):
        out = canonical_fetch_params("live", skill_id="ag", prior={
            "access_method": _PRICE, "params": {"targets": [], "evil": "x"},
        })
        # 'targets' is the only declared param; 'evil' is dropped (clean discipline).
        assert out["access_method"] == _PRICE
        assert "evil" not in out.get("params", {})

    def test_live_preserves_source_agnostic_carryover(self):
        out = canonical_fetch_params("live", skill_id="ag",
                                     prior={"format": "csv", "access_method": _PRICE})
        assert out["format"] == "csv"
        assert out["access_method"] == _PRICE

    def test_switch_live_to_upload_clears_live_keys(self):
        out = canonical_fetch_params("upload", skill_id="ag", prior={
            "source": "live", "access_method": _PRICE,
            "params": {"targets": [{"sku": "S"}]},
        })
        assert out["source"] == "upload"
        # the source-defining live key is gone (the stale-key risk).
        assert "access_method" not in out

    def test_switch_recording_to_live_drops_recording_id(self):
        out = canonical_fetch_params("live", skill_id="ag", prior={
            "source": "recording", "access_method": "browser_recording",
            "recording_id": "rec_abc",
        })
        assert out["source"] == "live"
        assert "recording_id" not in out
        # 'browser_recording' is not a registered live capability → dropped.
        assert "access_method" not in out

    def test_recording_carries_dynamic_params_and_phase_end(self):
        out = canonical_fetch_params("recording", skill_id="ag", prior={
            "recording_id": "rec_abc", "dynamic_params": {"from_Date": "2026-01-01"},
            "session_phase_end": 3,
        })
        assert out["recording_id"] == "rec_abc"
        assert out["dynamic_params"] == {"from_Date": "2026-01-01"}
        assert out["session_phase_end"] == 3

    def test_upload_carries_name_and_expected(self):
        out = canonical_fetch_params("upload", skill_id="ag",
                                     prior={"name": "cqt", "expected": ["a", "b"]})
        assert out == {"source": "upload", "name": "cqt", "expected": ["a", "b"]}


# ── 3. apply_fetch_config — per source, fail-loud ─────────────────────────────


def _fetch_spec(source: str, **params) -> dict:
    return {
        "skill_id": "ag",
        "operations": [
            {"id": "op_fetch", "kind": "fetch", "params": {"source": source, **params}},
            {"id": "op_other", "kind": "transform", "params": {}},
        ],
    }


def _op(spec: dict, op_id: str = "op_fetch") -> dict:
    return next(o for o in spec["operations"] if o["id"] == op_id)


class TestApplyFetchConfigLive:
    def test_live_config_persists_access_method_and_params(self):
        spec = _fetch_spec("live")
        out = apply_fetch_config(spec, "op_fetch", {
            "access_method": _PRICE,
            "params": {"targets": [{"sku": "S1", "url": "https://x/y"}]},
        })
        p = _op(out)["params"]
        assert p["source"] == "live"
        assert p["access_method"] == _PRICE
        assert p["params"]["targets"][0]["sku"] == "S1"

    def test_live_unknown_access_method_fails_loud(self):
        spec = _fetch_spec("live")
        with pytest.raises(FetchConfigError, match="không hỗ trợ năng lực live"):
            apply_fetch_config(spec, "op_fetch", {"access_method": "no_such_cap"})

    def test_live_bad_param_item_fails_loud(self):
        spec = _fetch_spec("live")
        # targets item missing required 'url' → fail-loud.
        with pytest.raises(FetchConfigError):
            apply_fetch_config(spec, "op_fetch", {
                "access_method": _PRICE, "params": {"targets": [{"competitor": "tiki"}]},
            })

    def test_live_targets_must_be_list(self):
        spec = _fetch_spec("live")
        with pytest.raises(FetchConfigError, match="danh sách"):
            apply_fetch_config(spec, "op_fetch", {
                "access_method": _PRICE, "params": {"targets": "not-a-list"},
            })


class TestApplyFetchConfigRecording:
    def test_recording_config_validates_and_persists(self):
        spec = _fetch_spec("recording", access_method="browser_recording",
                           recording_id="rec_abc")
        out = apply_fetch_config(spec, "op_fetch", {
            "dynamic_params": {"from_Date": "2026-01-01"}, "session_phase_end": 2,
        })
        p = _op(out)["params"]
        assert p["recording_id"] == "rec_abc"
        assert p["dynamic_params"] == {"from_Date": "2026-01-01"}
        assert p["session_phase_end"] == 2

    def test_recording_bad_session_phase_end_fails_loud(self):
        spec = _fetch_spec("recording", access_method="browser_recording",
                           recording_id="rec_abc")
        with pytest.raises(FetchConfigError):
            apply_fetch_config(spec, "op_fetch", {"session_phase_end": "not-an-int"})

    def test_recording_bad_dynamic_params_value_fails_loud(self):
        spec = _fetch_spec("recording", access_method="browser_recording",
                           recording_id="rec_abc")
        with pytest.raises(FetchConfigError):
            apply_fetch_config(spec, "op_fetch", {"dynamic_params": {"k": 123}})


class TestApplyFetchConfigUpload:
    def test_upload_config_persists_name_and_expected(self):
        spec = _fetch_spec("upload")
        out = apply_fetch_config(spec, "op_fetch", {"name": "cqt", "expected": ["a", "b"]})
        p = _op(out)["params"]
        assert p["source"] == "upload"
        assert p["name"] == "cqt"
        assert p["expected"] == ["a", "b"]

    def test_upload_blank_name_fails_loud(self):
        spec = _fetch_spec("upload")
        with pytest.raises(FetchConfigError, match="name"):
            apply_fetch_config(spec, "op_fetch", {"name": "   "})

    def test_upload_bad_expected_fails_loud(self):
        spec = _fetch_spec("upload")
        with pytest.raises(FetchConfigError, match="expected"):
            apply_fetch_config(spec, "op_fetch", {"expected": [1, 2, 3]})


class TestApplyFetchConfigMissingOp:
    def test_missing_op_raises_plain_valueerror_not_config_error(self):
        spec = _fetch_spec("live")
        with pytest.raises(ValueError) as ei:
            apply_fetch_config(spec, "op_nope", {"access_method": _PRICE})
        # plain ValueError (op-not-found → 404), NOT a FetchConfigError (→ 422)
        assert not isinstance(ei.value, FetchConfigError)


# ── 4. validate_live_config ───────────────────────────────────────────────────


class TestValidateLiveConfig:
    def test_unknown_method_lists_registered(self):
        with pytest.raises(FetchConfigError) as ei:
            validate_live_config("bogus", {})
        assert _PRICE in str(ei.value)  # the registered options are surfaced

    def test_valid_returns_clean_params(self):
        am, params = validate_live_config(_PRICE, {
            "targets": [{"sku": "S", "url": "u", "competitor": "c"}], "junk": 1,
        })
        assert am == _PRICE
        assert "junk" not in params  # unknown keys dropped
        assert params["targets"][0]["sku"] == "S"

    def test_required_item_field_missing_raises(self):
        with pytest.raises(FetchConfigError, match="bắt buộc"):
            validate_live_config(_PRICE, {"targets": [{"sku": "S"}]})  # missing url

    def test_capability_in_registry_map(self):
        assert _PRICE in LIVE_CAPABILITY_BY_METHOD
        for am in _TAX:
            assert am in LIVE_CAPABILITY_BY_METHOD
