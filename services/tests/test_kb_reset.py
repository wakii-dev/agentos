"""Spec kb-doc-faq-lifecycle R-23 (S3-H): ``scripts/kb_reset.py`` — the controlled KB
wipe. Runs ONLY on the per-test PostgreSQL clone (never a cluster database).

Fixture: two tenants' documents + FAQ run through the real ingest / gate / approval
path, one ``eval-faq-golden`` document, and the soft-linked rows the FK graph cannot see
(conflict, ingest job, display counter, shorthand, category suggestion, feedback).
Proved: the dry run counts and writes nothing; ``--apply`` removes everything but the
golden category in one transaction, leaves no orphan (FK graph + soft references),
detaches curated shorthand instead of deleting it, audits per tenant, deletes the
MinIO originals after the commit (failures reported); a second run is a no-op; the
``--tenant`` and ``--department`` filters; a new un-declared soft link fails the completeness test.
"""
from __future__ import annotations

import pytest

from scripts import kb_reset
from services.api._kb_db import kb_connection
from services.runtime.migrations._kb_vocab import EVAL_DEPARTMENT

from .test_kb_faq_approval import LEAVE_DOC, TENANT, _ingest, _run_gate, _walk_chain

OTHER = "long_chau"


def _q(sql: str, params: tuple = ()) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()] if cur.description else []
        conn.commit()
    return rows


def _count(table: str, where: str = "TRUE", params: tuple = ()) -> int:
    return int(_q(f"SELECT count(*) AS n FROM {table} WHERE {where}", params)[0]["n"])


def _other_tenant_doc() -> int:
    from services.runtime.knowledge.ingest import KnowledgeIngestor

    scope = _q("INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, NULL, "
               "'Long Châu') ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, "
               "'')) DO UPDATE SET label = EXCLUDED.label RETURNING id", (OTHER,))[0]["id"]
    with kb_connection() as conn:
        result = KnowledgeIngestor(conn, OTHER).ingest_document(
            collection_name="policy", markdown=LEAVE_DOC.replace("412", "777"),
            title="Nghỉ phép LC", doc_code="QĐ-2026-777", scope_ids=[scope],
            audience=[{"kind": "all"}], object_key=f"kb/{OTHER}/u1/nghi-phep.pdf")
        conn.commit()
    return int(result["document_id"])


@pytest.fixture()
def corpus() -> dict:
    hr_doc = _ingest()
    hr_faqs = _run_gate(hr_doc)
    _walk_chain(hr_faqs[0])                       # one released: gate log, revisions
    golden_doc = _ingest(LEAVE_DOC.replace("412", "900"), doc_code="QĐ-2026-900")
    golden_faqs = _run_gate(golden_doc)
    cat = _q("INSERT INTO kb_category (tenant_id, slug, label, ord, owner_department_slug) "
             "VALUES (%s, %s, 'Eval golden', 999, %s) ON CONFLICT (coalesce(tenant_id, ''), "
             "slug) DO UPDATE SET label = EXCLUDED.label RETURNING id",
             (TENANT, kb_reset.GOLDEN_CATEGORY, EVAL_DEPARTMENT))  # D-17: golden → eval
    _q("UPDATE kb_document SET category_id = %s WHERE id = %s", (cat[0]["id"], golden_doc))
    _q("UPDATE kb_document SET object_key = %s WHERE id = %s",
       (f"kb/{TENANT}/u0/nghi-phep.docx", hr_doc))
    other_doc = _other_tenant_doc()
    # Soft links (no FK): the graph cannot see them, SOFT_REFERENCES must.
    _q("INSERT INTO kb_conflict (tenant_id, attribute, subject_a, subject_b, kind, detail) "
       "VALUES (%s, 'so_ngay', %s, %s, 'value', 'x')",
       (TENANT, f"document:{hr_doc}", f"faq:{hr_faqs[0]}"))
    _q("INSERT INTO kb_ingest_job (id, tenant_id, object_key, filename, title, "
       "collection_name, status, document_id, created_by) VALUES ('job-1', %s, %s, "
       "'a.docx', 'A', 'policy', 'ready', %s, 't')",
       (TENANT, f"kb/{TENANT}/u0/staging.docx", hr_doc))
    _q("INSERT INTO kb_display_seq (tenant_id, scope, scope_key, last_value) VALUES "
       "(%s, 'faq', %s, 3), (%s, 'faq', %s, 2) ON CONFLICT DO NOTHING",
       (TENANT, str(hr_doc), TENANT, str(golden_doc)))
    _q("INSERT INTO kb_shorthand (tenant_id, term, expansion, source, created_by, "
       "source_document_id) VALUES (%s, 'NP', 'nghỉ phép', 'admin', 't', %s)",
       (TENANT, hr_doc))
    _q("INSERT INTO kb_category_suggestion (tenant_id, document_id, suggested_slug, chosen_slug, "
       "verdict, actor) VALUES (%s, %s, 'human-resources', 'human-resources', 'accepted', 't')",
       (TENANT, hr_doc))
    _q("INSERT INTO kb_faq_feedback (faq_id, tenant_id, helpful) VALUES (%s, %s, TRUE)",
       (hr_faqs[0], TENANT))
    return {"hr_doc": hr_doc, "hr_faqs": hr_faqs, "golden_doc": golden_doc,
            "golden_faqs": golden_faqs, "other_doc": other_doc}


def _run(**kwargs):
    deleted: list[str] = []
    with kb_connection() as conn:
        plan, failed = kb_reset.run(conn, actor="tester",
                                    deleter=kwargs.pop("deleter", deleted.append), **kwargs)
    return plan, failed, deleted


def test_dry_run_counts_per_table_tenant_category_and_writes_nothing(corpus):
    before = {t: _count(t) for t in ("kb_document", "kb_faq", "kb_section", "kb_chunk",
                                     "kb_gate_log", "kb_conflict")}
    plan, failed, deleted = _run(tenants=None, do_apply=False)
    assert plan.counts["kb_document"]["(n/a)"] == 2       # hr + long_chau, not golden
    assert plan.counts["kb_faq"][TENANT] == len(corpus["hr_faqs"])
    assert plan.counts["kb_conflict"][TENANT] >= 1      # ours + any the gate recorded
    assert plan.counts["kb_ingest_job"] == {TENANT: 1}
    # KEPT rows pointing at wiped ones are detached, never deleted: curated shorthand,
    # and the golden copies flagged as near-duplicates of the wiped HR FAQ.
    assert plan.detach["kb_shorthand.source_document_id"] == 1
    assert set(plan.detach) <= {"kb_shorthand.source_document_id", "kb_faq.near_dup_of"}
    by_tenant = {(r["tenant_id"], r["category"]) for r in plan.roots}
    # the HR document is filed under ``human-resources`` (v2 R-25, ``_kb_faq_support``)
    assert (TENANT, "human-resources") in by_tenant and (OTHER, "(none)") in by_tenant
    assert plan.golden["documents"] == 1
    assert plan.golden["faqs"] >= len(corpus["golden_faqs"])
    assert set(plan.object_keys) == {f"kb/{TENANT}/u0/nghi-phep.docx",
                                     f"kb/{TENANT}/u0/staging.docx",
                                     f"kb/{OTHER}/u1/nghi-phep.pdf"}
    assert (failed, deleted) == ([], []), "a dry run touches no object"
    assert {t: _count(t) for t in before} == before
    assert _count("audit_events", "event_type = %s", (kb_reset.AUDIT_EVENT,)) == 0


def test_apply_keeps_only_the_golden_category_and_leaves_no_orphan(corpus):
    plan, failed, deleted = _run(tenants=None, do_apply=True)
    assert failed == [] and sorted(deleted) == sorted(plan.object_keys)
    docs = [r["id"] for r in _q("SELECT id FROM kb_document ORDER BY id")]
    assert docs == [corpus["golden_doc"]]
    faqs = {r["id"] for r in _q("SELECT id FROM kb_faq")}
    golden = {r["id"] for r in _q("SELECT id FROM kb_faq WHERE source_document_id = %s",
                                  (corpus["golden_doc"],))}
    assert set(corpus["golden_faqs"]) <= golden and faqs == golden
    assert _count("kb_section", "document_id <> %s", (corpus["golden_doc"],)) == 0
    assert _count("kb_chunk", "document_id <> %s", (corpus["golden_doc"],)) == 0
    assert _count("kb_gate_log", "subject_kind = 'faq' AND NOT subject_id = ANY(%s)",
                  (list(faqs),)) == 0
    assert _count("kb_faq_feedback") == 0 and _count("kb_conflict") == 0
    assert _count("kb_ingest_job") == 0 and _count("kb_category_suggestion") == 0
    assert [r["scope_key"] for r in _q("SELECT scope_key FROM kb_display_seq "
                                       "WHERE scope = 'faq'")] == [str(corpus["golden_doc"])]
    assert _count("kb_faq", "near_dup_of IS NOT NULL AND near_dup_of <> ALL(%s)",
                  (list(faqs),)) == 0
    shorthand = _q("SELECT source_document_id FROM kb_shorthand WHERE term = 'NP'")
    assert shorthand == [{"source_document_id": None}], "curated shorthand is kept"
    with kb_connection() as conn:
        assert kb_reset.orphans(conn) == {}
    audits = _q("SELECT tenant_id, actor, payload_json FROM audit_events WHERE "
                "event_type = %s ORDER BY tenant_id", (kb_reset.AUDIT_EVENT,))
    assert [(a["tenant_id"], a["actor"]) for a in audits] == [(TENANT, "tester"),
                                                               (OTHER, "tester")]
    assert audits[0]["payload_json"]["total_rows"] == plan.total


def test_every_fk_child_of_a_wiped_row_is_gone(corpus):
    """FK-complete: for every discovered edge, no child row points at a missing parent —
    proved on the graph itself, not on a hand-written list of tables."""
    _run(tenants=None, do_apply=True)
    with kb_connection() as conn:
        edges = kb_reset.fk_edges(conn)
    assert {"kb_chunk", "kb_section", "kb_faq_revision"} <= {e["child"] for e in edges}
    for e in edges:
        left = _count(f"{e['child']} c", f"c.{e['col']} IS NOT NULL AND NOT EXISTS "
                      f"(SELECT 1 FROM {e['parent']} p WHERE p.id = c.{e['col']})")
        assert left == 0, e


def test_a_second_run_is_a_no_op(corpus):
    _run(tenants=None, do_apply=True)
    plan, failed, deleted = _run(tenants=None, do_apply=True)
    assert plan.total == 0 and plan.detach == {} and deleted == [] and failed == []
    assert _count("audit_events", "event_type = %s", (kb_reset.AUDIT_EVENT,)) == 2


def test_the_tenant_filter_wipes_only_that_tenant(corpus):
    _run(tenants=[OTHER], do_apply=True)
    assert _count("kb_document", "id = %s", (corpus["other_doc"],)) == 0
    assert _count("kb_document", "id = %s", (corpus["hr_doc"],)) == 1
    assert _count("kb_faq", "id = ANY(%s)", (corpus["hr_faqs"],)) == len(corpus["hr_faqs"])


def _hr_category(doc_id: int) -> None:
    cat = _q("INSERT INTO kb_category (tenant_id, slug, label, ord, owner_department_slug) "
             "VALUES (%s, 'hr-policy', 'Chính sách HR', 1, 'hr') ON CONFLICT (coalesce("
             "tenant_id, ''), slug) DO UPDATE SET label = EXCLUDED.label RETURNING id", (TENANT,))
    _q("UPDATE kb_document SET category_id = %s WHERE id = %s", (cat[0]["id"], doc_id))


def test_the_department_filter_wipes_only_that_department(corpus):
    _hr_category(corpus["hr_doc"])                # other_doc stays uncategorized
    plan, _failed, _deleted = _run(tenants=None, do_apply=True, departments=["hr"])
    assert plan.departments == ["hr"]
    assert _count("kb_document", "id = %s", (corpus["hr_doc"],)) == 0
    assert _count("kb_faq", "id = ANY(%s)", (corpus["hr_faqs"],)) == 0
    assert _count("kb_document", "id = ANY(%s)",
                  ([corpus["other_doc"], corpus["golden_doc"]],)) == 2


def test_the_uncategorized_flag_adds_documents_without_a_category(corpus, monkeypatch, capsys):
    import services.api.config as config
    from services.api.app import get_store

    _hr_category(corpus["hr_doc"])
    monkeypatch.setattr(config, "get_db_url", lambda: get_store().dsn)
    monkeypatch.setattr(kb_reset, "delete_objects", lambda keys, deleter=None: [])
    assert kb_reset.main(["--department", "hr", "--uncategorized", "--apply"]) == 0
    assert "phòng ban: (none), hr" in capsys.readouterr().out
    assert _count("kb_document", "id = ANY(%s)", ([corpus["hr_doc"], corpus["other_doc"]],)) == 0
    assert _count("kb_document", "id = %s", (corpus["golden_doc"],)) == 1
    assert _count("kb_faq", "id = ANY(%s)", (corpus["golden_faqs"],)) == len(corpus["golden_faqs"])


def test_object_failures_are_reported_after_the_commit(corpus):
    def refuse(key: str) -> None:
        if key.endswith(".pdf"):
            raise OSError("bucket unreachable")

    plan, failed, _deleted = _run(tenants=None, do_apply=True, deleter=refuse)
    assert [key for key, _ in failed] == [f"kb/{OTHER}/u1/nghi-phep.pdf"]
    assert "bucket unreachable" in failed[0][1]
    assert _count("kb_document", "id = %s", (corpus["other_doc"],)) == 0, "DB committed"


def test_every_unconstrained_reference_column_is_declared():
    """A ``kb_*`` column that names a document / FAQ / subject but carries NO foreign
    key is invisible to the graph — it must be declared in ``SOFT_REFERENCES``."""
    with kb_connection() as conn:
        edges = {(e["child"], e["col"]) for e in kb_reset.fk_edges(conn)}
        columns = kb_reset.table_columns(conn)
    declared = {(r.table, r.column) for r in kb_reset.SOFT_REFERENCES}
    suspects = {(t, c) for t, cols in columns.items() for c in cols
                if c in ("document_id", "faq_id", "subject_id") or c.endswith("_document_id")}
    assert suspects - edges - declared == set()


def test_the_cli_refuses_a_v2_target_and_dry_runs_by_default(monkeypatch, capsys):
    import services.api.config as config

    v2 = "postgresql://u:p@h/agentops"  # naming-ignore: the v2 target the tool must refuse
    monkeypatch.setattr(config, "get_db_url", lambda: v2)
    assert kb_reset.main([]) == 2
    monkeypatch.setattr(config, "get_db_url", lambda: "sqlite:///x.db")
    assert kb_reset.main([]) == 1
    assert "postgresql" in capsys.readouterr().err


def test_the_cli_dry_run_then_apply_on_the_app_database(corpus, monkeypatch, capsys):
    """``main`` end to end on the app's database (the per-test clone): the default run
    prints the plan and deletes nothing; ``--apply`` wipes (objects via the gateway,
    stubbed here — never a real bucket from a test)."""
    import services.api.config as config
    from services.api.app import get_store

    monkeypatch.setattr(config, "get_db_url", lambda: get_store().dsn)
    removed: list[str] = []
    monkeypatch.setattr(kb_reset, "delete_objects",
                        lambda keys, deleter=None: removed.extend(keys) or [])
    assert kb_reset.main([]) == 0
    out = capsys.readouterr().out
    assert "CHẠY THỬ" in out and "kb_document" in out and removed == []
    assert _count("kb_document") == 3
    assert kb_reset.main(["--apply", "--actor", "cli-test", "--json"]) == 0
    assert '"applied": true' in capsys.readouterr().out
    assert _count("kb_document") == 1 and len(removed) == 3


@pytest.mark.parametrize("environment", ["production", "uat", "staging", "producton"])
def test_the_cli_refuses_apply_outside_local_and_ci(environment, corpus, monkeypatch, capsys):
    """Review pass 1: ``--apply`` only where R-23 runs it (local / CI); staging,
    production and an unrecognised name refuse BEFORE connecting — nothing deleted."""
    import services.api.config as config
    from services.api.app import get_store

    monkeypatch.setattr(config, "get_db_url", lambda: get_store().dsn)
    monkeypatch.setenv("AGENTOS_ENVIRONMENT", environment)
    assert kb_reset.main(["--apply"]) == 2
    assert "từ chối --apply" in capsys.readouterr().err
    assert _count("kb_document") == 3
