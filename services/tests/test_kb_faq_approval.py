"""T-10 (spec kb-quality-wave-2): the FAQ approval chain R-19 · R-20 · R-23 · R-26b.

Per-test PostgreSQL clone: seeded chain rows, stores and HTTP surface see ONE real DB.
Documents are filed under ``hr`` and tokens carry it (v2 R-25, ``_kb_faq_support``).

What is pinned here (each maps to the spec's red-when-removed table):

* **R-19** a generated FAQ enters stage 1 and NEVER serves before the final stage
  (``test_generated_faq_never_serves_before_final_stage``); every transition is
  journalled with its stage + acting role; only the stage's role may push forward;
  ``per_question`` vs ``per_document`` is enforced from data; ``can_edit`` decides who
  may rewrite at a step; ``restore`` / ``acknowledge`` cannot sneak past the chain; and
  switching to a 2-level chain is a DATA edit with no code change
  (``test_two_level_chain_is_a_data_edit``).
* **R-20** the 3 HR roles carry the KB rights from the SOURCE (not a live-patched row),
  and a role outside the step gets 403 with ``message_vi``.
* **R-23** an FAQ survives a re-ingest through the durable ``(document_id, section_ord)``
  key (``test_faq_survives_reingest``).
* **R-26b** an FAQ created from an unanswered question resolves that backlog row only
  when it clears the FINAL stage.
* **R-12 / OQ-1(b)** (spec kb-harness-wave-3) RBAC is the ONLY path that opens the
  verdict surface — the stage's ``role`` still decides WHICH step, and revoking the
  grant closes authoring *and* verdicts alike (D-A1, a stage-action bypass, was
  dropped). No second permission key gates a verdict.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.auth import Principal, current_principal
from services.runtime.knowledge import faq_approval, faq_gen, faq_publish, faq_store

from ._kb_faq_support import DEPT, as_hr as _as, rv as _rv  # noqa: F401 - DEPT: suites
from ._kb_faq_support import file_under_hr as _file_under_hr

TENANT = "fptshop"
#: Legacy HR tokens: ``hr.operator`` / ``hr.lead`` act AS ``kb.author`` / ``kb.lead``
#: (``LEGACY_ROLE_EQUIVALENTS``, spec kb-doc-faq-lifecycle D-3); ``hr.approver`` reads.
OPERATOR, LEAD, APPROVER = "hr.operator", "hr.lead", "hr.approver"
#: The shared 2-level chain (D-3) — read from DATA in every test; these names are only
#: used to ASSERT the seed, never to drive the walk.
AUTHOR_ROLE, LEAD_ROLE = "kb.author", "kb.lead"
AUTHOR_STEP, LEAD_STEP = "author-review", "lead-review"
#: finance.lead's roles: authoring group ⇒ holds kb.faq.edit but owns NO chain stage.
AUTHORING = ("finance.tax_lead", "finance.operator")

LEAVE_DOC = """Quyết định QĐ-2026-412 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.

Điều 6. Thủ tục đăng ký
Nhân viên gửi đơn trước 3 ngày làm việc cho quản lý trực tiếp.
"""


# ── fixtures / helpers ───────────────────────────────────────────────────────


def _seed_scope() -> int:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (TENANT, None, "FPTShop"))
        return int(cur.fetchone()["id"])


def _ingest(markdown: str = LEAVE_DOC, *, doc_code: str = "QĐ-2026-412") -> int:
    from services.runtime.knowledge.ingest import KnowledgeIngestor

    scope = _seed_scope()
    with kb_connection() as conn:
        result = KnowledgeIngestor(conn, TENANT).ingest_document(
            collection_name="policy", markdown=markdown, title="Nghỉ phép",
            doc_code=doc_code, scope_ids=[scope], audience=[{"kind": "all"}])
        _file_under_hr(conn, int(result["document_id"]))
        conn.commit()
    return int(result["document_id"])


def _run_gate(document_id: int) -> list[int]:
    """Propose + gate one document through the REAL chain entry path."""
    from services.runtime.knowledge.faq_gate import load_document, load_sections
    from services.runtime.knowledge.structure import split_sections

    with kb_connection() as conn:
        doc = load_document(conn, TENANT, document_id)
        eligible = load_sections(conn, TENANT, document_id, doc["content"])
        sections = [s for s in split_sections(doc["content"]) if int(s.ord) in eligible]
        proposals = faq_gen.propose_for_sections(sections, tenant_id=TENANT, mock=True)
        report = faq_publish.publish_derived(conn, TENANT, document_id, proposals,
                                             actor="test")
        conn.commit()
    return list(report.published_faq_ids)


@pytest.fixture()
def seeded() -> dict:
    """A document whose FAQ have been gated — i.e. they are WAITING at stage 1."""
    document_id = _ingest()
    faq_ids = _run_gate(document_id)
    assert faq_ids, "the mock proposer must produce at least one FAQ"
    return {"document_id": document_id, "faq_ids": faq_ids}


def _chain() -> tuple:
    with kb_connection() as conn:
        return faq_approval.load_chain(conn, TENANT)


def _faq(faq_id: int) -> dict:
    with kb_connection() as conn:
        row = faq_store.get_faq(conn, TENANT, faq_id)
    assert row is not None, f"faq {faq_id} vanished"
    return row


def _journal(faq_id: int) -> list[dict]:
    """``kb_gate_log`` rows for one FAQ, OLDEST first (the decision history)."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT decision, coalesce(detail,'') AS detail, actor, actor_role, "
            "       approval_stage_id FROM kb_gate_log "
            "WHERE tenant_id = %s AND subject_kind = 'faq' AND subject_id = %s "
            "ORDER BY id", (TENANT, int(faq_id)))
        return [dict(r) for r in cur.fetchall()]


def _advance_once(faq_id: int, *, actor: str = "test", roles: tuple = ()) -> dict:
    """Pass the FAQ through the stage it is waiting on, acting as that stage's role.

    The role comes from the stage row, so the SAME helper drives a 3-stage and a
    2-stage chain — which is the point of R-19.
    """
    with kb_connection() as conn:
        chain = faq_approval.load_chain(conn, TENANT)
        row = faq_store.get_faq(conn, TENANT, faq_id)
        stage = faq_approval.pending_stage(chain, row)
        assert stage is not None, f"faq {faq_id} is not waiting in the chain"
        acting = roles or (stage.role,)
        if stage.granularity == faq_approval.GRANULARITY_PER_DOCUMENT:
            faq_approval.approve_document(
                conn, TENANT, int(row["source_document_id"]), actor=actor,
                roles=_as(*acting), stage_key=stage.stage_key)
        else:
            faq_approval.approve(conn, TENANT, faq_id, actor=actor, roles=_as(*acting))
        conn.commit()
    return _faq(faq_id)


def _walk_chain(faq_id: int, *, actor: str = "test") -> dict:
    """Drive one FAQ to the end of whatever chain is configured."""
    row = _faq(faq_id)
    for _ in range(len(_chain()) + 1):
        if faq_approval.pending_stage(_chain(), row) is None:
            break
        row = _advance_once(faq_id, actor=actor)
    return row


def _client(*roles: str, tenant: str = TENANT) -> TestClient:
    """The KB FAQ router (approval sub-router included) with a principal of ``roles``.

    An isolated app + ``current_principal`` override is the only way to exercise the HR
    roles: they exist in ``auth.VALID_ROLES`` and the realm, but the dev-token seed
    catalog has no HR user, and inventing one would change a shared fixture.
    """
    from services.api import routes_kb_faq

    app = FastAPI()
    app.include_router(routes_kb_faq.router)
    principal = Principal(username=f"test.{roles[0]}", email="t@local", name="T",
                          roles=list(roles), groups=list(roles), tenant_id=tenant,
                          departments=[DEPT])
    app.dependency_overrides[current_principal] = lambda: principal
    return TestClient(app, raise_server_exceptions=False)


def _override_stage(stage_key: str, **fields) -> None:
    """Write a TENANT-OWNED copy of a shared stage — the documented way to change the
    chain for one tenant (archive it, flip ``can_edit``, …) WITHOUT touching code."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_approval_stage (tenant_id, stage_key, label, role, "
            "    granularity, can_edit, ord, status) "
            "SELECT %(tenant)s, stage_key, label, role, "
            "       coalesce(%(gran)s, granularity), coalesce(%(can_edit)s, can_edit), ord, "
            "       coalesce(%(status)s, status) "
            "  FROM kb_approval_stage WHERE tenant_id IS NULL AND stage_key = %(key)s "
            "ON CONFLICT (coalesce(tenant_id,''), coalesce(category_id,0), stage_key) "
            "DO UPDATE "
            "   SET status = EXCLUDED.status, can_edit = EXCLUDED.can_edit, "
            "       granularity = EXCLUDED.granularity",
            {"tenant": TENANT, "key": stage_key, "status": fields.get("status"),
             "can_edit": fields.get("can_edit"), "gran": fields.get("granularity")})
        conn.commit()


# ── R-19 · the serving boundary ──────────────────────────────────────────────


def test_the_shared_chain_is_seeded_as_data(seeded):
    """D-3: two ordered levels for every department, each a (role, granularity,
    can_edit) triple; the retired 3-level steps are ARCHIVED, never deleted."""
    chain = _chain()
    assert [s.stage_key for s in chain] == [AUTHOR_STEP, LEAD_STEP]
    assert [s.role for s in chain] == [AUTHOR_ROLE, LEAD_ROLE]
    assert [s.granularity for s in chain] == [faq_approval.GRANULARITY_PER_QUESTION] * 2
    assert all(s.can_edit for s in chain), "both levels may fix wording"
    assert faq_approval.is_final(chain, chain[-1]) and not faq_approval.is_final(
        chain, chain[0])
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT stage_key, status FROM kb_approval_stage WHERE tenant_id IS "
                    "NULL AND category_id IS NULL AND stage_key = ANY(%s)",
                    (["draft-review", "director-release"],))
        assert {r["status"] for r in cur.fetchall()} == {"archived"}


def test_generated_faq_never_serves_before_final_stage(seeded):
    """R-19 #15 red-when-removed: let ``_publish_faq`` write ``published`` and this fails.

    The serving predicate is ONE condition, so "cannot be answered with" is proved by the
    row's status plus the router's SQL — not by a second gate somebody could forget.
    """
    from services.runtime.ai import kb_answer_router

    assert "f.status = 'published'" in kb_answer_router._FAQ_SQL, (
        "T1 must stay status-gated — widening this query would serve unapproved FAQ")
    chain = _chain()
    for faq_id in seeded["faq_ids"]:
        row = _faq(faq_id)
        assert row["status"] == faq_store.STATUS_CANDIDATE
        assert row["approval_stage_id"] == chain[0].id, "must enter at stage 1"
        assert row["origin"] == "generated"
    with kb_connection() as conn:
        assert faq_store.list_faq(conn, TENANT, status="published",
                                  document_id=seeded["document_id"]) == []

    final = _walk_chain(seeded["faq_ids"][0])
    assert final["status"] == faq_store.STATUS_PUBLISHED
    assert final["published_by"].startswith("gate:"), (
        "the release must not erase PRODUCTION provenance — who released it is the "
        "journal's job (stage + actor + actor_role)")
    assert final["published_at"] is not None, "published_at is the release timestamp"
    assert final["approval_stage_id"] == chain[-1].id, (
        "a published row stays pinned to the stage that released it (audit)")
    # The document-wide release only touches what REACHED the final stage: the other
    # question of the same document never passed the per-question reviews, so it is
    # still waiting at stage 1 — a release cannot sweep up unreviewed content.
    other = _faq(seeded["faq_ids"][-1])
    assert other["status"] == faq_store.STATUS_CANDIDATE
    assert other["approval_stage_id"] == chain[0].id


def test_every_transition_is_journalled_with_stage_and_role(seeded):
    """R-19: each decision carries role + person + time, and the final one is ``published``."""
    faq_id = seeded["faq_ids"][0]
    entry = _journal(faq_id)
    assert [e["decision"] for e in entry] == [faq_approval.DECISION_SUBMITTED]
    assert entry[0]["approval_stage_id"] == _chain()[0].id

    _walk_chain(faq_id)
    rows = _journal(faq_id)
    decisions = [e["decision"] for e in rows]
    assert decisions[0] == faq_approval.DECISION_SUBMITTED
    assert decisions[-1] == "published", "the FINAL stage's decision is the publish"
    assert decisions.count(faq_approval.DECISION_STAGE_APPROVED) == len(_chain()) - 1
    stages = {s.id: s.role for s in _chain()}
    for entry in rows[1:]:
        assert entry["actor_role"] == stages[entry["approval_stage_id"]], (
            "the journal must name the ROLE that decided, not just the username")
        assert entry["actor"] == "test"


def test_only_a_holder_of_the_step_or_a_later_one_may_push_forward(seeded):
    """R-20 + D-4: level 1 cannot decide level 2's step (a later step's holder MAY
    decide an earlier one — skip-ahead, ``test_kb_faq_governance.py``)."""
    faq_id = seeded["faq_ids"][0]
    with kb_connection() as conn:   # v2 R-25: no level in the department ⇒ refused first
        with pytest.raises(PermissionError) as exc:
            faq_approval.approve(conn, TENANT, faq_id, actor="fin", roles=_as(*AUTHORING))
        assert exc.value.code == "FORBIDDEN_DEPARTMENT"
        conn.rollback()
    row = _advance_once(faq_id, roles=_as(OPERATOR))     # level 1 → Chờ duyệt
    assert row["approval_stage_id"] == _chain()[1].id
    with kb_connection() as conn:
        with pytest.raises(faq_approval.ChainRoleError) as exc:
            faq_approval.approve(conn, TENANT, faq_id, actor="op", roles=_as(OPERATOR))
        assert exc.value.code == "FORBIDDEN_APPROVAL_STAGE" and LEAD_ROLE in str(exc.value)
        conn.rollback()
    assert _faq(faq_id)["status"] == faq_store.STATUS_CANDIDATE


def test_platform_admin_reads_but_gives_no_verdict(seeded):
    """D-15 / OQ-7: ``platform.admin`` is no stage override — ``ADMIN_READ_ONLY`` (403)."""
    faq_id = seeded["faq_ids"][0]
    with kb_connection() as conn:
        with pytest.raises(PermissionError) as exc:
            faq_approval.approve(conn, TENANT, faq_id, actor="admin",
                                 roles=_as(faq_approval.ADMIN_ROLE))
        assert exc.value.code == "ADMIN_READ_ONLY"
        conn.rollback()
    assert _faq(faq_id)["approval_stage_id"] == _chain()[0].id
    assert [e["decision"] for e in _journal(faq_id)] == [faq_approval.DECISION_SUBMITTED]


def test_granularity_is_enforced_from_data_in_both_directions(seeded):
    """``per_question`` ≠ ``per_document``: using the wrong verb is a 409, not a guess.
    The tenant makes its final step a per-document release — granularity is DATA."""
    _override_stage(LEAD_STEP, granularity="per_document")
    faq_id = seeded["faq_ids"][0]
    chain = _chain()
    with kb_connection() as conn:
        # a per_question stage cannot be cleared with a document-wide decision …
        with pytest.raises(faq_approval.ChainStateError) as exc:
            faq_approval.approve_document(
                conn, TENANT, seeded["document_id"], actor="op", roles=_as(OPERATOR),
                stage_key=chain[0].stage_key)
        assert exc.value.code == "WRONG_GRANULARITY"
        conn.rollback()
    _advance_once(faq_id)                            # stage 1 → 2 (per_document)
    with kb_connection() as conn:
        # … and the per_document release cannot be given one question at a time.
        with pytest.raises(faq_approval.ChainStateError) as exc:
            faq_approval.approve(conn, TENANT, faq_id, actor="lead", roles=_as(LEAD))
        assert exc.value.code == "WRONG_GRANULARITY"
        conn.rollback()
    assert _faq(faq_id)["status"] == faq_store.STATUS_CANDIDATE


def test_per_document_release_moves_the_whole_set_in_one_decision(seeded):
    """A per-document release: every question of the document goes live together."""
    _override_stage(LEAD_STEP, granularity="per_document")
    for faq_id in seeded["faq_ids"]:
        _advance_once(faq_id)
    with kb_connection() as conn:
        result = faq_approval.approve_document(
            conn, TENANT, seeded["document_id"], actor="lead", roles=_as(LEAD),
            stage_key=LEAD_STEP, note="phát hành")
        conn.commit()
    assert sorted(result["published_faq_ids"]) == sorted(seeded["faq_ids"])
    assert result["advanced_faq_ids"] == [] and result["next_stage"] is None
    assert all(_faq(i)["status"] == faq_store.STATUS_PUBLISHED
               for i in seeded["faq_ids"])


def test_the_number_of_levels_is_a_data_edit(seeded):
    """R-19 acceptance: 2 ↔ 1 level changes DATA only — no code knows the count."""
    _override_stage(LEAD_STEP, status="archived")
    chain = _chain()
    assert [s.stage_key for s in chain] == [AUTHOR_STEP], (
        "a tenant-owned archived row must remove the shared stage for this tenant")

    document_id = _ingest(LEAVE_DOC.replace("12 ngày", "14 ngày"),
                          doc_code="QĐ-2026-413")
    faq_ids = _run_gate(document_id)
    row = _walk_chain(faq_ids[0])
    assert row["status"] == faq_store.STATUS_PUBLISHED
    decisions = [e["decision"] for e in _journal(faq_ids[0])]
    assert decisions == [faq_approval.DECISION_SUBMITTED, "published"], (
        "one stage ⇒ its decision IS the release")


def test_no_chain_configured_keeps_the_historical_direct_publish():
    """Degrade-to-resolvable: an un-seeded tenant must not have its KB frozen."""
    for key in (AUTHOR_STEP, LEAD_STEP):
        _override_stage(key, status="archived")
    assert _chain() == ()
    document_id = _ingest(LEAVE_DOC.replace("12 ngày", "15 ngày"),
                          doc_code="QĐ-2026-414")
    faq_ids = _run_gate(document_id)
    row = _faq(faq_ids[0])
    assert row["status"] == faq_store.STATUS_PUBLISHED
    assert row["approval_stage_id"] is None
    assert [e["decision"] for e in _journal(faq_ids[0])] == ["published"]


def test_regenerating_an_unchanged_document_does_not_reset_the_chain(seeded):
    """Idempotence: a second ingest must not discard approvals already given."""
    faq_id = seeded["faq_ids"][0]
    _advance_once(faq_id)
    stage_before = _faq(faq_id)["approval_stage_id"]
    assert stage_before == _chain()[1].id

    assert _run_gate(seeded["document_id"]) == [], "nothing new to admit"
    assert _faq(faq_id)["approval_stage_id"] == stage_before, (
        "re-running the generator must leave a mid-approval row where it stands")


# ── R-19 · can_edit, send-back, reject, and the doors that must stay shut ────


def test_can_edit_false_blocks_rewriting_at_that_stage(seeded):
    """``can_edit`` is DATA: flip it off and the step may review but not author."""
    _override_stage(AUTHOR_STEP, can_edit=False)
    faq_id = seeded["faq_ids"][0]
    client = _client(OPERATOR)
    res = client.patch(f"/kb/faq/{faq_id}", json={"row_version": _rv(faq_id),
                                                  "answer": "Nhân viên được nghỉ 12 ngày phép mỗi năm."})
    assert res.status_code == 403, res.text
    body = res.json()["detail"]
    assert body["error"] == "STAGE_NOT_EDITABLE"
    assert body["message_vi"], "the screen must have something to show"
    assert _faq(faq_id)["origin"] == "generated", "the refused save must not touch the row"


def test_the_stage_role_may_edit_and_the_edit_never_publishes(seeded):
    """An edit inside the chain is authoring, not a release."""
    faq_id = seeded["faq_ids"][0]
    stage = _chain()[0]
    res = _client(OPERATOR).patch(
        f"/kb/faq/{faq_id}",
        json={"row_version": _rv(faq_id), "answer": "Nhân viên được nghỉ 12 ngày phép mỗi năm."})
    assert res.status_code == 200, res.text
    row = _faq(faq_id)
    assert row["status"] == faq_store.STATUS_CANDIDATE
    assert row["approval_stage_id"] == stage.id, "it keeps waiting at the SAME stage"
    assert row["origin"] == "manual"
    journal = _journal(faq_id)[-1]
    assert journal["approval_stage_id"] == stage.id
    assert journal["actor_role"] == AUTHOR_ROLE, "the legacy token acts AS kb.author"


def test_a_role_outside_the_chain_cannot_edit_a_pending_faq(seeded):
    """R-20: holding ``kb.faq.edit`` is not holding the step. 403 names what is missing."""
    res = _client(*AUTHORING).patch(f"/kb/faq/{seeded['faq_ids'][0]}",
                                    json={"row_version": _rv(seeded['faq_ids'][0]),
                                          "question": "Nghỉ phép bao nhiêu ngày?"})
    assert res.status_code == 403, res.text
    body = res.json()["detail"]   # v2 R-25: no level in ``hr`` ⇒ the department gate
    assert body["error"] == "FORBIDDEN_DEPARTMENT" and body["department"] == DEPT


def test_reject_needs_a_reason_code_and_leaves_the_row_unservable(seeded):
    """"từ chối" is an alias of Huỷ (R-7): no cancel CODE ⇒ 422, never a lost row."""
    faq_id = seeded["faq_ids"][0]
    client = _client(OPERATOR)
    bad = client.post(f"/kb/approval/faq/{faq_id}/reject", json={"row_version": _rv(faq_id),
                                                                 "reason": "sai"})
    assert bad.status_code == 422, bad.text
    assert "mã lý do" in bad.json()["detail"]["message_vi"].lower()

    ok = client.post(f"/kb/approval/faq/{faq_id}/reject",
                     json={"row_version": _rv(faq_id),
                           "reason_code": "TRUNG_LAP", "reason": "Trùng với QĐ-2026-100"})
    assert ok.status_code == 200, ok.text
    row = _faq(faq_id)
    assert row["status"] == "rejected" and row["has_embedding"] is False, (
        "a rejected row keeps no embedding — the second lock against serving it")
    assert ok.json()["cancel_reason_code"] == "TRUNG_LAP"
    last = _journal(faq_id)[-1]
    assert last["decision"] == "rejected" and last["actor_role"] == AUTHOR_ROLE


def test_a_cancelled_faq_cannot_be_resubmitted(seeded):
    """Huỷ is final (R-2): the old "gửi duyệt lại" door refuses it — 409 FAQ_TERMINAL."""
    faq_id = seeded["faq_ids"][0]
    client = _client(OPERATOR)
    client.post(f"/kb/approval/faq/{faq_id}/reject",
                json={"row_version": _rv(faq_id), "reason_code": "KHAC", "note": "sai nguồn"})
    res = client.post(f"/kb/approval/faq/{faq_id}/submit", json={"row_version": _rv(faq_id)})
    assert res.status_code == 409, res.text
    assert res.json()["detail"]["error"] == "FAQ_TERMINAL"
    assert _faq(faq_id)["status"] == "rejected"


def test_restore_and_acknowledge_cannot_bypass_the_chain(seeded):
    """R-19: ``published`` has ONE door; under a chain the legacy re-admit paths are gone."""
    faq_id = seeded["faq_ids"][0]
    client = _client(OPERATOR)
    for path, code in (("restore", "RESTORE_DISABLED"), ("acknowledge", "ACKNOWLEDGE_DISABLED")):
        res = client.post(f"/kb/faq/{faq_id}/{path}", json={"row_version": _rv(faq_id)})
        assert res.status_code == 409, f"{path}: {res.text}"
        assert res.json()["detail"]["error"] == code
    assert _faq(faq_id)["status"] == faq_store.STATUS_CANDIDATE

    # A cancelled row is final — it must not be restorable either.
    client.post(f"/kb/approval/faq/{faq_id}/reject",
                json={"row_version": _rv(faq_id), "reason_code": "KHAC", "note": "sai nguồn"})
    res = _client(LEAD).post(f"/kb/faq/{faq_id}/restore", json={"row_version": _rv(faq_id)})
    assert res.status_code == 409, res.text
    assert res.json()["detail"]["error"] == "RESTORE_DISABLED"


def test_a_released_faq_is_removed_by_the_final_stage_and_never_restored(seeded):
    """Spec kb-doc-faq-lifecycle R-8 replaces #14: Gỡ (``/remove``) — level 2 only, reason
    mandatory, ``GO_LE`` — and Đã gỡ is final (R-2). The old ``/retract`` is 409 (R-34)."""
    faq_id = seeded["faq_ids"][0]
    _walk_chain(faq_id)
    old = _client(LEAD).post(f"/kb/faq/{faq_id}/retract",
                             json={"row_version": _rv(faq_id), "reason": "x"})
    assert old.status_code == 409 and old.json()["detail"]["error"] == "RETRACT_DISABLED"
    refused = _client(OPERATOR).post(f"/kb/faq/{faq_id}/remove", json={"row_version": _rv(faq_id),
                                                                       "reason": "x"})
    assert refused.status_code == 403, refused.text
    lead = _client(LEAD)
    assert lead.post(f"/kb/faq/{faq_id}/remove",
                     json={"row_version": _rv(faq_id)}).status_code == 422
    res = lead.post(f"/kb/faq/{faq_id}/remove", json={"row_version": _rv(faq_id),
                                                      "reason": "nguồn đã đổi"})
    assert res.status_code == 200, res.text
    assert res.json()["removal_code"] == "GO_LE" and res.json()["status"] == "retracted"
    again = lead.post(f"/kb/faq/{faq_id}/restore", json={"row_version": _rv(faq_id)})
    assert again.status_code == 409 and again.json()["detail"]["error"] == "RESTORE_DISABLED"


# ── the HTTP surface the FE (3-B) consumes ──────────────────────────────────


def test_chain_endpoint_is_the_only_source_of_steps(seeded):
    """The screen renders steps from this response — never from a hardcoded list."""
    res = _client(LEAD).get("/kb/approval/chain")
    assert res.status_code == 200, res.text
    body = res.json()
    assert [s["stage_key"] for s in body["stages"]] == [AUTHOR_STEP, LEAD_STEP]
    assert body["final_stage_key"] == LEAD_STEP
    assert [s["can_act"] for s in body["stages"]] == [True, True], (
        "the lead may act on their own step AND, skip-ahead (D-4), on level 1's")
    assert [s["can_act"] for s in _client(OPERATOR).get(
        "/kb/approval/chain").json()["stages"]] == [True, False]
    first = body["stages"][0]
    assert first["pending_total"] == len(seeded["faq_ids"])
    assert first["granularity"] == "per_question" and first["is_final"] is False
    assert set(body["granularities"]) == {"per_question", "per_document"}


def test_queue_rejects_an_unknown_stage_instead_of_answering_nothing(seeded):
    res = _client(OPERATOR).get("/kb/approval/queue?stage=khong-ton-tai")
    assert res.status_code == 409, res.text
    assert res.json()["detail"]["error"] == "STAGE_NOT_FOUND"


def test_queue_can_be_narrowed_to_one_document(seeded):
    other = _ingest(LEAVE_DOC.replace("12 ngày", "16 ngày"), doc_code="QĐ-2026-415")
    _run_gate(other)
    res = _client(OPERATOR).get(
        f"/kb/approval/queue?stage={AUTHOR_STEP}&document_id={seeded['document_id']}")
    assert res.status_code == 200, res.text
    assert sorted(r["id"] for r in res.json()["faq"]) == sorted(seeded["faq_ids"])
    assert res.json()["stage"]["can_act"] is True


def test_a_reader_role_is_refused_the_mutations(seeded):
    """Auth default DENY: ``kb.read`` alone cannot move content through the chain."""
    client = _client("finance.approver")
    res = client.post(f"/kb/approval/faq/{seeded['faq_ids'][0]}/approve",
                      json={"row_version": _rv(seeded['faq_ids'][0])})
    assert res.status_code == 403, res.text
    assert res.json()["detail"]["error"] == "FORBIDDEN_FAQ_EDIT"
    assert res.json()["detail"]["message_vi"]


def test_approving_a_row_outside_the_chain_is_a_409(seeded):
    faq_id = seeded["faq_ids"][0]
    _walk_chain(faq_id)
    res = _client(APPROVER).post(f"/kb/approval/faq/{faq_id}/approve",
                                 json={"row_version": _rv(faq_id)})
    assert res.status_code == 409, res.text
    assert res.json()["detail"]["error"] == "NOT_IN_CHAIN"


def test_approving_an_unknown_faq_is_a_404():
    res = _client(OPERATOR).post("/kb/approval/faq/999999/approve", json={"row_version": 1})
    assert res.status_code == 404, res.text
    assert res.json()["detail"]["error"] == "FAQ_NOT_FOUND"


# ── R-20 · the rights come from the SOURCE ──────────────────────────────────


def test_hr_roles_hold_the_kb_keys_in_code_not_only_in_a_patched_row():
    """R-20 red-when-removed: drop ``hr.*`` from ``permissions.py`` and this fails.

    The grant used to exist ONLY as a hand-edited ``rbac_permissions`` row on one
    cluster, so a fresh cluster denied the people who own HR content.
    """
    from services.api.permissions import PERMISSIONS

    for key in ("kb.admin", "kb.faq.edit"):
        roles = PERMISSIONS[key].default_roles
        assert {OPERATOR, LEAD, APPROVER} <= set(roles), key
    from services.runtime.migrations.kb_quality_wave2 import (
        HR_KB_PERMISSIONS, HR_KB_ROLES,
    )
    assert set(HR_KB_ROLES) == {OPERATOR, LEAD, APPROVER}
    assert set(HR_KB_PERMISSIONS) == {"kb.admin", "kb.faq.edit"}, (
        "the migration converges exactly the keys the code widened")


# ── R-12 / OQ-1(b) · ONE grant path, and the stage still decides the step ────
#
# OQ-1(b) kept RBAC as the ONLY way to open the verdict surface and DROPPED D-A1 (a
# stage-action gate that would have let any role named by an active stage give a
# verdict without holding ``kb.faq.edit``). These tests pin both halves of what that
# decision means, so re-introducing a bypass turns them red.


@pytest.fixture()
def _matrix():
    """Reset the RBAC store + its process-level cache around a matrix edit — a revoke
    that leaked would silently change which roles the OTHER tests can act as."""
    from services.runtime import rbac_permissions_store as rbac_store

    rbac_store.reset_store()
    yield rbac_store
    rbac_store.reset_store()


def test_the_matrix_and_not_only_the_code_default_grants_the_hr_roles(_matrix):
    """OQ-1(b) end to end: code default → seeded row → the resolver the live gate reads.

    R-20's test proves the SOURCE carries the grant; this proves a migrated database
    actually resolves it, which is the claim OQ-1(b) rests on when it refuses to open
    a second authorization surface.
    """
    granted = set(_matrix.get_roles("kb.faq.edit"))
    assert {OPERATOR, LEAD, APPROVER} <= granted
    from services.runtime.knowledge import approval_consistency as consistency

    assert set(consistency.granted_roles()) == granted, (
        "D-A2 must judge stages against the SAME resolver the gate uses")


def test_the_permission_opens_the_surface_and_the_stage_decides_the_step(seeded):
    """The two decisions stay separate and are reported with DIFFERENT codes.

    ``kb.faq.edit`` answers "may this person touch FAQ at all"; WHO decides at a step
    is the stage's ``role`` (data). An HR operator holds the permission, so stage 1 is
    theirs — and stage 2 is refused as ``FORBIDDEN_APPROVAL_STAGE``, not as a missing
    permission, because the matrix is not what denied them.
    """
    faq_id = seeded["faq_ids"][0]
    client = _client(OPERATOR)
    first = client.post(f"/kb/approval/faq/{faq_id}/approve", json={"row_version": _rv(faq_id)})
    assert first.status_code == 200, first.text
    assert _faq(faq_id)["status"] == faq_store.STATUS_CANDIDATE   # moved, not published

    second = client.post(f"/kb/approval/faq/{faq_id}/approve", json={"row_version": _rv(faq_id)})
    assert second.status_code == 403, second.text
    body = second.json()["detail"]
    assert body["error"] == "FORBIDDEN_APPROVAL_STAGE"
    assert body["required_role"] == LEAD_ROLE and body["stage_key"] == LEAD_STEP


def test_revoking_the_grant_closes_the_WHOLE_faq_surface(seeded, _matrix):
    """D-A1 is gone: a role the chain names but the matrix no longer grants gets 403 at
    the permission gate — on the verdict endpoints too, not just on authoring.

    Red if a stage-action bypass is re-introduced: the approve call would answer 200
    because ``hr.operator`` is still stage 1's role. The exit-gate pair "can act at
    stage 1 / cannot ``POST /kb/faq``" therefore holds under (b) exactly when the grant
    is revoked — which is the misconfiguration D-A2 reports.
    """
    faq_id = seeded["faq_ids"][0]
    keep = [r for r in _matrix.get_roles("kb.faq.edit") if r != OPERATOR]
    _matrix.set_roles("kb.faq.edit", keep, updated_by="test")
    client = _client(OPERATOR)

    created = client.post("/kb/faq", json={
        "question": "Nghỉ phép năm được bao nhiêu ngày?",
        "answer": "Nhân viên được nghỉ 12 ngày phép mỗi năm.",
        "source_document_id": seeded["document_id"]})
    assert created.status_code == 403, created.text
    assert created.json()["detail"]["error"] == "FORBIDDEN_FAQ_EDIT"

    verdict = client.post(f"/kb/approval/faq/{faq_id}/approve", json={"row_version": _rv(faq_id)})
    assert verdict.status_code == 403, verdict.text
    assert verdict.json()["detail"]["error"] == "FORBIDDEN_FAQ_EDIT", (
        "the stage's role must NOT open the verdict surface on its own (D-A1 dropped)")
    # the engine still names hr.operator as stage 1's decider — the matrix is what denied
    assert faq_approval.may_act(_chain()[0], [OPERATOR]) is True


def test_no_second_permission_key_gates_the_verdict():
    """R-12: "Không thêm permission key thứ hai". A second key would duplicate the
    stage's ``role`` in a place HR cannot edit and drift the day a role changes."""
    import inspect

    from services.api import routes_kb_approval
    from services.api._kb_faq_http import require_faq_edit
    from services.api.permissions import PERMISSIONS

    assert [k for k in PERMISSIONS if k.startswith("kb.faq.")] == ["kb.faq.edit"]
    verdicts = (routes_kb_approval.submit_faq, routes_kb_approval.approve_faq,
                routes_kb_approval.reject_faq, routes_kb_approval.approve_document)
    for endpoint in verdicts:
        dependency = inspect.signature(endpoint).parameters["p"].default.dependency
        assert dependency is require_faq_edit, endpoint.__name__


# ── R-26b · the backlog link ────────────────────────────────────────────────


def _unanswered(question: str = "Nghỉ phép năm được bao nhiêu ngày?") -> int:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_unanswered (tenant_id, question_redacted, reason, "
            "    stopped_at_tier) VALUES (%s, %s, %s, %s) RETURNING id",
            (TENANT, question, "no_document", "t2"))
        row_id = int(cur.fetchone()["id"])
        conn.commit()
    return row_id


def _resolved_at(unanswered_id: int):
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT resolved_at FROM kb_unanswered WHERE id = %s",
                    (int(unanswered_id),))
        return cur.fetchone()["resolved_at"]


def test_faq_from_an_unanswered_question_resolves_it_only_after_the_final_stage(seeded):
    """R-26b: a drafted answer answers nobody — the backlog closes on release."""
    backlog_id = _unanswered()
    res = _client(OPERATOR).post("/kb/faq", json={
        "question": "Nghỉ phép năm được bao nhiêu ngày?",
        "answer": "Nhân viên được nghỉ 12 ngày phép mỗi năm.",
        "source_document_id": seeded["document_id"],
        "source_unanswered_id": backlog_id,
    })
    assert res.status_code == 200, res.text
    faq_id = int(res.json()["id"])
    row = _faq(faq_id)
    assert row["status"] == faq_store.STATUS_CANDIDATE, (
        "a hand-written FAQ enters the chain like every other one")
    assert row["approval_stage_id"] == _chain()[1].id, (
        "entry-by-creator (D-4): level 1 already approved its own addition")
    assert row["source_unanswered_id"] == backlog_id
    assert _resolved_at(backlog_id) is None

    _advance_once(faq_id)
    assert _faq(faq_id)["status"] == faq_store.STATUS_PUBLISHED
    assert _resolved_at(backlog_id) is not None, "released ⇒ the backlog row is handled"


def test_an_unknown_unanswered_id_is_refused_at_creation(seeded):
    res = _client(OPERATOR).post("/kb/faq", json={
        "question": "Câu hỏi thử?",
        "answer": "Nhân viên được nghỉ 12 ngày phép mỗi năm.",
        "source_document_id": seeded["document_id"],
        "source_unanswered_id": 987654,
    })
    assert res.status_code == 422, res.text
    assert "câu chưa trả lời" in res.json()["detail"]["message_vi"].lower()


# ── R-23 · the durable FAQ↔section binding ──────────────────────────────────


def test_faq_survives_reingest(seeded):
    """R-23 red-when-removed: bind FAQ↔section by path again and this fails.

    ``kb_section.id`` is re-created by every ingest and ``section_path`` is the string
    R-5 rewrites; ``(source_document_id, section_ord)`` is what survives both.
    """
    from services.runtime.knowledge.doc_ingest import clear_partial, write_sections
    from services.runtime.knowledge.faq_gate import load_document
    from services.runtime.knowledge.structure import split_sections

    faq_id = seeded["faq_ids"][0]
    _walk_chain(faq_id)
    before = _faq(faq_id)
    assert before["status"] == faq_store.STATUS_PUBLISHED
    assert before["section_ord"] is not None, "the durable half must be stored"
    old_section_id = before["section_id"]

    with kb_connection() as conn:
        doc = load_document(conn, TENANT, seeded["document_id"])
        clear_partial(conn, seeded["document_id"])     # what a re-ingest does first
        conn.commit()
    orphan = _faq(faq_id)
    assert orphan["section_id"] is None, (
        "the FK is ON DELETE SET NULL — a re-ingest degrades the pointer, never raises")

    with kb_connection() as conn:
        write_sections(conn, seeded["document_id"], TENANT,
                       list(split_sections(doc["content"])))
        rebound = faq_store.rebind_sections(conn, TENANT, seeded["document_id"])
        conn.commit()
    assert rebound >= 1
    after = _faq(faq_id)
    assert after["section_id"] is not None and after["section_id"] != old_section_id, (
        "fresh BIGSERIAL id — proof the match was NOT by id")
    assert after["section_ord"] == before["section_ord"]
    assert after["status"] == faq_store.STATUS_PUBLISHED

    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS total FROM kb_faq WHERE tenant_id = %s "
            "  AND source_document_id = %s AND status = 'published' "
            "  AND section_id IS NULL", (TENANT, seeded["document_id"]))
        assert int(cur.fetchone()["total"]) == 0, "R-23 acceptance: 0 orphaned answers"
        assert faq_store.rebind_sections(conn, TENANT, seeded["document_id"]) == 0, (
            "idempotent: a second run changes nothing")
        conn.commit()
