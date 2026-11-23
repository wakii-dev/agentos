"""Display order of ``GET /approvals`` (spec approvals-filter-v2 R-5, #2309).

Red if: the key ignores ``decided_at`` for a settled row / uses it for a pending one · the two
orders are not exact mirrors · a row with no readable time is not last in BOTH orders · no
``sort`` re-orders the list (client cũ phải nhận đúng thứ tự cũ) · an unknown ``sort`` is
ignored instead of 422 · the sort runs BEFORE the cross-tenant merge · it is applied before the
filter instead of after it.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services.api._approval_filters import SORT_ORDERS, parse_filter_params
from services.api._approval_sort import sort_approvals, sort_key
from services.tests.test_approval_filters import (  # noqa: F401  (fixtures + helpers of the route tests)
    OTHER_TENANT, _approval, _expect, _get, _list, client, seeded,
)


def _row(approval_id: str, *, terminal=False, created="2026-11-10T09:00:00+00:00",
         surfaced=None, decided=None) -> dict:
    return {"approval_id": approval_id, "terminal": terminal, "created_at": created,
            "surfaced_at": surfaced, "decided_at": decided}


def _ids(rows) -> list[str]:
    return [r["approval_id"] for r in rows]


# ── pure: the key ──────────────────────────────────────────────────────────────

def test_a_settled_row_is_placed_by_decided_at():
    row = _row("a", terminal=True, created="2026-11-01T00:00:00+00:00",
               surfaced="2026-11-02T00:00:00+00:00", decided="2026-11-09T00:00:00+00:00")
    assert sort_key(row) == datetime(2026, 11, 9, tzinfo=timezone.utc)  # red if decided_at is ignored


def test_a_pending_row_ignores_a_partial_signature_decided_at():
    row = _row("a", terminal=False, created="2026-11-01T00:00:00+00:00",
               surfaced="2026-11-02T00:00:00+00:00", decided="2026-11-09T00:00:00+00:00")
    assert sort_key(row) == datetime(2026, 11, 2, tzinfo=timezone.utc)  # surfaced_at, not decided_at


def test_key_falls_back_surfaced_then_created_and_a_settled_row_without_decided_at():
    assert sort_key(_row("a", surfaced="2026-11-03T00:00:00+00:00")) == datetime(
        2026, 11, 3, tzinfo=timezone.utc)
    assert sort_key(_row("a", created="2026-11-01T00:00:00+00:00")) == datetime(
        2026, 11, 1, tzinfo=timezone.utc)
    legacy = _row("a", terminal=True, created="2026-11-01T00:00:00+00:00", decided=None)
    assert sort_key(legacy) == datetime(2026, 11, 1, tzinfo=timezone.utc)  # OQ-2 fallback


def test_key_compares_instants_across_offsets_and_reads_naive_as_utc():
    plus7 = sort_key(_row("a", created="2026-11-05T01:00:00+07:00"))  # = 2026-11-04T18:00Z
    naive = sort_key(_row("b", created="2026-11-04T17:00:00"))
    assert plus7 > naive


def test_key_is_none_when_no_time_is_readable():
    assert sort_key({"approval_id": "x", "created_at": "garbage"}) is None
    assert sort_key({"approval_id": "x"}) is None


# ── pure: the order ────────────────────────────────────────────────────────────

ROWS = [
    _row("p_old", created="2026-11-01T00:00:00+00:00"),
    _row("s_new", terminal=True, created="2026-11-02T00:00:00+00:00", decided="2026-11-20T00:00:00+00:00"),
    _row("p_mid", created="2026-11-10T00:00:00+00:00"),
    _row("s_mid", terminal=True, created="2026-11-03T00:00:00+00:00", decided="2026-11-15T00:00:00+00:00"),
]


def test_newest_and_oldest_are_exact_mirrors():
    newest = _ids(sort_approvals(ROWS, "newest"))
    assert newest == ["s_new", "s_mid", "p_mid", "p_old"]
    assert _ids(sort_approvals(ROWS, "oldest")) == newest[::-1]


def test_ties_break_on_approval_id_and_the_orders_still_mirror():
    tied = [_row(i, created="2026-11-10T00:00:00+00:00") for i in ("b", "a", "c")]
    assert _ids(sort_approvals(tied, "newest")) == ["c", "b", "a"]
    assert _ids(sort_approvals(tied, "oldest")) == ["a", "b", "c"]


def test_a_row_without_a_readable_time_is_last_in_both_orders():
    rows = [_row("ok_1"), {"approval_id": "bad", "created_at": None}, _row("ok_2", created="2026-11-11T00:00:00+00:00")]
    assert _ids(sort_approvals(rows, "newest")) == ["ok_2", "ok_1", "bad"]
    assert _ids(sort_approvals(rows, "oldest")) == ["ok_1", "ok_2", "bad"]


def test_no_sort_returns_the_very_same_list_untouched():
    rows = list(ROWS)
    assert sort_approvals(rows, None) is rows
    assert _ids(rows) == _ids(ROWS)


def test_sorting_does_not_mutate_its_input_nor_drop_a_row():
    before = list(ROWS)
    out = sort_approvals(ROWS, "oldest")
    assert ROWS == before and sorted(_ids(out)) == sorted(_ids(ROWS))


# ── pure: the parameter ────────────────────────────────────────────────────────

def test_parse_sort_accepts_the_two_orders_and_treats_blank_as_absent():
    assert SORT_ORDERS == ("newest", "oldest")
    assert parse_filter_params(sort="oldest").sort == "oldest"
    assert parse_filter_params(sort=" newest ").sort == "newest"
    for blank in (None, "", "   "):
        assert parse_filter_params(sort=blank).sort is None


def test_sort_is_not_a_filter():
    assert not parse_filter_params(sort="oldest").active


@pytest.mark.parametrize("value", ["sideways", "NEWEST", "asc", "1"])
def test_unknown_sort_is_a_422_naming_the_parameter(value):
    from services.api.errors import AppException

    with pytest.raises(AppException) as exc:
        parse_filter_params(sort=value)
    assert exc.value.definition.status == 422
    assert exc.value.extensions["fields"] == {"sort": "unknown_value"}


# ── routes (PG) ────────────────────────────────────────────────────────────────

def _decided_at(store, approval_id: str, when: str) -> None:
    with store._conn() as c:
        store._exec(c, "UPDATE approvals SET decided_at=? WHERE approval_id=?",
                    (datetime.fromisoformat(when), approval_id))


@pytest.fixture
def dated(pg_store, seeded):
    """Settle the two decided rows at controlled times: ``med_done`` LATE, ``rej_none`` EARLY
    (before ``hi_tads`` was created), so decision order ≠ creation order."""
    _decided_at(pg_store, seeded["med_done"], "2026-11-20T10:00:00+00:00")
    _decided_at(pg_store, seeded["rej_none"], "2026-10-30T10:00:00+00:00")
    return seeded


def test_route_without_sort_keeps_the_historical_order(client, dated):
    assert _list(client) == _expect(dated, "rej_none", "med_done", "lo_fads", "hi_tads")
    assert _list(client, {"sort": ""}) == _list(client)  # blank = absent


def test_route_sort_mixes_decision_date_and_raised_date(client, dated):
    # med_done decided 11-20 · lo_fads raised 11-05 · hi_tads raised 11-01 · rej_none decided 10-30
    assert _list(client, {"sort": "newest"}) == _expect(dated, "med_done", "lo_fads", "hi_tads", "rej_none")
    assert _list(client, {"sort": "oldest"}) == _expect(dated, "rej_none", "hi_tads", "lo_fads", "med_done")


def test_route_decided_tab_is_ordered_by_decision_date_not_creation_date(client, dated):
    assert _list(client, {"status": "approved", "sort": "newest"}) == _expect(dated, "med_done")
    both = _list(client, {"status": "rejected", "sort": "newest"})
    assert both == _expect(dated, "rej_none")
    # created order would put rej_none (11-12) first; decision order puts it last
    assert _list(client, {"sort": "newest"}).index(dated["rej_none"]) == 3


def test_route_sort_applies_after_the_filter(client, dated):
    assert _list(client, {"project": "TADS", "sort": "newest"}) == _expect(dated, "med_done", "hi_tads")
    assert _list(client, {"project": "TADS", "sort": "oldest"}) == _expect(dated, "hi_tads", "med_done")


def test_route_unknown_sort_is_422_and_facets_ignore_sort(client, dated):
    r = _get(client, "/approvals", {"sort": "sideways"})
    assert r.status_code == 422, r.text
    body = r.json()
    assert body["code"] == "VALIDATION_ERROR" and body["fields"] == {"sort": "unknown_value"}
    assert _get(client, "/approvals/facets", {"sort": "oldest"}).status_code == 200


@pytest.mark.parametrize("order", ["newest", "oldest"])
def test_route_sorts_cross_tenant_rows_after_the_merge(client, pg_store, dated, monkeypatch, order):
    from services.api import _approval_cross_tenant

    other = _approval(pg_store, OTHER_TENANT, {"issue_key": "LCP-1", "title": "Cross tenant",
                                               "priority": "Critical"},
                      created="2026-11-02T10:00:00+00:00", decided_by="lc.person")
    _decided_at(pg_store, other, "2026-11-04T10:00:00+00:00")

    def _assigned_here(store, p, *, status, home):
        return [r for r in store.list_approvals(status=status) if r["approval_id"] == other]

    monkeypatch.setattr(_approval_cross_tenant, "assigned_elsewhere", _assigned_here)
    newest = _expect(dated, "med_done", "lo_fads") + [other] + _expect(dated, "hi_tads", "rej_none")
    # xt.merge always puts the foreign row first; only the re-sort after it puts it between
    assert _list(client, {"sort": order}) == (newest if order == "newest" else newest[::-1])
