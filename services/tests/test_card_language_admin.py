"""TD-1964 / IR-R2b-1 — admin API for the per-tenant intent-routing settings
(``/admin/intent-settings``, panel "Định tuyến ý định" on ``/admin/settings``).

Red when reverted:
  * the route is mounted (404 otherwise) and default-DENY (403 for a non-admin);
  * ``intent.card_language_mode`` round-trips: PUT → DB → GET row ``source=db`` → the
    per-turn reader (``intent.config.load``) sees it; ``null`` resets to the default;
  * ``intent.effectful_margin`` is a bounded float: in-range saves, out-of-range / wrong
    type / bool are refused with nothing written;
  * every write leaves one ``admin.intent_setting.set`` audit row with before/after;
  * an unknown key is 400 ``UNKNOWN_FLAG``;
  * ``intent.derive_hosts.<name>`` (spec access-request-chat-self-service T-17): one ``str``
    row per ``hosts_config`` a PUBLISHED workflow of THE tenant declares (fail-closed ""
    until set) or a value is stored for; a write is checked entry by entry with the reader's
    host rule (malformed ⇒ 422, nothing stored), lands in ``intent.config.derive_hosts``,
    ``null`` removes; a name the reader refuses is 400; a stored bad entry shows ``invalid``
    with the value the reader really applies.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.runtime.intent import config as intent_config
from services.runtime.intent.slot_derive import DERIVE_KEY
from services.runtime.intent_admin_settings import DERIVE_HOSTS_MAX_LEN, EFFECTFUL_MARGIN_MAX
from services.runtime.tenant_config_store import get_value, set_value

_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"
_TENANT = "fptshop"
_URL = "/admin/intent-settings"
_MODE = intent_config.KEY_CARD_LANGUAGE_MODE
_MARGIN = intent_config.KEY_EFFECTFUL_MARGIN
_INTAKE = intent_config.KEY_TICKET_INTAKE_WORKFLOW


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
                         intent_config.KEY_SLOT_MODEL_FILL, _INTAKE}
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
    (_INTAKE, "wf ams w1 01"),
    (_INTAKE, "x" * 129),
    (_INTAKE, 7),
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


# --- intent.derive_hosts.<name> (spec access-request-chat-self-service T-17) -------------

_FIXED = {_MODE, _MARGIN, intent_config.KEY_DECISION_ENABLED, intent_config.KEY_SLOT_MODEL_FILL,
          _INTAKE}
_JIRA_KEY = intent_config.KEY_DERIVE_HOSTS_PREFIX + "jira"
_WIKI_KEY = intent_config.KEY_DERIVE_HOSTS_PREFIX + "confluence"
_JIRA, _WIKI = "jira.example.test", "wiki.example.test"
_D_JIRA = {"from_url": {"hosts_config": "jira", "path": ["/browse/{value}-{_}"]}}


def _workflow(wf_id: str, tenant: str, status: str, *derive: dict) -> None:
    """A workflow row with one ``x-agentos-derive`` input per ``derive`` declaration."""
    inputs = [{"name": f"in_{i}", DERIVE_KEY: d} for i, d in enumerate(derive)]
    with get_store()._conn() as c, c.cursor() as cur:
        cur.execute("INSERT INTO workflows (id, tenant_id, name, owner_sub, visibility, status,"
                    " definition_json) VALUES (%s, %s, %s, 'finance.lead', 'tenant', %s,"
                    " %s::jsonb)", (wf_id, tenant, wf_id, status, json.dumps({"inputs": inputs})))


def test_a_declared_hosts_config_is_one_row_allowing_nothing_until_set(client):
    _workflow("wf_t17_pub", _TENANT, "published", _D_JIRA,
              {"from_url": {"path": ["/x/{value}/"]}})  # malformed: no hosts_config
    _workflow("wf_t17_draft", _TENANT, "draft",
              {"from_url": {"hosts_config": "drafted", "query": "id"}})
    _workflow("wf_t17_other", "long_chau", "published",
              {"from_url": {"hosts_config": "elsewhere", "query": "id"}})
    rows = _rows(client)
    assert set(rows) - _FIXED == {_JIRA_KEY}
    row = rows[_JIRA_KEY]
    assert (row["kind"], row["group"], row["value"], row["source"], row["seed_value"]) == (
        "str", "intent", "", "default", "")
    assert row["max_len"] == DERIVE_HOSTS_MAX_LEN
    assert intent_config.derive_hosts(_TENANT, "jira") == frozenset()


def test_derive_hosts_round_trip_to_the_reader_and_are_audited(client):
    _workflow("wf_t17_pub", _TENANT, "published", _D_JIRA)
    n0 = len(_audits())
    resp = _put(client, _JIRA_KEY, f"{_JIRA.upper()}, {_JIRA}:8443 {_JIRA}")
    assert resp.status_code == 200, resp.text
    row = {r["key"]: r for r in resp.json()["settings"]}[_JIRA_KEY]
    assert (row["value"], row["source"]) == (f"{_JIRA}, {_JIRA}:8443", "db")
    _bust()
    assert intent_config.derive_hosts(_TENANT, "jira") == frozenset({_JIRA, f"{_JIRA}:8443"})
    audits = _audits()
    assert len(audits) == n0 + 1
    p = _payload(audits[0])
    assert (p["key"], p["before"], p["after"], p["after_source"]) == (
        _JIRA_KEY, "", f"{_JIRA}, {_JIRA}:8443", "db")
    # null removes: nothing is allowed again; the declared row stays
    assert _put(client, _JIRA_KEY, None).status_code == 200
    _bust()
    assert _rows(client)[_JIRA_KEY]["source"] == "default"
    assert intent_config.derive_hosts(_TENANT, "jira") == frozenset()


def test_any_valid_name_is_writable_and_listed_while_a_value_is_stored(client):
    """The e2e / CI door: ``PUT {tenant_id, key: "intent.derive_hosts.<name>", value}``
    works before any workflow declares the name; the row lives while a value is stored."""
    resp = _put(client, _WIKI_KEY, _WIKI)
    assert resp.status_code == 200, resp.text
    assert _rows(client)[_WIKI_KEY]["value"] == _WIKI
    _bust()
    assert intent_config.derive_hosts(_TENANT, "confluence") == frozenset({_WIKI})
    assert intent_config.all_derive_hosts(_TENANT) == frozenset({_WIKI})  # the redactor's set
    assert _put(client, _WIKI_KEY, None).status_code == 200
    assert _WIKI_KEY not in _rows(client)


@pytest.mark.parametrize("value,named", [
    (f"{_JIRA} bad_host!", "bad_host!"),
    (f"https://{_JIRA}/browse", "https://"),
    (5, "expected a string"),
    (True, "expected a string"),
    ("a" * (DERIVE_HOSTS_MAX_LEN + 1), str(DERIVE_HOSTS_MAX_LEN)),
])
def test_a_malformed_host_list_is_refused_and_nothing_is_written(client, value, named):
    n0 = len(_audits())
    resp = _put(client, _JIRA_KEY, value)
    assert resp.status_code == 422, resp.text
    assert named in resp.json()["detail"]
    assert len(_audits()) == n0
    assert get_value(get_store(), _TENANT, _JIRA_KEY) is None


@pytest.mark.parametrize("key", ["intent.derive_hosts.", "intent.derive_hosts.Jira",
                                 "intent.derive_hosts.../x", "intent.derive_hostsjira"])
def test_a_derive_hosts_key_whose_name_the_reader_refuses_is_unknown(client, key):
    resp = _put(client, key, _JIRA)
    assert resp.status_code == 400 and resp.json().get("code") == "UNKNOWN_FLAG"
    assert get_value(get_store(), _TENANT, key) is None


def test_a_stored_malformed_entry_shows_what_the_reader_applies(client):
    set_value(get_store(), _TENANT, _JIRA_KEY, f"{_JIRA} bad_host!")  # e.g. an old SQL write
    row = _rows(client)[_JIRA_KEY]
    assert (row["source"], row["value"], row["stored_raw"]) == (
        "invalid", _JIRA, f"{_JIRA} bad_host!")
    assert "bad_host!" in row["error"]
    _bust()
    assert intent_config.derive_hosts(_TENANT, "jira") == frozenset({_JIRA})


def test_ticket_intake_workflow_round_trips_to_the_reader_and_is_audited(client):
    """#2201 / spec ams-use-case-contract R-8: the key the chat intake reads is settable
    through the one admin path (it was read-only in code before — no way to switch it on)."""
    row = _rows(client)[_INTAKE]
    assert (row["kind"], row["value"], row["source"]) == ("str", "", "default")
    assert intent_config.ticket_intake_workflow(_TENANT) is None
    n0 = len(_audits())
    resp = _put(client, _INTAKE, "wf_ams_w1_01.fptshop")
    assert resp.status_code == 200, resp.text
    _bust()
    assert intent_config.ticket_intake_workflow(_TENANT) == "wf_ams_w1_01.fptshop"
    assert len(_audits()) == n0 + 1
    assert _put(client, _INTAKE, None).status_code == 200
    _bust()
    assert intent_config.ticket_intake_workflow(_TENANT) is None
