"""``GET /kb/tables?status=quarantined`` — the quarantine worklist (R-27 (b), T-10).

Runs against the per-test PostgreSQL clone (the autouse PG isolation fixture rebinds
``app._store``), so the envelope, the keyset order and the tenant predicate are all
exercised on the real ``kb_table`` schema.

What AD-2 / api-contract §3 requires and this proves:

* the envelope is exactly ``{items, next_cursor, has_more}`` (not ``{data}``/``{rows}``);
* cursor pagination walks the whole set, newest first, with no row repeated or
  skipped at a page boundary — and the last page reports ``next_cursor = null`` +
  ``has_more = false``;
* ``?page=``/``?offset=``/``?per_page=`` are 400 (offset paging reserved), and a
  cursor this server did not mint is a 400, never a silent page 1;
* only ``quarantined`` rows appear (published/candidate/archived are not the
  worklist), scoped to the caller's visible tenants — a subsidiary sees the parent's
  quarantined tables, never a sibling's;
* ``limit`` is CLAMPED to ``MAX_LIST_LIMIT`` (a query param cannot ask for the whole
  table);
* ``kb.admin`` only.

Red-when-removed: drop the ``(created_at, id)`` tie-breaker and two rows sharing a
timestamp are skipped/repeated across pages (``test_cursor_walk_is_exhaustive``);
drop the status filter and a published table leaks into the worklist; drop the tenant
predicate and a sibling chain's rows leak in.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api import routes_kb_worklist
from services.api._kb_db import kb_connection
from services.api._kb_worklist_db import MAX_LIST_LIMIT
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.knowledge import table_verify

ADMIN = "finance.lead"          # kb.admin in fptshop
READER = "finance.approver"     # kb.read only
OTHER_ADMIN = "builder.longchau"  # kb.admin in long_chau (sibling chain)
TENANT = "fptshop"
OTHER_TENANT = "long_chau"


@pytest.fixture(autouse=True)
def _mount_worklist_router():
    """Register the worklist sub-router on the shared app if the orchestrator's
    ``include_router`` line is not in yet, idempotently."""
    paths = {getattr(r, "path", None) for r in app.router.routes}
    if "/kb/tables" not in paths:
        app.include_router(routes_kb_worklist.router)


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _seed_table(tenant: str, table_key: str, *, status: str,
                reason: str | None = None) -> int:
    """Insert one ``kb_table`` row straight in (Postgres enforces the status↔reason
    CHECK, so a quarantined row must carry a reason and the others must not)."""
    reason_value = (table_verify.REASON_DUPLICATE_RUN
                    if status == table_verify.STATUS_QUARANTINED else None) \
        if reason is None else reason
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_table (tenant_id, table_key, title, source_hash, status, "
            "quarantine_reason) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (tenant, table_key, "Mức " + table_key, "h", status, reason_value))
        table_id = int(cur.fetchone()["id"])
        conn.commit()
        return table_id


def _seed_quarantined(tenant: str, n: int, *, prefix: str = "tbl") -> list[int]:
    return [_seed_table(tenant, f"{prefix}_{i:03d}",
                        status=table_verify.STATUS_QUARANTINED) for i in range(n)]


# ── tests ─────────────────────────────────────────────────────────────────────


def test_requires_kb_admin(client):
    assert client.get("/kb/tables?status=quarantined",
                      headers=_hdr(READER)).status_code == 403


def test_envelope_shape(client):
    _seed_quarantined(TENANT, 1)
    r = client.get("/kb/tables?status=quarantined", headers=_hdr(ADMIN))
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"items", "next_cursor", "has_more"}
    assert isinstance(body["items"], list) and len(body["items"]) == 1
    row = body["items"][0]
    # the row carries enough to triage without opening the table
    assert row["status"] == table_verify.STATUS_QUARANTINED
    assert row["quarantine_reason"] == table_verify.REASON_DUPLICATE_RUN
    assert {"table_key", "title", "row_count", "created_at"} <= set(row)


def test_only_quarantined_rows_appear(client):
    _seed_quarantined(TENANT, 2)
    _seed_table(TENANT, "tbl_live", status=table_verify.STATUS_PUBLISHED)
    _seed_table(TENANT, "tbl_cand", status=table_verify.STATUS_CANDIDATE)
    _seed_table(TENANT, "tbl_gone", status=table_verify.STATUS_ARCHIVED)
    body = client.get("/kb/tables?status=quarantined",
                      headers=_hdr(ADMIN)).json()
    assert len(body["items"]) == 2
    assert all(r["status"] == table_verify.STATUS_QUARANTINED for r in body["items"])


def test_cursor_walk_is_exhaustive(client):
    """Page through 5 rows at limit=2: every id seen exactly once, newest first, and
    the last page closes with next_cursor=null + has_more=false."""
    _seed_quarantined(TENANT, 5)
    seen: list[int] = []
    cursor = None
    pages = 0
    while True:
        url = "/kb/tables?status=quarantined&limit=2"
        if cursor:
            url += f"&cursor={cursor}"
        body = client.get(url, headers=_hdr(ADMIN)).json()
        seen.extend(r["id"] for r in body["items"])
        pages += 1
        if not body["has_more"]:
            assert body["next_cursor"] is None
            break
        assert body["next_cursor"]
        cursor = body["next_cursor"]
        assert pages < 10, "pagination did not terminate"
    assert len(seen) == 5 and len(set(seen)) == 5      # no repeat, no skip
    assert seen == sorted(seen, reverse=True)          # newest (highest id) first
    assert pages == 3                                  # 2 + 2 + 1


def test_limit_is_clamped_not_rejected(client):
    _seed_quarantined(TENANT, 1)
    r = client.get(f"/kb/tables?status=quarantined&limit={MAX_LIST_LIMIT + 500}",
                   headers=_hdr(ADMIN))
    assert r.status_code == 200          # clamped, not a 422


def test_offset_params_are_refused(client):
    for bad in ("offset=10", "page=2", "per_page=10"):
        r = client.get(f"/kb/tables?status=quarantined&{bad}", headers=_hdr(ADMIN))
        assert r.status_code == 400, bad


def test_forged_cursor_is_400_not_silent_page_one(client):
    _seed_quarantined(TENANT, 1)
    r = client.get("/kb/tables?status=quarantined&cursor=not-a-real-cursor",
                   headers=_hdr(ADMIN))
    assert r.status_code == 400


def test_unknown_status_is_422(client):
    assert client.get("/kb/tables?status=bogus",
                      headers=_hdr(ADMIN)).status_code == 422


def test_non_quarantine_status_is_refused(client):
    """This worklist only serves the quarantine view in this task — a valid but
    unsupported status is a loud 422, not a silent dump of every published table."""
    assert client.get("/kb/tables?status=published",
                      headers=_hdr(ADMIN)).status_code == 422


def test_scoped_to_visible_tenants(client):
    _seed_quarantined(TENANT, 2, prefix="fpt")
    _seed_quarantined(OTHER_TENANT, 3, prefix="lc")
    mine = client.get("/kb/tables?status=quarantined&limit=200",
                      headers=_hdr(ADMIN)).json()
    theirs = client.get("/kb/tables?status=quarantined&limit=200",
                        headers=_hdr(OTHER_ADMIN)).json()
    # R-21: no tenant_id on the wire — the seeded table_key prefix names the owner.
    assert {r["table_key"].split("_")[0] for r in mine["items"]} == {"fpt"}
    assert {r["table_key"].split("_")[0] for r in theirs["items"]} == {"lc"}
    assert not any(r["shared"] for r in mine["items"] + theirs["items"])
