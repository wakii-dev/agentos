"""Capability cards: generate → review → index (spec R-1, R-3, T-4b).

Claims: a card is generated deterministically from stored data, re-generation is a
no-op, approval is refused for a stale card (running version moved), one approved
card per label, approval writes ``origin='card'`` examples and retire/supersede
removes them, every transition is audited, tenants are isolated (RLS + filter), and a
failed index write degrades to resolvable instead of failing the approval.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.capabilities import cards
from services.runtime.capabilities.card_render import card_hash
from services.tests._capability_support import (
    OTHER_TENANT, TENANT, WF_PRIVATE, WF_SHARED, WF_WORKER, definition, fake_embed,
    seed_registry,
)

REVIEWER = "reviewer.sub-0001"
READER_ROLE = "agentos_cap_card_reader"


@pytest.fixture
def seeded(pg_conn):
    seed_registry(pg_conn)
    return pg_conn


def _one(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def _card_for(conn, wf_id, status=None):
    rows = cards.list_cards(conn, tenant_id=TENANT, label=f"workflow:{wf_id}", status=status)
    return rows[-1]


def _index_rows(conn, card_id):
    return _one(conn, "SELECT label, text FROM intent_example WHERE origin='card' "
                      "AND source_ref=%s", (f"card:{card_id}",))


def test_generation_drafts_one_card_per_published_workflow_and_is_idempotent(seeded):
    first = cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER)
    assert len(first["created"]) == 3 and first["unchanged"] == []
    again = cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER)
    assert again["created"] == [] and sorted(again["unchanged"]) == sorted(first["created"])
    rows = cards.list_cards(seeded, tenant_id=TENANT)
    assert {r["label"] for r in rows} == {f"workflow:{w}" for w in
                                          (WF_SHARED, WF_WORKER, WF_PRIVATE)}
    assert all(r["status"] == "draft" and r["card_version"] == 1 for r in rows)


def test_the_card_body_comes_from_the_stored_rows(seeded):
    from services.runtime.workflow_versions._common import definition_hash

    cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER,
                                  workflow_ids=[WF_SHARED])
    row = _card_for(seeded, WF_SHARED)
    body = row["body"]
    assert body["vi"]["name"] == "Đối soát thử nghiệm"
    assert body["vi"]["purpose"] == "Đối soát số liệu thử"
    assert body["vi"]["keys"] == ["finance", "inside"]
    assert 2 <= len(body["vi"]["examples"]) <= cards.MAX_EXAMPLES
    assert body["slots"][0] == {"name": "period", "type": "date", "required": True}
    assert body["en"]["translated_by"] is None and body["en"]["name"] == ""
    assert row["version_hash"] == definition_hash(definition(WF_SHARED))
    assert row["version_ref"] == f"{WF_SHARED}@1.0.0"
    assert row["card_hash"] == card_hash(body)


def test_authored_pack_examples_and_negatives_shape_the_card(seeded):
    from services.runtime.intent import events

    events.upsert_example(seeded, tenant_id=TENANT, label=f"workflow:{WF_SHARED}",
                          text="đối soát giúp em số liệu hôm nay", embedding=fake_embed("x"),
                          origin="seed", source_ref="pack:cap-pack")
    rows = __import__("services.runtime.capabilities.registry", fromlist=["x"]) \
        .published_workflows(seeded, tenant_id=TENANT, workflow_ids=[WF_SHARED])
    body = cards.workflow_card_body(
        rows[0], pack_examples=["đối soát giúp em số liệu hôm nay"],
        pack_workflow={"intent": {"examples": [], "negative_examples": ["quy định đối soát"]}})
    assert body["vi"]["examples"][0] == "đối soát giúp em số liệu hôm nay"
    assert body["vi"]["not_this"] == [{"hint": "quy định đối soát", "see": None}]
    stored = cards._pack_examples(seeded, TENANT, f"workflow:{WF_SHARED}")
    assert stored == ["đối soát giúp em số liệu hôm nay"]


def test_approval_indexes_the_card_and_audits(seeded):
    cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER)
    card = _card_for(seeded, WF_SHARED)
    result = cards.approve(seeded, tenant_id=TENANT, card_id=card["id"], actor=REVIEWER,
                           embed=fake_embed)
    assert result["status"] == "approved" and result["indexed"] is True
    stored = cards.get_card(seeded, tenant_id=TENANT, card_id=card["id"])
    assert stored["approved_by"] == REVIEWER and stored["approved_at"] is not None
    rows = _index_rows(seeded, card["id"])
    assert rows and {r["label"] for r in rows} == {f"workflow:{WF_SHARED}"}
    assert "Đối soát thử nghiệm" in {r["text"] for r in rows}
    events = [r["event_type"] for r in _one(
        seeded, "SELECT event_type FROM audit_events WHERE payload_json->>'card_id'=%s "
                "ORDER BY id", (card["id"],))]
    assert events == ["capability_card.generated", "capability_card.approved"]
    assert WF_SHARED not in cards.uncovered_workflows(seeded, tenant_id=TENANT)
    assert sorted(cards.uncovered_workflows(seeded, tenant_id=TENANT)) == \
        sorted([WF_WORKER, WF_PRIVATE])


def _publish_new_version(conn, wf_id, version="1.1.0"):
    from services.runtime.workflow_versions._common import definition_hash

    body = dict(definition(wf_id), domain="treasury")
    with conn.cursor() as cur:
        cur.execute("INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
                    "definition_json, definition_hash) VALUES (%s,%s,%s,%s,%s::jsonb,%s)",
                    (f"v_{wf_id}_{version}", wf_id, TENANT, version, json.dumps(body),
                     definition_hash(body)))
        cur.execute("UPDATE workflows SET current_version_id=%s, version=%s, "
                    "definition_json=%s::jsonb WHERE id=%s",
                    (f"v_{wf_id}_{version}", version, json.dumps(body), wf_id))
    conn.commit()


def test_a_card_for_an_old_version_cannot_be_approved_and_coverage_drops(seeded):
    cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER)
    card = _card_for(seeded, WF_SHARED)
    cards.approve(seeded, tenant_id=TENANT, card_id=card["id"], actor=REVIEWER,
                  embed=fake_embed)
    _publish_new_version(seeded, WF_SHARED)
    assert WF_SHARED in cards.uncovered_workflows(seeded, tenant_id=TENANT)
    with pytest.raises(cards.CardError) as exc:
        cards.approve(seeded, tenant_id=TENANT, card_id=card["id"], actor=REVIEWER,
                      embed=fake_embed)
    assert exc.value.code == "card_stale"
    regenerated = cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER,
                                                workflow_ids=[WF_SHARED])
    assert len(regenerated["created"]) == 1
    fresh = _card_for(seeded, WF_SHARED, status="draft")
    assert fresh["card_version"] == 2 and fresh["version_ref"] == f"{WF_SHARED}@1.1.0"


def test_approving_a_new_version_supersedes_the_old_and_moves_the_index(seeded):
    cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER)
    v1 = _card_for(seeded, WF_SHARED)
    cards.approve(seeded, tenant_id=TENANT, card_id=v1["id"], actor=REVIEWER, embed=fake_embed)
    _publish_new_version(seeded, WF_SHARED)
    cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER,
                                  workflow_ids=[WF_SHARED])
    v2 = _card_for(seeded, WF_SHARED, status="draft")
    result = cards.approve(seeded, tenant_id=TENANT, card_id=v2["id"], actor=REVIEWER,
                           embed=fake_embed)
    assert result["superseded"] == [v1["id"]]
    assert cards.get_card(seeded, tenant_id=TENANT, card_id=v1["id"])["status"] == "retired"
    assert _index_rows(seeded, v1["id"]) == [] and _index_rows(seeded, v2["id"])
    approved = cards.list_cards(seeded, tenant_id=TENANT, status="approved",
                                label=f"workflow:{WF_SHARED}")
    assert [r["id"] for r in approved] == [v2["id"]]
    assert WF_SHARED not in cards.uncovered_workflows(seeded, tenant_id=TENANT)


def test_a_newer_draft_retires_the_older_draft(seeded):
    cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER)
    v1 = _card_for(seeded, WF_SHARED)
    _publish_new_version(seeded, WF_SHARED)
    cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER)
    assert cards.get_card(seeded, tenant_id=TENANT, card_id=v1["id"])["status"] == "retired"


def test_retire_removes_the_index_and_a_rejected_text_is_not_redrafted(seeded):
    cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER)
    card = _card_for(seeded, WF_SHARED)
    cards.approve(seeded, tenant_id=TENANT, card_id=card["id"], actor=REVIEWER,
                  embed=fake_embed)
    assert cards.retire(seeded, tenant_id=TENANT, card_id=card["id"], actor=REVIEWER,
                        reason="rejected")["status"] == "retired"
    assert _index_rows(seeded, card["id"]) == []
    again = cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER,
                                          workflow_ids=[WF_SHARED])
    assert again["created"] == []
    with pytest.raises(cards.CardError) as exc:
        cards.approve(seeded, tenant_id=TENANT, card_id=card["id"], actor=REVIEWER)
    assert exc.value.code == "card_retired"


def test_system_cards_are_drafts_and_approve_without_a_source_row(seeded):
    result = cards.ensure_system_cards(seeded, tenant_id=TENANT, actor=REVIEWER)
    assert len(result["created"]) == 5
    assert cards.ensure_system_cards(seeded, tenant_id=TENANT, actor=REVIEWER)["created"] == []
    kb = cards.list_cards(seeded, tenant_id=TENANT, label="kb:default")[0]
    assert kb["status"] == "draft" and kb["kind"] == "kb"
    out = cards.approve(seeded, tenant_id=TENANT, card_id=kb["id"], actor=REVIEWER,
                        embed=fake_embed)
    assert out["indexed"] is True
    texts = {r["text"] for r in _index_rows(seeded, kb["id"])}
    assert "Policy and procedure questions" in texts   # EN half is indexed too


def test_one_approved_card_per_label_is_enforced_by_the_schema(seeded):
    import psycopg

    cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER)
    card = _card_for(seeded, WF_SHARED)
    cards.approve(seeded, tenant_id=TENANT, card_id=card["id"], actor=REVIEWER,
                  embed=fake_embed)
    with pytest.raises(psycopg.errors.UniqueViolation):
        with seeded.cursor() as cur:
            cur.execute("INSERT INTO capability_cards (id, tenant_id, label, kind, "
                        "card_version, card_hash, body, status) VALUES "
                        "('dup', %s, %s, 'workflow', 9, 'h', '{}'::jsonb, 'approved')",
                        (TENANT, f"workflow:{WF_SHARED}"))
    seeded.rollback()


def test_a_failed_index_write_keeps_the_approval_and_reports_it(seeded):
    cards.generate_workflow_cards(seeded, tenant_id=TENANT, actor=REVIEWER)
    card = _card_for(seeded, WF_SHARED)

    def broken(_text):
        raise RuntimeError("embedder down")

    before = cards.CARD_INDEX_ERRORS._value.get()
    out = cards.approve(seeded, tenant_id=TENANT, card_id=card["id"], actor=REVIEWER,
                        embed=broken)
    assert out == {"card_id": card["id"], "status": "approved", "indexed": False,
                   "superseded": []}
    assert cards.CARD_INDEX_ERRORS._value.get() == before + 1
    healed = cards.approve(seeded, tenant_id=TENANT, card_id=card["id"], actor=REVIEWER,
                           embed=fake_embed)
    assert healed["indexed"] is True and _index_rows(seeded, card["id"])


def test_tenants_are_isolated_by_filter_and_rls(seeded):
    cards.ensure_system_cards(seeded, tenant_id=TENANT, actor=REVIEWER)
    cards.ensure_system_cards(seeded, tenant_id=OTHER_TENANT, actor=REVIEWER)
    other = cards.list_cards(seeded, tenant_id=OTHER_TENANT)[0]
    with pytest.raises(cards.CardError):
        cards.approve(seeded, tenant_id=TENANT, card_id=other["id"], actor=REVIEWER)
    with seeded.cursor() as cur:
        cur.execute(f"""DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{READER_ROLE}') THEN
                CREATE ROLE {READER_ROLE} NOLOGIN; END IF; END $$""")
        cur.execute(f"GRANT SELECT ON capability_cards TO {READER_ROLE}")
    seeded.commit()
    seen = {}
    for tenant in (TENANT, OTHER_TENANT):
        with seeded.cursor() as cur:
            cur.execute(f"SET LOCAL ROLE {READER_ROLE}")
            cur.execute("SELECT set_config('app.tenant', %s, true)", (tenant,))
            cur.execute("SELECT DISTINCT tenant_id FROM capability_cards")
            seen[tenant] = {r["tenant_id"] for r in cur.fetchall()}
        seeded.rollback()
    assert seen == {TENANT: {TENANT}, OTHER_TENANT: {OTHER_TENANT}}


def test_the_migration_is_idempotent(seeded):
    from services.runtime.migrations.capability_cards import apply_postgres

    apply_postgres(seeded)
    apply_postgres(seeded)
    policies = _one(seeded, "SELECT policyname FROM pg_policies WHERE tablename="
                            "'capability_cards'")
    assert [p["policyname"] for p in policies] == ["capability_cards_tenant"]
