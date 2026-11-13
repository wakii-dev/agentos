"""R-1 contract — a published FAQ always has a live source document (spec kb-golden-90).

The regression this pins: on CI, three documents were archived on 2026-10-15 by the
connector-sync deletion path (``source_store.archive_document``), which flipped
``kb_document.status`` and evicted the answer cache but did NOT retract the 209 FAQ
derived from them. ``ai/kb_faq_sql.FAQ_SQL`` joins ``kb_document`` and requires
``d.status = 'ready'``, so those rows stayed ``published`` in every admin screen
while being unservable in T1 — the KB answered "chưa tìm thấy văn bản" to questions
it held HR-approved answers for. Two days later the golden run scored 0.6813 with 59
of 87 wrong turns traceable to exactly those rows
(``docs/_handoff/kb-golden-90-diagnosis.md`` §3.1).

Runs against the per-test PostgreSQL clone (the autouse PG isolation fixture rebinds
``app._store``), so every path is exercised through its REAL writer on a real
database — the only way to prove a cascade that lives inside a SQL writer.

Each test is RED when its guard is removed:

* drop ``sync_for_document`` from ``source_store.archive_document`` ⇒
  ``TestConnectorSync::test_archiving_retracts_the_published_faq`` sees the exact CI
  state again (a ``published`` FAQ on an ``archived`` document);
* from ``source_store.restore_document`` ⇒ ``…test_restore_republishes…`` fails and
  one sync reporting a record deleted permanently destroys every derived FAQ;
* from ``doc_quality.write_terminal_status`` ⇒ ``TestIngestPaths::test_ocr_review…``
  and ``…test_hand_back_retracts_then_ready_restores`` fail;
* from ``kb_reingest._prepare_row`` ⇒ ``…test_hand_back…`` leaves FAQ published
  while the document sits in ``processing``;
* from ``knowledge/ingest.py``'s failure branch ⇒ ``…test_ingest_failure…`` fails;
* from ``_kb_db.update_document`` ⇒ ``TestAdminPatch`` fails both ways;
* relax ``restore_for_document``'s ``retract_reason`` filter to all retracted rows ⇒
  the two "never undone" tests fail (a human decision would be reversed by a status
  flip);
* drop its span re-verification ⇒ ``…test_restore_refuses_when_the_answer_is_gone``
  puts an answer that is no longer in the document back in front of employees;
* drop the sweep ⇒ ``TestDriftDetector::test_sweep_repairs_a_writer_with_no_hook``
  fails, which is the backstop for ``doc_ingest.mark_failed`` (that module is at its
  500-LOC budget and cannot host the call).
"""
from __future__ import annotations

import ast
import importlib
import inspect
from datetime import datetime as real_datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from services.api._kb_db import kb_connection
from services.api.app import app
from services.runtime.knowledge import (
    business_date, doc_ingest, faq_gate as gate, faq_lifecycle, faq_store, faq_unservable,
    kb_reingest, source_store,
)

from ._kb_doc_fixtures import (
    ADMIN, TENANT, doc, doc_status, faq_row, hdr, publish_faq, scope, yesterday,
)
from ._kb_doc_fixtures import today as fixture_today

GAUGE = "agentos_kb_faq_published_unservable"


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


# ── helpers ──────────────────────────────────────────────────────────────────


def _archive(document_id: int, tenant: str = TENANT) -> bool:
    with kb_connection() as conn:
        archived = source_store.archive_document(conn, tenant, document_id)
        conn.commit()
    return archived


def _restore(document_id: int, tenant: str = TENANT) -> bool:
    with kb_connection() as conn:
        restored = source_store.restore_document(conn, tenant, document_id)
        conn.commit()
    return restored


def _gate_log(faq_id: int, decision: str, tenant: str = TENANT) -> list[dict]:
    """Journal rows for one FAQ + decision — the oversight surface R-1 requires."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT actor, reason_code, detail FROM kb_gate_log WHERE tenant_id = %s "
            "  AND subject_kind = 'faq' AND subject_id = %s AND decision = %s "
            "ORDER BY id", (tenant, int(faq_id), decision))
        return [dict(r) for r in cur.fetchall()]


def _set_retracted(faq_id: int, reason: str, tenant: str = TENANT) -> None:
    """Put a row in the state ANOTHER retraction ground leaves behind."""
    with kb_connection() as conn:
        faq_store.update_faq(conn, tenant, faq_id, status="retracted",
                             retract_reason=reason)
        conn.commit()


def _drift() -> dict[str, int]:
    with kb_connection() as conn:
        return faq_unservable.count_published_unservable(conn)


#: The answer this suite publishes, and the section of ``_kb_doc_fixtures.BODY`` it
#: is verbatim in. The shared ``publish_faq`` helper binds to the FIRST section
#: (``ord = 0``), which for that body is the title line — so its ``answer_spans`` are
#: NOT in its own section, a row the publish gate would have rejected (condition 1,
#: "answer is verbatim"). Harmless for tests that only ever retract; fatal here,
#: because restoring RE-VERIFIES the spans and would refuse a legitimate row for a
#: fixture artefact. So this suite publishes a gate-consistent FAQ: bound to the
#: section whose text contains the answer.
ANSWER = "Nhân viên được nghỉ 12 ngày phép mỗi năm."


def _publish_grounded_faq(document_id: int, *, tenant: str = TENANT,
                          question: str = "Được nghỉ bao nhiêu ngày phép?") -> int:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, section_path FROM kb_section WHERE document_id = %s "
                "  AND tenant_id = %s AND section_path <> '' ORDER BY ord LIMIT 1",
                (int(document_id), tenant))
            section = cur.fetchone()
        assert section is not None, "fixture body produced no titled section"
        faq_id = faq_store.insert_faq(
            conn, tenant, question=question, answer=ANSWER, answer_spans=[ANSWER],
            document_id=int(document_id), section_id=int(section["id"]),
            section_path=str(section["section_path"]), status="published",
            published_by=ADMIN)
        conn.commit()
    return faq_id


# ── the connector-sync path that caused the CI regression ────────────────────


class TestConnectorSync:
    def test_archiving_retracts_the_published_faq(self):
        """The CI bug, exactly: archiving through the sync path left the derived FAQ
        ``published`` behind a document T1 can no longer join."""
        document_id = doc()
        faq_id = publish_faq(document_id)

        assert _archive(document_id) is True

        assert doc_status(document_id) == "archived"
        row = faq_row(faq_id)
        assert row["status"] == "retracted"
        assert row["retract_reason"] == gate.REASON_SOURCE_NOT_LIVE
        assert _drift() == {}

    def test_the_retraction_is_journalled_as_a_lifecycle_decision(self):
        """R-1: auto-retractions are journalled, and the ACTOR is what makes them
        reversible — a human decision carries a username and is never undone."""
        document_id = doc()
        faq_id = publish_faq(document_id)

        _archive(document_id)

        entries = _gate_log(faq_id, gate.DECISION_RETRACTED)
        assert len(entries) == 1
        assert entries[0]["actor"] == faq_lifecycle.ACTOR_LIFECYCLE

    def test_archiving_twice_journals_one_retraction(self):
        """Idempotent: only ``published`` rows are touched, so a second sync pass
        over the same deletion reports and records nothing new."""
        document_id = doc()
        faq_id = publish_faq(document_id)

        _archive(document_id)
        assert _archive(document_id) is False

        assert len(_gate_log(faq_id, gate.DECISION_RETRACTED)) == 1

    def test_restore_republishes_what_the_lifecycle_retracted(self):
        """The reversible half. Without it, one sync reporting a record deleted
        destroys every FAQ derived from the document for good."""
        document_id = doc()
        faq_id = _publish_grounded_faq(document_id)
        _archive(document_id)
        assert faq_row(faq_id)["status"] == "retracted"

        assert _restore(document_id) is True

        row = faq_row(faq_id)
        assert row["status"] == "published"
        assert row["retract_reason"] is None
        restored = _gate_log(faq_id, gate.DECISION_RESTORED)
        assert len(restored) == 1
        assert restored[0]["actor"] == faq_lifecycle.ACTOR_LIFECYCLE

    def test_restore_keeps_the_faq_servable_by_scope(self):
        """A restored row must carry the document's applicability again — ``FAQ_SQL``
        filters on it, so an FAQ without scopes is published-but-unservable, i.e. the
        very state this invariant exists to abolish (R-17)."""
        document_id = doc()
        faq_id = _publish_grounded_faq(document_id)
        _archive(document_id)

        _restore(document_id)

        assert faq_row(faq_id)["scope_ids"], "restored FAQ lost its applicability"

    def test_restore_never_undoes_a_human_retraction(self):
        """A document coming back says nothing about a person's decision to pull an
        answer. Reversing it would silently re-publish content a human withdrew."""
        from services.api import _kb_faq_db

        document_id = doc()
        faq_id = _publish_grounded_faq(document_id)
        with kb_connection() as conn:
            _kb_faq_db.retract(conn, TENANT, faq_id, actor=ADMIN, reason="sai chính sách")
            conn.commit()
        assert faq_row(faq_id)["retract_reason"] == gate.REASON_MANUAL

        _archive(document_id)
        _restore(document_id)

        assert faq_row(faq_id)["status"] == "retracted"
        assert faq_row(faq_id)["retract_reason"] == gate.REASON_MANUAL
        assert _gate_log(faq_id, gate.DECISION_RESTORED) == []

    def test_restore_never_undoes_a_feedback_retraction(self):
        """Readers voting an answer wrong is also a content judgement — a live source
        document does not make a mis-worded FAQ correct."""
        document_id = doc()
        faq_id = _publish_grounded_faq(document_id)
        _set_retracted(faq_id, gate.REASON_FEEDBACK)

        _archive(document_id)
        _restore(document_id)

        assert faq_row(faq_id)["status"] == "retracted"
        assert faq_row(faq_id)["retract_reason"] == gate.REASON_FEEDBACK

    def test_restore_refuses_when_the_answer_is_no_longer_in_the_source(self):
        """Restoring is a GATE run, not a status flip: if the document came back with
        different text, the stored answer is no longer grounded and must stay out."""
        document_id = doc()
        faq_id = _publish_grounded_faq(document_id)
        _archive(document_id)
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE kb_document SET content = %s WHERE id = %s",
                ("Điều 5. Nghỉ phép hằng năm\n\nChế độ phép đã được thay đổi.\n",
                 document_id))
            conn.commit()

        _restore(document_id)

        assert faq_row(faq_id)["status"] == "retracted"
        assert _gate_log(faq_id, gate.DECISION_RESTORED) == []


# ── ingest / re-ingest writers ───────────────────────────────────────────────


class TestIngestPaths:
    def test_ocr_review_terminal_status_retracts(self):
        """``mark_ready(provenance='ocr')`` parks the document on ``ocr_review`` —
        deliberately NOT servable — so what it derived may not stay published."""
        document_id = doc()
        faq_id = publish_faq(document_id)

        with kb_connection() as conn:
            assert doc_ingest.mark_ready(conn, document_id,
                                         provenance="ocr") == doc_ingest.OCR_REVIEW_STATUS
            conn.commit()

        assert faq_row(faq_id)["status"] == "retracted"
        assert _drift() == {}

    def test_hand_back_retracts_then_ready_restores(self):
        """A re-ingest is the full round trip: ``processing`` is not servable, and the
        terminal status landing ``ready`` again must bring the FAQ back — otherwise a
        single re-ingest silently costs a document every FAQ it ever had."""
        document_id = doc()
        faq_id = _publish_grounded_faq(document_id)

        with kb_connection() as conn:
            kb_reingest._prepare_row(conn, document_id, None)
        assert doc_status(document_id) == "processing"
        assert faq_row(faq_id)["status"] == "retracted"

        with kb_connection() as conn:
            assert doc_ingest.mark_ready(conn, document_id) == "ready"
            conn.commit()

        assert faq_row(faq_id)["status"] == "published"
        assert _drift() == {}

    def test_a_failed_re_ingest_leaves_nothing_published(self, monkeypatch):
        """The composed re-ingest failure, which is the only reachable route from
        ``ready`` to ``failed`` for a document that has FAQ.

        ``ingest_document`` SKIPS a resumable row that is still ``ready``
        (``skipped: True``, nothing written), so a live document cannot be failed
        directly — it must first be handed back to ``processing`` by the re-ingest
        tool. This test drives that whole sequence and asserts the end state is
        consistent: the document is ``failed`` and nothing derived from it is
        published. The hook in ``knowledge/ingest.py``'s failure branch is the
        belt-and-braces half (``mark_failed`` carries no tenant and its module is at
        the 500-LOC budget, so the rule cannot live in that writer).
        """
        from services.runtime.knowledge.ingest import KnowledgeIngestor

        scope_id = scope()
        document_id = doc(scope_id=scope_id)
        faq_id = _publish_grounded_faq(document_id)
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT object_key FROM kb_document WHERE id = %s", (document_id,))
            object_key = str(cur.fetchone()["object_key"])

        with kb_connection() as conn:
            kb_reingest._prepare_row(conn, document_id, None)
        assert faq_row(faq_id)["status"] == "retracted"

        monkeypatch.setattr(
            "services.runtime.knowledge.ingest._embed_batch",
            lambda *a, **k: (_ for _ in ()).throw(RuntimeError("embed down")))
        with kb_connection() as conn:
            with pytest.raises(RuntimeError):
                KnowledgeIngestor(conn, TENANT).ingest_document(
                    collection_name="policy",
                    markdown="Điều 9. Nghỉ việc riêng\n\nNhân viên được nghỉ 3 ngày.\n",
                    title="Quyết định nghỉ phép", doc_code="QĐ-2026-015",
                    scope_ids=[scope_id], audience=[{"kind": "all"}],
                    object_key=object_key, mime_type="application/pdf")

        assert doc_status(document_id) == "failed"
        assert faq_row(faq_id)["status"] == "retracted"
        assert _drift() == {}

    def test_a_live_document_is_never_re_ingested_in_place(self):
        """Pins the premise the test above relies on: a resumable row that is still
        ``ready`` is skipped, so ``mark_failed`` can never strand published FAQ on a
        document that was live. Written down because the opposite reading of
        ``find_resumable`` (its status filter includes ``ready``) is what made the
        ingest-failure path look like a hole in the invariant."""
        from services.runtime.knowledge.ingest import KnowledgeIngestor

        scope_id = scope()
        document_id = doc(scope_id=scope_id)
        faq_id = _publish_grounded_faq(document_id)
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT object_key FROM kb_document WHERE id = %s", (document_id,))
            object_key = str(cur.fetchone()["object_key"])

        with kb_connection() as conn:
            result = KnowledgeIngestor(conn, TENANT).ingest_document(
                collection_name="policy",
                markdown="Điều 9. Nghỉ việc riêng\n\nNhân viên được nghỉ 3 ngày.\n",
                title="Quyết định nghỉ phép", doc_code="QĐ-2026-015",
                scope_ids=[scope_id], audience=[{"kind": "all"}],
                object_key=object_key, mime_type="application/pdf")
            conn.commit()

        assert result["skipped"] is True
        assert int(result["document_id"]) == document_id
        assert doc_status(document_id) == "ready"
        assert faq_row(faq_id)["status"] == "published"


# ── the admin PATCH path ─────────────────────────────────────────────────────


class TestAdminPatch:
    def test_archive_then_ready_round_trips_through_the_route(self, client):
        """R-1 changes the PATCH path to be reversible: the pre-existing one-way rule
        ("restoring never re-publishes") made an admin mis-click unrecoverable for
        every derived row. The response contract is unchanged — restorations are
        journalled and metered, not added as a new key the FE types do not know."""
        document_id = doc()
        faq_id = _publish_grounded_faq(document_id)

        archived = client.patch(f"/kb/documents/{document_id}",
                                json={"status": "archived"}, headers=hdr(ADMIN))
        assert archived.status_code == 200, archived.text
        assert archived.json()["retracted_faq_ids"] == [faq_id]
        assert archived.json()["retract_reason"] == gate.REASON_SOURCE_NOT_LIVE

        back = client.patch(f"/kb/documents/{document_id}", json={"status": "ready"},
                            headers=hdr(ADMIN))

        assert back.status_code == 200, back.text
        assert back.json()["retracted_faq_ids"] == []
        assert faq_row(faq_id)["status"] == "published"

    def test_a_closed_effective_window_retracts_and_reopening_restores(self, client):
        """Expiry is the second ground R-1 names ("hết hiệu lực"): the status still
        reads ``ready`` but the document is out of service, and the drift query has
        to agree with the reconcile about that or the gauge could never reach zero."""
        document_id = doc()
        faq_id = _publish_grounded_faq(document_id)

        client.patch(f"/kb/documents/{document_id}",
                     json={"effective_to": yesterday().isoformat()}, headers=hdr(ADMIN))
        assert faq_row(faq_id)["status"] == "retracted"
        assert _drift() == {}

        client.patch(f"/kb/documents/{document_id}", json={"clear_effective_to": True},
                     headers=hdr(ADMIN))

        assert faq_row(faq_id)["status"] == "published"


# ── drift detector: count, gauge, sweep, startup ─────────────────────────────


class TestDriftDetector:
    def test_sweep_repairs_a_writer_with_no_hook(self):
        """The level-triggered backstop. Simulates what every un-hooked writer does
        — flip the status, leave the derived rows — which is also how a status edited
        by hand during an incident reaches the database."""
        document_id = doc()
        faq_id = publish_faq(document_id)
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("UPDATE kb_document SET status = 'failed' WHERE id = %s",
                        (document_id,))
            conn.commit()
        assert _drift() == {TENANT: 1}

        with kb_connection() as conn:
            report = faq_unservable.sweep_unservable(conn)
            conn.commit()

        assert report["documents"] == 1
        assert report["retracted"] == [faq_id]
        assert faq_row(faq_id)["status"] == "retracted"
        assert _drift() == {}

    def test_the_count_matches_what_the_sweep_repairs(self):
        """One predicate, two uses (``NOT_LIVE_SQL`` + ``verify_source_live``): a
        gauge counting rows the reconcile does not fix could never reach zero."""
        document_id = doc()
        publish_faq(document_id)
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("UPDATE kb_document SET effective_to = %s WHERE id = %s",
                        (yesterday(), document_id))
            conn.commit()

        before = _drift()
        with kb_connection() as conn:
            swept = faq_unservable.sweep_unservable(conn)
            conn.commit()

        assert before == {TENANT: 1}
        assert len(swept["retracted"]) == 1
        assert _drift() == {}

    def test_the_gauge_reports_zero_for_a_clean_corpus(self):
        """Every known tenant is written, zeros included — a gauge only set on
        findings is indistinguishable from a gauge nobody updates."""
        publish_faq(doc())

        with kb_connection() as conn:
            total = faq_unservable.refresh_unservable_gauge(conn)

        assert total == 0
        assert REGISTRY.get_sample_value(GAUGE, {"tenant": TENANT}) == 0.0

    def test_the_gauge_counts_the_drift(self):
        document_id = doc()
        publish_faq(document_id)
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("UPDATE kb_document SET status = 'archived' WHERE id = %s",
                        (document_id,))
            conn.commit()

        with kb_connection() as conn:
            total = faq_unservable.refresh_unservable_gauge(conn)

        assert total == 1
        assert REGISTRY.get_sample_value(GAUGE, {"tenant": TENANT}) == 1.0

    def test_startup_check_repairs_and_reports(self):
        """The boot pass: count → repair → publish. It is the reason the CI corpus
        heals itself on the next deploy instead of waiting for a human to notice."""
        document_id = doc()
        faq_id = publish_faq(document_id)
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("UPDATE kb_document SET status = 'archived' WHERE id = %s",
                        (document_id,))
            conn.commit()

        with kb_connection() as conn:
            out = faq_unservable.startup_check(conn)

        assert out["before"] == 1
        assert out["retracted"] == [faq_id]
        assert out["after"] == 0
        assert faq_row(faq_id)["status"] == "retracted"

    def test_startup_check_never_blocks_boot(self):
        """Fail-safe by contract (R-1 "không chặn boot"): a broken connection is
        logged and returns, never raised at the API bootstrap."""
        class Exploding:
            def cursor(self):
                raise RuntimeError("db gone")

        out = faq_unservable.startup_check(Exploding())

        assert out == {"before": 0, "documents": 0, "retracted": [], "after": 0}


# ── registry contract: a NEW status writer cannot skip the rule ──────────────


class TestOcrReviewDecision:
    """``ocr_review`` → ``ready`` / ``archived`` — the ONE door out of that state.

    ``doc_ingest.resolve_ocr_review`` writes ``kb_document.status`` and is reached
    only through ``POST /kb/documents/{id}/ocr-review``, so the hook lives in the
    route (``doc_ingest`` is exactly at its 500-LOC budget, TD-0472) and the module
    is registered in ``STATUS_WRITER_MODULES`` for the AST contract above.
    """

    def _to_ocr_review(self, document_id: int) -> None:
        with kb_connection() as conn:
            assert doc_ingest.mark_ready(
                conn, document_id, provenance="ocr") == doc_ingest.OCR_REVIEW_STATUS
            conn.commit()

    def test_approving_restores_what_the_ingest_terminal_status_retracted(self, client):
        """The permanent-loss path this review closed.

        A document that was live with published FAQ, re-ingested from a scan, lands
        on ``ocr_review`` and the terminal-status writer retracts its FAQ (correct —
        ``ocr_review`` is not servable). APPROVING it returns the document to
        ``ready``, and nothing else in the system would ever bring those FAQ back:
        the drift sweep looks for ``published`` FAQ behind a NON-live document, never
        for lifecycle-retracted FAQ behind a live one, so the gauge reads 0 while the
        answers are gone. Red when ``faq_lifecycle.sync_for_document`` is removed
        from ``routes_kb_ocr.review_ocr_document``: the row stays ``retracted``
        forever. Observed on CI in this wave (TD-0470, documents #190/#191 were
        re-ingested to ``ocr_review`` and re-approved).
        """
        document_id = doc()
        faq_id = _publish_grounded_faq(document_id)
        self._to_ocr_review(document_id)
        assert faq_row(faq_id)["status"] == "retracted"

        r = client.post(f"/kb/documents/{document_id}/ocr-review",
                        json={"decision": "ready", "note": "đã đối chiếu"},
                        headers=hdr(ADMIN))

        assert r.status_code == 200, r.text
        assert doc_status(document_id) == "ready"
        assert faq_row(faq_id)["status"] == "published"
        assert faq_row(faq_id)["retract_reason"] is None
        assert _drift() == {}

    def test_rejecting_leaves_nothing_published(self, client):
        """``archived`` is the other direction: the reconcile must not republish."""
        document_id = doc()
        faq_id = _publish_grounded_faq(document_id)
        self._to_ocr_review(document_id)

        r = client.post(f"/kb/documents/{document_id}/ocr-review",
                        json={"decision": "archived"}, headers=hdr(ADMIN))

        assert r.status_code == 200, r.text
        assert doc_status(document_id) == "archived"
        assert faq_row(faq_id)["status"] == "retracted"
        assert _drift() == {}


class TestOneClock:
    def test_the_liveness_decision_reads_the_database_clock(self, monkeypatch):
        """ONE clock: the reconcile must judge the effective window on the DATABASE's
        BUSINESS date (``business_date.BUSINESS_DATE_SQL`` = ``now() AT TIME ZONE
        <daily_job_timezone>``, BR-08), the same clock the drift query
        (``NOT_LIVE_SQL``) and the serving predicate (``FAQ_SQL``) use.

        Pinned so it is red at ANY hour, not only when the machine's zone and the DB's
        disagree: the DB session runs at UTC-12, the business zone is UTC+14 (26 h
        apart ⇒ ``CURRENT_DATE`` ≠ the business date all day) and the process clock is
        pushed 2 days ahead. Red when ``sync_for_document`` stops passing ``today=``
        (``verify_source_live`` falls back to the PROCESS clock), when ``_db_today``
        reads the process clock, or when it goes back to ``SELECT CURRENT_DATE`` (the
        session's date, not the business date — the 00:00–07:00 VN flip of S7).
        """
        class _ProcessClockAhead(real_datetime):
            @classmethod
            def now(cls, tz=None):  # noqa: D102 — process clock 2 days off the DB
                return real_datetime.now(tz) + timedelta(days=2)

        monkeypatch.setattr(business_date, "datetime", _ProcessClockAhead)
        seen: list = []
        real = gate.verify_source_live

        def spy(document, *, today=None):
            seen.append(today)
            return real(document, today=today)

        document_id = doc()
        _publish_grounded_faq(document_id)
        # Spy ONLY the reconcile under test. Seeding (upload + publish) runs before the pin
        # on the default business zone, so a spy installed earlier also recorded THAT day —
        # which differs from the pinned UTC+14 day for 7 h of every day (17:00–24:00 VN),
        # making this test red by the wall clock (#1611), not by the code.
        monkeypatch.setattr(gate, "verify_source_live", spy)
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SET TIME ZONE 'Etc/GMT+12'")          # session = UTC-12
                cur.execute(
                    "INSERT INTO kb_lifecycle_setting (tenant_id, department_slug, key, value)"
                    " VALUES (NULL, NULL, %s, to_jsonb(%s::text))"
                    " ON CONFLICT (coalesce(tenant_id, ''), coalesce(department_slug, ''), key)"
                    " DO UPDATE SET value = EXCLUDED.value",
                    (business_date.SETTING_TIMEZONE, "Etc/GMT-14"))  # business = UTC+14
            faq_lifecycle.sync_for_document(conn, document_id, tenant_id=TENANT)
            with conn.cursor() as cur:
                cur.execute(f"SELECT {business_date.BUSINESS_DATE_SQL} AS business, "
                            "CURRENT_DATE AS session")
                row = cur.fetchone()
            conn.rollback()

        assert row["business"] != row["session"], "the pin no longer splits the clocks"
        assert seen, "the reconcile never asked whether the source is live"
        assert all(day == row["business"] for day in seen), (
            f"liveness judged on {seen} instead of the database's business date "
            f"{row['business']} (session CURRENT_DATE {row['session']})")


    def test_the_suites_today_is_the_business_date_not_current_date(self):
        """The test fixtures build every effective window from ``_kb_doc_fixtures.today``;
        it must be the SAME clock the code decides on (``business_today``), else
        "tomorrow" in a fixture is "today" for the code for the hours the two disagree
        (S7: 8 lifecycle tests red between 00:00 and 07:00 VN, green in the afternoon).

        Hour-independent: the business zone is pinned to whichever of UTC+14 / UTC-12
        (26 h apart ⇒ they never share a date) is NOT on the session's ``CURRENT_DATE``
        right now. Red when ``today()`` goes back to ``SELECT CURRENT_DATE``.
        """
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT CURRENT_DATE AS session, "
                        "(now() AT TIME ZONE 'Etc/GMT-14')::date AS east")
            row = cur.fetchone()
            zone = "Etc/GMT-14" if row["east"] != row["session"] else "Etc/GMT+12"
            cur.execute(
                "INSERT INTO kb_lifecycle_setting (tenant_id, department_slug, key, value)"
                " VALUES (NULL, NULL, %s, to_jsonb(%s::text))"
                " ON CONFLICT (coalesce(tenant_id, ''), coalesce(department_slug, ''), key)"
                " DO UPDATE SET value = EXCLUDED.value",
                (business_date.SETTING_TIMEZONE, zone))
            conn.commit()
        with kb_connection() as conn, conn.cursor() as cur:
            business = business_date.business_today(conn)
            cur.execute("SELECT CURRENT_DATE AS session")
            session = cur.fetchone()["session"]

        assert business != session, "the pin no longer splits the clocks"
        assert fixture_today() == business, (
            f"fixture today() {fixture_today()} is not the business date {business} "
            f"(session CURRENT_DATE {session})")


class TestWriterRegistryContract:
    """Source inspection only (no DB) — the same posture as ``test_guard_surfaces``.

    ``archive_document`` shipped without the cascade and nothing failed. This makes
    the omission machine-checkable: every module registered as a
    ``kb_document.status`` writer must CALL an enforcement door.
    """

    @staticmethod
    def _calls(module, names: tuple[str, ...]) -> bool:
        tree = ast.parse(inspect.getsource(module))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            if isinstance(fn, ast.Name) and fn.id in names:
                return True
            if isinstance(fn, ast.Attribute) and fn.attr in names:
                return True
        return False

    def test_registry_shape(self):
        assert faq_lifecycle.STATUS_WRITER_MODULES, "at least one writer must be registered"
        for module_path in faq_lifecycle.STATUS_WRITER_MODULES.values():
            importlib.import_module(module_path)

    @pytest.mark.parametrize(
        "ground,module_path", sorted(faq_lifecycle.STATUS_WRITER_MODULES.items()))
    def test_every_status_writer_calls_an_enforcement_door(self, ground, module_path):
        module = importlib.import_module(module_path)
        assert self._calls(module, faq_lifecycle.ENFORCEMENT_CALLS), (
            f"{ground!r} ({module_path}) writes kb_document.status but calls none of "
            f"{faq_lifecycle.ENFORCEMENT_CALLS} — a published FAQ would be left behind "
            "a non-live document, unservable and silent (R-1)")

    def test_the_restorable_reason_is_the_lifecycle_one(self):
        """Pins the two vocabularies together: the reason the lifecycle WRITES on a
        retraction must be the one it is allowed to UNDO, or a restore would quietly
        never fire."""
        from services.runtime.knowledge import supersede_cascade

        assert faq_lifecycle.RESTORABLE_REASON == supersede_cascade.RETRACT_REASON_NOT_LIVE
        assert faq_lifecycle.RESTORABLE_REASON in gate.REASONS
        assert supersede_cascade.RETRACT_REASON != faq_lifecycle.RESTORABLE_REASON
