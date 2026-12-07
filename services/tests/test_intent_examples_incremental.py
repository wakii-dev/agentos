"""#2660: ``write_workflow_examples`` is INCREMENTAL.

Every api boot re-installs the worker packs and each published workflow went through
``write_workflow_examples``, which deleted every generated row and re-embedded all of
them (~27 sentences, ~2.5 s CPU per workflow) — the api event loop starved and
liveness killed the pods. Each test is RED when the sync goes back to
delete-all + re-embed-all. Rows and embed COUNTS are the claim, so the embedder is a
counting double (:func:`services.tests._capability_support.fake_embed`).
"""
from __future__ import annotations

import pytest

from services.runtime.intent import examples
from services.runtime.intent.schema_ddl import apply_to
from services.tests._capability_support import fake_embed

TENANT = "fptshop"
OWNER = "finance.lead"
WF = "wf_incremental_test"
NAME = "Đối soát sao kê ngân hàng"
DESC = "Đối chiếu sao kê với sổ thu chi. Báo khoản lệch."


class CountingEmbed:
    def __init__(self) -> None:
        self.texts: list[str] = []

    def __call__(self, text: str) -> list[float]:
        self.texts.append(text)
        return fake_embed(text)


@pytest.fixture
def db(pg_conn):
    from services.api.config_flags import get_embedding_dim

    apply_to(pg_conn, get_embedding_dim())
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
            " visibility, status, definition_json) VALUES (%s, %s, %s, %s, %s,"
            " 'tenant', 'published', '{\"inputs\": []}'::jsonb)",
            (WF, TENANT, NAME, DESC, OWNER))
    pg_conn.commit()
    return pg_conn


def _rows(conn) -> set[tuple[str, str]]:
    with conn.cursor() as cur:
        cur.execute("SELECT label, text FROM intent_example WHERE tenant_id = %s"
                    " AND origin = 'generated' AND source_ref = %s",
                    (TENANT, f"workflow:{WF}"))
        return {(r["label"], r["text"]) for r in cur.fetchall()}


def _wanted(name: str = NAME, desc: str = DESC) -> set[tuple[str, str]]:
    texts = examples.workflow_example_texts(name, desc)
    return {(f"{family}:{WF}", text) for family in ("workflow", "status")
            for text in texts[family]}


def _set(conn, **cols) -> None:
    sets = ", ".join(f"{c} = %s" for c in cols)
    with conn.cursor() as cur:
        cur.execute(f"UPDATE workflows SET {sets} WHERE id = %s", (*cols.values(), WF))
    conn.commit()


def _sync(conn, embed):
    return examples.write_workflow_examples(conn, tenant_id=TENANT, workflow_id=WF,
                                            embed=embed)


def test_an_unchanged_workflow_costs_zero_embeddings(db):
    first = CountingEmbed()
    counts = _sync(db, first)
    want = _wanted()
    assert counts["removed"] == 0
    assert counts["workflow"] + counts["status"] == len(want) == len(first.texts)
    before = _rows(db)
    assert before == want

    second = CountingEmbed()
    again = _sync(db, second)
    assert again == {"removed": 0, "workflow": 0, "status": 0}
    assert second.texts == [] and _rows(db) == before


def test_a_rename_embeds_only_the_new_sentences_and_drops_the_old(db):
    _sync(db, CountingEmbed())
    old = _rows(db)
    _set(db, name="Đối chiếu ngân hàng")
    want = _wanted("Đối chiếu ngân hàng")
    new_pairs = want - old
    stale = old - want
    assert new_pairs and stale

    emb = CountingEmbed()
    counts = _sync(db, emb)
    assert sorted(emb.texts) == sorted(text for _l, text in new_pairs)
    assert counts["workflow"] + counts["status"] == len(new_pairs)
    assert counts["removed"] == len(stale)
    assert _rows(db) == want


def test_a_row_stored_without_an_embedding_is_embedded_again(db):
    _sync(db, CountingEmbed())
    with db.cursor() as cur:
        cur.execute("UPDATE intent_example SET embedding = NULL WHERE tenant_id = %s"
                    " AND label = %s AND text = %s", (TENANT, f"workflow:{WF}",
                                                      "chạy đối soát sao kê ngân hàng"))
        assert cur.rowcount == 1
    db.commit()

    emb = CountingEmbed()
    counts = _sync(db, emb)
    assert emb.texts == ["chạy đối soát sao kê ngân hàng"]
    assert counts == {"removed": 0, "workflow": 1, "status": 0}
    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM intent_example WHERE tenant_id = %s"
                    " AND source_ref = %s AND embedding IS NULL", (TENANT, f"workflow:{WF}"))
        assert cur.fetchone()["n"] == 0


def test_an_unpublished_workflow_loses_every_generated_row_without_embedding(db):
    _sync(db, CountingEmbed())
    total = len(_rows(db))
    _set(db, status="archived")

    emb = CountingEmbed()
    counts = _sync(db, emb)
    assert counts == {"removed": total, "workflow": 0, "status": 0}
    assert emb.texts == [] and _rows(db) == set()


def test_rows_outside_the_generated_scope_are_left_alone(db):
    from services.runtime.intent import events

    events.upsert_example(db, tenant_id=TENANT, label=f"workflow:{WF}", text="câu người dùng",
                          embedding=fake_embed("x"), origin="confirmed", owner_sub=OWNER,
                          source_ref=f"workflow:{WF}")
    _sync(db, CountingEmbed())
    _set(db, status="archived")
    _sync(db, CountingEmbed())
    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM intent_example WHERE tenant_id = %s"
                    " AND origin = 'confirmed' AND text = 'câu người dùng'", (TENANT,))
        assert cur.fetchone()["n"] == 1


def test_the_tenant_half_still_runs_for_an_unchanged_published_workflow(db, monkeypatch):
    """RED when ``refresh_workflow_examples`` keeps gating on rows WRITTEN this call."""
    ran: list[str] = []
    monkeypatch.setattr(examples, "refresh_tenant_examples",
                        lambda conn, *, tenant_id, embed=None: ran.append(tenant_id)
                        or {"pack": 0, "kb": 0})
    examples.refresh_workflow_examples(db, tenant_id=TENANT, workflow_id=WF,
                                       embed=CountingEmbed())
    examples.refresh_workflow_examples(db, tenant_id=TENANT, workflow_id=WF,
                                       embed=CountingEmbed())
    assert ran == [TENANT, TENANT]

    _set(db, status="archived")
    counts = examples.refresh_workflow_examples(db, tenant_id=TENANT, workflow_id=WF,
                                                embed=CountingEmbed())
    assert ran == [TENANT, TENANT] and counts["pack"] == 0 and counts["kb"] == 0
