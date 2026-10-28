"""kb-v2-port T-13 — the v3 deltas on top of the ported v2 dictionary + T0 re-ask.

Red-when-reverted map:

* ``TestVocabularyOwner``  — the store re-exports the migration's tuples (one
                             vocabulary); re-spelling them in the store goes red.
* ``TestAudit``            — every dictionary write and review lands ONE
                             ``audit_events`` row in the SAME transaction (R-13);
                             removing ``audit`` from ``put_abbreviation`` /
                             ``propose_rows`` / ``update_shorthand`` goes red. v2
                             (BR-14): the payload carries ``before`` / ``after``.
* ``TestActionNextStep``   — the T0 action tier never reaches v2's HR leave tool:
                             the action path belongs to the Intent Gateway.
"""
from __future__ import annotations

import inspect

from services.api._kb_db import kb_connection
from services.runtime.ai import kb_intent_guards as guards
from services.runtime.ai import kb_shorthand_store as store
from services.runtime.migrations import kb_shorthand as migration

from ._kb_shorthand_fixtures import (  # noqa: F401 - fixtures are collected by name
    ADMIN, TENANT, _fresh_dictionary_cache, _hdr, _put, client,
)


def _audit_rows(event_type: str) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT actor, event_type, payload_json, tenant_id FROM audit_events "
            "WHERE event_type = %s ORDER BY id", (event_type,))
        return [dict(r) for r in cur.fetchall()]


class TestVocabularyOwner:
    def test_store_vocabulary_is_the_migrations_objects(self):
        """Identity, not equality: a re-spelled copy in the store would still be
        equal today and drift tomorrow."""
        assert store.STATUSES is migration.STATUSES
        assert store.SOURCES is migration.SOURCES
        assert store.KINDS is migration.KINDS
        assert store.DEFAULT_KIND is migration.DEFAULT_KIND
        assert store.KIND_SYNONYM is migration.KIND_SYNONYM


class TestAudit:
    def test_admin_post_records_one_write_event_with_actor_and_tenant(self, client):
        res = client.post("/kb/shorthand", headers=_hdr(ADMIN), json={
            "term": "zzq", "expansion": "đã kiểm toán", "kind": "abbreviation"})
        assert res.status_code == 200, res.text
        rows = _audit_rows(store.AUDIT_WRITE)
        assert len(rows) == 1
        assert rows[0]["actor"] == ADMIN
        assert rows[0]["tenant_id"] == TENANT
        payload = rows[0]["payload_json"]
        assert payload["action"] == "create" and payload["before"] is None
        assert payload["after"]["term"] == "zzq" and payload["after"]["status"] == "active"
        assert payload["source"] == "admin"

    def test_review_patch_records_a_review_event(self, client):
        row_id = _put("zzr", "", status="proposed", tenant=TENANT, source="mined")
        res = client.patch(f"/kb/shorthand/{row_id}", headers=_hdr(ADMIN),
                           json={"status": "active", "expansion": "đã duyệt"})
        assert res.status_code == 200, res.text
        rows = _audit_rows(store.AUDIT_REVIEW)
        assert len(rows) == 1
        assert rows[0]["actor"] == ADMIN
        payload = rows[0]["payload_json"]
        assert payload["before"]["id"] == payload["after"]["id"] == row_id
        assert (payload["before"]["status"], payload["after"]["status"]) == (
            "proposed", "active")
        assert (payload["before"]["expansion"], payload["after"]["expansion"]) == (
            "", "đã duyệt")

    def test_batch_is_one_event_and_a_no_op_batch_is_none(self):
        rows = [{"term": f"zzb{i}", "expansion": ""} for i in range(3)]
        with kb_connection() as conn:
            landed = store.propose_rows(conn, TENANT, rows, source="mined",
                                        created_by="miner")
        assert len(landed) == 3 and {r["status"] for r in landed} == {"proposed"}
        events = _audit_rows(store.AUDIT_WRITE)
        assert len(events) == 1 and events[0]["payload_json"]["count"] == 3
        # A re-run lands nothing (never over an existing row), so it claims no change.
        with kb_connection() as conn:
            again = store.propose_rows(conn, TENANT, rows, source="mined",
                                       created_by="miner")
        assert again == []
        assert len(_audit_rows(store.AUDIT_WRITE)) == 1


class TestActionNextStep:
    def test_action_tier_carries_no_next_step(self):
        assert guards.leave_next_step(guards.ACTION_TIER, object()) is None
        assert guards.leave_next_step("T2", object()) is None

    def test_no_second_path_to_an_hr_tool(self):
        body = inspect.getsource(guards.leave_next_step).split('"""')[-1]
        assert "import" not in body and "hr_leave_tools" not in body
