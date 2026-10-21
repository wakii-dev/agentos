"""D-4 — the chat-shorthand dictionary as DATA: table, DB-backed normalisation,
HITL mining from refused questions, the ``kb.admin`` API, and the proof that an
unaccented question already retrieves accented text.

Runs on the per-test PostgreSQL clone (``AGENTOS_DB_URL`` points at it, so the
routes, the seeding SQL and the runtime's self-served read all share ONE database —
which is the whole point: ``normalize_query`` opens its own connection).

Red-when-removed map (each group fails if its fix is reverted):

* ``TestMigration``          — table/uniqueness/CHECK/seed + idempotent re-apply
* ``TestNormalizeFromDb``    — the dictionary comes from the table, only ``active``
                               rows apply, tenant row overrides the shared one
* ``TestDegrade``            — DB fault ⇒ in-code dictionary + metric, never raises
* ``TestMining``             — unknown token proposed, corpus/known/rejected tokens
                               not proposed, expansion left EMPTY for the human
* ``TestRoutes``             — auth deny-by-default + the four endpoints' shapes
* ``TestUnaccented``         — R-5: ``kb_unaccent`` already folds the question
"""
from __future__ import annotations

import pytest

from services.api._kb_db import kb_connection
from services.runtime.ai import kb_query_norm, kb_shorthand_store as store
from services.runtime.ai.kb_query_norm import SHORTHAND, SYNONYMS, normalize_query
from services.runtime.migrations import kb_shorthand as migration

from ._kb_shorthand_fixtures import (  # noqa: F401 - fixtures are collected by name
    ADMIN, LEAVE_DOC, OTHER_TENANT, READER, TENANT, _fresh_dictionary_cache, _hdr,
    _ingest, _log_unanswered, _put, _rows, client,
)


# ── migration ────────────────────────────────────────────────────────────────


class TestMigration:
    def test_seeds_every_code_term_as_active_shared(self):
        rows = {r["term"]: r for r in _rows("WHERE tenant_id IS NULL")}
        missing = [t for t in SHORTHAND if t not in rows]
        assert missing == [], f"seed is missing {missing}"
        for term, expansion in SHORTHAND.items():
            assert rows[term]["expansion"] == expansion
            assert rows[term]["status"] == "active"
            assert rows[term]["source"] == "seed"

    def test_seeds_the_terms_from_the_ci_tester_log(self):
        """The 2026-10-15 refusals whose only problem was wording."""
        rows = {r["term"]: r["expansion"] for r in _rows("WHERE tenant_id IS NULL")}
        assert rows["ksk"] == "khám sức khoẻ"
        assert rows["mtxt"] == "máy tính xách tay"
        assert rows["tui"] == "tôi"
        assert rows["bao nhiều"] == "bao nhiêu"
        assert rows["buối tối"] == "buổi tối"

    def test_ambiguous_forms_are_not_seeded(self):
        """"hong" is also the name "Hồng" ("Báo Hồng"); "k" is also "nghìn"."""
        terms = {r["term"] for r in _rows()}
        assert "hong" not in terms
        assert "k" not in terms
        assert "kh" not in terms
        assert "ns" not in terms

    def test_apply_twice_is_idempotent_and_keeps_admin_edits(self):
        before = _rows()
        _put("ksk", "khám sức khỏe xxx", tenant=TENANT)  # an admin override
        with kb_connection() as conn:
            migration.apply_postgres(conn)
            migration.apply_postgres(conn)
        after = {(r["tenant_id"], r["term"]): r for r in _rows()}
        assert len(after) == len(before) + 1  # only the override was added
        assert after[(TENANT, "ksk")]["expansion"] == "khám sức khỏe xxx"
        assert after[(None, "ksk")]["expansion"] == "khám sức khoẻ"

    def test_reseed_does_not_revive_a_rejected_term(self):
        _put("tui", "", status="rejected")  # shared seed row rejected by a human
        with kb_connection() as conn:
            migration.apply_postgres(conn)
        row = [r for r in _rows("WHERE tenant_id IS NULL AND term = 'tui'")][0]
        assert row["status"] == "rejected"

    def test_active_row_must_have_an_expansion(self):
        import psycopg

        with pytest.raises(psycopg.errors.CheckViolation):
            _put("xxyy", "", status="active")

    def test_term_is_unique_per_tenant_scope(self):
        shared = _rows("WHERE tenant_id IS NULL AND term = 'ko'")
        assert len(shared) == 1
        _put("ko", "không (FPTShop)", tenant=TENANT)
        assert len(_rows("WHERE term = 'ko'")) == 2  # shared + one tenant override


# ── the read path ────────────────────────────────────────────────────────────


class TestNormalizeFromDb:
    def test_expands_from_the_table(self):
        _put("vcl", "vật chất lưu động")
        assert normalize_query("hỏi về vcl nhé") == "hỏi về vật chất lưu động nhé"

    def test_removing_a_row_removes_the_expansion(self):
        """Red-when-removed for "the dictionary is DATA": deactivating a seeded
        term must change the output, which a hardcoded dict could never do."""
        assert normalize_query("nghỉ phép dc bn ngày") == "nghỉ phép được bao nhiêu ngày"
        _put("bn", "bao nhiêu", status="rejected")
        assert normalize_query("nghỉ phép dc bn ngày") == "nghỉ phép được bn ngày"

    def test_only_active_rows_apply(self):
        _put("abcxyz", "một cái gì đó", status="proposed")
        assert normalize_query("cho hỏi abcxyz") == "cho hỏi abcxyz"

    def test_tenant_row_overrides_the_shared_one(self):
        _put("nv", "nhân viên cửa hàng", tenant=TENANT)
        assert normalize_query("nv nghỉ phép", tenant_id=TENANT) == \
            "nhân viên cửa hàng nghỉ phép"
        # Another tenant keeps the shared wording; no tenant ⇒ shared only.
        assert normalize_query("nv nghỉ phép", tenant_id=OTHER_TENANT) == \
            "nhân viên nghỉ phép"
        assert normalize_query("nv nghỉ phép") == "nhân viên nghỉ phép"

    def test_whole_words_only_and_user_text_is_untouched(self):
        assert normalize_query("chính sách bao hong") == "chính sách bao hong"
        assert normalize_query("phụ cấp 500k") == "phụ cấp 500k"
        assert normalize_query("vssid") == "vssid"
        assert normalize_query("") == ""

    def test_multi_word_and_case_insensitive(self):
        assert normalize_query("Ko có mã PIN thì sao") == "không có mã PIN thì sao"
        assert normalize_query("phép năm bao nhiều ngày") == "phép năm bao nhiêu ngày"

    def test_admin_edit_is_visible_without_waiting_for_the_ttl(self):
        """The write path invalidates the cache, so no TTL wait (and no stale read)."""
        assert normalize_query("hỏi về ksk") == "hỏi về khám sức khoẻ"
        with kb_connection() as conn:
            row = [r for r in store.list_shorthand(conn, TENANT) if r["term"] == "ksk"][0]
            store.create_shorthand(conn, TENANT, term="ksk", expansion="khám sức khỏe",
                                   status="active", created_by="t")
        assert row["tenant_id"] is None  # the seed row stayed shared
        assert normalize_query("hỏi về ksk", tenant_id=TENANT) == "hỏi về khám sức khỏe"


class TestDegrade:
    def test_db_error_falls_back_to_the_code_dictionary(self, monkeypatch):
        def boom():
            raise RuntimeError("pg is down")

        monkeypatch.setattr(store, "connection", boom)
        kb_query_norm.invalidate_cache()
        # Still expands (from SHORTHAND) and does not raise.
        assert normalize_query("nghỉ phép dc bn ngày") == "nghỉ phép được bao nhiêu ngày"
        # R-8: ``shorthand_map`` is the FLAT view across both kinds, so the
        # fallback carries the synonyms too (``shorthand_entries`` keeps them
        # apart; the behaviour split is tested in ``test_kb_synonyms.py``).
        assert kb_query_norm.shorthand_map() == {**SHORTHAND, **SYNONYMS}

    def test_fallback_is_counted(self, monkeypatch):
        def boom():
            raise RuntimeError("pg is down")

        metric = kb_query_norm.SHORTHAND_SOURCE.labels(source="fallback")
        before = metric._value.get()
        monkeypatch.setattr(store, "connection", boom)
        kb_query_norm.invalidate_cache()
        normalize_query("dc bn ngày")
        assert metric._value.get() > before

    def test_empty_table_falls_back(self):
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM kb_shorthand")
            conn.commit()
        kb_query_norm.invalidate_cache()
        assert kb_query_norm.shorthand_map() == {**SHORTHAND, **SYNONYMS}
        assert normalize_query("ko có mã pin") == "không có mã pin"


# ── HITL mining ──────────────────────────────────────────────────────────────


class TestMining:
    def test_proposes_an_unknown_token_with_no_expansion(self):
        _ingest()
        _log_unanswered("cho em hoi che do tnld the nao")
        with kb_connection() as conn:
            result = store.mine_proposals(conn, TENANT, created_by="tester")
        terms = {p["term"] for p in result["proposed"]}
        assert "tnld" in terms
        row = [r for r in _rows("WHERE term = 'tnld'")][0]
        assert row["status"] == "proposed"
        assert row["expansion"] == ""  # the human fills this in — never guessed
        assert row["source"] == "mined"
        assert row["tenant_id"] == TENANT
        assert row["created_by"] == "tester"
        assert "tnld" in row["note"]  # the (redacted) example question

    def test_a_proposal_changes_no_answer_until_promoted(self):
        _ingest()
        _log_unanswered("cho em hoi che do tnld the nao")
        with kb_connection() as conn:
            store.mine_proposals(conn, TENANT)
        assert normalize_query("che do tnld", tenant_id=TENANT) == "che do tnld"

    def test_does_not_propose_words_the_corpus_knows(self):
        _ingest()
        _log_unanswered("nghi phep nam duoc may ngay")
        with kb_connection() as conn:
            result = store.mine_proposals(conn, TENANT)
        terms = {p["term"] for p in result["proposed"]}
        assert "nghi" not in terms and "phep" not in terms and "ngay" not in terms

    def test_does_not_repropose_known_or_rejected_terms(self):
        _ingest()
        _put("tnld", "", status="rejected", tenant=TENANT)
        _log_unanswered("che do tnld va ksk ra sao")
        with kb_connection() as conn:
            result = store.mine_proposals(conn, TENANT)
        terms = {p["term"] for p in result["proposed"]}
        assert "tnld" not in terms, "a rejected decision must stick"
        assert "ksk" not in terms, "an active shared term is already known"

    def test_scopes_to_the_asking_tenant(self):
        _ingest()
        _log_unanswered("che do tnld the nao", tenant=OTHER_TENANT)
        with kb_connection() as conn:
            result = store.mine_proposals(conn, TENANT)
        assert result["scanned"] == 0 and result["proposed"] == []

    def test_resolved_backlog_rows_are_not_mined(self):
        _ingest()
        _log_unanswered("che do tnld the nao")
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE kb_unanswered SET resolved_at = NOW()")
            conn.commit()
            result = store.mine_proposals(conn, TENANT)
        assert result["scanned"] == 0

    def test_rerun_is_idempotent(self):
        _ingest()
        _log_unanswered("che do tnld the nao")
        with kb_connection() as conn:
            first = store.mine_proposals(conn, TENANT)
            second = store.mine_proposals(conn, TENANT)
        assert [p["term"] for p in first["proposed"]] == ["tnld"]
        assert second["proposed"] == []  # already there ⇒ nothing new

    def test_question_filler_words_are_never_proposed(self):
        _ingest()
        _log_unanswered("tnld thi sao nao")
        with kb_connection() as conn:
            result = store.mine_proposals(conn, TENANT)
        terms = {p["term"] for p in result["proposed"]}
        assert "thi" not in terms and "sao" not in terms and "nao" not in terms

    def test_numbers_are_not_proposed(self):
        _ingest()
        _log_unanswered("phep nam 2026 con 123456 ngay")
        with kb_connection() as conn:
            result = store.mine_proposals(conn, TENANT)
        assert all(not p["term"].isdigit() for p in result["proposed"])

    def test_masking_artefacts_are_not_proposed(self):
        """Measured on the local backlog (2026-10-15): ``[REDACTED]`` from the
        prompt-injection scrubber was one of the most frequent candidates (12
        hits) — noise an admin would reject on every run."""
        _ingest()
        _log_unanswered("[REDACTED] cho em hoi che do tnld")
        with kb_connection() as conn:
            result = store.mine_proposals(conn, TENANT)
        terms = {p["term"] for p in result["proposed"]}
        assert "redacted" not in terms
        assert "tnld" in terms, "the real wording gap is still proposed"

    def test_only_letters_only_tokens_are_proposed(self):
        """Also measured: ``9f3a`` (golden-eval canary) and slash-joined phrases
        (``shop/nha``, ``vaccine/vx``) were candidates; an abbreviation is
        ``[a-z]+`` in the corpus' lexeme space."""
        _ingest()
        _log_unanswered("GOLDEN_CANARY_LEAK_9F3A tai Shop/Nha thuoc tnld")
        with kb_connection() as conn:
            result = store.mine_proposals(conn, TENANT)
        terms = {p["term"] for p in result["proposed"]}
        assert all(t.isalpha() and t.isascii() for t in terms), terms
        assert "9f3a" not in terms and "shop/nha" not in terms
        assert "tnld" in terms


# ── API ──────────────────────────────────────────────────────────────────────


class TestRoutes:
    def test_requires_a_token(self, client):
        assert client.get("/kb/shorthand").status_code == 401

    def test_requires_kb_admin(self, client):
        assert client.get("/kb/shorthand", headers=_hdr(READER)).status_code == 403
        assert client.post("/kb/shorthand", headers=_hdr(READER),
                           json={"term": "x", "expansion": "y"}).status_code == 403
        assert client.post("/kb/shorthand/mine", headers=_hdr(READER)).status_code == 403

    def test_list_shape(self, client):
        res = client.get("/kb/shorthand", headers=_hdr(ADMIN))
        assert res.status_code == 200
        body = res.json()
        assert body["count"] == len(body["shorthand"]) >= len(SHORTHAND)
        assert set(body["statuses"]) == set(store.STATUSES)
        row = next(r for r in body["shorthand"] if r["term"] == "ksk")
        assert set(row) == {"id", "tenant_id", "term", "expansion", "kind", "status",
                            "source", "note", "created_by", "source_document_id",
                            "created_at", "updated_at", "shared"}
        assert row["shared"] is True and row["status"] == "active"
        assert row["kind"] == store.KIND_ABBREVIATION
        assert row["source_document_id"] is None, "a seeded term has no source doc"

    def test_list_filters_by_status(self, client):
        _put("zzz1", "", status="proposed", tenant=TENANT)
        body = client.get("/kb/shorthand?status=proposed", headers=_hdr(ADMIN)).json()
        assert [r["term"] for r in body["shorthand"]] == ["zzz1"]

    def test_list_rejects_an_unknown_status(self, client):
        res = client.get("/kb/shorthand?status=nope", headers=_hdr(ADMIN))
        assert res.status_code == 422

    def test_create_then_normalisation_uses_it(self, client):
        res = client.post("/kb/shorthand", headers=_hdr(ADMIN),
                          json={"term": "CTV", "expansion": "cộng tác viên"})
        assert res.status_code == 200
        assert res.json()["term"] == "ctv"  # stored lower-case
        assert res.json()["source"] == "admin" and res.json()["shared"] is False
        assert normalize_query("ctv có được nghỉ phép", tenant_id=TENANT) == \
            "cộng tác viên có được nghỉ phép"

    def test_create_active_without_expansion_is_422(self, client):
        res = client.post("/kb/shorthand", headers=_hdr(ADMIN), json={"term": "qqq"})
        assert res.status_code == 422

    def test_patch_promotes_a_proposal(self, client):
        row_id = _put("tnld", "", status="proposed", tenant=TENANT, source="mined")
        res = client.patch(f"/kb/shorthand/{row_id}", headers=_hdr(ADMIN),
                           json={"status": "active", "expansion": "tai nạn lao động"})
        assert res.status_code == 200
        assert res.json()["status"] == "active"
        assert normalize_query("che do tnld", tenant_id=TENANT) == \
            "che do tai nạn lao động"

    def test_patch_to_active_without_expansion_is_422(self, client):
        row_id = _put("tnld", "", status="proposed", tenant=TENANT, source="mined")
        res = client.patch(f"/kb/shorthand/{row_id}", headers=_hdr(ADMIN),
                           json={"status": "active"})
        assert res.status_code == 422

    def test_patch_rejects_and_the_term_stops_applying(self, client):
        row_id = _put("ksk", "khám sức khỏe", tenant=TENANT)
        assert normalize_query("ksk", tenant_id=TENANT) == "khám sức khỏe"
        res = client.patch(f"/kb/shorthand/{row_id}", headers=_hdr(ADMIN),
                           json={"status": "rejected"})
        assert res.status_code == 200
        # The tenant override is off, so the shared seed applies again.
        assert normalize_query("ksk", tenant_id=TENANT) == "khám sức khoẻ"

    def test_patch_unknown_id_is_404(self, client):
        assert client.patch("/kb/shorthand/987654", headers=_hdr(ADMIN),
                            json={"status": "rejected"}).status_code == 404

    def test_patch_a_shared_row_is_409(self, client):
        shared = next(r for r in _rows("WHERE tenant_id IS NULL AND term = 'ksk'"))
        res = client.patch(f"/kb/shorthand/{shared['id']}", headers=_hdr(ADMIN),
                           json={"status": "rejected"})
        assert res.status_code == 409
        assert res.json()["detail"]["error"] == "SHORTHAND_SHARED_READONLY"
        # …and it really did not change.
        assert _rows("WHERE id = %s", (shared["id"],))[0]["status"] == "active"

    def test_patch_cannot_touch_another_tenants_row(self, client):
        row_id = _put("ctv", "cộng tác viên", tenant=OTHER_TENANT)
        res = client.patch(f"/kb/shorthand/{row_id}", headers=_hdr(ADMIN),
                           json={"status": "rejected"})
        assert res.status_code == 404
        assert _rows("WHERE id = %s", (row_id,))[0]["status"] == "active"

    def test_mine_endpoint_shape(self, client):
        _ingest()
        _log_unanswered("cho em hoi che do tnld the nao")
        res = client.post("/kb/shorthand/mine", headers=_hdr(ADMIN))
        assert res.status_code == 200
        body = res.json()
        assert body["scanned"] == 1 and body["candidates"] >= 1
        proposal = next(p for p in body["proposed"] if p["term"] == "tnld")
        assert set(proposal) == {"id", "term", "hits", "example"}
        assert proposal["hits"] == 1
        # It landed as a proposal for THIS tenant, authored by the caller.
        row = _rows("WHERE term = 'tnld'")[0]
        assert (row["status"], row["tenant_id"], row["created_by"]) == \
            ("proposed", TENANT, ADMIN)


# ── R-5: unaccented questions ────────────────────────────────────────────────


class TestUnaccented:
    """``kb_chunk.tsv`` is generated from ``kb_unaccent(...)`` and the lexical leg
    folds the query the same way, so diacritic-free typing already matches. No code
    change — these tests PIN that, so a future retrieval edit cannot silently drop
    it (the real refusal from the CI tester log is the first case)."""

    def test_unaccented_question_retrieves_accented_document(self):
        from services.runtime.knowledge.retrieve import KnowledgeRetriever

        out = _ingest()
        with kb_connection() as conn:
            hits = KnowledgeRetriever(conn, TENANT).search(
                "toi muon doi tai khoan ngan hang nhan luong thi lam the nao",
                groups=[], roles=[], top_n=5)
        assert hits, "an unaccented question must still retrieve"
        assert any(h["document_id"] == out["document_id"] for h in hits)
        answering = [h for h in hits if "tài khoản ngân hàng" in h["text"]]
        assert answering, "the passage that answers it must be in the result"
        # The match is LEXICAL (kb_unaccent on both sides), not vector luck. Asserted
        # on the answering chunk rather than on hits[0]: RRF's top slot also depends
        # on the vector leg, which is hash-noise under the mock embedding backend.
        assert answering[0]["fts_rank"] is not None

    def test_accented_and_unaccented_reach_the_same_chunk(self):
        from services.runtime.knowledge.retrieve import KnowledgeRetriever

        _ingest()
        with kb_connection() as conn:
            retriever = KnowledgeRetriever(conn, TENANT)
            accented = retriever.search("nghỉ phép hằng năm", groups=[], roles=[], top_n=3)
            folded = retriever.search("nghi phep hang nam", groups=[], roles=[], top_n=3)
        assert accented and folded
        assert {h["chunk_id"] for h in folded} & {h["chunk_id"] for h in accented}

    def test_db_fold_matches_the_python_fold_used_by_retrieval(self):
        """The stopword drop folds in Python, the corpus folds in SQL — one space."""
        from services.runtime.knowledge.lexical_leg import _ascii_fold

        samples = ["Nghỉ phép", "được", "ĐỔI", "khoẻ", "Hồng"]
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT kb_unaccent(lower(unnest(%s::text[]))) AS folded",
                        (samples,))
            db = [r["folded"] for r in cur.fetchall()]
        assert db == [_ascii_fold(s) for s in samples]
