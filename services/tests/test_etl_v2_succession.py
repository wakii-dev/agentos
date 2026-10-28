"""kb-v2-port S4 — id-map succession after a v2 re-ingest, on PostgreSQL.

v2 re-ingests a document by HARD-DELETING its child rows and re-creating them with
new ids and the same natural key. After an earlier pass, ``etl_id_map`` still names
the vanished v2 id as owner of the v3 row; the incoming row must take that row over
(succession) — but a natural key claimed by a v2 id that STILL exists stays a loud
duplicate. Pinned here, each red when ``succession.settle_contested`` is reverted to
"always collide":

(a) succession, write + dry + re-run no-op (kb_section, the kind failure);
(a') the same mechanism on another entity, with ``--retire-missing`` (kb_category);
(b) owner still alive in v2 ⇒ IdCollisionError, nothing written;
(c) the verifier and the reconciliation agree after a succession.

Fixtures (private writable source + migrated v3 clone) come from the T-9 suite.
"""
from __future__ import annotations

import pytest

from services.runtime.etl_v2 import job
from services.runtime.etl_v2.ownership import IdCollisionError
from services.runtime.etl_v2.source_sample import SAMPLE
from services.runtime.etl_v2.spec import translate_object_key
from services.tests.test_etl_v2_kb_port import (  # noqa: F401 — pytest fixtures
    _dst,
    _dst_id,
    _one,
    _recon,
    _src,
    _Store,
    _verify,
    env,
    source,
)


def _entity(body, entity):
    return next(e for e in body["entities"] if e["entity"] == entity)


def _map(env, entity):
    with _dst(env) as conn:
        return dict(conn.execute("SELECT src_id, dst_id FROM etl_id_map WHERE entity = %s",
                                 (entity,)).fetchall())


def _repoint(conn, column: str, old: int, new: int) -> None:
    """Move every v2 reference ``column = old`` to ``new`` (what the re-ingest does)."""
    tables = [r[0] for r in conn.execute(
        "SELECT table_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND column_name = %s", (column,)).fetchall()]
    for table in tables:
        conn.execute(f'UPDATE "{table}" SET "{column}" = %s WHERE "{column}" = %s', (new, old))


def _reingest_section(env) -> None:
    """v2 re-ingest of document 11: section 21 is deleted, 22 re-created at ord 0."""
    with _src(env) as conn:
        conn.execute("DELETE FROM kb_section WHERE id = 21")
        conn.execute("INSERT INTO kb_section (id, document_id, tenant_id, section_path, "
                     "content_hash, ord) VALUES (22, 11, 'frt', '1.1', 'sh2', 0)")
        _repoint(conn, "section_id", 21, 22)
        conn.commit()


# ── (a) succession ───────────────────────────────────────────────────────────


def test_reingested_child_succeeds_the_vanished_row_and_rerun_is_a_no_op(env):
    job.run()
    section = _dst_id(env, "kb_section", 21)
    _reingest_section(env)

    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    row = _entity(body, "kb_section")
    assert (row["succeeded_vanished_v2_ids"], row["new_ids"], row["inserted"]) == (1, 0, 0)
    assert _map(env, "kb_section") == {"22": str(section)}, "stale mapping kept"
    with _dst(env) as conn:
        assert _one(conn, "SELECT content_hash FROM kb_section WHERE id = %s",
                    (section,))[0] == "sh2"
        assert _one(conn, "SELECT count(*) FROM kb_section")[0] == len(SAMPLE["kb_section"])
        assert _one(conn, "SELECT section_id FROM kb_chunk WHERE id = %s",
                    (_dst_id(env, "kb_chunk", 31),))[0] == section

    again = job.run().body
    assert again["verdict"]["ok"], again["verdict"]
    kb = [e for e in again["entities"] if e["group"] == "knowledge"]
    assert sum(e["inserted"] + e["updated"] + e["new_ids"] + e["succeeded_vanished_v2_ids"]
               for e in kb) == 0
    assert _map(env, "kb_section") == {"22": str(section)}


def test_dry_run_reports_the_succession_and_writes_no_mapping(env):
    job.run()
    before = _map(env, "kb_section")
    _reingest_section(env)
    body = job.run(dry_run=True).body
    assert _entity(body, "kb_section")["succeeded_vanished_v2_ids"] == 1
    assert _map(env, "kb_section") == before, "a dry run re-pointed the map"


def test_succession_is_generic_and_survives_retire_missing(env):
    job.run()
    category = _dst_id(env, "kb_category", 11)
    with _src(env) as conn:  # the category is re-created under a new id, same slug
        conn.execute("INSERT INTO kb_category (id, tenant_id, slug, label, ord, status, "
                     "owner_department_slug, created_at, updated_at) SELECT 12, tenant_id, "
                     "slug, label, ord, status, owner_department_slug, created_at, now() "
                     "FROM kb_category WHERE id = 11")
        conn.execute("DELETE FROM kb_category WHERE id = 11")
        _repoint(conn, "category_id", 11, 12)
        conn.commit()
    body = job.run(retire_missing=True).body
    assert body["verdict"]["ok"], body["verdict"]
    assert _entity(body, "kb_category")["succeeded_vanished_v2_ids"] == 1
    assert _recon(body, "kb_category")["retired"] == 0
    assert _dst_id(env, "kb_category", 12) == category
    with _dst(env) as conn:
        assert _one(conn, "SELECT status FROM kb_category WHERE id = %s",
                    (category,))[0] != "archived", "the succeeded row was retired"


# ── (b) a live owner with the SAME key is a duplicate; a renamed one is not ──


def _dup_category(env) -> None:
    """v2 gains a second LIVE category whose key folds onto the migrated one (frt→ho)."""
    with _src(env) as conn:
        conn.execute("INSERT INTO kb_category (id, tenant_id, slug, label, ord, status, "
                     "owner_department_slug, created_at, updated_at) VALUES (13, 'frt', "
                     "'leave-policy', 'dup', 30, 'active', 'hr', now(), now())")
        conn.commit()


def test_a_live_owner_with_the_same_key_is_a_true_duplicate(env):
    job.run()
    before = _map(env, "kb_category")
    _dup_category(env)
    with pytest.raises(IdCollisionError, match="WITH THE SAME key"):
        job.run()
    assert _map(env, "kb_category") == before


def test_a_renamed_owner_yields_its_key_and_gets_a_new_row(env):
    job.run()
    section = _dst_id(env, "kb_section", 21)
    with _src(env) as conn:  # 21 moves to ord 5 (still live); 22 takes ord 0
        conn.execute("UPDATE kb_section SET ord = 5 WHERE id = 21")
        conn.execute("INSERT INTO kb_section (id, document_id, tenant_id, content_hash, ord) "
                     "VALUES (22, 11, 'frt', 'sh2', 0)")
        conn.commit()
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    assert _dst_id(env, "kb_section", 22) == section
    moved = _dst_id(env, "kb_section", 21)
    assert moved != section
    with _dst(env) as conn:
        assert _one(conn, "SELECT ord FROM kb_section WHERE id = %s", (moved,))[0] == 5
    assert _entity(body, "kb_section")["rekeyed_by_natural_key"] == 2


# ── (c) verify + reconcile agree ─────────────────────────────────────────────


def test_verify_and_reconcile_agree_after_a_succession(env, monkeypatch, capsys):
    job.run()
    _reingest_section(env)
    body = job.run().body
    recon = _recon(body, "kb_section")
    assert recon["ok"] and recon["expected_checksum"] == recon["actual_checksum"], recon
    key = next(r["object_key"] for r in SAMPLE["kb_document"])
    code, out = _verify(env, monkeypatch, capsys,
                        source_client=_Store({key: b"x"}),
                        dest_client=_Store({translate_object_key(key, 1): b"x"}))
    assert code == 0, out
    assert "PASS  samples:kb_section" in out and "PASS  samples:kb_chunk" in out


# ── (d) relocation: v2 re-derived an entity table and REUSED ids ─────────────


def _entities(env, *rows: tuple[int, str], fresh: bool = False) -> None:
    """v2 ``kb_entity`` rows ``(id, name)``; ``fresh`` = re-derive (delete all first)."""
    with _src(env) as conn:
        if fresh:
            conn.execute("DELETE FROM kb_entity")
        else:
            conn.execute("INSERT INTO kb_entity_type (type, label, status, created_at) "
                         "VALUES ('pham_vi', 'Phạm vi', 'active', now())")
        for ident, name in rows:
            conn.execute("INSERT INTO kb_entity (id, tenant_id, type, canonical_name, "
                         "name_folded, aliases, aliases_folded, status, created_at, "
                         "updated_at) VALUES (%s, 'frt', 'pham_vi', %s, lower(%s), '{}', "
                         "'{}', 'published', now(), now())", (ident, name, name))
        conn.commit()


def test_reused_id_moves_onto_the_row_of_its_key_and_the_successor_takes_the_rest(env):
    _entities(env, (201, "Alpha"), (202, "Beta"))
    job.run()
    alpha, beta = _dst_id(env, "kb_entity", 201), _dst_id(env, "kb_entity", 202)
    _entities(env, (201, "Beta"), (203, "Alpha"), fresh=True)
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    assert _map(env, "kb_entity") == {"201": str(beta), "203": str(alpha)}
    row = _entity(body, "kb_entity")  # 201 re-keyed onto Beta, 203 succeeds the orphan
    assert (row["rekeyed_by_natural_key"], row["succeeded_vanished_v2_ids"]) == (1, 1)
    with _dst(env) as conn:
        assert _one(conn, "SELECT count(*) FROM kb_entity WHERE id IN (%s, %s)",
                    (alpha, beta))[0] == 2


def test_a_v3_row_left_without_owner_is_reported_then_retired(env):
    _entities(env, (201, "Alpha"), (202, "Beta"))
    job.run()
    alpha = _dst_id(env, "kb_entity", 201)
    _entities(env, (201, "Beta"), fresh=True)
    from services.runtime.etl_v2.job import EtlFailure

    with pytest.raises(EtlFailure) as exc:
        job.run()
    assert _recon(exc.value.body, "kb_entity")["missing_at_source"] == 1
    body = job.run(retire_missing=True).body
    assert body["verdict"]["ok"], body["verdict"]
    with _dst(env) as conn:
        assert _one(conn, "SELECT status FROM kb_entity WHERE id = %s",
                    (alpha,))[0] == "archived"


def test_a_three_cycle_permutation_is_resolved_by_natural_key(env):
    _entities(env, (201, "Alpha"), (202, "Beta"), (203, "Gamma"))
    job.run()
    dst = {name: _dst_id(env, "kb_entity", i)
           for i, name in ((201, "Alpha"), (202, "Beta"), (203, "Gamma"))}
    _entities(env, (201, "Beta"), (202, "Gamma"), (203, "Alpha"), fresh=True)
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    assert _map(env, "kb_entity") == {"201": str(dst["Beta"]), "202": str(dst["Gamma"]),
                                      "203": str(dst["Alpha"])}
    assert _entity(body, "kb_entity")["rekeyed_by_natural_key"] == 3
    with _dst(env) as conn:
        assert _one(conn, "SELECT count(*) FROM kb_entity")[0] == 3 + _native_entities(conn)
    again = job.run().body  # stable: a re-run is a no-op
    assert _entity(again, "kb_entity")["rekeyed_by_natural_key"] == 0
    assert _entity(again, "kb_entity")["updated"] == 0


def _native_entities(conn) -> int:
    return _one(conn, "SELECT count(*) FROM kb_entity WHERE id NOT IN "
                      "(SELECT dst_id::bigint FROM etl_id_map WHERE entity = 'kb_entity')")[0]


def test_a_permutation_rewrites_downstream_references_in_an_incremental_pass(env):
    _entities(env, (201, "Alpha"), (202, "Beta"))
    with _src(env) as conn:  # a fact about v2 entity 202; it is NOT touched afterwards
        conn.execute("INSERT INTO kb_fact (id, tenant_id, attribute, value, value_type, "
                     "evidence_span, status, subject_entity_id, created_at, updated_at) "
                     "VALUES (501, 'frt', 'size', '1', 'number', '1', 'published', 202, "
                     "now() - interval '1 day', now() - interval '1 day')")
        conn.commit()
    job.run()
    alpha, beta = _dst_id(env, "kb_entity", 201), _dst_id(env, "kb_entity", 202)
    fact = _dst_id(env, "kb_fact", 501)
    with _dst(env) as conn:
        assert _one(conn, "SELECT subject_entity_id FROM kb_fact WHERE id = %s",
                    (fact,))[0] == beta
    _entities(env, (201, "Beta"), (202, "Alpha"), fresh=True)  # v2 id 202 is now Alpha
    body = job.run(incremental=True).body
    assert body["verdict"]["ok"], body["verdict"]
    assert _dst_id(env, "kb_entity", 202) == alpha
    with _dst(env) as conn:  # the unchanged fact still follows v2 id 202 → now Alpha
        assert _one(conn, "SELECT subject_entity_id FROM kb_fact WHERE id = %s",
                    (fact,))[0] == alpha


# ── (e) a dry run reports EVERY collision at once ────────────────────────────


def test_dry_run_collects_collisions_of_all_entities_write_stops_at_the_first(env):
    _entities(env, (201, "Alpha"), (202, "Beta"))
    job.run()
    _dup_category(env)
    with _src(env) as conn:  # a second live entity whose key folds onto 201 (frt→ho)
        conn.execute("INSERT INTO kb_entity (id, tenant_id, type, canonical_name, "
                     "name_folded, aliases, aliases_folded, status, created_at, updated_at) "
                     "VALUES (204, 'frt', 'pham_vi', 'Alpha', 'alpha', '{}', '{}', "
                     "'published', now(), now())")
        conn.commit()
    with pytest.raises(IdCollisionError) as dry:
        job.run(dry_run=True)
    assert "kb_category" in str(dry.value) and "kb_entity" in str(dry.value)
    assert "collision(s)" in str(dry.value) and "Report:" in str(dry.value)
    # The written report agrees with the refusal (T-22 pass 3: it used to say PASS).
    md = str(dry.value).rsplit("Report: ", 1)[1].strip()
    text = open(md, encoding="utf-8").read()
    assert "**Verdict: FAIL**" in text and "Natural-key collisions" in text
    with pytest.raises(IdCollisionError) as write:
        job.run()
    assert "kb_category" in str(write.value) and "kb_entity" not in str(write.value)


# ── (f) kb_chunk soft-retire + succession (AD-S4-3) ──────────────────────────


def _chunk_status(env, dst_id) -> str:
    with _dst(env) as conn:
        return _one(conn, "SELECT status FROM kb_chunk WHERE id = %s", (dst_id,))[0]


def test_retire_archives_only_mapped_vanished_chunks_and_a_successor_reactivates(env):
    job.run()
    gone, kept = _dst_id(env, "kb_chunk", 32), _dst_id(env, "kb_chunk", 31)
    doc = _dst_id(env, "kb_document", 11)
    with _dst(env) as conn:  # a v3-native chunk on the migrated document
        native = _one(conn, "INSERT INTO kb_chunk (document_id, ord, text) "
                            "VALUES (%s, 99, 'v3 native') RETURNING id", (doc,))[0]
        conn.commit()
    with _src(env) as conn:  # v2 re-ingest dropped ord 1
        conn.execute("DELETE FROM kb_chunk WHERE id = 32")
        conn.commit()
    body = job.run(retire_missing=True).body
    assert body["verdict"]["ok"], body["verdict"]
    assert _recon(body, "kb_chunk")["retired"] == 1
    assert (_chunk_status(env, gone), _chunk_status(env, kept),
            _chunk_status(env, native)) == ("archived", "active", "active")
    with _dst(env) as conn:
        assert _one(conn, "SELECT count(*) FROM kb_chunk WHERE id = %s", (gone,))[0] == 1

    with _src(env) as conn:  # the next re-ingest brings ord 1 back under a new id
        conn.execute("INSERT INTO kb_chunk (id, document_id, ord, text, metadata, "
                     "section_path, section_id) VALUES (33, 11, 1, 'Nghỉ không lương', "
                     "'{}', '1.2', 21)")
        conn.commit()
    body = job.run(retire_missing=True).body
    assert body["verdict"]["ok"], body["verdict"]
    assert _entity(body, "kb_chunk")["succeeded_vanished_v2_ids"] == 1
    assert _dst_id(env, "kb_chunk", 33) == gone
    assert _chunk_status(env, gone) == "active", "a live v2 successor stays archived"


def test_verify_ignores_the_vector_of_an_archived_chunk(env):
    from services.runtime.etl_v2.verify import check_vectors

    job.run()
    chunk, faq = _dst_id(env, "kb_chunk", 32), _dst_id(env, "kb_faq", 41)
    with _dst(env) as conn:
        conn.execute("UPDATE kb_chunk SET embedding = NULL, status = 'archived' "
                     "WHERE id = %s", (chunk,))
        conn.execute("UPDATE kb_faq SET embedding = NULL, status = 'archived' "
                     "WHERE id = %s", (faq,))
        conn.commit()
        checks = {c.name: c for c in check_vectors(conn)}
        assert checks["vectors:kb_chunk"].ok and checks["vectors:kb_faq"].ok
        conn.execute("UPDATE kb_chunk SET status = 'active' WHERE id = %s", (chunk,))
        conn.execute("UPDATE kb_faq SET status = 'published' WHERE id = %s", (faq,))
        checks = {c.name: c for c in check_vectors(conn)}
        assert not checks["vectors:kb_chunk"].ok and not checks["vectors:kb_faq"].ok
        assert "reembed --table kb_faq" in checks["vectors:kb_faq"].detail


def test_verify_requires_every_vector_column_of_a_served_row(env):
    from services.runtime.etl_v2.verify import check_vectors

    job.run()
    with _dst(env) as conn:
        conn.execute("UPDATE kb_intent_example SET embedding_folded = NULL")
        check = next(c for c in check_vectors(conn) if c.name == "vectors:kb_intent_example")
        assert not check.ok and "embedding_folded: 1 NULL" in check.detail


# ── (g) ONE vector rule: reembed owns vector content after first sight ──────


def _rebuilt(env, chunk) -> list[float]:
    """Simulate the canonical rebuild: a different (valid, unit) vector on the row."""
    vec = [0.0] * 768
    vec[7] = 1.0
    with _dst(env) as conn:
        conn.execute("UPDATE kb_chunk SET embedding = %s::vector WHERE id = %s",
                     (str(vec), chunk))
        conn.commit()
    return vec


def test_a_rebuilt_vector_survives_a_re_run_and_verify_passes(env, monkeypatch, capsys):
    job.run()
    chunk = _dst_id(env, "kb_chunk", 31)
    vec = _rebuilt(env, chunk)
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]  # checksum ignores vectors
    row = _entity(body, "kb_chunk")
    assert (row["updated"], row["inserted"]) == (0, 0), "a rebuilt vector counted as drift"
    with _src(env) as conn:  # another column changes in v2: the row IS rewritten …
        conn.execute("UPDATE kb_chunk SET page_from = 9 WHERE id = 31")
        conn.commit()
    body = job.run().body
    assert body["verdict"]["ok"] and _entity(body, "kb_chunk")["updated"] == 1
    with _dst(env) as conn:
        stored = _one(conn, "SELECT embedding::text FROM kb_chunk WHERE id = %s", (chunk,))[0]
    # … but its rebuilt vector is kept: its text did not change
    assert [round(float(x), 6) for x in stored.strip("[]").split(",")] == vec
    key = next(r["object_key"] for r in SAMPLE["kb_document"])
    code, out = _verify(env, monkeypatch, capsys, source_client=_Store({key: b"x"}),
                        dest_client=_Store({translate_object_key(key, 1): b"x"}))
    assert code == 0, out


def test_a_vector_follows_v2_when_its_text_changes(env):
    job.run()
    chunk = _dst_id(env, "kb_chunk", 31)
    _rebuilt(env, chunk)
    with _src(env) as conn:
        conn.execute("UPDATE kb_chunk SET text = 'Nghỉ phép 14 ngày/năm' WHERE id = 31")
        conn.commit()
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    assert _entity(body, "kb_chunk")["updated"] == 1
    with _dst(env) as src_vec, _src(env) as v2:
        new = _one(src_vec, "SELECT embedding::text FROM kb_chunk WHERE id = %s", (chunk,))[0]
        old = _one(v2, "SELECT embedding::text FROM kb_chunk WHERE id = 31")[0]
    assert [round(float(x), 4) for x in new.strip("[]").split(",")] == \
        [round(float(x), 4) for x in old.strip("[]").split(",")]


def test_a_null_v3_vector_is_filled_from_v2_when_the_row_is_rewritten(env):
    """T-22 pass 3: ``ELSE COALESCE(t.vec, EXCLUDED.vec)`` — red when the ELSE keeps
    ``t.vec``: a NULL left by an earlier fault stayed NULL across every later pass."""
    job.run()
    chunk = _dst_id(env, "kb_chunk", 31)
    with _dst(env) as conn:
        conn.execute("UPDATE kb_chunk SET embedding = NULL WHERE id = %s", (chunk,))
        conn.commit()
    with _src(env) as conn:  # an unrelated column changes, so the row is rewritten
        conn.execute("UPDATE kb_chunk SET page_from = 9 WHERE id = 31")
        conn.commit()
    assert job.run().body["verdict"]["ok"]
    with _dst(env) as conn:
        assert _one(conn, "SELECT embedding IS NOT NULL FROM kb_chunk WHERE id = %s",
                    (chunk,))[0]
