"""T-22 review — two KB admin writes that answered 500 for a refusable request.

* ``PATCH /kb/approval/stages/{id}`` onto an ``ord`` another step of the same chain
  holds: the unique violation aborted the transaction, and the read that names the
  category in the 422 then failed (``InFailedSqlTransaction`` ⇒ 500). The UPDATE now
  runs in a SAVEPOINT. Red when the savepoint is removed.
* ``PATCH /kb/shorthand/{id}`` with ``{"expansion": ""}`` on an ACTIVE row: the store
  only checked "active needs an expansion" when the request itself set
  ``status=active``, so the blank reached the DB CHECK (500). The store now judges the
  row as it will be. Red when that check goes back to ``status == "active"`` only.
"""
from __future__ import annotations

from services.api._kb_db import kb_connection
from services.runtime.ai import kb_shorthand_store as store

from ._kb_shorthand_fixtures import (  # noqa: F401 - fixtures are collected by name
    ADMIN as SH_ADMIN, TENANT, _fresh_dictionary_cache, _hdr, _put, client,
)
from .test_kb_approval_chain_category import ADMIN, AF_ROLE, AF_SLUG, _configurable
from .test_kb_approval_chain_category import _client as _stage_client


def test_patching_a_stage_onto_a_taken_ord_is_a_422_not_a_500():
    _configurable()   # spec v2 D-16: only a non-lifecycle chain takes new steps
    api = _stage_client(ADMIN)
    one = api.post("/kb/approval/stages", json={
        "stage_key": "af-one", "label": "Một", "role": AF_ROLE,
        "category": AF_SLUG, "ord": 15})
    two = api.post("/kb/approval/stages", json={
        "stage_key": "af-two", "label": "Hai", "role": AF_ROLE,
        "category": AF_SLUG, "ord": 16})
    assert one.status_code == 200 and two.status_code == 200, two.text

    clash = api.patch(f"/kb/approval/stages/{two.json()['id']}", json={"ord": 15})

    assert clash.status_code == 422, clash.text
    assert "Thứ tự 15" in clash.json()["detail"]["message_vi"]


def test_blanking_the_expansion_of_an_active_row_is_a_422_not_a_500(client):  # noqa: F811
    row_id = _put("zzk", "khám sức khoẻ", status="active", tenant=TENANT)

    res = client.patch(f"/kb/shorthand/{row_id}", headers=_hdr(SH_ADMIN),
                       json={"expansion": "   "})

    assert res.status_code == 422, res.text
    assert res.json()["detail"]["error"] == "EXPANSION_REQUIRED"   # v2 R-46 rule code
    with kb_connection() as conn:
        row = store.get_shorthand(conn, TENANT, row_id)
    assert row is not None and row["expansion"] == "khám sức khoẻ"


def test_a_failed_ingest_dispatch_does_not_echo_the_internal_error():
    """§8.6 no-leak: the 502 body is generic; the Temporal error stays in the log."""
    import asyncio

    import pytest
    from fastapi import HTTPException

    from services.api import _kb_upload

    class _Client:
        async def start_workflow(self, *a, **k):
            raise RuntimeError("dial tcp temporal-frontend.agentos-infra.svc:7233 refused")

    with pytest.raises(HTTPException) as exc:
        asyncio.run(_kb_upload.start_ingest_workflow(_Client(), "job-1", {}))

    assert exc.value.status_code == 502
    assert exc.value.detail["error"] == "INGEST_DISPATCH_FAILED"
    assert "temporal-frontend" not in str(exc.value.detail)
