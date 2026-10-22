"""Shared setup for the `test_teach_rec_{replay,probe,trial}*` suites (spec
teach-recorded-workflow-e2e T-4). Real Postgres, real SQL; only the object store and
the FPT Chat send are replaced (no MinIO / chat in the unit harness) — at the module
attributes the code under test reads, so the boundary logic around them stays real.
"""
from __future__ import annotations

import itertools
import json
from typing import Any

import pytest

from services.runtime.devices import artifacts
from services.tests._de_support import (
    OWNER, TENANT, device_client, device_env, ensure_pairing_schema,
    register_device_permissions,
)

register_device_permissions()

INTERNAL_TOKEN = "test-internal-token"  # noqa: S105 - test fixture, not a secret

#: A download recording (no form submit): navigate, pick the period, download.
DOWNLOAD_STEPS: list[dict] = [
    {"seq": 1, "action": "navigate", "url": "https://portal.example.test/report"},
    {"seq": 2, "action": "input", "value": "{{runtime.date_from}}",
     "selectors": [{"strategy": "css", "value": "#from"}]},
    {"seq": 3, "action": "select", "value": "{{runtime.branch}}",
     "selectors": [{"strategy": "css", "value": "#branch"}]},
    {"seq": 4, "action": "click", "selectors": [{"strategy": "text", "value": "Tải về"}]},
]
#: A form-submit recording: fill, submit (marked), read the result back.
WRITE_STEPS: list[dict] = [
    {"seq": 1, "action": "navigate", "url": "https://portal.example.test/form"},
    {"seq": 2, "action": "input", "value": "{{runtime.amount}}",
     "selectors": [{"strategy": "css", "value": "#amount"}]},
    {"seq": 3, "action": "click", "submits": True,
     "selectors": [{"strategy": "text", "value": "Gửi"}]},
    {"seq": 4, "action": "read_text", "result_field": "code",
     "selectors": [{"strategy": "css", "value": "#code"}]},
]


def typed_schema(**extra: Any) -> dict:
    """A `schema_version` 2 parameter schema (D-5) + expectations."""
    return {
        "schema_version": 2,
        "params": [
            {"key": "date_from", "label": "Từ ngày", "type": "date", "format": "dd/MM/yyyy",
             "required": True, "mode": "runtime", "bind": {"step_seq": 2, "field": "value"}},
            {"key": "branch", "label": "Chi nhánh", "type": "enum",
             "enum_values": ["HN", "DN", "HCM"], "required": True, "mode": "iterate",
             "bind": {"step_seq": 3, "field": "value"}},
        ],
        "expectations": {"file_kind": "xlsx", "required_columns": ["Mã", "Số tiền"],
                         "row_range": {"min": 1, "max": 100}},
        **extra,
    }


def seed_recording(pg_store, *, recording_id: str, steps: list[dict], config: Any,
                   version: int = 1, session: str = "ts_teach_rec", tenant_id: str = TENANT,
                   target_url: str | None = "https://portal.example.test/report",
                   effect: str | None = "read") -> str:
    """``effect`` defaults to ``read`` (a download the teacher classified read, TD-0674 —
    as ``_de_support.seed_recording``); a form recording passes ``None`` (unclassified
    ⇒ write) or ``write``."""
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO skill_recordings (id, tenant_id, version, current_version, "
            "recorded_steps, recorded_by, status, team_session_id, source_key, target_url, "
            "dynamic_param_config, effect) VALUES (?,?,?,?,?,?,'draft',?,?,?,?,?)",
            (recording_id, tenant_id, version, version, pg_store._json(steps), OWNER,
             session, recording_id, target_url, json.dumps(config), effect))
    return recording_id


def teach_session(owner: str = OWNER) -> str:
    from services.api.teams_session_store import get_teams_session_store

    return get_teams_session_store().create_session(TENANT, owner=owner, name="phiên dạy")


@pytest.fixture()
def signer(monkeypatch):
    counter = itertools.count(1)

    def fake(object_key, *, content_type=None):
        return {"url": f"https://s3.test/{object_key}?sig={next(counter)}",
                "method": "PUT", "object_key": object_key, "bucket": "b",
                "expires_in": 900,
                "headers": {"Content-Type": content_type} if content_type else {}}

    monkeypatch.setattr(artifacts, "presign_put", fake)
    return fake


@pytest.fixture()
def client(pg_store, monkeypatch, signer):
    device_env(monkeypatch)
    monkeypatch.setenv("AGENTOS_EDGE_INTERNAL_TOKEN", INTERNAL_TOKEN)
    from services.api import teams_session_store

    monkeypatch.setenv("AGENTOS_DB_URL", pg_store.dsn)
    teams_session_store.reset_store()
    ensure_pairing_schema(pg_store)
    yield from device_client(pg_store)


@pytest.fixture()
def sent(monkeypatch):
    """Capture FPT Chat sends (the one notification path) instead of calling out."""
    from services.notifications import service

    out: list = []

    def fake(recipients, text, *, tenant_id=None, **_kw):
        out.append({"recipients": list(recipients), "text": text, "tenant_id": tenant_id})
        return service.NotificationResult(sent=True, recipients_count=len(recipients))

    monkeypatch.setattr(service, "send_text", fake)
    return out


def internal_post(api, path: str, body: dict) -> dict:
    response = api.post(path, json=body, headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"})
    assert response.status_code == 200, response.text
    return response.json()


def rows(pg_store, sql: str, params: tuple = ()) -> list[dict]:
    with pg_store._conn() as c:
        return [dict(r) for r in pg_store._fetchall(c, sql, params)]


__all__ = ["DOWNLOAD_STEPS", "INTERNAL_TOKEN", "WRITE_STEPS", "client", "internal_post",
           "rows", "seed_recording", "sent", "signer", "teach_session", "typed_schema"]
