from __future__ import annotations

import pytest

from services.api._provisional_recording_binding import (
    RecordingBindingAmbiguous,
    _mapping,
)
from services.api._recording_shared import RecordingStartBody
from services.api.routes_recording_library import (
    _persist_test_result,
    _read_test_result,
    _touch_heartbeat,
)
from services.runtime.ai._intake_build_parts import build_portal_skill
from services.runtime.migrations._core_ddl_workforce import RECORDINGS
from services.runtime.migrations.workflow_session_bindings import (
    POSTGRES_WORKFLOW_SESSION_BINDINGS,
)


def _worker(worker_id: str, source_key: str | None, url: str | None) -> dict:
    return {"worker_id": worker_id, "source_key": source_key, "target_url": url}


def test_source_key_wins_over_declaration_order() -> None:
    recordings = [
        {"id": "r2", "source_key": "src2", "target_url": "https://same.example/b"},
        {"id": "r1", "source_key": "src1", "target_url": "https://same.example/a"},
    ]
    workers = [
        _worker("a1", "src1", "https://same.example/a"),
        _worker("a2", "src2", "https://same.example/b"),
    ]
    assert [(r["id"], a["worker_id"]) for r, a in _mapping(recordings, workers)] == [
        ("r2", "a2"), ("r1", "a1")]


def test_unique_host_then_order_fallback() -> None:
    recordings = [
        {"id": "host", "target_url": "https://portal-a.example/report"},
        {"id": "fallback", "target_url": None},
    ]
    workers = [
        _worker("a_other", None, "https://portal-b.example"),
        _worker("a_host", None, "https://portal-a.example/login"),
    ]
    assert [(r["id"], a["worker_id"]) for r, a in _mapping(recordings, workers)] == [
        ("host", "a_host"), ("fallback", "a_other")]


def test_duplicate_explicit_source_identity_fails_loud() -> None:
    with pytest.raises(RecordingBindingAmbiguous, match="multiple fetch skills"):
        _mapping(
            [{"id": "r", "source_key": "src"}, {"id": "r2", "source_key": "other"}],
            [_worker("a1", "src", None), _worker("a2", "src", None)],
        )


def test_portal_factory_preserves_source_identity() -> None:
    spec, _node, session = build_portal_skill(0, {
        "name": "ERP", "kind": "portal", "source_key": "src_erp",
        "target_url": "https://erp.example/export",
    })
    params = spec["operations"][0]["params"]
    assert params["source_key"] == session["source_key"] == "src_erp"
    assert params["target_url"] == session["target_url"]


def test_provisional_schema_is_additive_and_constrained() -> None:
    assert RecordingStartBody(target_url="https://example", source_key="src1").source_key == "src1"
    # v3: the recording DDL moved into the single owner ``migrations/agentos_core``
    # (rendered from ``_core_ddl_workforce.RECORDINGS``); the v2 module
    # ``migrations/agent_recordings`` was deleted with the rest of the v2 history  naming-ignore: names the deleted v2 module
    # steps. Same two guarantees, canonical v3 names:
    #   chk_skill_recordings_owner             (was agent_recordings_owner_check)  naming-ignore: v2 constraint name, for traceability
    #   idx_skill_recordings_draft_source_version (was idx_recordings_draft_source_version)
    recording_ddl = "\n".join(RECORDINGS)
    binding_ddl = "\n".join(POSTGRES_WORKFLOW_SESSION_BINDINGS)
    assert "chk_skill_recordings_owner" in recording_ddl
    assert "idx_skill_recordings_draft_source_version" in recording_ddl
    assert "idx_wsb_draft_source" in binding_ddl
    assert "wsb_scope_identity_check" in binding_ddl


class _Cursor:
    pass


class _Conn:
    def __enter__(self):
        return _Cursor()

    def __exit__(self, *_args):
        return None


class _Store:
    def __init__(self, row=None):
        self.row = row
        self.calls = []

    def _conn(self):
        return _Conn()

    def _json(self, value):
        return value

    def _exec(self, _cursor, sql, params):
        self.calls.append((sql, params))

    def _fetchone(self, _cursor, sql, params):
        self.calls.append((sql, params))
        return self.row


def test_test_run_storage_uses_source_key_only_when_explicitly_allowed() -> None:
    store = _Store(row={"test_result": {"status": "running"}})
    _persist_test_result(
        store, skill_id="src1", recording_id="rec1", tid="tenant1",
        payload={"status": "running"}, allow_provisional=True,
    )
    assert "source_key=%s" in store.calls[-1][0]
    assert store.calls[-1][1][-3:] == ("src1", "src1", "tenant1")
    found, result = _read_test_result(
        store, "src1", "rec1", "tenant1", allow_provisional=True,
    )
    assert found and result == {"status": "running"}
    assert "source_key=%s" in store.calls[-1][0]


def test_heartbeat_v1_stays_worker_strict_and_provisional_is_source_aware() -> None:
    store = _Store()
    _touch_heartbeat(
        store, skill_id="legacy", recording_id="rec1", tid="tenant1",
        invocation_id="inv1", ts="2026-01-01T00:00:00+00:00",
    )
    assert "source_key" not in store.calls[-1][0]
    _touch_heartbeat(
        store, skill_id="src1", recording_id="rec2", tid="tenant1",
        invocation_id="inv2", ts="2026-01-01T00:00:00+00:00",
        allow_provisional=True,
    )
    assert "(skill_id=%s OR source_key=%s)" in store.calls[-1][0]
