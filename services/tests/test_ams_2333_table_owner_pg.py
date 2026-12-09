"""#2333 (spec ams-use-case-contract R-2, option iii) — required-data table ownership on real PG.

A table name belongs to ONE pack per tenant (``pack_tables._install``) and W1 installs before
W2, so the required-data table is W1's ``ams_required_fields``; W2 stops declaring its old
``ams_ticket_required_fields``. Proven here on the real loader:

* fresh tenant: W1 installs (W1-01 binds ``ams_required_fields``) — also covered by the
  test_s1c_* pilots, which install W1 alone;
* already-installed tenant: W2's old table (1.6.0, owner W2) is in place; the new W1 and the
  new W2 tables still install — the old rows stay (no uninstall) and nothing reads them.

Both failure shapes were reproduced on EKS before the rename (#2333 report): W1 reading W2's
table ⇒ ``not installed``; W1 shipping the OLD name ⇒ ``a name belongs to one pack``.
"""
from __future__ import annotations

import json

from services.runtime.workforce_seed import load_pack, seed_worker_pack
from services.tests.test_s1c_data_pilot import TENANT, W1, db  # noqa: F401 — the PG fixture

W2 = "ams-w2-order-payment-investigation"
OLD, NEW = "ams_ticket_required_fields", "ams_required_fields"


def _old_w2_row(store) -> None:
    """The state of a tenant installed before #2333: W2 owns ``ams_ticket_required_fields``."""
    from services.runtime.workforce_seed.pack_tables import install_tables

    table = next(t for t in load_pack(W1)["tables"] if t["name"] == NEW)
    old = {**json.loads(json.dumps(table)), "name": OLD, "version": "1.6.0",
           "rows": table["rows"][:3]}
    with store._conn() as conn:  # noqa: SLF001
        install_tables(store, conn, {"pack_id": W2, "tables": [old]}, TENANT)
        conn.commit()


def _owners(store) -> dict[str, set[str]]:
    with store._conn() as conn:  # noqa: SLF001
        rows = store._fetchall(  # noqa: SLF001
            conn, "SELECT name, pack_id FROM pack_tables WHERE tenant_id = %s AND name = ANY(%s)",
            (TENANT, [OLD, NEW]))
    out: dict[str, set[str]] = {}
    for r in rows:
        out.setdefault(str(r["name"]), set()).add(str(r["pack_id"]))
    return out


def test_w1_installs_on_a_fresh_tenant_and_owns_the_table(db):  # noqa: F811
    summary = seed_worker_pack(db, load_pack(W1), tenant_id=TENANT)
    assert len(summary["instances"][0]["workflow_ids"]) == 4
    assert _owners(db) == {NEW: {W1}}


def test_an_already_installed_tenant_takes_the_new_w1_and_w2_tables(db):  # noqa: F811
    from services.runtime.workforce_seed.pack_tables import install_tables, read_table

    _old_w2_row(db)
    seed_worker_pack(db, load_pack(W1), tenant_id=TENANT)   # no «a name belongs to one pack»
    with db._conn() as conn:  # noqa: SLF001
        install_tables(db, conn, load_pack(W2), TENANT)      # W2 no longer declares OLD
        conn.commit()
        assert read_table(db, conn, TENANT, NEW)["version"] == "1.28.0"  # ams_required_fields 1.28.0 (as the other tests pin); #2171: 1.1.9 = + INC-14.1 order_code, shop; #2488: 1.1.8 = − SR-22.2 user
    assert _owners(db) == {OLD: {W2}, NEW: {W1}}           # old rows stay, unread
