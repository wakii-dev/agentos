"""T-1 — document store admin surface (spec ``kb-feedback-wave`` R-1/R-2/R-5/R-7/R-10).

Runs against the per-test PostgreSQL clone (the autouse PG isolation fixture rebinds
``app._store``), so routes, seeding and assertions all share one real DB. The object
store is faked at the one seam the production code presigns through and the fake
RECORDS the parameters, because what is signed into the URL — the response-header
overrides — is the whole of the view-vs-download decision (R-5). Seeding helpers are
shared with ``test_kb_categories.py`` (``_kb_doc_fixtures``).

Each test is RED when its guard is removed: read the source document with the
caller's tenant instead of the VISIBLE set, or validate the object key against the
READER rather than the document's OWNER ⇒ the holding-company cases 404 again
(BUG-FRT-SRC); drop the audience re-check ⇒ ``…still_checks_audience`` lets a
stranger in; hand out ``download_url`` unconditionally ⇒ ``…null_for_a_plain_reader``
fails; drop ``retract_derived_for`` from ``doc_ingest.supersede_previous`` ⇒
``…explicit_supersede…`` sees a ``published`` FAQ on a dead document (TD-0376), and
``faq_lifecycle.sync_for_document`` from ``_kb_db.update_document`` ⇒ the
archive/expire cases fail; ignore an unknown
``?effective=`` ⇒ ``…unknown_effective…`` fails; count ``total`` without the page's
filters ⇒ ``…total_under_the_same_filters`` fails.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app
from services.runtime.knowledge import faq_store

from ._kb_doc_fixtures import (
    ADMIN,
    CONFIG,
    OTHER_READER,
    PARENT,
    READER,
    SIBLING,
    category,
    days_ago,
    doc,
    doc_status,
    fact_status,
    faq_row,
    hdr,
    install_presigner,
    publish_faq,
    publish_fact,
    scope,
    section_of,
    tomorrow,
    yesterday,
)


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


@pytest.fixture()
def presign(monkeypatch):
    return install_presigner(monkeypatch)


# ── R-1 · BUG-FRT-SRC: the citation link onto a holding-company document ─────


class TestSourceVisibility:
    def test_a_subsidiary_employee_opens_a_holding_company_document(self, client, presign):
        """The bug: ``frt`` documents are retrieved and cited for an FPTShop
        employee, but the endpoint behind the citation read them with the READER's
        tenant and validated the key (``kb/frt/…``) against the reader, so every one
        answered 404."""
        document_id = doc(tenant=PARENT, title="Quy định Hội sở")

        r = client.get(f"/kb/documents/{document_id}/source", headers=hdr(READER))

        assert r.status_code == 200, r.text
        assert r.json()["view_url"].startswith("https://minio.example/kb/frt/")
        # Proof the key was validated against the OWNER, not the reader: the signed
        # key is the parent's, and validation would have refused it otherwise.
        assert presign.calls[0]["Key"].startswith("kb/frt/")

    def test_a_sibling_tenants_document_is_not_found(self, client, presign):
        """fptshop ⇄ long_chau stay absolutely isolated — widening to the parent must
        not become widening to a sibling."""
        document_id = doc(tenant=SIBLING)

        r = client.get(f"/kb/documents/{document_id}/source", headers=hdr(READER))

        assert r.status_code == 404
        assert presign.calls == []

    def test_a_holding_company_document_still_checks_audience(self, client, presign):
        """Reading wider must not read deeper: the audience gate is unchanged, and a
        reader outside it gets 404 (not 403), so the endpoint cannot be used to probe
        which documents exist."""
        document_id = doc(tenant=PARENT,
                          audience=[{"kind": "group", "value": "finance.approver"}])

        allowed = client.get(f"/kb/documents/{document_id}/source", headers=hdr(READER))
        denied = client.get(f"/kb/documents/{document_id}/source",
                            headers=hdr(OTHER_READER))

        assert allowed.status_code == 200, allowed.text
        assert denied.status_code == 404

    def test_a_key_outside_the_owning_tenant_is_refused(self, client, presign):
        """The widening replaces "key must match the reader" with "key must match the
        OWNER" — not with "any key will do". A row whose key belongs to a third
        tenant is still refused, and nothing is signed."""
        document_id = doc(tenant=PARENT, key_tenant=SIBLING)

        r = client.get(f"/kb/documents/{document_id}/source", headers=hdr(READER))

        assert r.status_code == 404
        assert presign.calls == []

    def test_a_document_without_an_object_key_is_not_found(self, client, presign):
        document_id = doc(with_key=False)

        assert client.get(f"/kb/documents/{document_id}/source",
                          headers=hdr(READER)).status_code == 404


# ── R-5 · view inline by default, download only when allowed ─────────────────


class TestViewAndDownload:
    def test_view_url_is_inline_and_url_is_its_alias(self, client, presign):
        """#1 "phải tải văn bản mới xem được": the default link now RENDERS. ``url``
        stays as an alias of ``view_url`` because the citation UI already reads it."""
        document_id = doc()

        body = client.get(f"/kb/documents/{document_id}/source",
                          headers=hdr(READER)).json()

        assert body["url"] == body["view_url"]
        assert "disposition=inline" in body["view_url"]
        assert presign.dispositions() == ["inline"]
        # An inline view also needs the content type: MinIO serves an object with no
        # stored type as a download whatever the disposition says.
        assert presign.calls[0]["ResponseContentType"] == "application/pdf"

    def test_a_pdf_stored_as_octet_stream_is_served_and_reported_as_pdf(
            self, client, presign):
        """#2777 (ci row TEST-3.1): the browser sent ``application/octet-stream`` for a
        real PDF. The type is derived from the key, so the existing row embeds in the
        "Bản gốc" frame (FE embeds only ``application/pdf``) with no backfill."""
        document_id = doc(mime_type="application/octet-stream")

        body = client.get(f"/kb/documents/{document_id}/source",
                          headers=hdr(READER)).json()

        assert body["mime_type"] == "application/pdf"
        assert presign.dispositions() == ["inline"]
        assert presign.calls[0]["ResponseContentType"] == "application/pdf"

    def test_an_html_original_is_never_served_inline(self, client, presign):
        """#2777: an HTML original must not render as a page on the object-store host."""
        document_id = doc(mime_type="text/html", filename="trang.html")

        body = client.get(f"/kb/documents/{document_id}/source",
                          headers=hdr(READER)).json()

        assert "disposition=attachment" in body["view_url"]
        assert presign.dispositions() == ["attachment"]

    def test_download_url_is_null_for_a_plain_reader(self, client, presign):
        """AD-1: default is view-only. The absence of the link IS the enforcement —
        no second presign is issued, so there is nothing to lift out of the payload."""
        document_id = doc()

        body = client.get(f"/kb/documents/{document_id}/source",
                          headers=hdr(READER)).json()

        assert body["download_url"] is None
        assert "attachment" not in " ".join(presign.dispositions())

    def test_kb_admin_may_always_download(self, client, presign):
        document_id = doc()

        body = client.get(f"/kb/documents/{document_id}/source",
                          headers=hdr(ADMIN)).json()

        assert "disposition=attachment" in body["download_url"]
        assert sorted(presign.dispositions()) == ["attachment", "inline"]

    def test_the_allow_download_flag_opens_download_for_an_employee(self, client, presign):
        """The flag is the admin's switch for "this one may be taken away" (R-5)."""
        document_id = doc()
        before = client.get(f"/kb/documents/{document_id}/source",
                            headers=hdr(READER)).json()
        assert before["download_url"] is None

        patched = client.patch(f"/kb/documents/{document_id}",
                               json={"allow_download": True}, headers=hdr(ADMIN))
        after = client.get(f"/kb/documents/{document_id}/source",
                           headers=hdr(READER)).json()

        assert patched.status_code == 200, patched.text
        assert patched.json()["allow_download"] is True
        assert "disposition=attachment" in after["download_url"]

    def test_the_download_name_keeps_the_file_extension(self, client, presign):
        """A title-derived name ("Quyết định nghỉ phép") would arrive extensionless
        and the OS would not know what opens it — the object key's basename is the
        uploader's own sanitised file name and still carries ``.pdf``."""
        document_id = doc()

        client.get(f"/kb/documents/{document_id}/source", headers=hdr(ADMIN))

        attachment = next(c for c in presign.calls
                          if str(c["ResponseContentDisposition"]).startswith("attachment"))
        assert 'filename="quydinh.pdf"' in attachment["ResponseContentDisposition"]

    def test_patch_writes_the_external_link_and_refuses_a_dangerous_scheme(self, client):
        """AD-2/AD-7: the QMS link is stored, and only ``http(s)`` — so the clickable
        renderer (R-14) can never be handed a ``javascript:`` URL."""
        document_id = doc()

        ok = client.patch(f"/kb/documents/{document_id}",
                          json={"external_url": "https://qms.example/doc/15"},
                          headers=hdr(ADMIN))
        bad = client.patch(f"/kb/documents/{document_id}",
                           json={"external_url": "javascript:alert(1)"},
                           headers=hdr(ADMIN))
        cleared = client.patch(f"/kb/documents/{document_id}",
                               json={"clear_external_url": True}, headers=hdr(ADMIN))

        assert ok.json()["external_url"] == "https://qms.example/doc/15"
        assert bad.status_code == 422
        assert cleared.json()["external_url"] is None

    def test_the_source_payload_carries_the_citation_fields(self, client, presign):
        """R-4 wants "mã hiệu + tên văn bản" on the citation, and AD-2 the external
        link — all three come from the row the endpoint already read."""
        document_id = doc()

        body = client.get(f"/kb/documents/{document_id}/source",
                          headers=hdr(READER)).json()

        assert body["doc_code"] == "QĐ-2026-015"
        assert body["title"] == "Quyết định nghỉ phép"
        assert body["expires_in"] > 0
        assert "external_url" in body


# ── R-2 / TD-0376 · leaving service retracts what the document derived ───────


class TestRetireCascade:
    def test_archiving_retracts_the_derived_faq_and_facts(self, client):
        """#14: the FAQ screen kept showing "đã duyệt" for a document the admin had
        just archived."""
        document_id = doc()
        faq_id, fact_id = publish_faq(document_id), publish_fact(document_id)

        r = client.patch(f"/kb/documents/{document_id}", json={"status": "archived"},
                         headers=hdr(ADMIN))

        assert r.status_code == 200, r.text
        assert r.json()["retracted_faq_ids"] == [faq_id]
        assert r.json()["retract_reason"] == "source_not_effective"
        assert faq_row(faq_id)["status"] == "retracted"
        assert fact_status(fact_id) == "retracted"

    def test_closing_the_effective_window_retracts(self, client):
        """"Ngừng hiệu lực" is the second ground: a past ``effective_to`` means the
        document is no longer in service even though its status still reads ready."""
        document_id = doc()
        faq_id = publish_faq(document_id)

        r = client.patch(f"/kb/documents/{document_id}",
                         json={"effective_to": yesterday().isoformat()}, headers=hdr(ADMIN))

        assert r.json()["retracted_faq_ids"] == [faq_id]
        assert faq_row(faq_id)["status"] == "retracted"

    def test_a_future_window_retracts_nothing(self, client):
        """The guard reads the DATE, not merely "effective_to was supplied" — closing
        a window in the future is scheduling, not withdrawal."""
        document_id = doc()
        faq_id = publish_faq(document_id)

        r = client.patch(f"/kb/documents/{document_id}",
                         json={"effective_to": tomorrow().isoformat()}, headers=hdr(ADMIN))

        assert r.json()["retracted_faq_ids"] == []
        assert faq_row(faq_id)["status"] == "published"

    def test_restoring_the_document_republishes_what_the_lifecycle_retracted(self, client):
        """Reversed by spec ``kb-golden-90`` R-1 (was: "restoring never re-publishes").

        The old one-way rule made an admin mis-click unrecoverable for every derived
        row, and the connector sync hit the same wall: one poll reporting a record
        deleted destroyed its FAQ for good. Restoring is still not a status flip —
        ``faq_lifecycle.restore_for_document`` re-runs the gate (source live, answer
        still verbatim, no conflict) and only ever touches rows the LIFECYCLE itself
        retracted, so this is the publish gate running, not a metadata side effect.
        Human and feedback retractions are never undone; that, the span
        re-verification and every other path are covered in
        ``test_kb_faq_lifecycle_invariant.py``.

        The FAQ is published against the section that CONTAINS its answer, because
        the shared ``publish_faq`` helper binds to the first section (the title line
        of ``BODY``) — a row the publish gate would have rejected, and one the
        restore correctly refuses.
        """
        document_id = doc()
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, section_path FROM kb_section WHERE document_id = %s "
                "  AND tenant_id = 'fptshop' AND section_path <> '' ORDER BY ord LIMIT 1",
                (document_id,))
            row = cur.fetchone()
            section_id, section_path = int(row["id"]), str(row["section_path"])
            faq_id = faq_store.insert_faq(
                conn, "fptshop", question="Được nghỉ bao nhiêu ngày phép?",
                answer="Nhân viên được nghỉ 12 ngày phép mỗi năm.",
                answer_spans=["Nhân viên được nghỉ 12 ngày phép mỗi năm."],
                document_id=document_id, section_id=section_id,
                section_path=section_path, status="published", published_by=ADMIN)
            conn.commit()
        client.patch(f"/kb/documents/{document_id}", json={"status": "archived"},
                     headers=hdr(ADMIN))
        assert faq_row(faq_id)["status"] == "retracted"

        r = client.patch(f"/kb/documents/{document_id}", json={"status": "ready"},
                         headers=hdr(ADMIN))

        assert r.json()["retracted_faq_ids"] == []
        assert faq_row(faq_id)["status"] == "published"

    def test_re_archiving_does_not_journal_a_second_retraction(self, client):
        """A double-click must not add a second journal row for one decision."""
        document_id = doc()
        publish_faq(document_id)
        client.patch(f"/kb/documents/{document_id}", json={"status": "archived"},
                     headers=hdr(ADMIN))

        again = client.patch(f"/kb/documents/{document_id}", json={"status": "archived"},
                             headers=hdr(ADMIN))

        assert again.json()["retracted_faq_ids"] == []

    def test_an_explicit_supersede_retracts_the_previous_version(self):
        """TD-0376: replacing a document BY NAME (``supersedes_id``) flipped the old
        row to ``superseded`` but left its FAQ reading ``published`` — while the
        date-based ground (same outcome) retracted correctly. One rule, both grounds.

        The replacement carries DIFFERENT text on purpose: identical content is
        caught by the ingest dedup (``find_duplicate``) and never becomes a second
        document, so it could not supersede anything.
        """
        scope_id = scope()
        old_id = doc(scope_id=scope_id, title="Quyết định nghỉ phép 2025",
                     doc_code="QĐ-2025-001")
        faq_id = publish_faq(old_id)

        doc(scope_id=scope_id, title="Quyết định nghỉ phép 2026",
            doc_code="QĐ-2026-001", supersedes_id=old_id,
            body="Điều 5. Nghỉ phép hằng năm\n\nNhân viên được nghỉ 14 ngày phép.\n")

        assert doc_status(old_id) == "superseded"
        assert faq_row(faq_id)["status"] == "retracted"
        assert faq_row(faq_id)["retract_reason"] == "source_changed"

    def test_dependents_counts_exactly_what_a_retire_would_pull(self, client):
        """Powers the confirmation box, so it must count what the retraction acts on
        — otherwise "sẽ rút N câu hỏi đáp" is a promise the retract does not keep."""
        document_id = doc()
        faq_id = publish_faq(document_id)
        publish_fact(document_id)
        with kb_connection() as conn:
            section_id, _ = section_of(document_id)
            faq_store.insert_faq(
                conn, "fptshop", question="Nghỉ phép có cộng dồn không?", answer="…",
                answer_spans=["…"], document_id=document_id, section_id=section_id,
                status="candidate")
            conn.commit()

        body = client.get(f"/kb/documents/{document_id}/dependents",
                          headers=hdr(ADMIN)).json()

        assert body["faq_published"] == 1
        assert body["faq_total"] == 2
        assert body["facts"] == 1
        # The promise is kept: archiving retracts exactly the published row counted.
        retracted = client.patch(f"/kb/documents/{document_id}",
                                 json={"status": "archived"},
                                 headers=hdr(ADMIN)).json()["retracted_faq_ids"]
        assert retracted == [faq_id]

    def test_dependents_of_another_tenants_document_is_not_found(self, client):
        document_id = doc(tenant=SIBLING)

        assert client.get(f"/kb/documents/{document_id}/dependents",
                          headers=hdr(ADMIN)).status_code == 404


# ── R-7 / R-10 · search + filters + bounded pages ────────────────────────────


class TestSearchAndFilters:
    def test_search_matches_an_exact_id_a_doc_code_and_a_title(self, client):
        """#13 "chọn văn bản thay thế phải gõ ID" — the picker searches instead."""
        wanted = doc(title="Quyết định nghỉ phép", doc_code="QĐ-2026-015")
        other = doc(title="Quy chế lương", doc_code="QC-2026-002", body="Quy chế lương.")

        def ids(q):
            r = client.get("/kb/documents", params={"q": q}, headers=hdr(ADMIN))
            assert r.status_code == 200, r.text
            return [d["id"] for d in r.json()["documents"]]

        assert ids(str(wanted)) == [wanted]
        assert ids("QĐ-2026") == [wanted]
        assert ids("nghỉ phép") == [wanted]
        assert other in ids("quy")

    def test_search_is_diacritic_insensitive(self, client):
        """Same folding (``kb_unaccent``) as the retrieval lexical leg, so "quyet
        dinh" finds "Quyết định" here exactly as it does in chat."""
        wanted = doc(title="Quyết định nghỉ phép")

        r = client.get("/kb/documents", params={"q": "quyet dinh"}, headers=hdr(ADMIN))

        assert [d["id"] for d in r.json()["documents"]] == [wanted]

    def test_a_huge_numeric_needle_is_not_an_error(self, client):
        """A pasted 30-digit string must not become a numeric-overflow 500; it simply
        has no id match and falls through to the text legs."""
        doc()

        r = client.get("/kb/documents", params={"q": "9" * 30}, headers=hdr(ADMIN))

        assert r.status_code == 200
        assert r.json()["documents"] == []

    def test_filters_narrow_by_status_scope_category_and_window(self, client):
        current = doc(title="Đang hiệu lực", doc_code="A-1",
                      effective_from=yesterday(), effective_to=tomorrow())
        expired = doc(title="Đã hết hiệu lực", doc_code="A-2", body="Van ban cu.",
                      effective_from=days_ago(30), effective_to=yesterday())
        future = doc(title="Sắp hiệu lực", doc_code="A-3", body="Van ban moi.",
                     effective_from=tomorrow())
        cat = category(client, slug="payroll-benefits-own", label="Lương riêng")
        client.patch(f"/kb/documents/{current}", json={"category_id": cat["id"]},
                     headers=hdr(ADMIN))
        client.patch(f"/kb/documents/{expired}", json={"status": "archived"},
                     headers=hdr(ADMIN))

        def ids(**params):
            return [d["id"] for d in client.get("/kb/documents", params=params,
                                                headers=hdr(ADMIN)).json()["documents"]]

        assert ids(effective="current") == [current]
        assert ids(effective="expired") == [expired]
        assert ids(effective="future") == [future]
        assert ids(category_id=cat["id"]) == [current]
        assert ids(status="archived") == [expired]
        assert set(ids(scope_id=scope())) >= {current, expired, future}
        assert ids(scope_id=scope(SIBLING)) == []
        # Filters AND together rather than replacing one another.
        assert ids(effective="current", category_id=cat["id"]) == [current]
        assert ids(effective="expired", category_id=cat["id"]) == []

    def test_an_unknown_effective_filter_is_422(self, client):
        """A filter the backend silently ignores shows the admin a list they believe
        is filtered — fail loud instead."""
        r = client.get("/kb/documents", params={"effective": "forever"},
                       headers=hdr(ADMIN))

        assert r.status_code == 422
        assert r.json()["detail"]["error"] == "VALIDATION_ERROR"

    def test_pages_report_the_total_under_the_same_filters(self, client):
        for n in range(3):
            doc(title=f"Quy định số {n}", doc_code=f"QD-{n}", body=f"Noi dung {n}.")
        doc(title="Quy chế khác", doc_code="QC-9", body="Khac han.")

        first = client.get("/kb/documents", params={"q": "quy dinh", "limit": 2},
                           headers=hdr(ADMIN)).json()
        second = client.get("/kb/documents",
                            params={"q": "quy dinh", "limit": 2, "offset": 2},
                            headers=hdr(ADMIN)).json()

        assert first["total"] == 3 and first["count"] == 2
        assert second["count"] == 1 and second["offset"] == 2
        # Total order: no row appears on both pages and none is skipped.
        assert len({d["id"] for d in first["documents"] + second["documents"]}) == 3

    def test_the_listing_stays_inside_one_tenant(self, client):
        mine, theirs = doc(), doc(tenant=SIBLING)

        ids = [d["id"] for d in client.get("/kb/documents",
                                           headers=hdr(ADMIN)).json()["documents"]]

        assert mine in ids and theirs not in ids


# ── R-10 · the extracted text + the processing detail ────────────────────────


class TestExtractedContent:
    def test_content_returns_what_ingest_extracted_by_section(self, client):
        """#6/#7: "xem nội dung đã trích xuất" — the chunk text, which is what the
        assistant can actually quote."""
        document_id = doc()

        body = client.get(f"/kb/documents/{document_id}/content",
                          headers=hdr(ADMIN)).json()

        assert body["document_id"] == document_id
        assert body["total"] >= 1 and body["chunk_total"] >= 1
        assert "12 ngày phép" in " ".join(s["text"] for s in body["sections"])
        assert all({"section_id", "section_path", "ord", "chunk_count", "text"}
                   <= set(s) for s in body["sections"])

    def test_content_is_paginated(self, client):
        document_id = doc(body="# A\n\nNoi dung A.\n\n# B\n\nNoi dung B.\n")

        first = client.get(f"/kb/documents/{document_id}/content",
                           params={"limit": 1}, headers=hdr(ADMIN)).json()
        second = client.get(f"/kb/documents/{document_id}/content",
                            params={"limit": 1, "offset": 1}, headers=hdr(ADMIN)).json()

        assert first["count"] == 1 and first["limit"] == 1
        assert second["offset"] == 1
        assert first["sections"][0]["section_id"] != second["sections"][0]["section_id"]

    def test_content_of_another_tenants_document_is_not_found(self, client):
        document_id = doc(tenant=SIBLING)

        assert client.get(f"/kb/documents/{document_id}/content",
                          headers=hdr(ADMIN)).status_code == 404

    def test_content_requires_kb_admin(self, client):
        document_id = doc()

        assert client.get(f"/kb/documents/{document_id}/content",
                          headers=hdr(READER)).status_code == 403

    def test_detail_reports_the_processing_numbers(self, client):
        """``status`` alone cannot tell a ``ready`` document with zero chunks (an
        empty parse) from a healthy one — #6 "trạng thái xử lý"."""
        document_id = doc()
        publish_faq(document_id)

        body = client.get(f"/kb/documents/{document_id}", headers=hdr(ADMIN)).json()

        detail = body["processing"]
        assert detail["chunk_count"] >= 1 and detail["section_count"] >= 1
        assert detail["faq_total"] == 1 and detail["faq_published"] == 1
        assert detail["status"] == "ready"
        assert "provenance" in detail


# ── kb-v2-port T-14: an admin PATCH that changes the lifecycle is journaled ──


def _doc_journal(document_id: int) -> list[tuple[str, str]]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT reason_code, actor FROM kb_gate_log "
            "WHERE subject_kind = 'document' AND document_id = %s ORDER BY id",
            (document_id,))
        return [(r["reason_code"], r["actor"]) for r in cur.fetchall()]


class TestPatchJournal:
    """RED when ``journal_admin_patch`` is dropped from ``_kb_db.update_document``:
    archive/restore/recategorize through PATCH then leave no ``kb_gate_log`` row."""

    def test_archive_then_restore_is_journaled_with_the_actor(self, client):
        document_id = doc()
        before = len(_doc_journal(document_id))
        for status in ("archived", "archived", "ready"):   # 2nd archive = double-click
            r = client.patch(f"/kb/documents/{document_id}", json={"status": status},
                             headers=hdr(ADMIN))
            assert r.status_code == 200, r.text

        assert _doc_journal(document_id)[before:] == [
            ("document_archived", ADMIN), ("document_restored", ADMIN)]

    def test_a_category_change_is_journaled_once(self, client):
        document_id = doc()
        cat = category(client, slug="journal-cat", label="Danh mục nhật ký")
        before = len(_doc_journal(document_id))
        for body in ({"category_id": cat["id"]}, {"category_id": cat["id"]},
                     {"title": "Chỉ đổi tên"}):
            assert client.patch(f"/kb/documents/{document_id}", json=body,
                                headers=hdr(ADMIN)).status_code == 200

        assert _doc_journal(document_id)[before:] == [("document_recategorized", ADMIN)]


def _audit(event_type: str) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT actor, payload_json FROM audit_events WHERE event_type = %s "
                    "ORDER BY id", (event_type,))
        return [dict(r) for r in cur.fetchall()]


class TestAdminWritesAudited:
    """kb-v2-port T-14: every KB admin write lands in ``audit_events`` with its actor.
    RED when ``_kb_docs_db.audit_admin_write`` is dropped from a write route."""

    def test_document_patch_category_and_scope_writes_are_audited(self, client):
        document_id = doc()
        assert client.patch(f"/kb/documents/{document_id}", json={"title": "Tên mới"},
                            headers=hdr(ADMIN)).status_code == 200
        cat = category(client, slug="audit-cat", label="Danh mục kiểm toán")
        # v2 R-26: category / scope writes are configuration (kb.config holder)
        assert client.patch(f"/kb/categories/{cat['id']}", json={"ord": 7},
                            headers=hdr(CONFIG)).status_code == 200
        made = client.post("/kb/scopes", json={"label": "Phạm vi kiểm toán"},
                           headers=hdr(CONFIG))
        assert made.status_code == 200, made.text
        assert client.patch(f"/kb/scopes/{made.json()['id']}", json={"label": "Đổi"},
                            headers=hdr(CONFIG)).status_code == 200

        patched = _audit("kb.document.patch")
        assert len(patched) == 1 and patched[0]["actor"] == ADMIN
        assert patched[0]["payload_json"]["document_id"] == document_id
        assert patched[0]["payload_json"]["fields"] == ["title"]
        assert [r["actor"] for r in _audit("kb.category.write")] == [CONFIG, CONFIG]
        assert [r["actor"] for r in _audit("kb.scope.write")] == [CONFIG, CONFIG]

    def test_a_refused_patch_writes_no_audit_row(self, client):
        document_id = doc()
        r = client.patch(f"/kb/documents/{document_id}", json={"status": "bogus"},
                         headers=hdr(ADMIN))
        assert r.status_code == 422
        assert _audit("kb.document.patch") == []
