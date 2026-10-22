"""R-8 (spec ``kb-feedback-wave``, HR feedback #2): the dictionary has SYNONYMS,
and a synonym WIDENS the retrieval query instead of replacing a word.

Runs on the per-test PostgreSQL clone, like ``test_kb_shorthand.py`` — the whole
point is that ``normalize_query``/``expand_query`` serve themselves a connection,
so the seeded rows and the runtime read must share ONE database.

Red-when-removed map (each group fails if its fix is reverted):

* ``TestKindVocabulary`` — store vocabulary == the DDL's CHECK (no drift), and the
                           column default keeps an old writer's rows behaving
* ``TestSeed``           — the HR synonym pairs are seeded ACTIVE with
                           ``kind='synonym'``, both directions, ``ON CONFLICT DO
                           NOTHING`` (no admin edit overwritten, no rejected term
                           revived)
* ``TestBehaviour``      — THE requirement: ``synonym`` ADDS (the original wording
                           survives), ``abbreviation`` still REPLACES
* ``TestSeams``          — the widening lands on the retrieval query ONLY, so the
                           T1 FAQ gate / topic phrase / prompt keep the employee's
                           own words
* ``TestRoutes``         — the admin API accepts, returns and filters ``kind``
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.ai import kb_query_norm, kb_shorthand_store as store
from services.runtime.ai.kb_query_norm import (
    SHORTHAND,
    SYNONYMS,
    expand_query,
    normalize_query,
)
from services.runtime.migrations import kb_shorthand as migration

ADMIN = "finance.lead"
READER = "finance.approver"
TENANT = "fptshop"

#: The pairs B asked for (both directions — an employee may type either side).
HR_PAIRS = (
    ("phép năm", "nghỉ phép hằng năm"),
    ("nghỉ việc", "thôi việc"),
    ("công tác phí", "phụ cấp công tác"),
    ("thai sản", "sinh con"),
)


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _fresh_dictionary_cache():
    kb_query_norm.invalidate_cache()
    yield
    kb_query_norm.invalidate_cache()


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _rows(where: str = "", params: tuple = ()) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT * FROM kb_shorthand {where} ORDER BY term", params)
        return [dict(r) for r in cur.fetchall()]


def _put(term: str, expansion: str, *, kind: str = store.KIND_SYNONYM,
         status: str = "active", tenant=None) -> int:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_shorthand (tenant_id, term, expansion, kind, status, "
                "source) VALUES (%s, %s, %s, %s, %s, 'admin') "
                "ON CONFLICT (coalesce(tenant_id, ''), term) DO UPDATE "
                "SET expansion = EXCLUDED.expansion, kind = EXCLUDED.kind, "
                "    status = EXCLUDED.status RETURNING id",
                (tenant, term, expansion, kind, status),
            )
            row_id = int(cur.fetchone()["id"])
        conn.commit()
    kb_query_norm.invalidate_cache()
    return row_id


class TestKindVocabulary:
    def test_kind_vocabulary_matches_the_ddl(self):
        """The store's vocabulary and the migration's CHECK must agree.

        They are two literals on purpose (importing a migration into the runtime
        read path would drag the whole ``migrations`` package in), so this is the
        guard that keeps them identical — a mismatch would let the API accept a
        kind the database rejects, or vice versa.
        """
        from services.runtime.migrations.kb_feedback_wave import SHORTHAND_KINDS

        assert store.KINDS == SHORTHAND_KINDS
        assert store.DEFAULT_KIND == store.KIND_ABBREVIATION

    def test_the_column_default_keeps_an_older_writer_behaving(self):
        """A writer that knows nothing about kinds must keep producing rows that
        REPLACE, which is what every pre-R-8 row did."""
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO kb_shorthand (tenant_id, term, expansion, status, "
                    "source) VALUES (%s, 'zzkind', 'giá trị', 'active', 'admin') "
                    "RETURNING kind", (TENANT,))
                assert cur.fetchone()["kind"] == store.KIND_ABBREVIATION
            conn.rollback()

    def test_an_unknown_kind_is_rejected_by_the_store(self):
        with kb_connection() as conn:
            with pytest.raises(ValueError, match="kind"):
                store.create_shorthand(conn, TENANT, term="zz", expansion="y",
                                       kind="nonsense")


class TestSeed:
    def test_the_hr_pairs_are_seeded_as_active_synonyms_both_ways(self):
        rows = {r["term"]: r for r in _rows("WHERE tenant_id IS NULL")}
        for left, right in HR_PAIRS:
            for term, expansion in ((left, right), (right, left)):
                assert term in rows, f"synonym {term!r} is not seeded"
                assert rows[term]["expansion"] == expansion
                assert rows[term]["kind"] == store.KIND_SYNONYM
                assert rows[term]["status"] == "active"
                assert rows[term]["source"] == "seed"

    def test_abbreviations_stay_abbreviations(self):
        rows = {r["term"]: r for r in _rows("WHERE tenant_id IS NULL")}
        for term in SHORTHAND:
            assert rows[term]["kind"] == store.KIND_ABBREVIATION, term

    def test_the_code_dictionaries_do_not_overlap(self):
        """One term, one kind — the uniqueness key is ``(tenant, term)``, so a term
        in both dicts would make the seed order decide its behaviour."""
        assert not set(SHORTHAND) & set(SYNONYMS)

    def test_reseed_is_idempotent_and_keeps_an_admin_correction(self):
        before = _rows()
        _put("phép năm", "nghỉ phép năm (sửa tay)", tenant=TENANT)
        with kb_connection() as conn:
            migration.apply_postgres(conn)
            migration.apply_postgres(conn)
        after = {(r["tenant_id"], r["term"]): r for r in _rows()}
        assert len(after) == len(before) + 1
        assert after[(TENANT, "phép năm")]["expansion"] == "nghỉ phép năm (sửa tay)"
        assert after[(None, "phép năm")]["expansion"] == "nghỉ phép hằng năm"

    def test_reseed_does_not_revive_a_rejected_synonym(self):
        _put("thai sản", "", kind=store.KIND_SYNONYM, status="rejected")
        with kb_connection() as conn:
            migration.apply_postgres(conn)
        row = _rows("WHERE tenant_id IS NULL AND term = 'thai sản'")[0]
        assert row["status"] == "rejected"


class TestBehaviour:
    def test_a_synonym_ADDS_and_the_original_wording_survives(self):
        """THE requirement: "đồng nghĩa mở rộng truy vấn (thêm, không thay)"."""
        widened = expand_query("phép năm được mấy ngày")
        assert widened.startswith("phép năm được mấy ngày")
        assert "nghỉ phép hằng năm" in widened

    def test_the_other_direction_works_too(self):
        widened = expand_query("nghỉ phép hằng năm tính thế nào")
        assert widened.startswith("nghỉ phép hằng năm tính thế nào")
        assert "phép năm" in widened

    def test_an_abbreviation_still_REPLACES(self):
        assert normalize_query("nghỉ phép dc bn ngày") == \
            "nghỉ phép được bao nhiêu ngày"

    def test_an_abbreviation_is_not_appended(self):
        assert "dc" not in normalize_query("nghỉ phép dc ngày")

    def test_a_question_with_no_synonym_is_untouched(self):
        question = "đổi tài khoản nhận lương làm thế nào"
        assert expand_query(question) == question

    def test_a_wording_already_present_is_not_appended_twice(self):
        question = "phép năm và nghỉ phép hằng năm khác gì nhau"
        assert expand_query(question) == question

    def test_several_synonyms_are_all_added_once(self):
        widened = expand_query("thủ tục nghỉ việc và phép năm")
        assert widened.count("thôi việc") == 1
        assert widened.count("nghỉ phép hằng năm") == 1

    def test_the_widening_is_bounded(self):
        """An unbounded tail would dilute the vector leg's embedding."""
        _put("ốm đau", "nghỉ bệnh", tenant=TENANT)  # a 5th synonym for this tenant
        question = " ".join(t for t, _ in HR_PAIRS) + " ốm đau"
        widened = expand_query(question, tenant_id=TENANT)
        added = widened[len(question):].split()
        assert added, "something should have been added"
        assert kb_query_norm.MAX_SYNONYM_TERMS == 4
        # 5 terms match, 4 wordings are added (the 5th is dropped, not truncated).
        assert sum(1 for _, right in HR_PAIRS if right in widened) \
            + (1 if "nghỉ bệnh" in widened else 0) == 4

    def test_whole_words_only(self):
        """"thai sản" inside a longer token must not fire."""
        assert expand_query("chế độ thai sảnxyz") == "chế độ thai sảnxyz"

    def test_only_active_rows_apply(self):
        _put("ốm đau", "nghỉ bệnh", status="proposed", tenant=TENANT)
        assert expand_query("chế độ ốm đau", tenant_id=TENANT) == "chế độ ốm đau"
        _put("ốm đau", "nghỉ bệnh", status="active", tenant=TENANT)
        assert expand_query("chế độ ốm đau", tenant_id=TENANT) == \
            "chế độ ốm đau nghỉ bệnh"

    def test_a_tenant_row_overrides_the_shared_synonym(self):
        _put("thai sản", "nghỉ sinh", tenant=TENANT)
        assert expand_query("chế độ thai sản", tenant_id=TENANT) == \
            "chế độ thai sản nghỉ sinh"
        assert expand_query("chế độ thai sản") == "chế độ thai sản sinh con"

    def test_a_tenant_may_reclassify_a_term_as_a_replacement(self):
        """``kind`` is per ROW, so one tenant can treat a term as an abbreviation
        while the shared dictionary treats it as a synonym."""
        _put("thai sản", "sinh con", kind=store.KIND_ABBREVIATION, tenant=TENANT)
        assert normalize_query("chế độ thai sản", tenant_id=TENANT) == \
            "chế độ sinh con"
        assert expand_query("chế độ thai sản", tenant_id=TENANT) == "chế độ thai sản"

    def test_degrade_keeps_both_kinds(self, monkeypatch):
        def boom():
            raise RuntimeError("pg is down")

        monkeypatch.setattr(store, "connection", boom)
        kb_query_norm.invalidate_cache()
        assert normalize_query("dc bn ngày") == "được bao nhiêu ngày"
        assert "nghỉ phép hằng năm" in expand_query("phép năm")
        entries = kb_query_norm.shorthand_entries()
        assert entries[store.KIND_ABBREVIATION] == SHORTHAND
        assert entries[store.KIND_SYNONYM] == SYNONYMS

    def test_the_flat_view_still_answers_what_a_term_means(self):
        flat = kb_query_norm.shorthand_map()
        assert flat["ksk"] == "khám sức khoẻ"
        assert flat["phép năm"] == "nghỉ phép hằng năm"


class TestSeams:
    def test_the_question_itself_is_never_widened(self):
        """``turn.search_question`` feeds the T1 FAQ near-exact gate, the refusal's
        verbatim topic phrase and the prompt; appending dictionary words there
        would have degraded the cheapest tier and put words the employee never
        typed into copy that promises to quote them."""
        question = "phép năm được mấy ngày"
        assert normalize_query(question) == question

    def test_retrieval_is_the_only_seam_that_widens(self):
        """Pins the wiring. R-7 (``kb-harness-hardening``) MOVED this seam one layer
        down: the cascade hands retrieval the question AS ASKED, and the widening is
        applied inside the retrieval tier for the LEXICAL leg only
        (``knowledge.retrieve.lexical_expansion_for`` → ``hybrid``'s ``exp_qtext``
        bind, the seam the entity expansion already used).

        Before R-7 the widened string was ``knowledge_search(query=…)``, so it also
        reached the vector embedding and the reranker — words nobody typed. The
        behavioural proof of the new split is
        ``test_kb_expansion_lexical_only.py``; this stays the cheap pin that the
        question itself is not what travels widened.
        """
        import inspect

        from services.runtime.ai import kb_answer_stages
        from services.runtime.knowledge.retrieve import KnowledgeRetriever

        cascade = inspect.getsource(kb_answer_stages.retrieve)
        assert "query=turn.search_question" in cascade
        assert "expand_query(" not in cascade
        tier = inspect.getsource(KnowledgeRetriever.search)
        assert "lexical_expansion=lexical_expansion_for(" in tier

    def test_the_faq_gate_still_sees_the_employees_wording(self):
        from services.runtime.ai import kb_faq_evidence

        asked = normalize_query("phép năm được mấy ngày")
        assert kb_faq_evidence.is_near_exact(asked, "Phép năm được mấy ngày?") is True
        # … and would NOT if the synonym had been appended to the question.
        assert kb_faq_evidence.is_near_exact(
            expand_query(asked), "Phép năm được mấy ngày?") is False


class TestRoutes:
    def test_list_returns_the_kind_and_its_vocabulary(self, client):
        body = client.get("/kb/shorthand", headers=_hdr(ADMIN)).json()
        assert body["kinds"] == list(store.KINDS)
        row = next(r for r in body["shorthand"] if r["term"] == "phép năm")
        assert row["kind"] == store.KIND_SYNONYM and row["shared"] is True
        assert "kind" in row

    def test_list_filters_by_kind(self, client):
        body = client.get(f"/kb/shorthand?kind={store.KIND_SYNONYM}&limit=500",
                          headers=_hdr(ADMIN)).json()
        terms = {r["term"] for r in body["shorthand"]}
        assert {left for left, _ in HR_PAIRS} <= terms
        assert "ksk" not in terms
        assert all(r["kind"] == store.KIND_SYNONYM for r in body["shorthand"])

    def test_list_rejects_an_unknown_kind(self, client):
        res = client.get("/kb/shorthand?kind=nope", headers=_hdr(ADMIN))
        assert res.status_code == 422
        assert res.json()["detail"]["error"] == "VALIDATION_ERROR"

    def test_create_a_synonym_then_it_widens_the_query(self, client):
        res = client.post("/kb/shorthand", headers=_hdr(ADMIN), json={
            "term": "BHXH một lần", "expansion": "rút bảo hiểm xã hội một lần",
            "kind": "synonym"})
        assert res.status_code == 200, res.json()
        assert res.json()["kind"] == "synonym"
        kb_query_norm.invalidate_cache()
        assert expand_query("hỏi về bhxh một lần", tenant_id=TENANT) == \
            "hỏi về bhxh một lần rút bảo hiểm xã hội một lần"

    def test_create_defaults_to_abbreviation(self, client):
        res = client.post("/kb/shorthand", headers=_hdr(ADMIN),
                          json={"term": "CTV", "expansion": "cộng tác viên"})
        assert res.status_code == 200
        assert res.json()["kind"] == store.KIND_ABBREVIATION
        kb_query_norm.invalidate_cache()
        assert normalize_query("ctv có được nghỉ phép", tenant_id=TENANT) == \
            "cộng tác viên có được nghỉ phép"

    def test_create_rejects_an_unknown_kind(self, client):
        res = client.post("/kb/shorthand", headers=_hdr(ADMIN), json={
            "term": "xx", "expansion": "yy", "kind": "nonsense"})
        assert res.status_code == 422

    def test_patch_reclassifies_a_term(self, client):
        row_id = _put("ốm đau", "nghỉ bệnh", kind=store.KIND_ABBREVIATION,
                      tenant=TENANT)
        res = client.patch(f"/kb/shorthand/{row_id}", headers=_hdr(ADMIN),
                           json={"kind": "synonym"})
        assert res.status_code == 200
        assert res.json()["kind"] == "synonym"
        kb_query_norm.invalidate_cache()
        assert expand_query("chế độ ốm đau", tenant_id=TENANT) == \
            "chế độ ốm đau nghỉ bệnh"

    def test_patch_rejects_an_unknown_kind(self, client):
        row_id = _put("ốm đau", "nghỉ bệnh", tenant=TENANT)
        res = client.patch(f"/kb/shorthand/{row_id}", headers=_hdr(ADMIN),
                           json={"kind": "nonsense"})
        assert res.status_code == 422

    def test_a_reader_still_cannot_write(self, client):
        assert client.post("/kb/shorthand", headers=_hdr(READER), json={
            "term": "x", "expansion": "y", "kind": "synonym"}).status_code == 403
