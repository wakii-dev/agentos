"""R-2 — the answer cache is for INDEPENDENT turns only (PG lane).

Spec ``kb-harness-hardening`` R-2 / G2 (TD-0453, HR feedback #16). The cache key is
``(tenant, normalised standalone question, scope)`` — it carries no conversation
anchor (``answer_cache.lookup_key``). So turn 3 of the #16 chain:

1. "mức hỗ trợ xăng xe khi điều động luân chuyển" → answered from the TRANSFER policy
2. "ai được hưởng chính sách hỗ trợ xăng xe này"   → answered from the same document
3. "là chỉ nhân viên cửa hàng thôi hay cả khối văn phòng"

was served from a cache entry some OTHER thread had written for the same words
under a different subject (observed: the commuting-allowance policy). Verbatim, with
citations, at verdict ``answered`` — silent-wrong at the worst place, because the
employee cannot see that the subject changed under them.

OQ-1 (B, 2026-10-17): a follow-up carrying a topic anchor neither READS nor WRITES
the cache. ONE function decides it (:func:`kb_answer_cache.cache_eligible`), used by
both sides, so the read and the write-back can never disagree.

Red when reverted: make ``cache_eligible`` ignore the anchor (return
``section_id is None and not mock``) and ``test_turn_three_is_not_served_from_a_warm
_cache`` fails — turn 3 comes back as ``T2_cache`` with the other thread's answer.

Doubles: FakeRedis at ``answer_cache._redis`` (the ONE cache seam), a scripted
composer, an allow-guard. Real ``pg_conn`` clone, mock embeddings.
"""
from __future__ import annotations

import os
import threading
from types import SimpleNamespace

import pytest

from services.runtime.ai import answer_cache as ac
from services.runtime.ai import kb_answer, kb_rewrite
from services.runtime.ai import kb_answer_cache as ac_wire
from services.runtime.ai import kb_answer_stages as stages
from services.runtime.ai.kb_answer import run_kb_turn
from services.runtime.ai.llm_service import LLMService
from services.runtime.knowledge.ingest import KnowledgeIngestor

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")
pytestmark = pytest.mark.skipif(
    not _PG_URL, reason="AGENTOPS_TEST_PG_URL not set — follow-up cache PG tests skipped")

TENANT = "long_chau"
USER = "nv.longchau"
GROUPS = ["kb.readers"]
ROLES = ["finance.operator"]

#: The #16 pair: two support policies that share almost every word and differ only
#: in the CASE they cover — which is why retrieval alone cannot tell them apart.
TRANSFER_DOC = """Quyết định QĐ-2026-311 hỗ trợ xăng xe khi điều động luân chuyển.

Điều 3. Mức hỗ trợ xăng xe khi điều động luân chuyển
Nhân viên được điều động luân chuyển được hỗ trợ xăng xe 1.200.000 đồng mỗi tháng.

Điều 4. Đối tượng được hưởng hỗ trợ xăng xe luân chuyển
Chính sách hỗ trợ xăng xe luân chuyển áp dụng cho nhân viên cửa hàng và nhân viên khối văn phòng.
"""

COMMUTE_DOC = """Quyết định QĐ-2026-450 hỗ trợ phương tiện đi làm hằng ngày.

Điều 2. Mức hỗ trợ phương tiện đi làm hằng ngày
Nhân viên được hỗ trợ phương tiện đi làm 300.000 đồng mỗi tháng.

Điều 3. Đối tượng được hưởng hỗ trợ phương tiện đi làm
Chính sách hỗ trợ phương tiện đi làm chỉ áp dụng cho nhân viên cửa hàng làm việc theo ca.
"""

Q1 = "mức hỗ trợ xăng xe khi điều động luân chuyển là bao nhiêu"
Q2 = "ai được hưởng chính sách hỗ trợ xăng xe này"
Q3 = "là chỉ nhân viên cửa hàng thôi hay cả khối văn phòng"
INDEPENDENT_Q = "mức hỗ trợ phương tiện đi làm hằng ngày là bao nhiêu"


# ── FakeRedis (get/setex/set-NX/delete/set-ops/incr/expire subset) ────────────
class FakeRedis:
    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.sets: dict[str, set[str]] = {}
        self._lock = threading.RLock()

    def get(self, name):
        with self._lock:
            return self.kv.get(name)

    def setex(self, name, _ttl, value):
        with self._lock:
            self.kv[name] = value
        return True

    def set(self, name, value, nx=False, ex=None):  # noqa: A003 — redis API name
        with self._lock:
            if nx and name in self.kv:
                return None
            self.kv[name] = value
            return True

    def incr(self, name):
        with self._lock:
            self.kv[name] = str(int(self.kv.get(name, "0")) + 1)
            return int(self.kv[name])

    def delete(self, *names):
        with self._lock:
            n = 0
            for name in names:
                n += 1 if self.kv.pop(name, None) is not None else 0
                n += 1 if self.sets.pop(name, None) is not None else 0
            return n

    def sadd(self, name, *members):
        with self._lock:
            s = self.sets.setdefault(name, set())
            before = len(s)
            s.update(members)
            return len(s) - before

    def smembers(self, name):
        with self._lock:
            return set(self.sets.get(name, set()))

    def srem(self, name, *members):
        with self._lock:
            s = self.sets.get(name) or set()
            n = 0
            for m in members:
                if m in s:
                    s.discard(m)
                    n += 1
            return n

    def scard(self, name):
        with self._lock:
            return len(self.sets.get(name, set()))

    def spop(self, name, count=1):
        with self._lock:
            s = self.sets.get(name)
            return [s.pop() for _ in range(min(int(count), len(s) if s else 0))]

    def expire(self, _name, _ttl):
        return True


@pytest.fixture
def fake(monkeypatch):
    r = FakeRedis()
    monkeypatch.setattr(ac, "_redis", lambda: r)
    return r


class ScriptedComposerLLM:
    """``LLMService.complete_stream`` double: one scripted answer per call, counted."""

    def __init__(self, texts: list[str]) -> None:
        self.texts = list(texts)
        self.calls: list[dict] = []

    def install(self, monkeypatch) -> "ScriptedComposerLLM":
        outer = self

        def fake_complete_stream(self, **kwargs):  # noqa: ANN001 — bound to LLMService
            outer.calls.append(kwargs)
            text = outer.texts[min(len(outer.calls) - 1, len(outer.texts) - 1)]
            return iter([
                {"type": "text", "text": text},
                {"type": "final", "message": SimpleNamespace(content=[], stop_reason="end_turn"),
                 "mock": False, "model": "m", "usage": {}, "latency_ms": 1.0,
                 "cost_usd": 0.0, "text": text, "stop_reason": "end_turn"},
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
    """R-29 rewrite OFF — a second model call, and R-2 must hold with it off (the
    retrieval bench runs it off too, ``kb_followup_topic`` module docstring)."""
    monkeypatch.setattr(
        stages, "rewrite_phase",
        lambda turn, **kwargs: kb_rewrite.Rewrite(
            question=turn.clean_question, outcome=kb_rewrite.OUTCOME_SKIPPED))


@pytest.fixture(autouse=True)
def _allow_guard(monkeypatch):
    from services.runtime.ai.guard import engine

    guard = AllowGuard()
    monkeypatch.setattr(engine, "_llm_service", lambda: guard)
    monkeypatch.setattr(engine, "_redis", lambda: None)
    return guard


# ── seeding ──────────────────────────────────────────────────────────────────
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


def _ingest(conn, markdown, *, title, scope_ids, doc_code) -> dict:
    return KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name="policy", markdown=markdown, title=title,
        scope_ids=scope_ids, audience=[{"kind": "all"}], doc_code=doc_code,
        owner_contact="nhansu@example.com")


def _chunk_with(conn, document_id: int, needle: str) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_chunk WHERE document_id=%s AND text LIKE %s "
                    "ORDER BY ord", (document_id, f"%{needle}%"))
        rows = cur.fetchall()
    assert rows, f"no chunk of document {document_id} contains {needle!r}"
    return int(rows[0]["id"])


def _conversation(conn) -> str:
    from services.runtime.ai import kb_answer_store as store

    return store.create_conversation(conn, TENANT, USER, title="")


def _turn(conn, question, *, conversation_id) -> list[dict]:
    return list(run_kb_turn(
        conn, tenant_id=TENANT, user_sub=USER, conversation_id=conversation_id,
        question=question, groups=list(GROUPS), roles=list(ROLES)))


def _done(events: list[dict]) -> dict:
    return next(e["data"] for e in events if e["event"] == "done")


@pytest.fixture
def world(pg_conn):
    """Both #16 policies ingested; returns the two documents + their key chunks."""
    scope_id = _scope(pg_conn)
    transfer = _ingest(pg_conn, TRANSFER_DOC, title="Hỗ trợ xăng xe luân chuyển",
                       scope_ids=[scope_id], doc_code="QĐ-2026-311")
    commute = _ingest(pg_conn, COMMUTE_DOC, title="Hỗ trợ phương tiện đi làm",
                      scope_ids=[scope_id], doc_code="QĐ-2026-450")
    return SimpleNamespace(
        transfer_doc=int(transfer["document_id"]),
        commute_doc=int(commute["document_id"]),
        transfer_who=_chunk_with(pg_conn, transfer["document_id"], "Đối tượng"),
        transfer_amount=_chunk_with(pg_conn, transfer["document_id"], "1.200.000"),
        commute_who=_chunk_with(pg_conn, commute["document_id"], "theo ca"),
        commute_amount=_chunk_with(pg_conn, commute["document_id"], "300.000"),
    )


def _warm_the_cache_for(conn, question: str, *, chunk_id: int, document_id: int,
                        body: str) -> None:
    """Pretend ANOTHER thread already asked ``question`` as a standalone question and
    had it answered from ``document_id`` — i.e. exactly the entry that made #16 wrong.

    Written through the real :func:`answer_cache.put`, so the entry carries real chunk
    versions and passes the freshness + ACL re-checks on read (otherwise the test
    would pass for the wrong reason)."""
    answer = ac.CachedAnswer(
        body=body, verdict="answered", tier=kb_answer.TIER_COMPOSER,
        scope=None,
        citations=({"chunk_id": chunk_id, "document_id": document_id,
                    "title": "Hỗ trợ phương tiện đi làm", "section_path": "Điều 3",
                    "page_from": None, "effective_from": None},),
        contact="nhansu@example.com",
    )
    assert ac.put(conn, tenant_id=TENANT, question=question, scope_id=None,
                  answer=answer, verified_and_guarded=True,
                  cited_chunk_ids=[chunk_id]) is True, "cache warm-up failed"


# ── THE regression: the #16 three-turn chain with a warm cache ───────────────
def test_turn_three_is_not_served_from_a_warm_cache(pg_conn, fake, world, monkeypatch):
    """#16 end to end. Turns 1–2 establish the TRANSFER policy as the thread's
    subject; the cache already holds an answer for turn 3's words that belongs to the
    COMMUTE policy. Turn 3 must compose on the thread's own evidence, not replay it.
    """
    llm = ScriptedComposerLLM([
        f"Nhân viên được điều động luân chuyển được hỗ trợ xăng xe 1.200.000 đồng "
        f"mỗi tháng [c:{world.transfer_amount}].",
        f"Chính sách hỗ trợ xăng xe luân chuyển áp dụng cho nhân viên cửa hàng và "
        f"nhân viên khối văn phòng [c:{world.transfer_who}].",
        f"Chính sách hỗ trợ xăng xe luân chuyển áp dụng cho nhân viên cửa hàng và "
        f"nhân viên khối văn phòng [c:{world.transfer_who}].",
    ]).install(monkeypatch)
    _warm_the_cache_for(
        pg_conn, Q3, chunk_id=world.commute_who, document_id=world.commute_doc,
        body="Chính sách hỗ trợ phương tiện đi làm chỉ áp dụng cho nhân viên "
             "cửa hàng làm việc theo ca.")
    # The warm entry is genuinely servable — proven by asking for it directly.
    assert ac.get(pg_conn, tenant_id=TENANT, question=Q3, scope_id=None,
                  groups=GROUPS, roles=ROLES) is not None

    thread = _conversation(pg_conn)
    first = _done(_turn(pg_conn, Q1, conversation_id=thread))
    assert first["verdict"] == "answered" and first["tier"] == kb_answer.TIER_COMPOSER
    second = _done(_turn(pg_conn, Q2, conversation_id=thread))
    assert second["verdict"] == "answered", "turn 2 must settle the thread's subject"
    assert [c["document_id"] for c in second["citations"]] == [world.transfer_doc]

    third = _done(_turn(pg_conn, Q3, conversation_id=thread))

    # NOT replayed: a real composer call, and the thread's own document.
    assert third["tier"] == kb_answer.TIER_COMPOSER, "turn 3 was served from the cache"
    assert third["tier"] != kb_answer.TIER_CACHE
    assert len(llm.calls) == 3, "turn 3 must reach the composer"
    assert [c["document_id"] for c in third["citations"]] == [world.transfer_doc]
    assert "300.000" not in third["reply"], "the look-alike policy's figure leaked"
    assert "nhân viên cửa hàng và nhân viên khối văn phòng" in third["reply"]
    assert "theo ca" not in third["reply"]


def test_an_anchored_follow_up_does_not_feed_the_cache_either(
    pg_conn, fake, world, monkeypatch,
):
    """The WRITE side of the same decision: a follow-up's answer is only correct
    inside its thread, so caching it would hand the same wrong answer to the next
    asker (the defect, in the other direction). ONE function decides both sides."""
    llm = ScriptedComposerLLM([
        f"Nhân viên được điều động luân chuyển được hỗ trợ xăng xe 1.200.000 đồng "
        f"mỗi tháng [c:{world.transfer_amount}].",
        f"Chính sách hỗ trợ xăng xe luân chuyển áp dụng cho nhân viên cửa hàng và "
        f"nhân viên khối văn phòng [c:{world.transfer_who}].",
    ]).install(monkeypatch)
    thread = _conversation(pg_conn)
    assert _done(_turn(pg_conn, Q1, conversation_id=thread))["verdict"] == "answered"
    key_before = set(fake.kv)

    follow_up = _done(_turn(pg_conn, Q2, conversation_id=thread))
    assert follow_up["verdict"] == "answered" and len(llm.calls) == 2

    new_keys = [k for k in set(fake.kv) - key_before if ":lk:" in k]
    assert not new_keys, f"an anchored follow-up wrote cache entries: {new_keys}"
    assert ac.get(pg_conn, tenant_id=TENANT, question=Q2, scope_id=None,
                  groups=GROUPS, roles=ROLES) is None


def test_an_independent_repeat_is_still_served_from_the_cache(
    pg_conn, fake, world, monkeypatch,
):
    """R-2's other half — the cache must keep working. The SAME question asked as the
    first turn of two different threads: the second one replays, with no composer
    call (the acceptance criterion "câu độc lập lặp lại vẫn ra T2_cache")."""
    llm = ScriptedComposerLLM([
        f"Nhân viên được hỗ trợ phương tiện đi làm 300.000 đồng mỗi tháng "
        f"[c:{world.commute_amount}].",
    ]).install(monkeypatch)

    first = _done(_turn(pg_conn, INDEPENDENT_Q, conversation_id=_conversation(pg_conn)))
    assert first["tier"] == kb_answer.TIER_COMPOSER and first["verdict"] == "answered"
    assert len(llm.calls) == 1

    second = _done(_turn(pg_conn, INDEPENDENT_Q, conversation_id=_conversation(pg_conn)))

    assert second["tier"] == kb_answer.TIER_CACHE == "T2_cache"
    assert second["verdict"] == "answered"
    assert len(llm.calls) == 1, "the cached turn must not call the composer"


# ── the decision function itself ─────────────────────────────────────────────
class TestEligibility:
    """``cache_eligible`` is the ONE place the rule lives — unit-level, no PG."""

    @staticmethod
    def _turn(anchor):
        return SimpleNamespace(turn_id="kbt_x", conn=None, tenant_id=TENANT,
                               _anchor=anchor)

    def test_an_independent_turn_is_eligible(self, monkeypatch):
        from services.runtime.ai import kb_followup_topic as followup

        monkeypatch.setattr(followup, "anchor", lambda turn: None)
        assert ac_wire.cache_eligible(self._turn(None), section_id=None, mock=False)

    def test_a_turn_with_a_topic_anchor_is_not(self, monkeypatch):
        from services.runtime.ai import kb_followup_topic as followup

        monkeypatch.setattr(
            followup, "anchor",
            lambda turn: followup.Anchor(frozenset({7}), "chính sách xăng xe"))
        assert not ac_wire.cache_eligible(self._turn(None), section_id=None, mock=False)

    def test_a_section_pinned_or_mock_turn_is_not(self, monkeypatch):
        from services.runtime.ai import kb_followup_topic as followup

        monkeypatch.setattr(followup, "anchor", lambda turn: None)
        assert not ac_wire.cache_eligible(self._turn(None), section_id=5, mock=False)
        assert not ac_wire.cache_eligible(self._turn(None), section_id=None, mock=True)

    def test_the_cascade_asks_this_function_and_nothing_else(self):
        """Pins the wiring: both the read gate and the write-back flag come from the
        one decision, so they cannot drift (``cache_eligible`` is passed into
        ``compose`` → ``cache_write``)."""
        import inspect

        source = inspect.getsource(kb_answer._turn_body)
        assert "cache_mod.cache_eligible(turn, section_id=section_id, mock=mock)" in source
        assert "cache_eligible=cache_eligible" in source
        assert "section_id is None and not mock" not in source
