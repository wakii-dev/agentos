"""R-9 / T-7 (spec kb-learning-loop) — the redactor keeps the tenant's OWN wording.

A capitalised multi-word span that occurs verbatim in a LIVE document of the tenant
("Vũng Tàu", "Cầu Giấy", the programme "Giới Thiệu Người Tài") is no longer masked as
``«NAME_n»``; real person names, ids and emails still are, and the redaction layer
still fails closed.

What each class locks (red when its mechanism is removed):

* ``TestVocabularyIsData`` — the span survives BECAUSE an ingested, serving document
  contains it (real ingest → real table → the production read on its own pooled
  connection). No document / other tenant / retired document / removed term ⇒ the
  mask is back. Reverting the ``redactor._gazetteer_for`` wiring or the ingest hook
  turns the "survives" tests red.
* ``TestPersonNamesStayMasked`` — names printed in the SAME document (signatory,
  honorific-led, foreign full name, given-name fragment) are not harvested and still
  mask; ids / tax numbers / emails are untouched by the vocabulary.
* ``TestFailClosed`` — table absent, read failure, ingest-hook fault ⇒ more masking,
  never an error leak; a missing NER layer on the end-user turn still RAISES.
* ``TestExtraction`` / ``TestMigration`` / ``TestBackfill`` — the pure rule, the
  idempotent schema, the one-time backfill.

Every name here is invented; no fixture comes from company data.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import redactor_ner
from services.runtime.ai.chat_turn_redaction import TurnRedaction
from services.runtime.ai.redactor import PolicyRegistry, RedactionPolicy, Redactor
from services.runtime.ai.redactor_ner import NerUnavailableError
from services.runtime.knowledge import entity_seed_admin_area as gaz
from services.runtime.knowledge import tenant_vocabulary as tv
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.migrations import kb_tenant_vocabulary as mig

TENANT = "fptshop"
OTHER_TENANT = "long_chau"
END_USER_DOMAIN, END_USER_FEATURE = ("finance", "p2_capture_spec_gen")

PROGRAMME = "Giới Thiệu Người Tài"
PLACES = ("Vũng Tàu", "Cầu Giấy")
SIGNATORY = "Phùng Văn Thử"          # invented; surname-led
HONORIFIC_NAME = "Minh Khuê Mẫu"     # invented; no surname, follows "chị"
FOREIGN_NAME = "Zorblat Quenwick"    # invented; non-Vietnamese syllables

POLICY_DOC = f"""Quy định chương trình {PROGRAMME} năm 2026.

Điều 1. Phạm vi
Chương trình {PROGRAMME} áp dụng cho nhân viên làm việc tại {PLACES[0]} và {PLACES[1]}.

Điều 2. Liên hệ
Đầu mối: chị {HONORIFIC_NAME}; điều phối viên {FOREIGN_NAME}.
Người ký: Giám Đốc {SIGNATORY}.
"""

QUESTION = f"Chương trình {PROGRAMME} ở {PLACES[0]} thưởng bao nhiêu?"


# ── fixtures / helpers ───────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _clean_state():
    redactor_ner.reset_state()
    gaz.invalidate_gazetteer()
    tv.invalidate_vocabulary()
    PolicyRegistry.reset()
    yield
    redactor_ner.reset_state()
    gaz.invalidate_gazetteer()
    tv.invalidate_vocabulary()
    PolicyRegistry.reset()


@pytest.fixture
def db(pg_store, pg_conn, monkeypatch):
    """Cloned PG DB; ``AGENTOS_DB_URL`` points the production read path at it."""
    monkeypatch.setenv("AGENTOS_DB_URL", pg_store.dsn)
    yield pg_conn


def _scope(conn, tenant: str) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, NULL, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id", (tenant, f"{tenant}·all"))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, tenant: str = TENANT, markdown: str = POLICY_DOC) -> int:
    result = KnowledgeIngestor(conn, tenant).ingest_document(
        collection_name="policy", markdown=markdown, title="Quy định khen thưởng",
        scope_ids=[_scope(conn, tenant)], audience=[{"kind": "all"}])
    assert result["status"] == "ready", result
    tv.invalidate_vocabulary()
    return int(result["document_id"])


@pytest.fixture
def ingested(db):
    return db, _ingest(db)


def _redact(text: str, tenant: str = TENANT) -> str:
    """Regex layer only (no presidio dependency) on the end-user surface policy."""
    policy = RedactionPolicy(domain=END_USER_DOMAIN, feature=END_USER_FEATURE,
                             use_presidio_ner=False)
    out, _ = Redactor().redact(text, policy, tenant_id=tenant)
    return out


def _turn(text: str, tenant: str = TENANT) -> str:
    """The real end-user chat turn: regex + NER, NER required (fail-closed)."""
    turn = TurnRedaction(RedactionPolicy(domain=END_USER_DOMAIN, feature=END_USER_FEATURE),
                         tenant)
    return turn.redact_text(text)


# ── 1. the vocabulary is DATA ────────────────────────────────────────────────

class TestVocabularyIsData:
    def test_baseline_without_documents_the_programme_is_masked(self, db):
        out = _redact(QUESTION)
        assert PROGRAMME not in out and "«NAME_" in out

    def test_after_ingest_the_programme_and_place_survive(self, ingested):
        out = _redact(QUESTION)
        assert PROGRAMME in out and PLACES[0] in out, out
        assert "«NAME_" not in out, out

    @pytest.mark.parametrize("place", PLACES)
    def test_every_place_in_the_document_survives(self, ingested, place):
        out = _redact(f"Phụ cấp đi lại ở {place} là bao nhiêu?")
        assert place in out and "«NAME_" not in out, out

    def test_unaccented_and_lowercase_variants_fold_to_the_same_term(self, ingested):
        assert tv.vocabulary_for(TENANT).allows("Gioi Thieu Nguoi Tai")

    def test_the_real_chat_turn_with_ner_keeps_the_programme(self, ingested):
        out = _turn(QUESTION)
        assert PROGRAMME in out and PLACES[0] in out, out

    def test_another_tenant_does_not_benefit(self, ingested):
        out = _redact(QUESTION, tenant=OTHER_TENANT)
        assert PROGRAMME not in out

    def test_no_tenant_means_no_vocabulary(self, ingested):
        out, _ = Redactor().redact(
            QUESTION, RedactionPolicy(domain="finance", feature="r1_nl_to_dsl",
                                      use_presidio_ner=False))
        assert PROGRAMME not in out

    def test_a_document_that_stops_serving_takes_its_terms_with_it(self, ingested):
        conn, doc_id = ingested
        assert PROGRAMME in _redact(QUESTION)
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_document SET status = 'archived' WHERE id = %s", (doc_id,))
        conn.commit()
        tv.invalidate_vocabulary()
        assert PROGRAMME not in _redact(QUESTION)

    def test_a_removed_term_stays_removed_across_reindex(self, ingested):
        conn, doc_id = ingested
        assert tv.remove_term(conn, TENANT, PROGRAMME) == 1
        conn.commit()
        tv.invalidate_vocabulary()
        assert PROGRAMME not in _redact(QUESTION)
        tv.index_document(conn, TENANT, doc_id)       # re-ingest must not revive it
        conn.commit()
        tv.invalidate_vocabulary()
        assert PROGRAMME not in _redact(QUESTION)
        assert PLACES[0] in _redact(QUESTION)          # only that term is gone

    def test_a_removed_term_suppresses_it_from_other_documents_too(self, ingested):
        conn, _ = ingested
        tv.remove_term(conn, TENANT, PROGRAMME)
        conn.commit()
        _ingest(conn, markdown=f"Phụ lục chương trình {PROGRAMME} bổ sung.\n")
        assert PROGRAMME not in _redact(QUESTION)

    def test_reindex_marks_terms_the_text_lost_as_stale(self, ingested):
        conn, doc_id = ingested
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_chunk SET text = 'nội dung mới' WHERE document_id = %s",
                        (doc_id,))
            cur.execute("UPDATE kb_section SET section_path = '' WHERE document_id = %s",
                        (doc_id,))
        counts = tv.index_document(conn, TENANT, doc_id)
        conn.commit()
        tv.invalidate_vocabulary()
        assert counts["stale"] > 0
        assert PROGRAMME not in _redact(QUESTION)


# ── 2. people, ids, emails stay masked ───────────────────────────────────────

class TestPersonNamesStayMasked:
    @pytest.mark.parametrize("name", [SIGNATORY, HONORIFIC_NAME, FOREIGN_NAME])
    def test_names_printed_in_the_document_still_mask(self, ingested, name):
        out = _redact(f"{name} có được thưởng chương trình {PROGRAMME} không?")
        assert name not in out, out
        assert PROGRAMME in out, out

    def test_given_name_fragment_and_title_plus_name_are_not_harvested(self, ingested):
        vocab = tv.vocabulary_for(TENANT)
        for span in ("Văn Thử", f"Giám Đốc {SIGNATORY}", "Khuê Mẫu", HONORIFIC_NAME,
                     FOREIGN_NAME, SIGNATORY):
            assert not vocab.allows(span), span

    def test_a_surname_led_span_never_passes_even_if_stored(self):
        vocab = tv.TenantVocabulary(TENANT, [SIGNATORY, "Trần Lâm Mẫu"])
        assert not vocab.allows(SIGNATORY) and not vocab.allows("Trần Lâm Mẫu")

    def test_ids_and_tax_numbers_are_masked_next_to_a_spared_term(self, ingested):
        out = _redact(f"CCCD 001099000001, MST 0312345678 tham gia {PROGRAMME}.")
        assert "001099000001" not in out and "0312345678" not in out
        assert PROGRAMME in out

    def test_email_still_masked_on_the_real_turn(self, ingested):
        out = _turn(f"Gửi hồ sơ {PROGRAMME} tới nhanvien.mau@example.com nhé")
        assert "nhanvien.mau@example.com" not in out
        assert PROGRAMME in out


# ── 3. fail-closed ───────────────────────────────────────────────────────────

class TestFailClosed:
    def test_a_read_failure_means_more_masking(self, ingested, monkeypatch):
        def _boom(*_a, **_k):
            raise RuntimeError("db down")

        monkeypatch.setattr(tv, "vocabulary_terms", _boom)
        tv.invalidate_vocabulary()
        assert PROGRAMME not in _redact(QUESTION)

    def test_a_gazetteer_failure_disables_the_whole_allowlist(self, ingested, monkeypatch):
        def _boom(_t):
            raise RuntimeError("gazetteer broke")

        monkeypatch.setattr(gaz, "gazetteer_for", _boom)
        assert PROGRAMME not in _redact(QUESTION)

    def test_missing_ner_on_the_end_user_turn_still_raises(self, ingested, monkeypatch):
        monkeypatch.setattr(redactor_ner, "_disabled", True, raising=False)
        monkeypatch.setattr(redactor_ner, "_disabled_reason", "presidio missing (test)",
                            raising=False)
        with pytest.raises(NerUnavailableError):
            _turn(QUESTION)

    def test_an_index_fault_never_fails_the_ingest(self, db, monkeypatch):
        def _boom(*_a, **_k):
            raise RuntimeError("vocabulary bug")

        monkeypatch.setattr(tv, "index_document", _boom)
        _ingest(db)                                  # still ready
        assert PROGRAMME not in _redact(QUESTION)    # just not spared

    def test_index_rejects_a_document_of_another_tenant(self, ingested):
        conn, doc_id = ingested
        with pytest.raises(ValueError):
            tv.index_document(conn, OTHER_TENANT, doc_id)


# ── 4. pure rule / schema / backfill ─────────────────────────────────────────

class TestExtraction:
    def test_harvests_programme_and_places_only(self):
        terms = tv.extract_terms(POLICY_DOC)
        assert {"gioi thieu nguoi tai", "vung tau", "cau giay"} <= set(terms)
        for leak in ("phung van thu", "van thu", "minh khue mau", "khue mau",
                     "zorblat quenwick", "giam doc phung van thu"):
            assert leak not in terms, leak

    def test_tone_exact_surname_does_not_cut_ordinary_words(self):
        """Folded, "Trình"/"Thiệu" collide with Trịnh/Thiều — tone-exact they do not."""
        assert "gioi thieu nguoi tai" in tv.extract_terms(f"Quy Trình {PROGRAMME}")

    def test_a_real_family_name_word_zones_conservatively(self):
        """"Chương" IS a family name: the 4 words from it are a possible name, so the
        span is not harvested from that heading (fail-closed; body text still is)."""
        assert "gioi thieu nguoi tai" not in tv.extract_terms(f"Chương Trình {PROGRAMME}")
        assert "gioi thieu nguoi tai" in tv.extract_terms(f"chương trình {PROGRAMME}")

    def test_one_word_and_six_word_spans_are_never_terms(self):
        vocab = tv.TenantVocabulary(TENANT, ["Tài", "A B C D E F"])
        assert len(vocab) == 0


class TestMigration:
    def test_applies_twice_and_reports_complete(self, pg_conn):
        mig.apply_postgres(pg_conn)
        mig.apply_postgres(pg_conn)
        assert mig.schema_complete(pg_conn)

    def test_status_is_a_closed_vocabulary(self, ingested):
        import psycopg

        conn, doc_id = ingested
        with pytest.raises(psycopg.errors.CheckViolation):
            with conn.cursor() as cur:
                cur.execute(f"UPDATE {mig.TABLE} SET status = 'deleted' "
                            "WHERE document_id = %s", (doc_id,))
        conn.rollback()


class TestBackfill:
    def test_backfill_restores_the_vocabulary_of_existing_documents(self, ingested):
        conn, _ = ingested
        with conn.cursor() as cur:
            cur.execute(f"DELETE FROM {mig.TABLE}")   # a DB from before R-9
        conn.commit()
        tv.invalidate_vocabulary()
        assert PROGRAMME not in _redact(QUESTION)
        totals = tv.backfill(conn, tenant_id=TENANT)
        assert totals["documents"] == 1 and totals["failed"] == 0 and totals["terms"] > 0
        assert PROGRAMME in _redact(QUESTION)
