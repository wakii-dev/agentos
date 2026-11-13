from datetime import datetime, timezone

import pytest

from services.runtime.recording_params import (
    RecordingParamError,
    resolve_param_config,
    validate_param_config,
)


def test_validate_param_config_returns_exact_public_shape():
    assert validate_param_config([
        {"key": "branch", "mode": "fixed", "value": "HN", "ignored": "x"},
        {"key": "from_Date", "mode": "relative", "relative": "d-1"},
        {"key": "keyword", "mode": "runtime"},
    ]) == [
        {"key": "branch", "mode": "fixed", "value": "HN"},
        {"key": "from_Date", "mode": "relative", "relative": "d-1"},
        {"key": "keyword", "mode": "runtime"},
    ]


@pytest.mark.parametrize("params", [
    [{"key": "x", "mode": "unknown"}],
    [{"key": "x", "mode": "fixed"}],
    [{"key": "x", "mode": "runtime"}, {"key": "x", "mode": "runtime"}],
])
def test_validate_param_config_fails_loud(params):
    with pytest.raises(RecordingParamError):
        validate_param_config(params)


def test_resolve_modes_and_relative_alias_with_captured_format():
    got = resolve_param_config(
        [
            {"key": "branch", "mode": "fixed", "value": "HCM"},
            {"key": "query", "mode": "runtime"},
            {"key": "from_Date", "mode": "relative", "relative": "mtd"},
        ],
        {"branch": "ignored", "query": "invoice", "legacy": 7},
        formats={"from_Date": "dd/MM/yyyy"},
        now=datetime(2026, 9, 15, tzinfo=timezone.utc),
    )
    assert got == {
        "branch": "HCM", "query": "invoice", "legacy": "7", "from_Date": "01/09/2026"
    }


def test_runtime_mode_missing_value_fails_loud():
    with pytest.raises(RecordingParamError, match="missing runtime parameter: query"):
        resolve_param_config([{"key": "query", "mode": "runtime"}], {})


def test_empty_config_preserves_legacy_values():
    assert resolve_param_config([], {"from_Date": "2026-09-14"}) == {
        "from_Date": "2026-09-14"
    }


def test_skill_recordings_declares_jsonb_param_column():
    # v2 added ``dynamic_param_config`` with an idempotent ``ADD COLUMN IF NOT EXISTS``
    # in ``migrations/agent_recordings``; v3 declares it INLINE in the single-owner  naming-ignore: names the deleted v2 module
    # CREATE TABLE (``migrations/agentos_core`` → ``_core_ddl_workforce.RECORDINGS``)
    # and that v2 module was deleted with the rest of the history steps. Same
    # guarantee, asserted against the owner that exists.
    from services.runtime.migrations._core_ddl_workforce import RECORDINGS

    ddl = " ".join(" ".join(s.split()) for s in RECORDINGS)
    assert "CREATE TABLE IF NOT EXISTS skill_recordings" in ddl
    assert "dynamic_param_config JSONB NOT NULL DEFAULT '[]'::jsonb" in ddl
