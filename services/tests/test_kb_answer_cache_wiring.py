"""T-1/T-3/T-5/T-7 — the verified-answer cache WIRED into the KB cascade (spec
``llm-cache-and-serving`` R-1/R-2/R-3/R-5/R-7/R-14). PG lane.

Doubles three model/infra seams, so there is NO Redis server, NO GPU and NO model:

* **Redis** at ``answer_cache._redis`` — a tiny in-proc :class:`FakeRedis` (the ONE
  seam the wiring uses for get/put/evict, singleflight coordination AND the promote
  counter), the same double pattern ``test_answer_cache`` uses;
* **composer** at ``LLMService.complete_stream`` — a :class:`ScriptedComposerLLM`
  that COUNTS calls, so "served from cache" is proven by *zero new composer calls*;
* **guard** at ``guard.engine._llm_service`` — an allow double, so the output guard
  passes and an answered turn is actually cached (R-1 only caches a guarded answer).

Runs on the shared ``pg_conn`` fidelity lane (fully-migrated clone, mock embeddings
deterministic per text). The cascade's own correctness (verifier, scope, citations)
is covered by ``test_kb_answer_cascade``; this file covers only the cache wiring.
"""
from __future__ import annotations

import os
import threading
import time
from types import SimpleNamespace

import pytest

from services.runtime.ai import answer_cache as ac
from services.runtime import redis_keys as rk
from services.runtime.ai import kb_answer
from services.runtime.ai import kb_answer_cache as ac_wire
from services.runtime.ai import kb_answer_stages
from services.runtime.ai import kb_persona as persona
from services.runtime.ai import kb_rewrite
from services.runtime.ai import kb_tone
from services.runtime.ai.kb_answer import run_kb_turn
from services.runtime.ai.llm_service import LLMService
from services.runtime.knowledge.ingest import KnowledgeIngestor

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")
pytestmark = pytest.mark.skipif(
    not _PG_URL, reason="AGENTOPS_TEST_PG_URL not set — cache-wiring PG tests skipped")

TENANT = "long_chau"
USER = "nv.longchau"
GROUPS = ["kb.readers"]
ROLES = ["finance.operator"]

LEAVE_DOC = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.
"""

HR_DOC = """Quy định QĐ-2026-700 nghỉ phép khối Nhân sự.

Điều 2. Nghỉ phép hằng năm
Nhân viên khối Nhân sự được nghỉ 15 ngày phép mỗi năm.
"""

QUESTION = "nghỉ phép hằng năm được bao nhiêu ngày"
#: A DIFFERENT question (so it keys a different cache entry) that the same document
#: answers — used to give a conversation an answer of its OWN before it hits the
#: cache, which is what makes the "already greeted" half of G1 testable.
OTHER_QUESTION = "nhân viên được nghỉ phép bao nhiêu ngày một năm"


# ── FakeRedis (thread-safe: SET-NX + INCR must be atomic for the singleflight test) ──
class FakeRedis:
    """decode_responses=True semantics. Supports the get/setex/set-NX/delete/set-ops/
    incr/expire subset used by answer_cache + singleflight + the promote counter."""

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
            s = self.sets.get(name)
            if not s:
                return 0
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
            popped = []
            for _ in range(min(int(count), len(s) if s else 0)):
                popped.append(s.pop())
            return popped

    def expire(self, _name, _ttl):
        return True


@pytest.fixture
def fake(monkeypatch):
    r = FakeRedis()
    monkeypatch.setattr(ac, "_redis", lambda: r)   # the ONE seam the wiring uses
    return r


# ── doubles ──────────────────────────────────────────────────────────────────
class ScriptedComposerLLM:
    """Scripted ``LLMService.complete_stream`` that COUNTS calls (reused seam)."""

    def __init__(self, texts: list[str]) -> None:
        self.texts = list(texts)
        self.calls: list[dict] = []

    def install(self, monkeypatch) -> "ScriptedComposerLLM":
        outer = self

        def fake_complete_stream(self, **kwargs):  # noqa: ANN001 — bound to LLMService
            outer.calls.append(kwargs)
            idx = min(len(outer.calls) - 1, len(outer.texts) - 1)
            text = outer.texts[idx]
            return iter([
                {"type": "text", "text": text},
                {"type": "final", "message": SimpleNamespace(content=[], stop_reason="end_turn"),
                 "mock": False, "model": "m", "usage": {}, "latency_ms": 1.0,
                 "cost_usd": 0.0, "text": text, "stop_reason": "end_turn"},
            ])

        monkeypatch.setattr(LLMService, "complete_stream", fake_complete_stream)
        return self


class AllowGuard:
    """Guard-model double that allows both directions, so an answered turn passes
    the output guard and is cached (R-1)."""

    def complete(self, *, feature: str, **_kwargs):  # noqa: ANN001 — mirrors LLMService.complete
        return SimpleNamespace(text='{"label":"allow","category":"none"}',
                               model="gemma4:e4b", provider="openai_compat")


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    """Force the real (non-mock) path so the cache + guard actually run."""
    monkeypatch.delenv("LLM_MOCK", raising=False)


@pytest.fixture(autouse=True)
def _no_rewrite(monkeypatch):
    """R-29 rewrite OFF (a second model call) — not under test here."""
    monkeypatch.setattr(
        kb_answer_stages, "rewrite_phase",
        lambda turn, **kwargs: kb_rewrite.Rewrite(
            question=turn.clean_question, outcome=kb_rewrite.OUTCOME_SKIPPED))


@pytest.fixture(autouse=True)
def _allow_guard(monkeypatch):
    """Allow both guard directions, no guard Redis (so the output guard passes)."""
    from services.runtime.ai.guard import engine

    guard = AllowGuard()
    monkeypatch.setattr(engine, "_llm_service", lambda: guard)
    monkeypatch.setattr(engine, "_redis", lambda: None)
    return guard


# ── seeding helpers ──────────────────────────────────────────────────────────
def _scope(conn, tenant=TENANT) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label, aliases, "
            "source_department_codes) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (tenant, None, f"{tenant}·all", [], []))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, markdown, *, title, scope_ids, doc_code, audience=None) -> dict:
    return KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name="policy", markdown=markdown, title=title,
        scope_ids=scope_ids, audience=audience or [{"kind": "all"}], doc_code=doc_code,
        owner_contact="nhansu@example.com")


def _chunk_with(conn, document_id: int, needle: str) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM kb_chunk WHERE document_id=%s AND text LIKE %s ORDER BY ord",
            (document_id, f"%{needle}%"))
        rows = cur.fetchall()
    assert rows, f"no chunk of document {document_id} contains {needle!r}"
    return int(rows[0]["id"])


def _conversation(conn) -> str:
    from services.runtime.ai import kb_answer_store as store

    return store.create_conversation(conn, TENANT, USER, title="")


def _turn(conn, question, *, conversation_id, groups=GROUPS, roles=ROLES,
          section_id=None) -> list[dict]:
    return list(run_kb_turn(
        conn, tenant_id=TENANT, user_sub=USER, conversation_id=conversation_id,
        question=question, groups=list(groups), roles=list(roles),
        section_id=section_id))


def _done(events: list[dict]) -> dict:
    return next(e["data"] for e in events if e["event"] == "done")


def _frame_lines(text: str) -> list[str]:
    """The persona frame lines present in a reply — the same closed-set, whole-line
    match ``kb_tone.split_frame`` and the verifier's carve-out use."""
    return [line.strip() for line in (text or "").splitlines()
            if line.strip() in persona.PERSONA_FRAME_LINES]


def _leave_fixture(conn):
    scope_id = _scope(conn)
    doc = _ingest(conn, LEAVE_DOC, title="Nghỉ phép", scope_ids=[scope_id],
                  doc_code="QĐ-2026-015")
    return scope_id, doc, _chunk_with(conn, doc["document_id"], "12 ngày")


# ── T-1/R-1: a repeat question is served from the cache, no second composer call ──
def test_repeat_question_served_from_cache(pg_conn, fake, monkeypatch):
    _scope_id, _doc, chunk = _leave_fixture(pg_conn)
    llm = ScriptedComposerLLM(
        [f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)

    first = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))
    assert first["tier"] == kb_answer.TIER_COMPOSER
    assert first["verdict"] == "answered"
    assert len(llm.calls) == 1

    events = _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))
    second = _done(events)
    # Served from the cache: a SEPARATE tier, verdict still answered, NO new composer
    # call, and the frame vocabulary a T2 answer emits (single delta + done).
    assert second["tier"] == kb_answer.TIER_CACHE == "T2_cache"
    assert second["verdict"] == "answered"
    assert len(llm.calls) == 1, "the cached turn must not call the composer"
    assert [e["event"] for e in events] == ["delta", "done"]
    # Identical ANSWER (the body the verifier proved) + citations, scope + intent
    # round-tripped. The persona FRAME is deliberately not compared: it belongs to
    # the asking conversation, not to the cached answer (G1) — see
    # ``test_cache_hit_wears_the_asking_threads_own_frame``.
    assert kb_tone.split_frame(second["reply"])[1].strip() == \
        kb_tone.split_frame(first["reply"])[1].strip()
    assert second["citations"] == first["citations"]
    assert second["scope"] == first["scope"]
    assert second["intent"] == first["intent"]
    assert [c["chunk_id"] for c in second["citations"]] == [chunk]
    # The streamed delta is byte-identical to the authoritative done.reply.
    assert next(e["data"]["text"] for e in events if e["event"] == "delta") == \
        second["reply"]
    # Per-caller identity is this turn's own, NOT the leader's.
    assert second["turn_id"] != first["turn_id"]
    assert second["conversation_id"] != first["conversation_id"]


# ── R-9: the STORED body is the display text that was actually shown ──────────
def test_the_cached_body_is_address_normalised(pg_conn, fake, monkeypatch):
    """R-9 (B 2026-10-18): the entry stores the frame-less DISPLAY text — the text
    the employee was shown and the output guard judged — so its reader-address
    words are already Tím's.

    Why it has its own test: the rendered reply is normalised either way, because
    ``emit_hit``/``wrap_reply`` run the address pass too (it is idempotent). The
    ARTIFACT is what would silently diverge. Red when the ``kb_address`` call at
    the final display site in ``kb_answer_progressive`` is removed: the stored
    body keeps the source's "Bạn …" while every rendered reply says "Anh chị …",
    so the cache would no longer hold what was served.
    """
    _scope_id, _doc, chunk = _leave_fixture(pg_conn)
    ScriptedComposerLLM(
        [f"Bạn được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)

    first = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))
    assert first["tier"] == kb_answer.TIER_COMPOSER and first["verdict"] == "answered"

    entry = ac.get(pg_conn, tenant_id=TENANT, question=QUESTION, scope_id=None,
                   groups=GROUPS, roles=ROLES)
    assert entry is not None
    assert entry.body == "Anh chị được nghỉ 12 ngày phép mỗi năm.", entry.body
    assert "Bạn được nghỉ" not in entry.body
    # The stored artifact IS the body of the reply that was served (no drift).
    assert kb_tone.split_frame(first["reply"])[1].strip() == entry.body


# ── G1: the FRAME belongs to the asking conversation, never to the cache entry ──
def test_cache_hit_wears_the_asking_threads_own_frame(pg_conn, fake, monkeypatch):
    """kb-dialog-quality G1, the defect B hit on ``kbc_0403855f64a1``: every
    ``T2_cache`` turn replayed the opener/closer of whichever conversation composed
    the answer first, so a thread that had already been greeted was greeted again
    (with a canned line it never produced itself).

    The fix is structural: the entry stores the frame-LESS body and
    ``kb_answer_cache.emit_hit`` re-applies the asking thread's own frame. Three
    threads, one cached answer:

    * **X** composes it (and is greeted, being X's first answer);
    * **Y** has already answered once ⇒ its cache hit opens with CONTENT, and shows
      no frame line Y has already used;
    * **Z** is fresh ⇒ its cache hit IS greeted (the rule is "greet once per
      thread", not "never greet from cache").

    Red when ``cache_write`` stores ``outcome.reply`` (or ``emit_hit`` replays
    ``hit.body`` unwrapped): Y re-greets, and X's stored entry carries a frame line.
    """
    _scope_id, _doc, chunk = _leave_fixture(pg_conn)
    fact = f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."
    llm = ScriptedComposerLLM([fact, fact]).install(monkeypatch)
    openers = (*persona.FAQ_OPENERS, *persona.FAQ_SENSITIVE_OPENERS)

    # X: composes + caches. First answer of its thread ⇒ greeted.
    x = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))
    assert x["tier"] == kb_answer.TIER_COMPOSER and x["verdict"] == "answered"
    assert x["reply"].startswith(openers), "X is a fresh thread: it opens"

    # The STORED artifact carries no frame line at all (the canonical check: the
    # closed set the verifier and the frame policy share).
    entry = ac.get(pg_conn, tenant_id=TENANT, question=QUESTION, scope_id=None,
                   groups=GROUPS, roles=ROLES)
    assert entry is not None
    assert _frame_lines(entry.body) == [], entry.body
    assert entry.body.startswith("Nhân viên được nghỉ 12 ngày")

    # Y: answers something else first (so Y has greeted), then asks X's question.
    # R-2 (``kb-harness-hardening``, OQ-1): Y's second turn is now a follow-up inside
    # an established thread, so it does NOT read the cache — it composes on the
    # thread's own evidence (the gate + the #16 regression live in
    # ``test_kb_followup_cache.py``). The G1 property under test is unchanged and
    # still asserted below: the frame is a function of the CONVERSATION, so an
    # already-greeted thread is not greeted again.
    y = _conversation(pg_conn)
    y_first = _done(_turn(pg_conn, OTHER_QUESTION, conversation_id=y))
    assert y_first["verdict"] == "answered"
    assert y_first["reply"].startswith(openers), "Y's own first answer opens"
    y_used = _frame_lines(y_first["reply"])

    y_events = _turn(pg_conn, QUESTION, conversation_id=y)
    y_hit = _done(y_events)
    assert y_hit["tier"] == kb_answer.TIER_COMPOSER, "an anchored follow-up used the cache"
    assert len(llm.calls) == 3, "Y's follow-up must reach the composer (R-2)"
    assert not y_hit["reply"].startswith(openers), "an already-greeted thread re-greeted"
    assert not y_hit["reply"].startswith("\n")      # no blank lead-in either
    assert y_hit["reply"].startswith("Nhân viên được nghỉ 12 ngày")
    assert not (set(_frame_lines(y_hit["reply"])) & set(y_used)), "frame line reused in Y"
    assert y_events[-1]["event"] == "done"

    # Z: a fresh thread served from the SAME entry still gets its greeting.
    z = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))
    assert z["tier"] == kb_answer.TIER_CACHE
    assert z["reply"].startswith(openers), "a fresh thread's cache hit must open"
    assert len(llm.calls) == 3, "no composer call for Z's cache hit"
    # Same answer, different frame: the body is what was stored (``split_frame``
    # keeps the blank separator lines the wrapper adds, hence the strip).
    assert kb_tone.split_frame(z["reply"])[1].strip() == entry.body


# ── T-1/R-14: the cache hit is observable (ANSWER_CACHE_TOTAL + tier metric) ──
def test_cache_hit_is_metered(pg_conn, fake, monkeypatch):
    from services.runtime.knowledge.metrics import ANSWER_TIER_TOTAL

    _scope_id, _doc, chunk = _leave_fixture(pg_conn)
    ScriptedComposerLLM(
        [f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)
    _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))  # miss → write

    hit_before = ac.ANSWER_CACHE_TOTAL.labels(result="hit", kind="exact")._value.get()
    tier_before = ANSWER_TIER_TOTAL.labels(tier="T2_cache", verdict="answered")._value.get()
    _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))  # hit
    assert ac.ANSWER_CACHE_TOTAL.labels(result="hit", kind="exact")._value.get() == hit_before + 1
    assert ANSWER_TIER_TOTAL.labels(tier="T2_cache", verdict="answered")._value.get() == tier_before + 1


# ── T-2/R-2: a different-audience asker is NOT cross-served — recompute instead ──
def test_different_audience_recomputes(pg_conn, fake, monkeypatch):
    scope_id = _scope(pg_conn)
    fin = _ingest(pg_conn, LEAVE_DOC, title="Nghỉ phép TC", scope_ids=[scope_id],
                  doc_code="QĐ-FIN", audience=[{"kind": "group", "value": "finance"}])
    hr = _ingest(pg_conn, HR_DOC, title="Nghỉ phép NS", scope_ids=[scope_id],
                 doc_code="QĐ-HR", audience=[{"kind": "group", "value": "hr"}])
    chunk_fin = _chunk_with(pg_conn, fin["document_id"], "12 ngày")
    chunk_hr = _chunk_with(pg_conn, hr["document_id"], "15 ngày")
    llm = ScriptedComposerLLM([
        f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk_fin}].",
        f"Nhân viên khối Nhân sự được nghỉ 15 ngày phép mỗi năm [c:{chunk_hr}].",
    ]).install(monkeypatch)

    a = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn),
                    groups=["finance", "kb.readers"]))
    assert a["verdict"] == "answered" and a["citations"][0]["chunk_id"] == chunk_fin
    assert len(llm.calls) == 1

    # Same question, HR asker: the finance chunk is invisible ⇒ acl_miss ⇒ recompute.
    before = ac.ANSWER_CACHE_TOTAL.labels(result="acl_miss", kind="exact")._value.get()
    b = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn),
                    groups=["hr", "kb.readers"]))
    assert b["tier"] == kb_answer.TIER_COMPOSER, "HR asker must NOT be served the finance cache"
    assert b["citations"][0]["chunk_id"] == chunk_hr
    assert len(llm.calls) == 2, "the composer ran again for the other audience"
    assert ac.ANSWER_CACHE_TOTAL.labels(result="acl_miss", kind="exact")._value.get() == before + 1


# ── T-3/R-3: superseding a cited document ⇒ the next identical turn is NOT cached ──
def test_superseded_cited_doc_is_not_served_from_cache(pg_conn, fake, monkeypatch):
    _scope_id, doc, chunk = _leave_fixture(pg_conn)
    ScriptedComposerLLM(
        [f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)
    first = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))
    assert first["tier"] == kb_answer.TIER_COMPOSER

    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET status='superseded' WHERE id=%s",
                    (doc["document_id"],))
    pg_conn.commit()

    second = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))
    # The cache read revalidates source versions: a non-ready cited doc is stale, so
    # the superseded answer is NEVER replayed (R-3).
    assert second["tier"] != kb_answer.TIER_CACHE


# ── T-3/R-3: the archive write site evicts cached answers citing the document ──
def test_archive_document_evicts_cache(pg_conn, fake, monkeypatch):
    from services.runtime.knowledge import source_store

    _scope_id, doc, chunk = _leave_fixture(pg_conn)
    ScriptedComposerLLM(
        [f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)
    _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))

    def _peek():
        return ac.get(pg_conn, tenant_id=TENANT, question=QUESTION, scope_id=None,
                      groups=GROUPS, roles=ROLES)

    assert _peek() is not None, "the answer was cached"
    assert source_store.archive_document(pg_conn, TENANT, doc["document_id"]) is True
    pg_conn.commit()
    assert _peek() is None, "archiving the cited document evicted its cached answer"


# ── invariant: a section-pinned turn neither reads nor writes the cache ──
def test_section_pinned_turn_bypasses_cache(pg_conn, fake, monkeypatch):
    _scope_id, _doc, chunk = _leave_fixture(pg_conn)
    llm = ScriptedComposerLLM(
        [f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)
    _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))  # populate cache
    assert len(llm.calls) == 1
    with pg_conn.cursor() as cur:
        cur.execute("SELECT section_id FROM kb_chunk WHERE id=%s", (chunk,))
        section_id = cur.fetchone()["section_id"]
    assert section_id is not None

    data = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn),
                       section_id=int(section_id)))
    # Section-pinned ⇒ did NOT read the cache (would otherwise be T2_cache) ⇒ composed.
    assert data["tier"] == kb_answer.TIER_COMPOSER
    assert len(llm.calls) == 2


# ── T-5/R-5: N concurrent identical misses collapse onto ONE composer call ──
def test_singleflight_collapses_concurrent_misses(fake):
    turn = SimpleNamespace(tenant_id=TENANT, search_question=QUESTION)
    calls: list[int] = []
    lock = threading.Lock()

    def compute() -> ac_wire.ComposeOutcome:
        with lock:
            calls.append(1)
        time.sleep(0.25)  # hold leadership so the other callers queue as followers
        return ac_wire.ComposeOutcome(
            ac_wire.ANSWERED, reply="Nghỉ 12 ngày.",
            citations=({"chunk_id": 7, "document_id": 3},), cited_chunk_ids=(7,))

    results: list[ac_wire.ComposeOutcome] = []
    rlock = threading.Lock()

    def worker():
        out = ac_wire.compose_singleflight(
            turn, scope_id=None, compute=compute, visible_chunk_ids={7})
        with rlock:
            results.append(out)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(calls) == 1, "exactly ONE composer call for 5 concurrent identical misses"
    assert len(results) == 5
    assert all(r.kind == ac_wire.ANSWERED for r in results)
    # Every caller got identical citations (the shared, re-decoded outcome).
    assert all(r.citations == results[0].citations for r in results)


# ── T-5/R-2: a singleflight FOLLOWER who cannot see the leader's cited chunks is
# NOT cross-served — it recomputes on its own ACL-filtered evidence. The key omits
# groups/roles (like the stored cache), so a different-audience asker CAN collide;
# without this re-check the leader's answer + citations would leak the evidence. ──
def test_singleflight_follower_without_visibility_recomputes(fake):
    turn = SimpleNamespace(tenant_id=TENANT, search_question=QUESTION)
    key = ac.lookup_key(TENANT, ac.normalize_question(QUESTION), None)
    # A different-audience LEADER already published an answer citing chunk 99.
    leader = ac_wire.ComposeOutcome(
        ac_wire.ANSWERED, reply="leaked finance answer",
        citations=({"chunk_id": 99, "document_id": 3},), cited_chunk_ids=(99,))
    fake.set(rk.singleflight_lock_key(key), "other-leader")          # lock held ⇒ this caller is a follower
    fake.setex(rk.singleflight_result_key(key), 60, leader.to_json())   # the leader's published result

    recomputed = ac_wire.ComposeOutcome(
        ac_wire.ANSWERED, reply="my own answer", citations=(), cited_chunk_ids=())
    calls: list[int] = []

    def compute() -> ac_wire.ComposeOutcome:
        calls.append(1)
        return recomputed

    # This asker's ACL-filtered hits do NOT include chunk 99.
    out = ac_wire.compose_singleflight(
        turn, scope_id=None, compute=compute, visible_chunk_ids={7, 8})
    assert out is recomputed, "a follower who cannot see the cited chunk must recompute"
    assert 99 not in out.cited_chunk_ids
    assert out.reply == "my own answer"
    assert calls == [1], "recomputed exactly once on this asker's own evidence"


# ── T-5/R-2: a SAME-audience follower (can see the cited chunks) reuses the shared
# answer — the ACL re-check must not needlessly defeat the dedup win. ──
def test_singleflight_follower_with_visibility_shares(fake):
    turn = SimpleNamespace(tenant_id=TENANT, search_question=QUESTION)
    key = ac.lookup_key(TENANT, ac.normalize_question(QUESTION), None)
    leader = ac_wire.ComposeOutcome(
        ac_wire.ANSWERED, reply="shared answer",
        citations=({"chunk_id": 7, "document_id": 3},), cited_chunk_ids=(7,))
    fake.set(rk.singleflight_lock_key(key), "other-leader")
    fake.setex(rk.singleflight_result_key(key), 60, leader.to_json())
    calls: list[int] = []

    def compute() -> ac_wire.ComposeOutcome:
        calls.append(1)
        return ac_wire.ComposeOutcome(ac_wire.ANSWERED, reply="should not run")

    out = ac_wire.compose_singleflight(
        turn, scope_id=None, compute=compute, visible_chunk_ids={7, 8})
    assert out.reply == "shared answer", "a visible-to-asker shared answer is reused"
    assert out.cited_chunk_ids == (7,)
    assert calls == [], "no recompute when the asker can see every cited chunk"


# ── T-7/R-7: ≥N answered hits promote the question to a kb_faq CANDIDATE ──
def test_promote_after_n_hits_creates_candidate(pg_conn, fake, monkeypatch):
    from services.api.config import settings

    monkeypatch.setattr(settings, "faq_promote_min_hits", 2, raising=False)
    _scope_id, doc, chunk = _leave_fixture(pg_conn)
    ScriptedComposerLLM(
        [f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)

    _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))  # miss → write
    _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))  # hit 1
    _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))  # hit 2 ⇒ promote

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT question, status, origin, published_by, answer_spans, section_id "
            "FROM kb_faq WHERE tenant_id=%s AND published_by=%s",
            (TENANT, "cache-promote"))
        rows = cur.fetchall()
    assert len(rows) == 1, "exactly one cache-promoted candidate"
    row = rows[0]
    assert row["status"] == "candidate"      # NOT published — a human reviews it
    assert row["origin"] == "generated"      # origin is CHECK-constrained to {generated,manual}
    assert row["published_by"] == "cache-promote"
    assert row["section_id"] is not None     # grounded to a real section (via the gate)
    # The span was verified verbatim against the source section (gate condition 1).
    spans = row["answer_spans"]
    assert spans and isinstance(spans, list) and spans[0]


# ── a repeat below the floor does NOT promote (exactly-at-floor, once) ──
def test_no_promote_below_floor(pg_conn, fake, monkeypatch):
    from services.api.config import settings

    monkeypatch.setattr(settings, "faq_promote_min_hits", 5, raising=False)
    _scope_id, _doc, chunk = _leave_fixture(pg_conn)
    ScriptedComposerLLM(
        [f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk}]."]).install(monkeypatch)
    _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))  # miss
    _turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn))  # hit 1 (< 5)

    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_faq WHERE tenant_id=%s AND published_by=%s",
                    (TENANT, "cache-promote"))
        assert cur.fetchone()["n"] == 0
