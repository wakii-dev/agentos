"""T-11 (spec kb-harness-wave-3): R-13 — the approval chain is scoped by CATEGORY,
configured as DATA, and can demand separation of duties.

Per-test PostgreSQL clone: seeded stages, widened keys, resolver and HTTP surface see
ONE real database (split out of ``test_kb_faq_approval.py``, TD-0523).

What is pinned here (each row maps to the spec's red-when-removed table for R-13): a
category chain governs its own content and the floor the rest; an ``archived`` specific
row removes a floor step; no category + a per-category-only step ⇒ 409
``STAGE_AMBIGUOUS``; SoD (``no_prev_actor``) and four-eyes (``no_self_edit``) are STEP
data; every admin write re-checks D-A2 (applied + 422 ``warnings[]``); the migration is
idempotent. Spec kb-doc-faq-lifecycle v2 (D-16, R-25): the shared 2-level chain's shape
is FIXED (409 ``CHAIN_FIXED``), so the configurable chain is exercised on categories
given a chain of their own (:func:`_configurable`), and every actor holds a level in
the content's department (:func:`_af_token`).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.auth import Principal, current_principal
from services.runtime import rbac_permissions_store as rbac_store
from services.runtime.knowledge import approval_chain, faq_approval, faq_store
from services.runtime.knowledge import approval_consistency as consistency
from services.runtime.migrations import kb_governance_wave3 as migration
from services.runtime.migrations import kb_sod_self_edit as sod_migration

from ._isolated_app import isolated_app
from ._kb_faq_support import rv as _rv
from .test_kb_faq_approval import _client as _hr_client, _faq as _hr_faq
from .test_kb_faq_approval import seeded  # noqa: F401  (fixture)

TENANT = "fptshop"
#: Legacy HR tokens — they act as the 2-level chain's roles through
#: ``LEGACY_ROLE_EQUIVALENTS`` (spec kb-doc-faq-lifecycle D-3).
OPERATOR, LEAD, APPROVER = "hr.operator", "hr.lead", "hr.approver"
#: The shared floor chain since D-3 (``kb_doc_faq_lifecycle_data.TWO_LEVEL_CHAIN``).
AUTHOR_STEP, LEAD_STEP = "author-review", "lead-review"
AUTHOR_ROLE, LEAD_ROLE = "kb.author", "kb.lead"
AF_ROLE = "finance.operator"
#: A second AF role, so a two-step AF chain has two DIFFERENT roles (skip-ahead, D-4:
#: one holder of both steps would decide both at once).
AF_LEAD_ROLE = "finance.tax_lead"
ADMIN = "platform.admin"
#: One of the ten seeded shared categories (``kb_feedback_wave``).
AF_SLUG = "finance-accounting"
#: Its owner department (spec v2 R-25: every category has one —
#: ``kb_lifecycle_v2.seed_category_department``).
AF_DEPT = "finance-accounting"


def _af_token(*roles: str):
    """An AF person's token claims: a level (Cấp 2) in :data:`AF_DEPT` — v2 R-25: no
    one acts without a level in the content's department — plus the step roles."""
    from services.runtime.knowledge.kb_claims import KbClaims

    return KbClaims([*roles, LEAD_ROLE], departments=[AF_DEPT])


def _configurable(*slugs: str) -> None:
    """Give each category a chain of its OWN (the floor's steps archived for it), so it
    is NOT a lifecycle category: spec v2 D-16 fixes the 2-level chain's shape, and the
    configurable chain this suite pins is the code KEPT for content outside it."""
    for slug in slugs or (AF_SLUG,):
        _af_only_chain(_category_id(slug))


# ── fixtures / helpers ───────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _clean_matrix():
    """Reset the RBAC store + its cache around every test — ``get_roles`` is cached
    per PROCESS, so a revoke leaking into the next test would change which stages the
    D-A2 call site finds broken."""
    rbac_store.reset_store()
    yield
    rbac_store.reset_store()


def _client(*roles: str, tenant: str = TENANT) -> TestClient:
    """The KB FAQ router (approval sub-router included) with a principal of ``roles``
    (isolated app: the dev-token catalog has no HR user)."""
    from services.api import routes_kb_faq

    app = isolated_app(routes_kb_faq.router)
    principal = Principal(username=f"test.{roles[0]}", email="t@local", name="T",  # v2 R-25:
                          roles=list(roles), groups=list(roles), tenant_id=tenant,
                          departments=[AF_DEPT])   # the AF department holds the steps
    app.dependency_overrides[current_principal] = lambda: principal
    return TestClient(app, raise_server_exceptions=False)


def _category_id(slug: str = AF_SLUG) -> int:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_category WHERE slug = %s "
                    "  AND (tenant_id IS NULL OR tenant_id = %s) "
                    "ORDER BY (tenant_id IS NULL), id LIMIT 1", (slug, TENANT))
        row = cur.fetchone()
    assert row is not None, f"the shared category {slug} must be seeded"
    return int(row["id"])


def _document(*, category_id: int | None = None) -> int:
    """One ``kb_document`` — the ONLY place an FAQ's category comes from (AD-10: there
    is no ``kb_faq.category_id`` to drift from the document)."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO kb_collection (tenant_id, name) VALUES (%s, %s) "
                    "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
                    "RETURNING id", (TENANT, "r13-chain"))
        collection_id = int(cur.fetchone()["id"])
        cur.execute(
            "INSERT INTO kb_document (collection_id, title, content, status, "
            "    category_id) VALUES (%s, %s, 'nội dung', 'ready', %s) RETURNING id",
            (collection_id, "Quy định thử R-13", category_id))
        document_id = int(cur.fetchone()["id"])
        conn.commit()
    return document_id


def _faq(document_id: int, *, question: str = "Nghỉ phép năm mấy ngày?") -> int:
    """An FAQ entering the chain through the ENGINE's own entry rule, so "waiting"
    means exactly what it means in production."""
    with kb_connection() as conn:
        status, stage_id = faq_approval.entry_state(conn, TENANT,
                                                    document_id=document_id)
        faq_id = faq_store.insert_faq(
            conn, TENANT, question=question, answer="12 ngày.",
            answer_spans=["12 ngày."], document_id=document_id, status=status,
            approval_stage_id=stage_id)
        conn.commit()
    return faq_id


def _stage(*, stage_key: str, role: str, ord_: int, category_id: int | None = None,
           tenant: str | None = TENANT, status: str = "active",
           granularity: str = "per_question", sod_mode: str = "off") -> int:
    """Write one chain row directly — the configuration an admin would save."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_approval_stage (tenant_id, category_id, stage_key, label, "
            "    role, granularity, can_edit, ord, status, sod_mode) "
            "VALUES (%s, %s, %s, %s, %s, %s, TRUE, %s, %s, %s) RETURNING id",
            (tenant, category_id, stage_key, f"Bước {stage_key}", role, granularity,
             ord_, status, sod_mode))
        stage_id = int(cur.fetchone()["id"])
        conn.commit()
    return stage_id


def _chain(category_id: int | None = None) -> tuple:
    with kb_connection() as conn:
        return faq_approval.load_chain(conn, TENANT, category_id=category_id)


def _resolve(category_id: int | None = None) -> approval_chain.Chain:
    with kb_connection() as conn:
        return faq_approval.resolve_chain(conn, TENANT, category_id=category_id)


# ── (1) the chain follows the CONTENT's category ─────────────────────────────


def test_a_category_chain_governs_its_category_and_the_floor_governs_the_rest():
    """R-13 (1) red-when-removed: ignore ``category_id`` in the resolution and the AF
    FAQ is judged by the HR chain — a finance release decided by HR."""
    af = _category_id()
    _stage(stage_key="af-review", role=AF_ROLE, ord_=11, category_id=af)

    af_chain = _chain(af)
    floor_chain = _chain(None)

    assert [s.stage_key for s in af_chain] == [AUTHOR_STEP, "af-review", LEAD_STEP]
    assert "af-review" not in [s.stage_key for s in floor_chain]
    assert [s.stage_key for s in floor_chain] == [AUTHOR_STEP, LEAD_STEP]
    # The AF step names ITS category; the floor rows name none (that is the floor).
    af_step = faq_approval.stage_by_key(af_chain, "af-review")
    assert af_step is not None and af_step.category_id == af
    assert af_step.category_slug == AF_SLUG
    assert all(s.category_id is None for s in floor_chain)


def test_the_more_specific_row_wins_per_stage_key_and_keeps_the_loser_as_an_alias():
    """Specificity ``2*(tenant) + 1*(category)``: a tenant+category row beats the
    floor for the SAME ``stage_key``, and the superseded id rides along so an FAQ
    already waiting on it does not fall out of the chain."""
    af = _category_id()
    specific = _stage(stage_key=AUTHOR_STEP, role=AF_ROLE, ord_=1, category_id=af)

    step = faq_approval.stage_by_key(_chain(af), AUTHOR_STEP)

    assert step is not None and step.id == specific, "the category row must win"
    assert step.role == AF_ROLE
    assert step.alias_ids, "the floor row's id must stay reachable as an alias"
    # The floor chain is untouched — another category still gets the level-1 role.
    floor = faq_approval.stage_by_key(_chain(None), AUTHOR_STEP)
    assert floor is not None and floor.role == AUTHOR_ROLE


def test_an_archived_specific_row_removes_a_step_the_floor_keeps():
    """How one category drops a review the rest of the company keeps — a DATA edit."""
    af = _category_id()
    _stage(stage_key="lead-review", role=LEAD, ord_=20, category_id=af,
           status="archived")

    assert "lead-review" not in [s.stage_key for s in _chain(af)]
    assert "lead-review" in [s.stage_key for s in _chain(None)]


def test_a_verdict_is_judged_by_the_chain_of_the_faq_own_category():
    """The boundary R-13 (1) relies on: ``faq_store`` already projects the category
    through ``source_document_id → kb_document``, so the engine needs no new column."""
    af = _category_id()
    af_first = _stage(stage_key="af-intake", role=AF_ROLE, ord_=1, category_id=af)
    faq_id = _faq(_document(category_id=af))

    with kb_connection() as conn:
        row = faq_store.get_faq(conn, TENANT, faq_id)
        assert row is not None
        assert faq_approval.category_of_row(row) == af, "the row carries its category"
        chain = faq_approval.resolve_chain(conn, TENANT, category_id=af).require()
        assert faq_approval.pending_stage(chain, row) is not None

    # It entered at the AF chain's FIRST step, not the HR one.
    assert row["approval_stage_id"] == af_first


# ── (2) nobody picks a category on the content's behalf ──────────────────────


def test_no_category_plus_a_step_that_exists_only_per_category_is_ambiguous():
    """R-13 red-when-removed: remove the refusal and the queue answers from ONE of the
    categories — filing unclassified content under a department nobody chose."""
    af = _category_id()
    hr = _category_id("human-resources")
    _stage(stage_key="shared-release", role=AF_ROLE, ord_=41, category_id=af)
    _stage(stage_key="shared-release", role=LEAD, ord_=42, category_id=hr)

    resolved = _resolve(None)

    assert [a.stage_key for a in resolved.ambiguous] == ["shared-release"]
    assert set(resolved.ambiguous[0].category_ids) == {af, hr}
    assert "không tự chọn hộ" in resolved.ambiguous[0].message_vi
    # The step is NOT silently in the chain either way.
    assert "shared-release" not in [s.stage_key for s in resolved.stages]
    with pytest.raises(faq_approval.ChainStateError) as caught:
        resolved.require()
    assert caught.value.code == "STAGE_AMBIGUOUS"


def test_the_ambiguity_is_a_409_on_the_queue_and_names_the_categories():
    af = _category_id()
    hr = _category_id("human-resources")
    _stage(stage_key="shared-release", role=AF_ROLE, ord_=41, category_id=af)
    _stage(stage_key="shared-release", role=LEAD, ord_=42, category_id=hr)

    answer = _client(OPERATOR).get("/kb/approval/queue?stage=author-review")

    assert answer.status_code == 409, answer.text
    body = answer.json()["detail"]
    assert body["error"] == "STAGE_AMBIGUOUS"
    assert "danh mục" in body["message_vi"]


def test_naming_the_category_resolves_what_was_ambiguous():
    """The way OUT of the refusal: say which category — then there is one answer."""
    af = _category_id()
    hr = _category_id("human-resources")
    _stage(stage_key="shared-release", role=AF_ROLE, ord_=41, category_id=af)
    _stage(stage_key="shared-release", role=LEAD, ord_=42, category_id=hr)

    resolved = _resolve(af)

    assert resolved.ambiguous == ()
    step = faq_approval.stage_by_key(resolved.stages, "shared-release")
    assert step is not None and step.role == AF_ROLE


def test_a_category_with_no_chain_of_its_own_falls_back_to_the_floor():
    """"Keep the shared chain as the floor" — a category nobody configured still has a
    chain, so its content waits instead of self-publishing."""
    assert [s.stage_key for s in _chain(_category_id())] == [AUTHOR_STEP, LEAD_STEP]


# ── (3) separation of duties is a property of the STEP ───────────────────────


def _af_only_chain(af: int, *, tenant: str | None = TENANT) -> None:
    """Give the AF category a chain of its OWN: archive every floor step for it (read
    from the floor itself, so this follows whatever the floor is).

    Also the plainest demonstration of "an ``archived`` specific row removes a step
    the floor keeps" — the AF chain is then exactly the steps written by the test, so
    "the step immediately after" is unambiguous.
    """
    for step in _chain(None):
        _stage(stage_key=step.stage_key, role=step.role, ord_=step.ord, category_id=af,
               status="archived", tenant=tenant)


def _submit_then_try_to_approve(actor: str, *, sod_mode: str) -> tuple:
    """Actor passes step 1 (as its role), then tries to give step 2's verdict (as ITS
    role) — the same PERSON at both steps, which is what SoD is about."""
    af = _category_id()
    _af_only_chain(af)
    first = _stage(stage_key="af-draft", role=AF_ROLE, ord_=1, category_id=af)
    second = _stage(stage_key="af-release", role=AF_LEAD_ROLE, ord_=2, category_id=af,
                    sod_mode=sod_mode)
    faq_id = _faq(_document(category_id=af))
    assert faq_id
    with kb_connection() as conn:
        row = faq_store.get_faq(conn, TENANT, faq_id)
        assert row is not None and row["approval_stage_id"] == first
        # The actor passes step 1 — journalled with stage + actor (kb_gate_log).
        faq_approval.approve(conn, TENANT, faq_id, actor=actor, roles=_af_token(AF_ROLE))
        conn.commit()
        row = faq_store.get_faq(conn, TENANT, faq_id)
    assert row is not None and row["approval_stage_id"] == second
    return faq_id, second


def test_sod_refuses_the_person_who_moved_the_faq_through_the_previous_step():
    """R-13 (3) red-when-removed: remove the check and one person walks a document
    through every level of its own chain."""
    faq_id, _second = _submit_then_try_to_approve("an.nguyen", sod_mode="no_prev_actor")

    with kb_connection() as conn:
        with pytest.raises(faq_approval.ChainRoleError) as caught:
            faq_approval.approve(conn, TENANT, faq_id, actor="an.nguyen",
                                 roles=_af_token(AF_LEAD_ROLE))
    assert caught.value.code == "FORBIDDEN_SOD"
    assert "phải do người khác quyết" in str(caught.value)


def test_sod_lets_a_DIFFERENT_person_decide_the_next_step():
    """The rule is about the PERSON, not the role: the same role, another human, passes."""
    faq_id, _second = _submit_then_try_to_approve("an.nguyen", sod_mode="no_prev_actor")

    with kb_connection() as conn:
        row = faq_approval.approve(conn, TENANT, faq_id, actor="binh.tran",
                                   roles=_af_token(AF_LEAD_ROLE))
        conn.commit()
    assert row is not None and row["status"] == faq_store.STATUS_PUBLISHED


def test_sod_off_is_the_default_and_changes_nothing():
    """OQ-16: ``off`` ⇒ today's behaviour. A tenant opts in by editing DATA."""
    assert approval_chain.SOD_OFF == "off"
    assert migration.SOD_MODES == ("off", "no_prev_actor")
    assert sod_migration.SOD_MODES == ("off", "no_prev_actor", "no_self_edit")
    faq_id, _second = _submit_then_try_to_approve("an.nguyen", sod_mode="off")

    with kb_connection() as conn:
        row = faq_approval.approve(conn, TENANT, faq_id, actor="an.nguyen",
                                   roles=_af_token(AF_LEAD_ROLE))
        conn.commit()
    assert row is not None and row["status"] == faq_store.STATUS_PUBLISHED


def test_sod_does_not_gate_the_conservative_direction():
    """Huỷ (``reject`` is its alias, R-7) moves content OUT of service — gating it would
    bar the only person who noticed the problem from acting on it."""
    faq_id, _second = _submit_then_try_to_approve("an.nguyen", sod_mode="no_prev_actor")

    with kb_connection() as conn:
        row = faq_approval.reject(conn, TENANT, faq_id, actor="an.nguyen",
                                  roles=_af_token(AF_LEAD_ROLE), reason_code="SAI_NOI_DUNG",
                                  reason="Số ngày không khớp văn bản.")
        conn.commit()
    assert row is not None and row["status"] == "rejected"


def test_sod_reads_the_journal_so_it_cannot_disagree_with_the_audit_trail():
    """No new column (R-13 (3)): the evidence IS ``kb_gate_log``'s stage + actor."""
    faq_id, second = _submit_then_try_to_approve("an.nguyen", sod_mode="no_prev_actor")

    with kb_connection() as conn:
        chain = faq_approval.resolve_chain(
            conn, TENANT, category_id=_category_id()).require()
        stage = faq_approval.stage_by_id(chain, second)
        assert stage is not None
        blocking = faq_approval.sod_blocking_stage(
            conn, TENANT, faq_id=faq_id, chain=chain, stage=stage, actor="an.nguyen")
        assert blocking is not None and blocking.stage_key == "af-draft"
        assert faq_approval.sod_blocking_stage(
            conn, TENANT, faq_id=faq_id, chain=chain, stage=stage,
            actor="binh.tran") is None


# ── (2) the admin surface: the chain is edited as data ───────────────────────


def test_the_stage_admin_surface_is_gated_by_kb_admin():
    """Auth default DENY (R-13 (2)): the gate is ``kb.admin``.

    The KB admin roles — which include the three HR levels — DO hold it: HR owns its
    own chain, that is the point of making it data. A role outside the KB admin group
    is refused on every verb, read included.
    """
    outsider = _client("legal.operator")
    assert outsider.get("/kb/approval/stages").status_code == 403
    assert outsider.post("/kb/approval/stages", json={
        "stage_key": "x-review", "label": "X", "role": LEAD}).status_code == 403
    assert outsider.patch("/kb/approval/stages/1", json={"ord": 3}).status_code == 403
    assert _client(ADMIN).get("/kb/approval/stages").status_code == 200
    assert _client(OPERATOR).get("/kb/approval/stages").status_code == 200


def test_an_admin_configures_a_category_chain_over_http_and_it_governs_that_category():
    """The whole point of R-13 (2): giving AF its own release is a SAVE, not a release."""
    _configurable()
    client = _client(ADMIN)

    created = client.post("/kb/approval/stages", json={
        "stage_key": "af-release", "label": "AF phát hành", "role": AF_ROLE,
        "category": AF_SLUG, "ord": 40, "granularity": "per_document"})

    assert created.status_code == 200, created.text
    body = created.json()
    assert body["category_slug"] == AF_SLUG and body["shared"] is False
    assert "tenant_id" not in body, "R-21: no tenant_id on the wire"
    assert [s.stage_key for s in _chain(_category_id())][-1] == "af-release"
    assert "af-release" not in [s.stage_key for s in _chain(None)]


def test_a_chain_write_is_audited_like_every_v3_admin_write():
    """kb-v2-port T-12: a stage create/patch lands in ``audit_events`` (who, which
    tenant, which step) — the v3 admin-write trail, as ``routes_rbac`` does."""
    _configurable()
    client = _client(ADMIN)
    created = client.post("/kb/approval/stages", json={
        "stage_key": "af-audit", "label": "AF kiểm", "role": AF_ROLE,
        "category": AF_SLUG, "ord": 41, "granularity": "per_document"})
    assert created.status_code == 200, created.text
    patched = client.patch(f"/kb/approval/stages/{created.json()['id']}",
                           json={"ord": 42})
    assert patched.status_code == 200, patched.text

    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT actor, tenant_id, payload_json FROM audit_events "
                    "WHERE event_type = 'kb.approval_stage.write' ORDER BY id")
        rows = cur.fetchall()
    assert [r["actor"] for r in rows] == [f"test.{ADMIN}"] * 2
    assert {r["tenant_id"] for r in rows} == {TENANT}
    assert all("af-audit" in str(r["payload_json"]) for r in rows)

def test_the_surface_lists_the_configuration_with_its_vocabularies():
    """Vocabularies ship WITH the data so the screen never re-spells them."""
    answer = _client(ADMIN).get("/kb/approval/stages").json()

    assert {"stages", "total", "warnings", "granularities", "statuses",
            "sod_modes"} <= set(answer)
    assert answer["sod_modes"] == list(sod_migration.SOD_MODES)
    assert [s["stage_key"] for s in answer["stages"]][:2] == [AUTHOR_STEP, LEAD_STEP]


def test_there_is_no_delete_archiving_is_the_soft_delete():
    """A hard DELETE would break every ``kb_gate_log`` row and waiting FAQ naming it."""
    client = _client(ADMIN)
    stage_id = _stage(stage_key="af-extra", role=AF_ROLE, ord_=45,
                      category_id=_category_id())

    assert client.delete(f"/kb/approval/stages/{stage_id}").status_code in (404, 405)
    patched = client.patch(f"/kb/approval/stages/{stage_id}",
                           json={"status": "archived"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["status"] == "archived"
    assert "af-extra" not in [s.stage_key for s in _chain(_category_id())]


def test_a_shared_row_is_read_only_and_says_how_to_override_it():
    """One unit's admin must not re-point a step another unit's FAQ wait at."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_approval_stage WHERE tenant_id IS NULL "
                    "  AND stage_key = 'lead-review'")
        shared_id = int(cur.fetchone()["id"])

    answer = _client(ADMIN).patch(f"/kb/approval/stages/{shared_id}",
                                  json={"label": "Đổi nhãn hàng dùng chung"})

    assert answer.status_code == 409, answer.text
    body = answer.json()["detail"]
    assert body["error"] == "STAGE_IS_SHARED"
    assert "POST /kb/approval/stages" in body["message_vi"]


def test_an_unknown_stage_id_is_404_not_409():
    answer = _client(ADMIN).patch("/kb/approval/stages/99999999", json={"ord": 7})

    assert answer.status_code == 404, answer.text
    assert answer.json()["detail"]["error"] == "STAGE_NOT_FOUND"


def test_a_display_label_where_a_role_belongs_is_refused_at_the_write():
    """R-12 at the admin door: that value could never be granted ``kb.faq.edit``, so
    it would create a step nobody can EVER decide — and no later edit repairs it."""
    _configurable()
    answer = _client(ADMIN).post("/kb/approval/stages", json={
        "stage_key": "bad-role", "label": "Bước sai vai", "role": "Trưởng phòng HR",
        "category": AF_SLUG})

    assert answer.status_code == 422, answer.text
    assert "định danh vai" in answer.json()["detail"]["message_vi"]


def test_an_unknown_category_is_refused_rather_than_filed_under_everything():
    answer = _client(ADMIN).post("/kb/approval/stages", json={
        "stage_key": "ghost-review", "label": "Bước mồ côi", "role": LEAD,
        "category": "khong-ton-tai"})

    assert answer.status_code == 422, answer.text
    assert "Không tìm thấy danh mục" in answer.json()["detail"]["message_vi"]
    assert "ghost-review" not in [s.stage_key for s in _chain(None)]


def test_two_categories_may_each_own_the_same_stage_key_and_the_same_ord():
    """The widened unique keys, proved through the WRITER that infers them: the narrow
    keys made a per-category chain impossible to insert at all."""
    client = _client(ADMIN)
    af, hr = _category_id(), _category_id("human-resources")
    _configurable(AF_SLUG, "human-resources")

    first = client.post("/kb/approval/stages", json={
        "stage_key": "unit-review", "label": "AF soát", "role": AF_ROLE,
        "category": AF_SLUG, "ord": 15})
    second = client.post("/kb/approval/stages", json={
        "stage_key": "unit-review", "label": "HR soát", "role": LEAD,
        "category": "human-resources", "ord": 15})

    assert first.status_code == 200 and second.status_code == 200, second.text
    assert first.json()["id"] != second.json()["id"]
    assert faq_approval.stage_by_key(_chain(af), "unit-review").role == AF_ROLE
    assert faq_approval.stage_by_key(_chain(hr), "unit-review").role == LEAD


def test_two_steps_of_the_SAME_chain_may_not_share_an_ord():
    """"The next stage" must never be a coin flip — refused with a readable sentence."""
    _configurable()
    client = _client(ADMIN)
    client.post("/kb/approval/stages", json={
        "stage_key": "af-one", "label": "Một", "role": AF_ROLE,
        "category": AF_SLUG, "ord": 15})

    clash = client.post("/kb/approval/stages", json={
        "stage_key": "af-two", "label": "Hai", "role": AF_ROLE,
        "category": AF_SLUG, "ord": 15})

    assert clash.status_code == 422, clash.text
    assert "Thứ tự 15" in clash.json()["detail"]["message_vi"]


def test_reposting_the_same_key_reconfigures_that_row_instead_of_duplicating_it():
    _configurable()
    client = _client(ADMIN)
    first = client.post("/kb/approval/stages", json={
        "stage_key": "af-release", "label": "AF phát hành", "role": AF_ROLE,
        "category": AF_SLUG, "ord": 40})
    again = client.post("/kb/approval/stages", json={
        "stage_key": "af-release", "label": "AF phát hành (sửa nhãn)", "role": AF_ROLE,
        "category": AF_SLUG, "ord": 40})

    assert first.json()["id"] == again.json()["id"]
    assert again.json()["label"] == "AF phát hành (sửa nhãn)"


# ── D-A2 call site 3: every chain write re-checks the R-12 invariant ─────────


def _without(role: str) -> list[str]:
    from services.api.permissions import default_roles

    return [r for r in default_roles("kb.faq.edit") if r != role]


def test_a_stage_write_that_leaves_a_step_nobody_can_decide_is_applied_AND_422():
    """The third call site of D-A2 (T-7 §4). Red-when-removed: drop the check and the
    admin gets a cheerful 200 while the queue behind that step freezes silently.

    422 *with the write kept* is deliberate — hard-blocking deadlocks the repair when
    the broken half IS the stage.
    """
    _configurable()
    rbac_store.set_roles("kb.faq.edit", _without(AF_ROLE), updated_by="test")

    answer = _client(ADMIN).post("/kb/approval/stages", json={
        "stage_key": "af-review", "label": "AF soát", "role": AF_ROLE,
        "category": AF_SLUG, "ord": 12})

    assert answer.status_code == 422, answer.text
    body = answer.json()["detail"]
    assert body["applied"] is True
    assert body["detail"].startswith("Đã LƯU"), "a client that only renders the error string must still tell the truth"
    assert [w["code"] for w in body["warnings"]] == ["APPROVAL_STAGE_UNACTIONABLE"]
    assert body["warnings"][0]["role"] == AF_ROLE
    # APPLIED: the row is really there, so the admin can repair it from either side.
    assert "af-review" in [s.stage_key for s in _chain(_category_id())]


def test_a_sound_stage_write_answers_200_with_no_warning():
    _configurable()
    answer = _client(ADMIN).post("/kb/approval/stages", json={
        "stage_key": "af-review", "label": "AF soát", "role": AF_ROLE,
        "category": AF_SLUG, "ord": 12})

    assert answer.status_code == 200, answer.text
    assert _client(ADMIN).get("/kb/approval/stages").json()["warnings"] == []


def test_the_chain_endpoint_carries_the_warnings_so_the_screen_can_say_WHY():
    """Boundary #9: the FE's third state ("nobody can decide at this step") is this
    field — an empty queue with no warning reads as "nothing to do"."""
    stage_id = _stage(stage_key="af-review", role=AF_ROLE, ord_=12,
                      category_id=_category_id())
    rbac_store.set_roles("kb.faq.edit", _without(AF_ROLE), updated_by="test")

    body = _client(ADMIN).get(f"/kb/approval/chain?category={AF_SLUG}").json()

    assert body["category_slug"] == AF_SLUG
    assert [w["stage_id"] for w in body["warnings"]] == [stage_id]
    assert "KHÔNG AI quyết được" in body["warnings"][0]["message_vi"]
    assert "af-review" in [s["stage_key"] for s in body["stages"]]


def test_an_unknown_category_on_the_chain_endpoint_is_422_not_the_floor():
    answer = _client(ADMIN).get("/kb/approval/chain?category=khong-ton-tai")

    assert answer.status_code == 422, answer.text


# ── the migration ────────────────────────────────────────────────────────────
# v3 port (T-12): v2's three "rewind R-13 then lift" tests are not ported. In v3
# ``kb_approval_stage`` is CREATED in its final shape by ``kb_quality_wave2`` (T-2
# decision 2), so a table without ``category_id``/``sod_mode`` is a state no v3 DB can
# be in; the final shape is pinned by ``test_kb_v2_port_schema.py``.


def _r13_schema(conn) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'kb_approval_stage' "
                    "  AND column_name = ANY(%s) ORDER BY 1",
                    (["category_id", "sod_mode"],))
        columns = [r["column_name"] for r in cur.fetchall()]
        cur.execute("SELECT indexname, indexdef FROM pg_indexes "
                    "WHERE tablename = 'kb_approval_stage' AND indexname = ANY(%s)",
                    (["uq_kb_approval_stage_key", "uq_kb_approval_stage_ord",
                      "idx_kb_approval_stage_lookup"],))
        indexes = {r["indexname"]: r["indexdef"] for r in cur.fetchall()}
        cur.execute("SELECT pg_get_constraintdef(oid) AS def FROM pg_constraint "
                    "WHERE conname = 'kb_approval_stage_sod_mode_chk'")
        row = cur.fetchone()
    return {"columns": columns, "indexes": indexes,
            "sod_check": None if row is None else row["def"]}


def test_the_migration_is_idempotent_on_an_already_converged_db():
    """Applying twice on a database that is already complete touches nothing — the
    reason :func:`apply_postgres` probes first: ``migrations.apply`` runs on EVERY
    ``Store()`` construction and a re-issued ``ALTER TABLE`` takes
    AccessExclusiveLock even when it changes nothing."""
    with kb_connection() as conn:
        assert migration.schema_complete(conn) is True
        before = _r13_schema(conn)
        migration.apply_postgres(conn)
        migration.apply_postgres(conn)
        assert migration.schema_complete(conn) is True
        assert _r13_schema(conn) == before, "a no-op apply must change nothing"
    assert len(before["indexes"]) == 3
    assert all("category_id" in d for d in before["indexes"].values()), before["indexes"]
    assert "no_prev_actor" in before["sod_check"]


def test_the_sod_vocabulary_is_owned_by_the_migration_and_asserted_by_the_engine():
    """A rename fails the boot instead of silently matching nothing."""
    assert approval_chain.SOD_MODES == sod_migration.SOD_MODES
    with kb_connection() as conn, conn.cursor() as cur:
        with pytest.raises(Exception):
            cur.execute("UPDATE kb_approval_stage SET sod_mode = 'whatever' "
                        "WHERE tenant_id IS NULL")
        conn.rollback()


# ── R-9 (kb-faq-admin-restore): "four-eyes" is per-step data, default off ───────


def _edit_then_send_on(faq_id: int, client) -> tuple:
    """The HR seed chain's ``can_edit`` step corrects the answer, then passes it on."""
    edited = client.patch(f"/kb/faq/{faq_id}",
                          json={"row_version": _rv(faq_id),
                                "answer": "Nhân viên được nghỉ 12 ngày phép mỗi năm."})
    assert edited.status_code == 200, edited.text
    assert _hr_faq(faq_id)["edited_by"] == f"test.{OPERATOR}", "the self-edit case"
    return edited, client.post(f"/kb/approval/faq/{faq_id}/approve",
                               json={"row_version": _rv(faq_id)})


def _set_first_step_sod(sod_mode: str) -> None:
    """Switch the seed chain's first step to ``sod_mode`` as DATA (a tenant override
    row). Spec v2 D-16: the admin surface refuses it on the fixed chain (409
    ``CHAIN_FIXED``, :func:`test_switching_four_eyes_is_an_audited_admin_write`); the
    engine's four-eyes rule this pins is the code kept for a configurable chain."""
    with kb_connection() as conn:
        first = faq_approval.load_chain(conn, TENANT)[0]
    _stage(stage_key=first.stage_key, role=first.role, ord_=first.ord,
           granularity=first.granularity, sod_mode=sod_mode)


def test_hr_can_edit_step_edits_then_sends_on_when_four_eyes_is_off(seeded):  # noqa: F811
    """R-9 red-when-removed: ungate ``assert_four_eyes`` and this is the 403 HR got
    six times — the default (``off`` = v2) must let the editor send the FAQ on."""
    faq_id = seeded["faq_ids"][0]
    with kb_connection() as conn:
        first = faq_approval.load_chain(conn, TENANT)[0]
    assert first.sod_mode == "off" and first.can_edit and first.role == AUTHOR_ROLE

    _edited, sent = _edit_then_send_on(faq_id, _hr_client(OPERATOR))

    assert sent.status_code == 200, sent.text
    assert _hr_faq(faq_id)["approval_stage_id"] != first.id, "it moved to step 2"


def test_no_self_edit_step_refuses_the_editor_and_lets_another_person_decide(
        seeded):  # noqa: F811
    """Opt-in per step: the same edit-then-send is 403 FORBIDDEN_SELF_APPROVAL, and a
    DIFFERENT person holding the same step may still pass it on (the rule is about the
    person). ``hr.operator`` and ``kb.author`` are the same level (D-3), two people."""
    _set_first_step_sod(sod_migration.SOD_NO_SELF_EDIT)
    faq_id = seeded["faq_ids"][0]

    _edited, sent = _edit_then_send_on(faq_id, _hr_client(OPERATOR))

    assert sent.status_code == 403, sent.text
    assert sent.json()["detail"]["error"] == "FORBIDDEN_SELF_APPROVAL"
    waiting_at = _hr_faq(faq_id)["approval_stage_id"]
    other = _hr_client(AUTHOR_ROLE).post(f"/kb/approval/faq/{faq_id}/approve",
                                         json={"row_version": _rv(faq_id)})
    assert other.status_code == 200, other.text
    assert _hr_faq(faq_id)["approval_stage_id"] != waiting_at


def test_switching_four_eyes_is_an_audited_admin_write():
    """Every change of the policy lands in ``audit_events`` with who and the new mode —
    on a configurable chain. On the fixed 2-level chain it is 409 ``CHAIN_FIXED`` (v2
    D-16)."""
    with kb_connection() as conn:
        first = faq_approval.load_chain(conn, TENANT)[0]
    fixed = _client(ADMIN).post("/kb/approval/stages", json={
        "stage_key": first.stage_key, "label": first.label, "role": first.role,
        "ord": first.ord, "sod_mode": sod_migration.SOD_NO_SELF_EDIT})
    assert fixed.status_code == 409 and fixed.json()["detail"]["error"] == "CHAIN_FIXED"
    _configurable()
    client = _client(ADMIN)
    body = {"stage_key": "af-check", "label": "AF soát", "role": AF_ROLE,
            "category": AF_SLUG, "ord": 5}
    on = client.post("/kb/approval/stages",
                     json={**body, "sod_mode": sod_migration.SOD_NO_SELF_EDIT})
    assert on.status_code == 200, on.text
    off = client.post("/kb/approval/stages", json={**body, "sod_mode": "off"})
    assert off.status_code == 200, off.text
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT actor, tenant_id, payload_json FROM audit_events "
                    "WHERE event_type = 'kb.approval_stage.write' ORDER BY id")
        rows = cur.fetchall()
    assert [r["actor"] for r in rows] == [f"test.{ADMIN}"] * 2
    assert {r["tenant_id"] for r in rows} == {TENANT}
    assert ['"no_self_edit"' in str(r["payload_json"]).replace("'", '"') for r in rows] \
        == [True, False]
    refused = client.patch(f"/kb/approval/stages/{off.json()['id']}",
                           json={"sod_mode": "nobody_but_me"})
    assert refused.status_code == 422, refused.text


def test_the_sod_self_edit_migration_widens_the_check_idempotently():
    """A database migrated before R-9 holds the two-value CHECK: the step replaces it
    ONCE (DROP + ADD in one transaction), then probes complete and is a no-op."""
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("ALTER TABLE kb_approval_stage "
                        "DROP CONSTRAINT kb_approval_stage_sod_mode_chk")
            cur.execute("ALTER TABLE kb_approval_stage ADD CONSTRAINT "
                        "kb_approval_stage_sod_mode_chk "
                        "CHECK (sod_mode IN ('off', 'no_prev_actor'))")
        conn.commit()
        assert sod_migration.schema_complete(conn) is False
        sod_migration.apply_postgres(conn)
        sod_migration.apply_postgres(conn)
        assert sod_migration.schema_complete(conn) is True
        assert migration.schema_complete(conn) is True, "wave 3 reads it by name"
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_approval_stage SET sod_mode = 'no_self_edit' "
                        "WHERE tenant_id IS NULL AND stage_key = 'author-review'")
            with pytest.raises(Exception):
                cur.execute("UPDATE kb_approval_stage SET sod_mode = 'whatever' "
                            "WHERE tenant_id IS NULL")
        conn.rollback()
