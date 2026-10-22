"""FIX L — after a re-ingest an FAQ follows its ANSWER, never its old ``section_ord``.

The defect this pins (measured on kind before the fix): ``reembed --rechunk`` predicted
**2128 → 2353 sections** over the stored corpus with **371 published FAQ** bound by
``(document_id, section_ord)`` alone, because R-9's cleanup changes the section layout.
An ord that still EXISTS then addresses a different section, and the ord-only UPDATE
re-bound onto it "successfully" — the FAQ kept serving its answer under someone else's
breadcrumb. Silent-wrong at a boundary.

Red-when-reverted map (revert the fix ⇒ the named group goes red):

* ``TestTheRule``            — the rule itself, pure: proof wins, the old ord is only a
                               tie-breaker between EXACT matches, and nothing unproved
                               is ever pointed somewhere.
* ``TestOnPostgres``         — the same rule through the real rows: a shifted layout
                               moves the pointer AND the breadcrumb, a deleted span
                               flags the row out of T1 with a reason code and a journal
                               entry, duplicates tie-break by the old ord, a row with no
                               spans keeps its ord (counted as unproved), and the pass is
                               idempotent. Both doors (``kb_reingest.rebind_faq`` and
                               ``faq_store.rebind_sections``) go through it.
* ``TestDryRunPredictsApply``— through the PRODUCTION activity (``kb_ingest_document``,
                               S3 fetch patched): what ``plan_for`` predicts per document
                               is what the apply path reports, including the move.
"""
from __future__ import annotations

import io

import pytest

from services.runtime.knowledge import faq_rebind as fr
from services.runtime.knowledge import faq_store, kb_reingest, reembed
from services.runtime.knowledge.faq_gate import load_sections
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.knowledge.structure import split_sections

TENANT = "fptshop"
COLL = "policy"

NIGHT_SPAN = "Nhân viên trực ca đêm được phụ cấp 200.000 đồng mỗi ca."
FILING_SPAN = "Nhân viên gửi đề nghị trước ngày 05 hằng tháng."

#: v1 — the FAQ's answer sits in the section at ord 1 ("Điều 1").
V1 = f"""Quyết định QĐ-2026-900 về phụ cấp trực.

Điều 1. Phụ cấp ca đêm
{NIGHT_SPAN}

Điều 2. Thủ tục đề nghị
{FILING_SPAN}
"""

#: v2 — an article appears BEFORE it (what R-9's cleanup does to the layout). ord 1
#: still exists, still breadcrumbs as "Điều 1", and now holds DIFFERENT text: the exact
#: shape that made the ord-only rebind silently wrong.
V2 = f"""Quyết định QĐ-2026-900 về phụ cấp trực.

Điều 1. Phạm vi áp dụng
Quy định này áp dụng cho nhân viên khối cửa hàng.

Điều 2. Phụ cấp ca đêm
{NIGHT_SPAN}

Điều 3. Thủ tục đề nghị
{FILING_SPAN}
"""

#: v3 — the answer is gone from the document altogether.
V3 = f"""Quyết định QĐ-2026-900 về phụ cấp trực.

Điều 1. Thủ tục đề nghị
{FILING_SPAN}
"""

#: v4 — the same sentence in two sections (an annex repeating an article).
V4 = f"""Quyết định QĐ-2026-900 về phụ cấp trực.

Điều 1. Phụ cấp ca đêm
{NIGHT_SPAN}

Điều 2. Phụ lục nhắc lại
{NIGHT_SPAN}
"""


# ── the rule, with no database at all ───────────────────────────────────────

def _cand(ord_: int, text: str, path: str = "", section_id: int | None = None):
    return fr.Candidate(ord=ord_, text=text, section_path=path, section_id=section_id)


class TestTheRule:
    def test_a_span_still_at_its_own_ord_stays_there(self):
        faq = fr.FaqRow(faq_id=1, spans=(NIGHT_SPAN,), section_ord=1)

        decision = fr.decide(faq, [_cand(0, "Mở đầu."), _cand(1, NIGHT_SPAN, "Điều 1")])

        assert (decision.outcome, decision.matched) == (fr.OUTCOME_SAME, 1)
        assert decision.target is not None and decision.target.ord == 1

    def test_a_span_that_moved_takes_the_pointer_with_it(self):
        """The core of FIX L: ord 1 still exists and still breadcrumbs the same way,
        so neither an ord check nor a path check would notice — only the text does."""
        faq = fr.FaqRow(faq_id=1, spans=(NIGHT_SPAN,), section_ord=1)
        candidates = [_cand(0, "Mở đầu."), _cand(1, "Quy định này áp dụng…", "Điều 1"),
                      _cand(2, NIGHT_SPAN, "Điều 2")]

        decision = fr.decide(faq, candidates)

        assert decision.outcome == fr.OUTCOME_MOVED
        assert decision.target is not None
        assert (decision.target.ord, decision.target.section_path) == (2, "Điều 2")
        assert "ord=1" in decision.detail and "ord=2" in decision.detail

    def test_whitespace_differences_do_not_break_the_match(self):
        """The matcher is the gate's own (``verify_spans`` → whitespace-normalised), so
        a re-render that re-wraps a line is a MATCH, not a lost binding."""
        faq = fr.FaqRow(faq_id=1, spans=("Nhân viên trực ca đêm được phụ cấp",),
                        section_ord=1)

        decision = fr.decide(faq, [_cand(1, "Nhân viên trực ca đêm\n  được  phụ cấp "
                                            "200.000 đồng mỗi ca.")])

        assert decision.outcome == fr.OUTCOME_SAME

    def test_a_vanished_span_is_flagged_not_rebound(self):
        faq = fr.FaqRow(faq_id=1, spans=(NIGHT_SPAN,), section_ord=1)

        decision = fr.decide(faq, [_cand(0, "Mở đầu."), _cand(1, FILING_SPAN, "Điều 1")])

        assert decision.outcome == fr.OUTCOME_NEEDS_REVIEW
        assert decision.reason == fr.REASON_SPAN_GONE
        assert decision.target is None, "never a pointer we cannot prove"

    def test_every_span_has_to_be_in_the_SAME_section(self):
        """A two-span answer split across two sections is not proved by either."""
        faq = fr.FaqRow(faq_id=1, spans=(NIGHT_SPAN, FILING_SPAN), section_ord=1)

        decision = fr.decide(faq, [_cand(1, NIGHT_SPAN), _cand(2, FILING_SPAN)])

        assert (decision.outcome, decision.reason) == (fr.OUTCOME_NEEDS_REVIEW,
                                                       fr.REASON_SPAN_GONE)

    def test_duplicate_spans_tie_break_on_the_old_ord(self):
        faq = fr.FaqRow(faq_id=1, spans=(NIGHT_SPAN,), section_ord=2)

        decision = fr.decide(faq, [_cand(1, NIGHT_SPAN, "Điều 1"),
                                   _cand(2, NIGHT_SPAN, "Điều 2")])

        assert (decision.outcome, decision.matched) == (fr.OUTCOME_SAME, 2)
        assert decision.target is not None and decision.target.ord == 2

    def test_duplicate_spans_with_no_old_ord_among_them_are_flagged(self):
        faq = fr.FaqRow(faq_id=1, spans=(NIGHT_SPAN,), section_ord=9)

        decision = fr.decide(faq, [_cand(1, NIGHT_SPAN), _cand(2, NIGHT_SPAN)])

        assert decision.outcome == fr.OUTCOME_NEEDS_REVIEW
        assert decision.reason == fr.REASON_NO_UNIQUE_SECTION
        assert decision.matched == 2 and "2 mục" in decision.detail

    def test_a_row_without_spans_keeps_its_ord_but_is_counted_as_unproved(self):
        """Legacy / hand-written rows carry no gate-verified span, so the durable key
        is all they ever had. Used — and reported — never silently called 'proved'."""
        faq = fr.FaqRow(faq_id=1, spans=(), section_ord=1)

        decision = fr.decide(faq, [_cand(0, "Mở đầu."), _cand(1, FILING_SPAN, "Điều 1")])

        assert decision.outcome == fr.OUTCOME_UNVERIFIED
        assert decision.target is not None and decision.target.ord == 1

    def test_no_spans_and_no_such_ord_is_flagged(self):
        decision = fr.decide(fr.FaqRow(faq_id=1, spans=(), section_ord=9),
                             [_cand(0, "Mở đầu.")])

        assert (decision.outcome, decision.reason) == (fr.OUTCOME_NEEDS_REVIEW,
                                                       fr.REASON_NO_UNIQUE_SECTION)

    def test_a_section_whose_text_cannot_be_recovered_never_wins_a_match(self):
        """``load_sections``' hash tripwire can leave a section text-less. Absence of
        text is not evidence of absence of the span: it may still take an UNPROVED
        by-ord binding, but it can never be reported as proof."""
        faq = fr.FaqRow(faq_id=1, spans=(NIGHT_SPAN,), section_ord=1)

        decision = fr.decide(faq, [_cand(1, "", "Điều 1"), _cand(2, "", "Điều 2")])

        assert decision.outcome == fr.OUTCOME_UNVERIFIED
        assert decision.target is not None and decision.target.ord == 1

    def test_counts_always_reports_every_outcome(self):
        tally = fr.counts([fr.decide(fr.FaqRow(faq_id=1, spans=(NIGHT_SPAN,),
                                               section_ord=1), [_cand(1, NIGHT_SPAN)])])

        assert tally == {"same": 1, "moved": 0, "needs_review": 0, "unverified": 0}
        assert set(tally) == set(fr.OUTCOMES), "a stable report shape"


# ── the same rule on real rows ──────────────────────────────────────────────

def _scope(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, NULL, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id", (TENANT, "FPTShop"))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, markdown: str = V1) -> int:
    out = KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name=COLL, markdown=markdown, title="Phụ cấp trực",
        doc_code="QĐ-2026-900", scope_ids=[_scope(conn)], audience=[{"kind": "all"}])
    conn.commit()
    return int(out["document_id"])


def _sections(conn, document_id: int) -> dict[int, dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT id, ord, section_path FROM kb_section "
                    "WHERE document_id = %s ORDER BY ord", (document_id,))
        return {int(r["ord"]): dict(r) for r in cur.fetchall()}


def _faq(conn, faq_id: int) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT section_id, section_ord, section_path, status, needs_review, "
                    "needs_review_reason FROM kb_faq WHERE id = %s", (faq_id,))
        return dict(cur.fetchone())


def _add_faq(conn, document_id: int, *, ord_: int, spans=(NIGHT_SPAN,),
             status: str = "published", question: str = "Phụ cấp ca đêm bao nhiêu?") -> int:
    """One FAQ written by the canonical writer, bound to the section at ``ord_``."""
    section = _sections(conn, document_id).get(ord_) or {}
    faq_id = faq_store.insert_faq(
        conn, TENANT, question=question, answer=faq_store.answer_from_spans(spans),
        answer_spans=list(spans), document_id=document_id,
        section_id=section.get("id"), section_path=str(section.get("section_path") or ""),
        section_ord=ord_, status=status, published_by="gate:test",
        embedding=[0.1] * 768)
    conn.commit()
    return int(faq_id)


def _reingest_sections(conn, document_id: int, markdown: str) -> None:
    """The section rewrite a re-ingest performs, without S3.

    Exactly the three writes the production path does: ``clear_partial`` DELETEs the
    sections (the ``ON DELETE SET NULL`` FK degrades every FAQ pointer),
    ``kb_document.content`` moves with the new text (``kb_reingest._prepare_row``), and
    ``write_sections`` re-inserts from today's splitter with FRESH ids.
    """
    from services.runtime.knowledge.doc_ingest import clear_partial, write_sections

    clear_partial(conn, document_id)
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET content = %s WHERE id = %s",
                    (markdown, document_id))
    write_sections(conn, document_id, TENANT, list(split_sections(markdown)))
    conn.commit()


def _journal(conn, faq_id: int) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT decision, reason_code, detail, actor FROM kb_gate_log "
                    "WHERE subject_kind = 'faq' AND subject_id = %s ORDER BY id",
                    (int(faq_id),))
        return [dict(r) for r in cur.fetchall()]


class TestOnPostgres:
    def test_the_faq_follows_its_span_to_the_new_ord(self, pg_conn):
        document_id = _ingest(pg_conn, V1)
        faq_id = _add_faq(pg_conn, document_id, ord_=1)
        before = _faq(pg_conn, faq_id)
        assert (before["section_ord"], before["section_path"]) == (1, "Điều 1")

        _reingest_sections(pg_conn, document_id, V2)
        assert _faq(pg_conn, faq_id)["section_id"] is None, "the FK must SET NULL"
        report = kb_reingest.rebind_faq(pg_conn, document_id)
        pg_conn.commit()

        after = _faq(pg_conn, faq_id)
        sections = _sections(pg_conn, document_id)
        assert after["section_ord"] == 2, "the pointer followed the answer, not the ord"
        assert after["section_path"] == "Điều 2"
        assert after["section_id"] == sections[2]["id"]
        assert after["needs_review"] is False and after["status"] == "published"
        assert report["counts"]["moved"] == 1 and report["unbound"] == []
        assert report["rebound"] >= 1

        # Why "moved" is the only correct answer: ord 1 still exists AND still
        # breadcrumbs as "Điều 1" — only its TEXT is somebody else's.
        texts = load_sections(pg_conn, TENANT, document_id, V2)
        assert sections[1]["section_path"] == "Điều 1"
        assert NIGHT_SPAN not in texts[1]["text"]
        assert NIGHT_SPAN in texts[2]["text"]

    def test_a_deleted_span_leaves_t1_with_a_reason_instead_of_a_wrong_pointer(
            self, pg_conn):
        document_id = _ingest(pg_conn, V1)
        faq_id = _add_faq(pg_conn, document_id, ord_=1)

        _reingest_sections(pg_conn, document_id, V3)
        report = kb_reingest.rebind_faq(pg_conn, document_id)
        pg_conn.commit()

        after = _faq(pg_conn, faq_id)
        assert after["section_id"] is None, "no pointer is better than a wrong one"
        assert after["needs_review"] is True
        assert after["needs_review_reason"] == fr.REASON_SPAN_GONE
        assert report["counts"]["needs_review"] == 1 and report["rebound"] == 0
        assert [row["id"] for row in report["unbound"]] == [faq_id], (
            "a published row that left T1 is what makes the CLI exit non-zero")
        # Out of T1 by construction (`kb_answer_router._FAQ_SQL` filters
        # `NOT f.needs_review`) and on HR's worklist.
        worklist = faq_store.list_faq(pg_conn, TENANT, needs_review=True)
        assert faq_id in [int(r["id"]) for r in worklist]
        entries = [e for e in _journal(pg_conn, faq_id)
                   if e["reason_code"] == fr.REASON_SPAN_GONE]
        assert len(entries) == 1 and entries[0]["actor"] == fr.ACTOR
        assert entries[0]["decision"] == "retracted"

    def test_two_identical_spans_tie_break_on_the_old_ord(self, pg_conn):
        document_id = _ingest(pg_conn, V1)
        kept = _add_faq(pg_conn, document_id, ord_=1)
        orphan = _add_faq(pg_conn, document_id, ord_=9,
                          question="Phụ cấp ca đêm là bao nhiêu tiền?")

        _reingest_sections(pg_conn, document_id, V4)
        report = kb_reingest.rebind_faq(pg_conn, document_id)
        pg_conn.commit()

        assert _faq(pg_conn, kept)["section_ord"] == 1, "the old ord broke the tie"
        assert _faq(pg_conn, kept)["section_path"] == "Điều 1"
        flagged = _faq(pg_conn, orphan)
        assert flagged["needs_review"] is True
        assert flagged["needs_review_reason"] == fr.REASON_NO_UNIQUE_SECTION
        assert report["counts"] == {"same": 1, "moved": 0, "needs_review": 1,
                                    "unverified": 0}

    def test_a_row_without_spans_keeps_its_ord_and_is_reported_unproved(self, pg_conn):
        document_id = _ingest(pg_conn, V1)
        faq_id = _add_faq(pg_conn, document_id, ord_=1, spans=())

        _reingest_sections(pg_conn, document_id, V2)
        report = kb_reingest.rebind_faq(pg_conn, document_id)
        pg_conn.commit()

        after = _faq(pg_conn, faq_id)
        assert after["section_ord"] == 1, "nothing to prove with ⇒ the durable key"
        assert after["section_id"] == _sections(pg_conn, document_id)[1]["id"]
        assert after["needs_review"] is False
        assert report["counts"]["unverified"] == 1 and report["rebound"] == 1

    def test_a_candidate_row_is_flagged_but_does_not_fail_the_run(self, pg_conn):
        """Exit-code semantics: only rows that were SERVED count as lost answers."""
        document_id = _ingest(pg_conn, V1)
        faq_id = _add_faq(pg_conn, document_id, ord_=1, status="candidate")

        _reingest_sections(pg_conn, document_id, V3)
        report = kb_reingest.rebind_faq(pg_conn, document_id)
        pg_conn.commit()

        assert _faq(pg_conn, faq_id)["needs_review"] is True
        assert report["counts"]["needs_review"] == 1
        assert report["unbound"] == [], "a candidate was never in T1"

    def test_the_pass_is_idempotent(self, pg_conn):
        document_id = _ingest(pg_conn, V1)
        night = _add_faq(pg_conn, document_id, ord_=1)
        filing = _add_faq(pg_conn, document_id, ord_=2, spans=(FILING_SPAN,),
                          question="Nộp đề nghị khi nào?")

        # V3 drops the night-shift article and leaves the filing one at ord 1.
        _reingest_sections(pg_conn, document_id, V3)
        first = kb_reingest.rebind_faq(pg_conn, document_id)
        pg_conn.commit()
        again = kb_reingest.rebind_faq(pg_conn, document_id)
        pg_conn.commit()

        assert first["counts"] == {"same": 0, "moved": 1, "needs_review": 1,
                                   "unverified": 0}
        assert _faq(pg_conn, filing)["section_ord"] == 1, "its span moved to Điều 1"
        assert _faq(pg_conn, night)["needs_review"] is True
        assert again["rebound"] == 0, "a settled document re-binds nothing"
        assert [row["id"] for row in again["unbound"]] == [night], (
            "still reported while unresolved — the operator must keep seeing it")
        demotions = [e for e in _journal(pg_conn, night)
                     if e["reason_code"] == fr.REASON_SPAN_GONE]
        assert len(demotions) == 1, "a second run must not append another journal row"
        assert _journal(pg_conn, filing) == [], "a re-bound row is not a gate decision"

    def test_an_already_flagged_row_keeps_its_first_reason(self, pg_conn):
        """Another check's signal (e.g. ``faq_clean``'s ``tone_pronoun``) is not
        overwritten — the row is out of T1 either way — but it is still reported."""
        document_id = _ingest(pg_conn, V1)
        faq_id = _add_faq(pg_conn, document_id, ord_=1)
        faq_store.update_faq(pg_conn, TENANT, faq_id, needs_review=True,
                             needs_review_reason="tone_pronoun")
        pg_conn.commit()

        _reingest_sections(pg_conn, document_id, V3)
        report = kb_reingest.rebind_faq(pg_conn, document_id)
        pg_conn.commit()

        assert _faq(pg_conn, faq_id)["needs_review_reason"] == "tone_pronoun"
        assert report["counts"]["needs_review"] == 1
        assert [row["id"] for row in report["unbound"]] == [faq_id]

    def test_both_doors_run_the_same_rule(self, pg_conn):
        """``faq_store.rebind_sections`` is the other entry point (API/tests) — it must
        not keep a second, ord-only rule alive beside this one."""
        document_id = _ingest(pg_conn, V1)
        faq_id = _add_faq(pg_conn, document_id, ord_=1)

        _reingest_sections(pg_conn, document_id, V2)
        rebound = faq_store.rebind_sections(pg_conn, TENANT, document_id)
        pg_conn.commit()

        assert rebound == 1
        assert _faq(pg_conn, faq_id)["section_ord"] == 2
        assert faq_store.rebind_sections(pg_conn, TENANT, document_id) == 0


# ── dry-run vs apply, through the production activity ───────────────────────

def _workbook(*rows: tuple[str, str]) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Trực"
    sheet.append(["Vị trí", "Phụ cấp"])
    for row in rows:
        sheet.append(list(row))
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


NIGHT = ("Bảo vệ ca đêm", "200.000 đồng/ca")
EVENING = ("Bảo vệ ca chiều", "180.000 đồng/ca")
SHEET_SPAN = "- Phụ cấp: 200.000 đồng/ca"


class TestDryRunPredictsApply:
    """The real path: ``reingest_one`` runs ``kb_ingest_document`` (S3 fetch patched),
    so the sections are written by the production pipeline and the FAQ rebinding is the
    one the operator will see."""

    @staticmethod
    def _seed(conn, object_key: str) -> int:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO kb_collection (tenant_id, name) VALUES (%s, %s) "
                        "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
                        "RETURNING id", (TENANT, COLL))
            collection_id = int(cur.fetchone()["id"])
            cur.execute(
                "INSERT INTO kb_document (collection_id, title, content, hash, status, "
                "object_key, mime_type) VALUES (%s, %s, %s, %s, 'ready', %s, %s) "
                "RETURNING id",
                (collection_id, "phu-cap.xlsx", "nội dung cũ", "h-phu-cap", object_key,
                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
            document_id = int(cur.fetchone()["id"])
            cur.execute("INSERT INTO kb_applicability (subject_kind, subject_id, "
                        "scope_id, tenant_id) VALUES ('document', %s, %s, %s)",
                        (document_id, _scope(conn), TENANT))
        conn.commit()
        return document_id

    @staticmethod
    def _run(conn, store) -> dict:
        row = kb_reingest.select_documents(conn, tenant_id=TENANT, formats=("excel",))[0]
        plan = kb_reingest.plan_for(conn, row)
        applied = kb_reingest.reingest_one(conn, store, row, plan.pop("_markdown"))
        return {"plan": plan, "applied": applied}

    def test_a_row_inserted_above_moves_the_faq_and_the_dry_run_says_so(
            self, pg_conn, pg_store, monkeypatch):
        from services.runtime.activities import _s3

        object_key = f"kb/{TENANT}/phu-cap.xlsx"
        document_id = self._seed(pg_conn, object_key)
        monkeypatch.setattr(_s3, "download_bytes_from_s3", lambda key: _workbook(NIGHT))
        self._run(pg_conn, pg_store)
        night_ord = next(
            ord_ for ord_, section in _sections(pg_conn, document_id).items()
            if "Bảo vệ ca đêm" in str(section["section_path"]))
        faq_id = _add_faq(pg_conn, document_id, ord_=night_ord, spans=(SHEET_SPAN,))

        # A row for the EVENING shift lands above it ⇒ every later ord shifts by one.
        monkeypatch.setattr(_s3, "download_bytes_from_s3",
                            lambda key: _workbook(EVENING, NIGHT))
        out = self._run(pg_conn, pg_store)

        predicted = out["plan"]["faq_rebind"]
        assert predicted == {"same": 0, "moved": 1, "needs_review": 0, "unverified": 0}
        assert out["applied"]["faq_rebind"] == predicted, (
            "the dry-run must predict what the apply path reports")
        assert out["applied"]["faq_unbound"] == []
        after = _faq(pg_conn, faq_id)
        sections = _sections(pg_conn, document_id)
        assert after["section_ord"] == night_ord + 1
        assert "Bảo vệ ca đêm" in str(sections[after["section_ord"]]["section_path"])
        assert after["section_id"] == sections[after["section_ord"]]["id"]
        assert "Bảo vệ ca chiều" in str(sections[night_ord]["section_path"]), (
            "the old ord is occupied by someone else — what the ord-only rule bound to")

    def test_the_run_report_and_the_rechunk_summary_carry_the_numbers(
            self, pg_conn, pg_store, monkeypatch):
        from services.runtime.activities import _s3

        object_key = f"kb/{TENANT}/phu-cap.xlsx"
        document_id = self._seed(pg_conn, object_key)
        monkeypatch.setattr(_s3, "download_bytes_from_s3", lambda key: _workbook(NIGHT))
        self._run(pg_conn, pg_store)
        night_ord = next(
            ord_ for ord_, section in _sections(pg_conn, document_id).items()
            if "Bảo vệ ca đêm" in str(section["section_path"]))
        _add_faq(pg_conn, document_id, ord_=night_ord, spans=("- Phụ cấp: KHÔNG CÓ",))

        monkeypatch.setattr(_s3, "download_bytes_from_s3", lambda key: _workbook(NIGHT))
        report = kb_reingest.reingest(pg_conn, document_id=document_id,
                                      formats=("excel",), dry_run=True)
        summary = reembed.rechunk(pg_conn, tenant_id=TENANT)

        assert report["faq_rebind"]["needs_review"] == 1
        assert report["faq_at_risk"] == 1, (
            "faq_at_risk stays the needs_review count so the exit codes keep meaning")
        assert summary["faq_needs_review"] == 1 and summary["faq_at_risk"] == 1
        assert summary["faq_rebind_moved"] == 0 and summary["faq_rebind_same"] == 0
        assert summary["faq_unbound"] == [], "a dry-run loses nothing"

    def test_an_unreadable_original_contributes_no_faq_numbers(self, pg_conn, monkeypatch):
        from services.runtime.activities import _s3

        self._seed(pg_conn, f"kb/{TENANT}/phu-cap.xlsx")

        def _boom(key: str) -> bytes:
            raise RuntimeError("endpoint unreachable")

        monkeypatch.setattr(_s3, "download_bytes_from_s3", _boom)
        report = kb_reingest.reingest(pg_conn, formats=("excel",), dry_run=True)

        assert len(report["unreadable"]) == 1
        assert report["faq_rebind"] == {"same": 0, "moved": 0, "needs_review": 0,
                                        "unverified": 0}
        assert report["faq_at_risk"] == 0


@pytest.mark.parametrize("reason", [fr.REASON_SPAN_GONE, fr.REASON_NO_UNIQUE_SECTION])
def test_every_reason_code_is_in_the_gate_vocabulary(reason):
    """The reason is a Prometheus label and a UI copy key — it must stay bounded."""
    from services.runtime.knowledge import faq_gate

    assert reason in faq_gate.REASONS
