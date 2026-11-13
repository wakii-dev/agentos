"""R-13 — every answered turn records WHICH category and WHOSE department (PG lane).

Spec ``kb-harness-hardening`` R-13 (C2, the data floor under TD-0455): a KB turn
left no dimension to report on, so "which business areas are being asked about, by
which units" could not be answered at all. Two columns on the turn's assistant row
(``migrations/kb_harness_hardening``):

``category_id``
    the business category of the FIRST cited source document — ``kb_document.
    category_id``, read tenant-scoped. An FAQ cites its SOURCE document, so T1 and
    T2 fill it the same way; a refusal cites nothing ⇒ NULL (never a guess).
``department_codes``
    the asker's SSO codes off the verified principal — codes, never names; an empty
    list collapses to NULL so there is ONE representation of "unknown".

Derived by :func:`kb_turn_outcome.dimensions` and written through the single
``kb_message`` door (:func:`kb_answer_store.insert_message`) at the one ``done``
boundary (:func:`kb_answer_frames.emit_done`), so no tier can forget them.

Red when reverted: drop the ``category_id``/``department_codes`` kwargs from
``emit_done`` and ``test_an_answered_turn_records_the_cited_documents_category``
fails (both columns come back NULL).
"""
from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_answer, kb_rewrite
from services.runtime.ai import kb_answer_stages as stages
from services.runtime.ai import kb_turn_outcome as outcome
from services.runtime.ai.kb_answer import run_kb_turn
from services.runtime.ai.llm_service import LLMService
from services.runtime.knowledge.ingest import KnowledgeIngestor

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")
pytestmark = pytest.mark.skipif(
    not _PG_URL, reason="AGENTOPS_TEST_PG_URL not set — message-dimension tests skipped")

TENANT = "long_chau"
USER = "nv.longchau"
GROUPS = ["kb.readers"]
ROLES = ["finance.operator"]
DEPARTMENTS = ["LC.HR.OPS", "LC.HR"]
QUESTION = "nghỉ phép hằng năm được bao nhiêu ngày"
NO_EVIDENCE_QUESTION = "quy định về xe đưa rước nhân viên nhà máy"

LEAVE_DOC = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.
"""


class ScriptedComposerLLM:
    def __init__(self, text: str) -> None:
        self.text = text

    def install(self, monkeypatch) -> "ScriptedComposerLLM":
        outer = self

        def fake_complete_stream(self, **_kwargs):  # noqa: ANN001 — bound to LLMService
            return iter([
                {"type": "text", "text": outer.text},
                {"type": "final", "message": SimpleNamespace(content=[], stop_reason="end_turn"),
                 "mock": False, "model": "m", "usage": {}, "latency_ms": 1.0,
                 "cost_usd": 0.0, "text": outer.text, "stop_reason": "end_turn"},
            ])

        monkeypatch.setattr(LLMService, "complete_stream", fake_complete_stream)
        return self


class AllowGuard:
    def complete(self, *, feature: str, **_kwargs):  # noqa: ANN001 — mirrors LLMService
        return SimpleNamespace(text='{"label":"allow","category":"none"}',
                               model="gemma4:e4b", provider="openai_compat")


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


@pytest.fixture(autouse=True)
def _no_rewrite(monkeypatch):
    monkeypatch.setattr(
        stages, "rewrite_phase",
        lambda turn, **kwargs: kb_rewrite.Rewrite(
            question=turn.clean_question, outcome=kb_rewrite.OUTCOME_SKIPPED))


@pytest.fixture(autouse=True)
def _allow_guard(monkeypatch):
    from services.runtime.ai.guard import engine

    monkeypatch.setattr(engine, "_llm_service", lambda: AllowGuard())
    monkeypatch.setattr(engine, "_redis", lambda: None)


@pytest.fixture(autouse=True)
def _no_answer_cache(monkeypatch):
    from services.runtime.ai import answer_cache as ac

    monkeypatch.setattr(ac, "_redis", lambda: None)


# ── seeding ──────────────────────────────────────────────────────────────────
def _category(conn, *, slug="leave-policy", label="Chế độ nghỉ phép") -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_category (tenant_id, slug, label, owner_department_slug) "
            "VALUES (%s, %s, %s, 'hr') RETURNING id",  # R-25: department required
            (TENANT, slug, label))
        category_id = int(cur.fetchone()["id"])
    conn.commit()
    return category_id


def _scope(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label, aliases, "
            "source_department_codes) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (TENANT, None, f"{TENANT}·all", [], []))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


@pytest.fixture
def world(pg_conn):
    """The leave policy, filed under a category — the shape R-13 reports on."""
    category_id = _category(pg_conn)
    doc = KnowledgeIngestor(pg_conn, TENANT).ingest_document(
        collection_name="policy", markdown=LEAVE_DOC, title="Nghỉ phép",
        scope_ids=[_scope(pg_conn)], audience=[{"kind": "all"}],
        doc_code="QĐ-2026-015", owner_contact="nhansu@example.com")
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET category_id = %s WHERE id = %s",
                    (category_id, doc["document_id"]))
        cur.execute("SELECT id FROM kb_chunk WHERE document_id = %s AND text LIKE %s "
                    "ORDER BY ord", (doc["document_id"], "%12 ngày%"))
        chunk = int(cur.fetchall()[0]["id"])
    pg_conn.commit()
    return SimpleNamespace(category_id=category_id, chunk=chunk,
                           document_id=int(doc["document_id"]))


def _conversation(conn) -> str:
    from services.runtime.ai import kb_answer_store as store

    return store.create_conversation(conn, TENANT, USER, title="")


def _turn(conn, question, *, departments=DEPARTMENTS, conversation_id=None) -> list[dict]:
    return list(run_kb_turn(
        conn, tenant_id=TENANT, user_sub=USER,
        conversation_id=conversation_id or _conversation(conn),
        question=question, groups=list(GROUPS), roles=list(ROLES),
        department_codes=list(departments)))


def _done(events: list[dict]) -> dict:
    return next(e["data"] for e in events if e["event"] == "done")


def _row(conn, message_id: str) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT role, verdict, category_id, department_codes "
                    "FROM kb_message WHERE id = %s", (message_id,))
        return dict(cur.fetchone())


# ── the two dimensions, on a real turn ───────────────────────────────────────
def test_an_answered_turn_records_the_cited_documents_category(
    pg_conn, world, monkeypatch,
):
    """T2: the answer cites the leave policy, so the row carries that document's
    category and the asker's department codes."""
    ScriptedComposerLLM(
        f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{world.chunk}].").install(monkeypatch)

    done = _done(_turn(pg_conn, QUESTION))

    assert done["verdict"] == "answered" and done["tier"] == kb_answer.TIER_COMPOSER
    assert [c["document_id"] for c in done["citations"]] == [world.document_id]
    assert _row(pg_conn, done["message_id"]) == {
        "role": "assistant", "verdict": "answered",
        "category_id": world.category_id, "department_codes": DEPARTMENTS}


def test_a_refusal_leaves_the_category_null_but_keeps_the_department(
    pg_conn, world, monkeypatch,
):
    """A turn we could not answer has NO category — the dimension is unknown, not
    guessed — while the asking unit is still known, which is what makes "which units
    are we failing" countable."""
    ScriptedComposerLLM(f"[c:{world.chunk}]").install(monkeypatch)

    done = _done(_turn(pg_conn, NO_EVIDENCE_QUESTION))

    assert done["verdict"] in ("abstained", "needs_clarify")
    row = _row(pg_conn, done["message_id"])
    assert row["category_id"] is None
    assert row["department_codes"] == DEPARTMENTS


def test_an_unknown_department_is_null_not_an_empty_array(pg_conn, world, monkeypatch):
    """ONE representation of "unknown": ``{}`` would be a second one, and every
    ``department_codes IS NOT NULL`` count would then include turns that know
    nothing (``kb_message_department_codes_chk`` forbids it outright)."""
    ScriptedComposerLLM(
        f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{world.chunk}].").install(monkeypatch)

    done = _done(_turn(pg_conn, QUESTION, departments=[]))

    assert done["verdict"] == "answered"
    assert _row(pg_conn, done["message_id"])["department_codes"] is None


def test_a_document_with_no_category_leaves_the_dimension_null(
    pg_conn, world, monkeypatch,
):
    """Not every document is filed yet; an unfiled one is simply unknown."""
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET category_id = NULL WHERE id = %s",
                    (world.document_id,))
    pg_conn.commit()
    ScriptedComposerLLM(
        f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{world.chunk}].").install(monkeypatch)

    done = _done(_turn(pg_conn, QUESTION))

    assert done["verdict"] == "answered"
    assert _row(pg_conn, done["message_id"])["category_id"] is None


def test_the_user_row_is_untouched(pg_conn, world, monkeypatch):
    """The dimensions belong to the ANSWER (they describe what was cited), so only
    the assistant row carries them — the user row keeps its R-6 outcome columns."""
    ScriptedComposerLLM(
        f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{world.chunk}].").install(monkeypatch)
    conversation_id = _conversation(pg_conn)

    _turn(pg_conn, QUESTION, conversation_id=conversation_id)

    with pg_conn.cursor() as cur:
        cur.execute("SELECT category_id, department_codes, outcome FROM kb_message "
                    "WHERE conversation_id = %s AND role = 'user'", (conversation_id,))
        row = dict(cur.fetchone())
    assert row == {"category_id": None, "department_codes": None, "outcome": "answered"}


# ── the derivation, in isolation ─────────────────────────────────────────────
class TestDimensions:
    def test_the_first_citation_wins(self, pg_conn, world):
        """Deterministic by the frame's own citation order — the passage the answer
        leads with."""
        turn = SimpleNamespace(conn=pg_conn, tenant_id=TENANT, turn_id="kbt_x",
                               department_codes=tuple(DEPARTMENTS))
        category_id, codes = outcome.dimensions(turn, [
            {"document_id": world.document_id}, {"document_id": 999999},
        ])
        assert (category_id, codes) == (world.category_id, tuple(DEPARTMENTS))

    def test_a_citation_without_a_document_is_skipped(self, pg_conn, world):
        turn = SimpleNamespace(conn=pg_conn, tenant_id=TENANT, turn_id="kbt_x",
                               department_codes=())
        assert outcome.dimensions(turn, [{"chunk_id": 1}, {"document_id": None},
                                         {"document_id": world.document_id}]) \
            == (world.category_id, ())

    def test_no_citations_means_no_category(self, pg_conn):
        turn = SimpleNamespace(conn=pg_conn, tenant_id=TENANT, turn_id="kbt_x",
                               department_codes=("LC.HR",))
        assert outcome.dimensions(turn, []) == (None, ("LC.HR",))
        assert outcome.dimensions(turn, None) == (None, ("LC.HR",))

    def test_another_tenants_document_reads_nothing(self, pg_conn, world):
        """Tenant-scoped through ``kb_collection``: a forged document id cannot read
        another tenant's category."""
        turn = SimpleNamespace(conn=pg_conn, tenant_id="fptshop", turn_id="kbt_x",
                               department_codes=())
        assert outcome.dimensions(turn, [{"document_id": world.document_id}]) \
            == (None, ())

    def test_a_broken_read_does_not_cost_the_answer(self, world):
        """The answer has already been delivered when the row is written, so a failed
        dimension read leaves the dimension unknown instead of raising."""
        class BoomConn:
            def cursor(self):
                raise RuntimeError("connection is closed")

        turn = SimpleNamespace(conn=BoomConn(), tenant_id=TENANT, turn_id="kbt_x",
                               department_codes=("LC.HR",))
        assert outcome.dimensions(turn, [{"document_id": world.document_id}]) \
            == (None, ("LC.HR",))

    def test_the_frame_boundary_is_the_only_writer(self):
        """Pins the wiring: the dimensions are derived at ``emit_done`` and passed to
        the ONE ``kb_message`` door, so a new tier gets them for free."""
        import inspect

        from services.runtime.ai import kb_answer_frames as frames

        source = inspect.getsource(frames.emit_done)
        assert "outcome_mod.dimensions(turn, data[\"citations\"])" in source
        assert "category_id=category_id, department_codes=codes," in source
