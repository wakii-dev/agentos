"""T-1 — the business-category catalog (spec ``kb-feedback-wave`` R-12, #12).

Categories are DATA (AD-3): HR/AF rename, reorder and archive them on the admin
screen, so changing the list never needs a release. Split from
``test_kb_documents_admin.py`` (shared seeding harness: ``_kb_doc_fixtures``) because
it is its own feature and the two suites together exceed the test LOC budget.

Each test is RED when its guard is removed: let ``PATCH`` write a SHARED row ⇒
``…shared_category_is_read_only…`` fails (one tenant's admin would rename a category
another tenant's documents are filed under); answer 409 for an unknown id ⇒
``…404_not_409`` fails; skip ``assert_category_assignable`` in the document writer or
the upload route ⇒ the cross-tenant / archived cases let a foreign ``category_id``
reach a document row, which the FK cannot catch (``kb_document`` has no
``tenant_id`` of its own — AD-10); drop the slug check ⇒ a non-English or malformed
identifier reaches ``?category=`` (rules.md §13.1).
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from services.api.app import app

from ._kb_doc_fixtures import (
    ADMIN,
    CONFIG,
    LC_ADMIN,
    READER,
    TENANT,
    category,
    doc,
    hdr,
    own_department,
    scope,
    upload,
)


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


class TestCatalog:
    def test_an_employee_can_read_the_catalog(self, client):
        """The category is a label on documents and citations an ordinary employee
        sees, so the screen rendering them needs the catalog (kb.read)."""
        r = client.get("/kb/categories", headers=hdr(READER))

        assert r.status_code == 200, r.text
        slugs = [c["slug"] for c in r.json()["categories"]]
        assert {"human-resources", "payroll-benefits", "other"} <= set(slugs)
        # Vocabulary ships with the data so FE does not re-spell it.
        assert r.json()["statuses"] == ["active", "archived"]

    def test_seeded_categories_are_shared_and_in_display_order(self, client):
        rows = client.get("/kb/categories", headers=hdr(ADMIN)).json()["categories"]

        seeded = [c for c in rows if c["shared"]]
        assert len(seeded) >= 10
        assert [c["ord"] for c in seeded] == sorted(c["ord"] for c in seeded)
        assert next(c for c in seeded if c["slug"] == "human-resources")["label"] == "Nhân sự"

    def test_a_created_category_belongs_to_the_callers_tenant_only(self, client):
        mine = category(client, slug="tax-filing", label="Khai thuế")

        theirs = client.get("/kb/categories", headers=hdr(LC_ADMIN)).json()["categories"]

        assert mine["shared"] is False and "tenant_id" not in mine
        assert mine["id"] not in [c["id"] for c in theirs]

    def test_posting_a_shared_slug_creates_a_tenant_override(self, client):
        """The documented way to re-word a shared category for one chain without
        touching the other's documents.

        Both rows stay in the list; the rule for a consumer de-duplicating by slug is
        a property of the DATA, not of the order — the row with a non-NULL
        ``tenant_id`` is the more specific one. (Order cannot carry that rule: an
        override sets its own ``ord``, so the pair need not even be adjacent.)
        """
        override = category(client, slug="other", label="Khác (FPTShop)")

        rows = client.get("/kb/categories", headers=hdr(ADMIN)).json()["categories"]

        same_slug = [c for c in rows if c["slug"] == "other"]
        assert override["shared"] is False
        assert sorted(c["shared"] for c in same_slug) == [False, True]
        assert [c for c in same_slug if not c["shared"]][0]["label"] == "Khác (FPTShop)"
        # Order is TOTAL (it ends in id), so paging the catalog is stable.
        again = client.get("/kb/categories", headers=hdr(ADMIN)).json()["categories"]
        assert [c["id"] for c in again] == [c["id"] for c in rows]

    def test_a_shared_category_is_read_only_and_says_how_to_override(self, client):
        shared = next(c for c in client.get("/kb/categories", headers=hdr(ADMIN))
                      .json()["categories"] if c["shared"])

        r = client.patch(f"/kb/categories/{shared['id']}", json={"label": "Đổi tên"},
                         headers=hdr(CONFIG))

        assert r.status_code == 409
        assert r.json()["detail"]["error"] == "CATEGORY_IS_SHARED"
        assert shared["slug"] in r.json()["detail"]["detail"]

    def test_an_unknown_category_is_404_not_409(self, client):
        """A wrong id must not masquerade as a permission problem."""
        assert client.patch("/kb/categories/999999", json={"label": "x"},
                            headers=hdr(CONFIG)).status_code == 404

    def test_renaming_reordering_and_archiving_an_own_category(self, client):
        mine = category(client, slug="internal-audit", label="Kiểm toán", ord=5)

        renamed = client.patch(f"/kb/categories/{mine['id']}",
                               json={"label": "Kiểm toán nội bộ", "ord": 7},
                               headers=hdr(CONFIG))
        archived = client.patch(f"/kb/categories/{mine['id']}",
                                json={"status": "archived"}, headers=hdr(CONFIG))
        visible = [c["slug"] for c in client.get("/kb/categories", headers=hdr(ADMIN))
                   .json()["categories"]]
        with_archived = [c["slug"] for c in client.get(
            "/kb/categories", params={"include_archived": True},
            headers=hdr(ADMIN)).json()["categories"]]

        assert renamed.json()["label"] == "Kiểm toán nội bộ" and renamed.json()["ord"] == 7
        assert archived.json()["status"] == "archived"
        assert "internal-audit" not in visible
        assert "internal-audit" in with_archived

    def test_a_non_english_or_malformed_slug_is_422(self, client):
        """The slug travels on ``?category=`` ⇒ English ASCII kebab-case only
        (rules.md §13.1); the DB CHECK is the backstop, this is the readable error."""
        for slug in ("Nhân sự", "nhan_su", "payroll--benefits", "-payroll", "pay roll"):
            r = client.post("/kb/categories", json={"slug": slug, "label": "X"},
                            headers=hdr(CONFIG))
            assert r.status_code == 422, f"{slug!r} should be refused: {r.text}"

    def test_a_capitalised_slug_is_normalised_not_refused(self, client):
        """Case and surrounding whitespace are NORMALISED (the stored value is still
        ASCII kebab-case, which is what the invariant is about) — refusing them would
        be pedantry at the admin's expense, while writing ``Payroll`` to the URL
        would break the invariant."""
        own_department("payroll-ops", TENANT)  # R-25 owner set by kb.config (T-14: 422)
        r = client.post("/kb/categories", json={"slug": " Payroll-Ops ", "label": "Lương"},
                        headers=hdr(CONFIG))

        assert r.status_code == 200, r.text
        assert r.json()["slug"] == "payroll-ops"

    def test_an_empty_label_is_422(self, client):
        r = client.post("/kb/categories", json={"slug": "legal-ops", "label": "   "},
                        headers=hdr(CONFIG))

        assert r.status_code == 422

    def test_writes_require_kb_config(self, client):
        """v2 R-26: the catalogue is configuration — Cấp 1 / Cấp 2 (kb.admin) read it."""
        body = {"slug": "x-y", "label": "X", "owner_department_slug": "hr"}
        for user in (READER, ADMIN):
            assert client.post("/kb/categories", json=body,
                               headers=hdr(user)).status_code == 403, user


class TestCategoryOnDocument:
    def test_a_document_takes_a_shared_or_own_category(self, client):
        document_id = doc()
        shared = next(c for c in client.get("/kb/categories", headers=hdr(ADMIN))
                      .json()["categories"] if c["slug"] == "human-resources")
        own = category(client, slug="shop-ops", label="Vận hành cửa hàng")

        with_shared = client.patch(f"/kb/documents/{document_id}",
                                   json={"category_id": shared["id"]}, headers=hdr(ADMIN))
        with_own = client.patch(f"/kb/documents/{document_id}",
                                json={"category_id": own["id"]}, headers=hdr(ADMIN))
        cleared = client.patch(f"/kb/documents/{document_id}",
                               json={"clear_category": True}, headers=hdr(ADMIN))

        assert with_shared.json()["category_slug"] == "human-resources"
        assert with_shared.json()["category_label"] == "Nhân sự"
        assert with_own.json()["category_id"] == own["id"]
        assert cleared.json()["category_id"] is None

    def test_a_document_cannot_be_filed_under_another_tenants_category(self, client):
        """``kb_document`` has no ``tenant_id`` of its own (it comes through
        ``collection_id``), so the FK cannot express "same tenant" — AD-10: the
        application layer is the ONLY place this is catchable."""
        document_id = doc()
        theirs = category(client, slug="lc-pharmacy", label="Nhà thuốc", user=LC_ADMIN)

        r = client.patch(f"/kb/documents/{document_id}",
                         json={"category_id": theirs["id"]}, headers=hdr(ADMIN))

        assert r.status_code == 422
        assert str(theirs["id"]) in json.dumps(r.json(), ensure_ascii=False)

    def test_a_document_cannot_be_filed_under_an_archived_category(self, client):
        document_id = doc()
        mine = category(client, slug="retired-area", label="Hết dùng")
        client.patch(f"/kb/categories/{mine['id']}", json={"status": "archived"},
                     headers=hdr(CONFIG))

        r = client.patch(f"/kb/documents/{document_id}",
                         json={"category_id": mine["id"]}, headers=hdr(ADMIN))

        assert r.status_code == 422


class TestUploadCategory:
    @pytest.fixture(autouse=True)
    def _fake_infra(self, monkeypatch):
        """Object store + Temporal faked at the seams the upload route imports them
        through, so the test exercises validation rather than infrastructure."""
        async def _store(object_key, data):
            return None

        async def _start(temporal_client, job_id, payload):
            return None

        async def _client():
            return object()

        monkeypatch.setattr("services.api._kb_upload.store_object", _store)
        monkeypatch.setattr("services.api._kb_upload.start_ingest_workflow", _start)
        monkeypatch.setattr("services.api.routes_kb_admin._get_temporal_client", _client)

    def test_upload_validates_and_echoes_the_category(self, client):
        """Validated at accept time so a foreign/archived category fails BEFORE a
        multi-megabyte file is processed. The row does not exist yet (``document_id``
        is null): the category is recorded on the job and put on the row the activity
        creates (S11 F-3)."""
        own = category(client, slug="warehouse", label="Kho vận")

        r = upload(client, scope_id=scope(), category_id=str(own["id"]))

        assert r.status_code == 200, r.text
        assert r.json()["category_id"] == own["id"]
        assert r.json()["document_id"] is None and r.json()["job_id"]

    def test_upload_refuses_another_tenants_category(self, client):
        theirs = category(client, slug="lc-only", label="Chỉ Long Châu", user=LC_ADMIN)

        r = upload(client, scope_id=scope(), category_id=str(theirs["id"]))

        assert r.status_code == 422
        assert "category_id" in r.json()["detail"]["fields"]

    def test_upload_without_a_category_is_refused(self, client):
        """v2 R-25 / D-17: no category ⇒ no owning department ⇒ nobody could ever act on
        the row — refused at the door (403 ``DEPARTMENT_REQUIRED``), nothing stored."""
        r = upload(client, scope_id=scope(), category_id="")

        assert r.status_code == 403, r.text
        assert r.json()["detail"]["error"] == "DEPARTMENT_REQUIRED"


class TestOwnerContact:
    """R-30 (TD-0560) — the route now accepts ``owner_contact`` /
    ``owner_department_slug``. The DB columns + write door existed since R-14; the
    gap was the HTTP surface, which is why every answer fell to ``tenant_default``
    and the feedback case ``refusal_contact_comes_from_the_consulted_scope`` was red.

    Each test is RED without the fix: drop the fields from ``CategoryBody`` /
    ``CategoryPatch`` (or stop threading them into the writer) and the owner never
    lands, so ``…post_sets_owner…`` and ``…patch_updates_owner…`` fail. The clear
    and the omit cases guard the "don't silently drop a contact" contract.
    """

    def test_post_sets_the_owner_contact_and_department(self, client):
        # Setting the owner DEPARTMENT is lifecycle configuration (kb.config, platform
        # admin — kb-doc-faq-lifecycle review pass 1); kb.admin alone gets 403
        # (test_kb_config_permission.py).
        row = category(client, slug="admin-ops", label="Hành chính", user=LC_ADMIN,
                       owner_contact="hanh-chinh@example.invalid",
                       owner_department_slug="administration")

        assert row["owner_contact"] == "hanh-chinh@example.invalid"
        assert row["owner_department_slug"] == "administration"

    def test_patch_updates_the_owner_contact(self, client):
        mine = category(client, slug="legal-ops2", label="Pháp chế")

        r = client.patch(f"/kb/categories/{mine['id']}",
                         json={"owner_contact": "phap-che@example.invalid"},
                         headers=hdr(CONFIG))

        assert r.status_code == 200, r.text
        assert r.json()["owner_contact"] == "phap-che@example.invalid"

    def test_empty_owner_contact_clears_it(self, client):
        mine = category(client, slug="it-ops", label="CNTT",
                        owner_contact="it@example.invalid")

        cleared = client.patch(f"/kb/categories/{mine['id']}",
                               json={"owner_contact": ""}, headers=hdr(CONFIG))

        assert cleared.json()["owner_contact"] is None

    def test_a_label_only_patch_leaves_the_owner_contact_untouched(self, client):
        mine = category(client, slug="sales-ops", label="Bán hàng",
                        owner_contact="ban-hang@example.invalid")

        renamed = client.patch(f"/kb/categories/{mine['id']}",
                               json={"label": "Bán hàng & CSKH"}, headers=hdr(CONFIG))

        assert renamed.json()["label"] == "Bán hàng & CSKH"
        assert renamed.json()["owner_contact"] == "ban-hang@example.invalid"

    def test_a_malformed_owner_department_slug_is_422(self, client):
        """``owner_department_slug`` is English ASCII kebab-case (R-14 CHECK),
        restated by the writer so the API answers 422, not 500."""
        r = client.post("/kb/categories",
                        json={"slug": "hr-ops", "label": "NS",
                              "owner_department_slug": "Nhân sự"},
                        headers=hdr(LC_ADMIN))

        assert r.status_code == 422


class TestCategorySuggestRoute:
    """R-30 — ``POST /kb/categories/suggest`` returns an AI suggestion and applies
    NOTHING (HITL, ADR-0073 Decision 4). The LLM is faked at the module seam so the
    route is exercised without a live endpoint; the point under test is the CONTRACT
    (suggestion in, no write out), not the model."""

    @pytest.fixture()
    def _fake_llm(self, monkeypatch):
        from services.runtime.ai import kb_category_classify as classify

        def _fake_suggest(categories, *, title, body, tenant_id, actor="", mock=False):
            slugs = classify.candidate_slugs(categories)
            if "human-resources" in slugs:
                return classify.CategorySuggestion(
                    slug="human-resources", reason="nói về nhân sự", model="fake")
            return None

        monkeypatch.setattr(classify, "suggest", _fake_suggest)

    def test_suggest_returns_a_candidate_without_applying_it(self, client, _fake_llm):
        r = client.post("/kb/categories/suggest",
                        json={"title": "Quy định nhân sự", "text": "nội dung"},
                        headers=hdr(ADMIN))

        assert r.status_code == 200, r.text
        assert r.json()["suggestion"]["slug"] == "human-resources"
        assert r.json()["suggestion"]["reason"]

    def test_suggest_requires_kb_admin(self, client, _fake_llm):
        r = client.post("/kb/categories/suggest",
                        json={"title": "x", "text": "y"}, headers=hdr(READER))

        assert r.status_code == 403

    def test_suggest_is_null_when_nothing_fits(self, client, monkeypatch):
        from services.runtime.ai import kb_category_classify as classify
        monkeypatch.setattr(classify, "suggest",
                            lambda *a, **k: None)

        r = client.post("/kb/categories/suggest",
                        json={"title": "x", "text": "y"}, headers=hdr(ADMIN))

        assert r.status_code == 200, r.text
        assert r.json()["suggestion"] is None
