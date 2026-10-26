"""TD-1964 / IR-R2b-1 — admin API for the per-tenant intent-routing settings
(``/admin/intent-settings``, panel "Định tuyến ý định" on ``/admin/settings``).

Red when reverted:
  * the route is mounted (404 otherwise) and default-DENY (403 for a non-admin);
  * ``intent.card_language_mode`` round-trips: PUT → DB → GET row ``source=db`` → the
    per-turn reader (``intent.config.load``) sees it; ``null`` resets to the default;
  * ``intent.effectful_margin`` is a bounded float: in-range saves, out-of-range / wrong
    type / bool are refused with nothing written;
  * every write leaves one ``admin.intent_setting.set`` audit row with before/after;
  * an unknown key is 400 ``UNKNOWN_FLAG``.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.runtime.intent import config as intent_config
from services.runtime.intent_admin_settings import EFFECTFUL_MARGIN_MAX

_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"
_TENANT = "fptshop"
_URL = "/admin/intent-settings"
_MODE = intent_config.KEY_CARD_LANGUAGE_MODE
_MARGIN = intent_config.KEY_EFFECTFUL_MARGIN


def _bust() -> None:
    from services.runtime.sot_cache import invalidate
    invalidate("tenant_config")


@pytest.fixture(autouse=True)
def _clean():
    _bust()
    yield
    _bust()


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(user: str = _ADMIN) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(user)}"}


def _rows(client) -> dict[str, dict]:
    resp = client.get(_URL, params={"tenant_id": _TENANT}, headers=_hdr())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["tenant_id"] == _TENANT
    return {r["key"]: r for r in body["settings"]}


def _put(client, key: str, value, user: str = _ADMIN):
    return client.put(_URL, json={"tenant_id": _TENANT, "key": key, "value": value},
                      headers=_hdr(user))


def _audits() -> list[dict]:
    rows = get_store().list_audit(page_size=200)[0]
    return [r for r in rows if r.get("event_type") == "admin.intent_setting.set"]


def _payload(row: dict) -> dict:
    import json
    p = row.get("payload")
    return json.loads(p) if isinstance(p, str) else p


def test_defaults_are_listed_with_their_shape(client):
    rows = _rows(client)
    assert set(rows) == {_MODE, _MARGIN, intent_config.KEY_DECISION_ENABLED,
                         intent_config.KEY_SLOT_MODEL_FILL}
    mode, margin = rows[_MODE], rows[_MARGIN]
    assert (mode["kind"], mode["value"], mode["source"]) == ("enum", "vi", "default")
    assert set(mode["choices"]) == {"vi", "en", "bilingual"}
    assert (margin["kind"], margin["source"]) == ("float", "default")
    assert margin["value"] == intent_config.DEFAULT_EFFECTFUL_MARGIN
    assert (margin["minimum"], margin["maximum"]) == (0.0, EFFECTFUL_MARGIN_MAX)


def test_non_admin_is_denied(client):
    assert client.get(_URL, params={"tenant_id": _TENANT},
                      headers=_hdr(_NON_ADMIN)).status_code == 403
    assert _put(client, _MODE, "en", user=_NON_ADMIN).status_code == 403


def test_card_language_round_trips_to_the_reader_and_is_audited(client):
    n0 = len(_audits())
    resp = _put(client, _MODE, "bilingual")
    assert resp.status_code == 200, resp.text
    row = {r["key"]: r for r in resp.json()["settings"]}[_MODE]
    assert (row["value"], row["source"]) == ("bilingual", "db")
    _bust()
    assert intent_config.load(_TENANT).card_language_mode == "bilingual"
    audits = _audits()
    assert len(audits) == n0 + 1
    p = _payload(audits[0])
    assert (p["key"], p["before"], p["after"], p["after_source"]) == (
        _MODE, "vi", "bilingual", "db")
    # null resets to the default
    assert _put(client, _MODE, None).status_code == 200
    _bust()
    assert _rows(client)[_MODE]["source"] == "default"
    assert intent_config.load(_TENANT).card_language_mode == "vi"


def test_effectful_margin_round_trips_to_the_reader(client):
    resp = _put(client, _MARGIN, 0.05)
    assert resp.status_code == 200, resp.text
    assert _rows(client)[_MARGIN]["value"] == 0.05
    _bust()
    assert intent_config.load(_TENANT).effectful_margin == 0.05
    assert _payload(_audits()[0])["after"] == 0.05
    assert _put(client, _MARGIN, 0).status_code == 200  # an int is a valid float
    assert _put(client, _MARGIN, None).status_code == 200


@pytest.mark.parametrize("key,value", [
    (_MARGIN, EFFECTFUL_MARGIN_MAX + 0.01),
    (_MARGIN, -0.01),
    (_MARGIN, "0.05"),
    (_MARGIN, True),
    (_MODE, "fr"),
    (_MODE, 1),
])
def test_bad_values_are_refused_and_nothing_is_written(client, key, value):
    n0 = len(_audits())
    resp = _put(client, key, value)
    assert resp.status_code == 422, resp.text
    assert len(_audits()) == n0
    assert _rows(client)[key]["source"] == "default"


def test_unknown_key_is_400(client):
    resp = _put(client, "intent.tau_route", 0.5)
    assert resp.status_code == 400
    assert resp.json().get("code") == "UNKNOWN_FLAG"
