"""Approving OCR must GENERATE FAQ, not merely reconcile them (R-18 / T-21).

The bug this file locks, reported by the BU and triaged as real against the code:

* ingest puts a scanned document in ``ocr_review``, so ``kb_derive_knowledge``
  skips it (``reason='ocr_review'`` — never propose from text nobody released);
* the OCR-approval handler only called ``faq_lifecycle.sync_for_document``, which
  RETRACTS and RESTORES rows that already exist and never generates any;
* nothing else ever re-ran derivation ⇒ a scanned document stayed at **zero FAQ
  forever**, while a text-layer document derived fine at ingest.

So the gap was in ORCHESTRATION, not in the derive activity or the publish gate, and
the fix is a missing edge: approval ⇒ background derive-only workflow.

Runs on REAL PostgreSQL (the autouse per-test clone of the migrated template), so
the fixtures go through the production writers — ``mark_ready`` applies the OCR gate
and ``faq_store.insert_faq`` writes the ``origin='generated'`` row the token guard
reads. Temporal is faked at the ONE seam production imports
(``routes_kb_ocr._get_temporal_client``), the same pattern as ``test_kb_routes`` /
``test_cross_domain_enterprise``: the assertion is on what gets DISPATCHED, because
running real derivation here would mean minutes of LLM calls per section.

Each test names what it is red against if the fix is reverted.
"""
from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services.api import routes_kb_ocr
from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.knowledge import doc_ingest, faq_store
from services.runtime.knowledge.ingest import KnowledgeIngestor

#: finance.lead → authoring group ⇒ holds ``kb.admin`` (same principals as
#: ``test_kb_ocr_review``, so the gate semantics are not re-invented here).
ADMIN = "finance.lead"
TENANT = "fptshop"
COLL = "policy"

SCAN_DOC = """Quy định QĐ-2026-311 về phụ cấp công tác.

Điều 3. Mức phụ cấp
Phụ cấp công tác trong nước là 200.000 đồng mỗi ngày.

Điều 4. Thời hạn thanh toán
Hồ sơ thanh toán nộp trong 10 ngày làm việc.
"""


class FakeTemporal:
    """Records ``start_workflow`` calls — the dispatch is what R-18 is about."""

    def __init__(self, *, raise_already_started: bool = False) -> None:
        self.started: list[dict] = []
        self.raise_already_started = raise_already_started

    async def start_workflow(self, name, payload, *, id, task_queue):  # noqa: A002
        if self.raise_already_started:
            from temporalio.exceptions import WorkflowAlreadyStartedError

            raise WorkflowAlreadyStartedError(id, name)
        self.started.append({"name": name, "payload": payload, "id": id,
                             "task_queue": task_queue})
        return SimpleNamespace(id=id)


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def temporal(monkeypatch):
    """Fake Temporal at the production seam. Returns the recorder."""
    fake = FakeTemporal()

    async def fake_client():
        return fake

    monkeypatch.setattr(routes_kb_ocr, "_get_temporal_client", fake_client)
    return fake


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _scope(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, NULL, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (TENANT, "FPTShop"))
        return int(cur.fetchone()["id"])


def _ingest_as_ocr(conn, *, doc_code: str = "QĐ-2026-311") -> int:
    """A scanned document waiting for review.

    Goes through ``mark_ready`` with the OCR provenance rather than a hand-written
    ``UPDATE … SET status='ocr_review'``: the premise of R-18 is that the ingest gate
    itself holds OCR text back, so the fixture must be produced by that gate.
    """
    result = KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name=COLL, markdown=SCAN_DOC, title="Phụ cấp công tác",
        doc_code=doc_code, scope_ids=[_scope(conn)], audience=[{"kind": "all"}])
    document_id = int(result["document_id"])
    status = doc_ingest.mark_ready(
        conn, document_id, provenance=doc_ingest.OCR_PROVENANCE)
    conn.commit()
    assert status == doc_ingest.OCR_REVIEW_STATUS, (
        "fixture premise broken: ingest no longer holds OCR text in review")
    return document_id


def _decide(client, document_id: int, decision: str, *, note: str = ""):
    return client.post(f"/kb/documents/{document_id}/ocr-review", headers=_hdr(ADMIN),
                       json={"decision": decision, "note": note})


def _status(conn, document_id: int) -> str:
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM kb_document WHERE id = %s", (document_id,))
        return str(cur.fetchone()["status"])


# ══════════════ R-18 headline: approval starts background derivation ══════════════


def test_approving_a_scanned_document_starts_background_derivation(client, temporal):
    """THE bug. Red before T-21: ``started`` stayed empty — approval reconciled an
    empty FAQ set and nothing ever derived, so the document kept zero FAQ forever."""
    from services.runtime.kb_derive_workflow import KB_DERIVE_WORKFLOW

    with kb_connection() as conn:
        document_id = _ingest_as_ocr(conn)

    assert _decide(client, document_id, "ready").status_code == 200
    assert len(temporal.started) == 1, (
        "approving released the text but no derivation was dispatched")
    started = temporal.started[0]
    assert started["name"] == KB_DERIVE_WORKFLOW
    # The RIGHT document and the RIGHT tenant — a derivation started for anything
    # else would silently leave this document empty while burning tokens elsewhere.
    assert started["payload"]["document_id"] == document_id
    assert started["payload"]["tenant_id"] == TENANT
    assert started["payload"]["actor"] == ADMIN
    assert started["task_queue"] == "agentos-default"
    assert str(document_id) in started["id"]
    with kb_connection() as conn:
        assert _status(conn, document_id) == "ready"


def test_derivation_is_a_background_workflow_not_an_inline_call(client, temporal,
                                                                monkeypatch):
    """The request must NOT run derivation itself: one blocking LLM call per section
    would hang (then time out) the approval. Red if the handler ever calls the
    activity or its proposer inline."""
    from services.runtime.knowledge import faq_gen

    def _explode(*a, **kw):  # pragma: no cover - must never run in a request
        raise AssertionError("derivation ran INLINE inside the HTTP request")

    monkeypatch.setattr(faq_gen, "propose_for_sections", _explode)
    with kb_connection() as conn:
        document_id = _ingest_as_ocr(conn)

    assert _decide(client, document_id, "ready").status_code == 200
    assert len(temporal.started) == 1


def test_it_starts_derive_only_never_a_re_ingest(client, temporal):
    """Re-ingesting would re-parse, re-chunk and re-embed text that is already
    stored, and re-apply supersede grounds the approval just applied. Red if the
    handler ever starts ``KbIngestWorkflow`` instead of the derive-only envelope."""
    from services.runtime.kb_derive_workflow import KB_DERIVE_WORKFLOW
    from services.runtime.kb_ingest_workflow import KB_INGEST_WORKFLOW

    with kb_connection() as conn:
        document_id = _ingest_as_ocr(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM kb_chunk WHERE document_id = %s",
                        (document_id,))
            chunks_before = int(cur.fetchone()["n"])
    assert chunks_before > 0, "fixture premise: the scan was already chunked"

    assert _decide(client, document_id, "ready").status_code == 200
    names = [s["name"] for s in temporal.started]
    assert names == [KB_DERIVE_WORKFLOW]
    assert KB_INGEST_WORKFLOW not in names
    # No payload key of the ingest contract leaked in (object_key / job_id): a
    # derive-only run must not carry re-ingest instructions.
    assert set(temporal.started[0]["payload"]) == {"tenant_id", "document_id", "actor"}


# ══════════════ the three cases that must NOT derive ══════════════


def test_archiving_keeps_todays_behaviour_and_derives_nothing(client, temporal):
    """``archived`` is a rejection: the text was never released, so reconciling
    (retract) stays the whole behaviour. Red if the trigger keys on "the call
    succeeded" instead of on ``decision='ready'``."""
    with kb_connection() as conn:
        document_id = _ingest_as_ocr(conn)

    assert _decide(client, document_id, "archived").status_code == 200
    assert temporal.started == []
    with kb_connection() as conn:
        assert _status(conn, document_id) == "archived"


def test_autogen_disabled_derives_nothing(client, temporal, monkeypatch):
    """``kb_faq_autogen_enabled`` is the ONE gate for LLM spend on derivation; a new
    caller must respect it. Red if the trigger ignores the flag — an operator who
    turned derivation off during an incident would still be billed."""
    monkeypatch.setenv("AGENTOS_KB_FAQ_AUTOGEN", "false")
    with kb_connection() as conn:
        document_id = _ingest_as_ocr(conn)

    assert _decide(client, document_id, "ready").status_code == 200
    assert temporal.started == []
    with kb_connection() as conn:
        assert _status(conn, document_id) == "ready", (
            "the flag must gate derivation only — never the approval itself")


def test_a_document_that_already_has_derived_faq_is_not_derived_again(client, temporal):
    """Idempotency at the DISPATCH tier (R-18). ``publish_derived`` already de-dupes
    by span, so a second run would not duplicate rows — it would simply pay for the
    same LLM calls twice. Red if the guard is removed."""
    with kb_connection() as conn:
        document_id = _ingest_as_ocr(conn)
        faq_store.insert_faq(
            conn, TENANT, question="Phụ cấp công tác trong nước là bao nhiêu?",
            answer="200.000 đồng mỗi ngày.",
            answer_spans=["Phụ cấp công tác trong nước là 200.000 đồng mỗi ngày."],
            document_id=document_id, origin="generated", status="candidate")
        conn.commit()

    assert _decide(client, document_id, "ready").status_code == 200
    assert temporal.started == []


def test_a_manual_faq_does_not_block_derivation(client, temporal):
    """The guard asks "has the MODEL run over this document", not "is there any FAQ":
    an admin who hand-wrote one FAQ must not lose derivation of the other sections.
    Red if the guard drops the ``origin='generated'`` predicate."""
    with kb_connection() as conn:
        document_id = _ingest_as_ocr(conn)
        faq_store.insert_faq(
            conn, TENANT, question="Hồ sơ thanh toán nộp trong bao lâu?",
            answer="Trong 10 ngày làm việc.",
            answer_spans=["Hồ sơ thanh toán nộp trong 10 ngày làm việc."],
            document_id=document_id, origin="manual", status="published")
        conn.commit()

    assert _decide(client, document_id, "ready").status_code == 200
    assert len(temporal.started) == 1


# ══════════════ degrade-to-resolvable: the approval always stands ══════════════


def test_missing_temporal_client_fails_loud_but_still_approves(client, monkeypatch,
                                                               caplog):
    """Governance beats convenience. The approval is journaled in ``kb_gate_log``, so
    a down queue must not report it as failed — but it must not be SILENT either
    (silence is the original bug). Red if the handler raises 503, or if it swallows
    the fault with no ERROR line for the operator."""
    async def no_client():
        return None

    monkeypatch.setattr(routes_kb_ocr, "_get_temporal_client", no_client)
    with kb_connection() as conn:
        document_id = _ingest_as_ocr(conn)

    with caplog.at_level(logging.ERROR, logger="agentos.api.routes_kb_ocr"):
        response = _decide(client, document_id, "ready")

    assert response.status_code == 200, "a queue outage must not undo an approval"
    with kb_connection() as conn:
        assert _status(conn, document_id) == "ready"
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) AS n FROM kb_gate_log WHERE tenant_id = %s "
                "  AND document_id = %s AND reason_code = 'ocr_review_approved'",
                (TENANT, document_id))
            assert int(cur.fetchone()["n"]) == 1, "the decision must still be journaled"
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert any(str(document_id) in m for m in errors), (
        f"no fail-loud ERROR naming document {document_id}: {errors}")


def test_a_dispatch_failure_also_leaves_the_approval_intact(client, monkeypatch,
                                                            caplog):
    """Same posture when the client EXISTS but refuses the start."""
    class Refusing:
        async def start_workflow(self, *a, **kw):
            raise RuntimeError("temporal frontend unreachable")

    async def refusing_client():
        return Refusing()

    monkeypatch.setattr(routes_kb_ocr, "_get_temporal_client", refusing_client)
    with kb_connection() as conn:
        document_id = _ingest_as_ocr(conn)

    with caplog.at_level(logging.ERROR, logger="agentos.api.routes_kb_ocr"):
        assert _decide(client, document_id, "ready").status_code == 200
    with kb_connection() as conn:
        assert _status(conn, document_id) == "ready"
    assert any(str(document_id) in r.getMessage()
               for r in caplog.records if r.levelno >= logging.ERROR)


def test_a_derivation_already_running_is_not_an_error(client, monkeypatch):
    """The workflow id is derived from the document, so Temporal itself rejects a
    second concurrent start — that rejection IS the idempotency guard (a
    double-clicked approval), not a fault to surface."""
    fake = FakeTemporal(raise_already_started=True)

    async def fake_client():
        return fake

    monkeypatch.setattr(routes_kb_ocr, "_get_temporal_client", fake_client)
    with kb_connection() as conn:
        document_id = _ingest_as_ocr(conn)

    assert _decide(client, document_id, "ready").status_code == 200
    with kb_connection() as conn:
        assert _status(conn, document_id) == "ready"


# ══════════════ the wiring cannot rot ══════════════


def test_the_workflow_reuses_the_one_derive_activity_and_its_budgets():
    """One activity, one gate: the derive-only envelope must not fork a second
    derivation path with its own name, timeout or retry policy."""
    from services.runtime import kb_derive_workflow as dwf
    from services.runtime.activities.kb_derive import KB_DERIVE_ACTIVITY
    from services.runtime.kb_ingest_workflow import (
        DERIVE_HEARTBEAT_TIMEOUT, DERIVE_RETRY, DERIVE_TIMEOUT)

    assert dwf.KB_DERIVE_ACTIVITY_NAME == KB_DERIVE_ACTIVITY
    assert dwf.DERIVE_TIMEOUT is DERIVE_TIMEOUT
    assert dwf.DERIVE_RETRY is DERIVE_RETRY
    assert dwf.DERIVE_HEARTBEAT_TIMEOUT is DERIVE_HEARTBEAT_TIMEOUT


def test_the_worker_registers_the_derive_workflow():
    """A workflow nobody serves would leave every approval's derivation queued
    forever — the zero-FAQ bug with extra steps. Same source-level pin as
    ``test_kb_routes`` uses for the ingest workflow (the import is function-local)."""
    from pathlib import Path

    from services.runtime.kb_derive_workflow import (
        KB_DERIVE_WORKFLOWS, KbDeriveKnowledgeWorkflow)

    assert KB_DERIVE_WORKFLOWS == [KbDeriveKnowledgeWorkflow]
    source = Path(__file__).resolve().parents[1].joinpath(
        "runtime", "worker.py").read_text(encoding="utf-8")
    assert "from .kb_derive_workflow import KB_DERIVE_WORKFLOWS" in source
    assert "*KB_DERIVE_WORKFLOWS" in source


def test_the_ocr_route_is_still_a_registered_status_writer():
    """R-18 ADDED derivation; it must not have displaced the lifecycle reconcile the
    invariant test pins (``sync_for_document`` for retract/restore)."""
    from services.runtime.knowledge.faq_lifecycle import STATUS_WRITER_MODULES

    assert STATUS_WRITER_MODULES["ocr_review"] == "services.api.routes_kb_ocr"
    import inspect

    source = inspect.getsource(routes_kb_ocr)
    assert "faq_lifecycle.sync_for_document" in source
