"""HR-07b T-17 / R-22 — ``portal_session_api`` read per row of an input table.

Same offline harness as ``test_portal_session_api`` (real ``http_gateway.fetch`` on an
``httpx.MockTransport``, injected session seams). Every value below is synthetic.
"""
from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

from services.runtime.activities import portal_session_api as psa
from services.runtime.activities.portal_session_helpers import fill_path, path_slots
from services.runtime.specs.live_capabilities import validate_live_config
from services.tests.test_portal_session_api import (  # noqa: F401 - _pin_dns is autouse
    EXPIRED, FRESH, FRESH2, HOST, FakeRefresh, FakeSessionApi, FakeStore, _ctx, _no_sleep,
    _payload, _pin_dns, _state,
)

DETAIL = "/app/services/envelope/api/envelope/v2/model/{envelope_id}"


def _params(**over: Any) -> dict:
    base = {"portal": "econtract", "token_cookie": "access_token",
            "refresh_url": f"https://{HOST}/app/", "path": DETAIL,
            "rows_path": "header.fields", "each_input": "rows"}
    base.update(over)
    return base


def _fields(env: str) -> dict:
    return {"id": f"h-{env}", "header": {"fields": [
        {"name": "Ngày ký", "type": "Date", "value": "01-11-2026"},
        {"name": "Số tài liệu", "type": "String", "value": f"no-{env}"}]}}


class Detail:
    """MockTransport answering ``…/model/<id>`` with that envelope's header fields."""

    def __init__(self, status: int = 200) -> None:
        self.status, self.requests = status, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        env = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(self.status, json=_fields(env))

    def factory(self):
        return httpx.AsyncClient(transport=httpx.MockTransport(self))


def _ctx_rows(rows: Any, store: FakeStore | None = None) -> dict:
    ctx = _ctx(store)
    ctx["inputs"] = {**ctx["inputs"], "rows": rows}
    return ctx


def _run(rows: Any, *, portal: Detail | None = None, api: FakeSessionApi | None = None,
         refresh: FakeRefresh | None = None, params: dict | None = None,
         store: FakeStore | None = None) -> dict:
    portal = portal or Detail()
    return asyncio.run(psa.portal_session_api(
        _ctx_rows(rows, store), run_id=None,
        fetch={"source": "live", "access_method": "portal_session_api",
               "params": params or _params()},
        _client_factory=portal.factory, _session_api=api or FakeSessionApi([_payload(FRESH)]),
        _refresh=refresh or FakeRefresh(None), _sleep=_no_sleep))


# ── registry + pure helpers ──────────────────────────────────────────────────


def test_each_params_declared():
    _, clean = validate_live_config("portal_session_api", _params(max_items=10))
    assert clean["each_input"] == "rows" and clean["max_items"] == 10


def test_path_slots_and_fill():
    assert path_slots("/a/{x}/b/{y}/{x}") == ["x", "y"]
    assert path_slots("/q?{{session.claim.ui.login}}") == []
    assert fill_path(DETAIL, {"envelope_id": "Ab_9-z"}).endswith("/model/Ab_9-z")
    assert fill_path("/n/{n}", {"n": 42}) == "/n/42"


@pytest.mark.parametrize("value", ["../x", "a/b", "a?b=1", "", "a%2F", "x" * 129, None,
                                   True, 1.5, ["a"]])
def test_fill_path_refuses_unsafe_values_without_echoing_them(value):
    with pytest.raises(psa.PortalSessionError) as exc:
        fill_path(DETAIL, {"envelope_id": value})
    assert "envelope_id" in str(exc.value)
    if isinstance(value, str) and value:
        assert value not in str(exc.value)


# ── per-row read ─────────────────────────────────────────────────────────────


def test_one_get_per_row_with_slot_columns_added():
    portal, store = Detail(), FakeStore()
    rows = [{"envelope_id": "E1", "x": 1}, {"envelope_id": "E2"}, {"envelope_id": "E3"}]
    out = _run(rows, portal=portal, store=store)
    assert [r.url.path for r in portal.requests] == [
        f"/app/services/envelope/api/envelope/v2/model/E{i}" for i in (1, 2, 3)]
    recs = out["records"]
    assert len(recs) == 6
    assert {(r["envelope_id"], r["name"]) for r in recs} >= {("E2", "Ngày ký")}
    assert all(set(r) == {"name", "type", "value", "envelope_id"} for r in recs)
    (audit,) = store.audits
    assert audit["payload"] == {"portal": "econtract", "rows": 6, "pages": 3,
                                "refreshed": False, "items": 3}


def test_table_envelope_and_table_ref_read_through_maybe_resolve(monkeypatch):
    import pandas as pd

    from services.runtime.perf import table_transport

    envelope = {"__kind__": table_transport.FRAME_ENVELOPE_KIND,
                "columns": ["envelope_id"], "records": [{"envelope_id": "E7"}]}
    portal = Detail()
    _run(envelope, portal=portal)
    assert [r.url.path.rsplit("/", 1)[-1] for r in portal.requests] == ["E7"]

    ref = {"__kind__": table_transport.TABLE_REF_KIND, "uri": "s3://b/k.parquet"}
    monkeypatch.setattr(table_transport, "resolve_ref",
                        lambda r, columns=None: pd.DataFrame({"envelope_id": ["E8", "E9"]}))
    portal = Detail()
    out = _run(ref, portal=portal)
    assert [r["envelope_id"] for r in out["records"]][::2] == ["E8", "E9"]


def test_empty_table_no_session_no_call():
    api, portal, store = FakeSessionApi([_payload(FRESH)]), Detail(), FakeStore()
    assert _run([], portal=portal, api=api, store=store) == {"records": []}
    assert portal.requests == [] and api.read_calls == [] and api.key_calls == []
    assert store.audits[0]["payload"]["items"] == 0


def test_more_rows_than_max_items_refused_before_any_call():
    api, portal = FakeSessionApi([_payload(FRESH)]), Detail()
    rows = [{"envelope_id": f"E{i}"} for i in range(4)]
    with pytest.raises(psa.PortalSessionError, match="max_items"):
        _run(rows, portal=portal, api=api, params=_params(max_items=3))
    assert portal.requests == [] and api.read_calls == []
    with pytest.raises(psa.PortalSessionError, match="max_items"):
        _run(rows[:1], params=_params(max_items=psa.MAX_ITEMS_CEILING + 1))


def test_default_max_items_is_fifty():
    rows = [{"envelope_id": f"E{i}"} for i in range(psa.DEFAULT_MAX_ITEMS + 1)]
    with pytest.raises(psa.PortalSessionError, match="max_items"):
        _run(rows)


def test_bad_value_in_any_row_refused_before_any_call():
    api, portal = FakeSessionApi([_payload(FRESH)]), Detail()
    with pytest.raises(psa.PortalSessionError, match="slot_value_invalid:envelope_id"):
        _run([{"envelope_id": "E1"}, {"envelope_id": "../admin"}], portal=portal, api=api)
    assert portal.requests == [] and api.read_calls == []
    with pytest.raises(psa.PortalSessionError, match="slot_missing:envelope_id"):
        _run([{"other": "E1"}], portal=portal)


def test_slots_without_each_input_refused():
    params = {k: v for k, v in _params().items() if k != "each_input"}
    with pytest.raises(psa.PortalSessionError, match="path_slots_without_each_input"):
        _run([], params=params)


@pytest.mark.parametrize("rows, code", [
    ("not a table", "each_input_not_table"), ([1, 2], "each_input_not_table")])
def test_input_must_be_a_table(rows, code):
    with pytest.raises(psa.PortalSessionError, match=code):
        _run(rows)


def test_missing_input_refused():
    ctx = _ctx()
    with pytest.raises(psa.PortalSessionError, match="each_input_missing:rows"):
        asyncio.run(psa.portal_session_api(
            ctx, run_id=None, fetch={"params": _params()},
            _client_factory=Detail().factory, _session_api=FakeSessionApi([_payload(FRESH)]),
            _refresh=FakeRefresh(None), _sleep=_no_sleep))


def test_slot_column_clash_refused():
    with pytest.raises(psa.PortalSessionError, match="slot_column_clash"):
        _run([{"id": "E1"}], params=_params(rows_path=".", path="/app/x/{id}"),
             portal=_ListOfIds())


class _ListOfIds(Detail):
    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(200, json=[{"id": "same-name-as-slot"}])


class _RenewOnFirst(Detail):
    """The gateway renews the expired token on the first call (``Set-Cookie``)."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        res = super().__call__(request)
        if len(self.requests) == 1:
            res.headers["set-cookie"] = f"access_token={FRESH2}; Path=/"
        return res


def test_expired_token_renewed_server_side_once_for_all_rows():
    api, refresh, portal = (FakeSessionApi([_payload(EXPIRED, 7)]), FakeRefresh(None),
                            _RenewOnFirst())
    _run([{"envelope_id": "E1"}, {"envelope_id": "E2"}], portal=portal, api=api,
         refresh=refresh)
    assert refresh.calls == [] and len(api.writes) == 1
    assert f"access_token={FRESH2}" in portal.requests[1].headers["cookie"]


def test_logged_out_mid_list_refreshes_once_then_parks():
    from services.runtime.operations.base import AwaitingLoginError

    portal, refresh = Detail(status=401), FakeRefresh(_state(FRESH2))
    with pytest.raises(AwaitingLoginError):
        _run([{"envelope_id": "E1"}, {"envelope_id": "E2"}], portal=portal, refresh=refresh)
    assert len(refresh.calls) == 1 and len(portal.requests) == 2  # E1 twice, E2 never


def test_http_error_on_a_row_fails_loud():
    with pytest.raises(psa.PortalSessionError, match="http_404"):
        _run([{"envelope_id": "E1"}], portal=Detail(status=404))
