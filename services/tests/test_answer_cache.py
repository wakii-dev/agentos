"""Answer-cache library tests (spec ``llm-cache-and-serving`` R-1/R-2/R-3/R-4/R-5).

PG fidelity lane: ``pg_conn`` is a real, fully-migrated throwaway Postgres (the
same fixture ``test_kb_policy_schema`` uses), so the version re-validation + ACL
predicates run against the REAL ``kb_chunk``/``kb_document``/``kb_document_audience``/
``kb_applicability`` schema. Redis is a tiny in-proc ``FakeRedis`` injected at the
``answer_cache._redis`` seam — exactly the double pattern ``test_guard_engine`` uses
for the guard verdict cache. No Redis server, no model endpoint.
"""
from __future__ import annotations

import json
import os

import pytest

from services.runtime.ai import answer_cache as ac
from services.runtime.ai.answer_cache import CachedAnswer, CitedChunk
from services.runtime import redis_keys as rk

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")

pytestmark = pytest.mark.skipif(
    not _PG_URL, reason="AGENTOPS_TEST_PG_URL not set — answer_cache PG tests skipped",
)

TENANT = "t1"


# ── FakeRedis (the get/setex/set-NX/delete/set-ops subset the cache uses) ─────
class FakeRedis:
    """decode_responses=True semantics (str in/out). TTLs are recorded (so a test can
    assert ``ttl > 0`` on every write) but not enforced for timing."""

    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.sets: dict[str, set[str]] = {}
        self.ttls: dict[str, int] = {}

    def get(self, name):
        return self.kv.get(name)

    def setex(self, name, ttl, value):
        self.kv[name] = value
        self.ttls[name] = ttl
        return True

    def set(self, name, value, nx=False, ex=None):  # noqa: A003 - redis API name
        if nx and name in self.kv:
            return None
        self.kv[name] = value
        if ex is not None:
            self.ttls[name] = ex
        return True

    def delete(self, *names):
        n = 0
        for name in names:
            n += 1 if self.kv.pop(name, None) is not None else 0
            n += 1 if self.sets.pop(name, None) is not None else 0
        return n

    def sadd(self, name, *members):
        s = self.sets.setdefault(name, set())
        before = len(s)
        s.update(members)
        return len(s) - before

    def smembers(self, name):
        return set(self.sets.get(name, set()))

    def srem(self, name, *members):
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
        return len(self.sets.get(name, set()))

    def spop(self, name, count=1):
        s = self.sets.get(name)
        popped = []
        for _ in range(min(int(count), len(s) if s else 0)):
            popped.append(s.pop())
        return popped

    def expire(self, name, ttl):
        self.ttls[name] = ttl
        return True


@pytest.fixture
def fake(monkeypatch):
    r = FakeRedis()
    monkeypatch.setattr(ac, "_redis", lambda: r)
    return r


# ── DB seed helpers ────────────────────────────────────────────────────────────
def _one(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def _collection(conn, tenant=TENANT, name="policy"):
    return _one(conn, "INSERT INTO kb_collection (tenant_id, name) VALUES (%s, %s) "
                      "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
                      "RETURNING id", (tenant, name))["id"]


def _document(conn, cid, *, status="ready", version=1):
    return _one(conn, "INSERT INTO kb_document (collection_id, content, status, version) "
                      "VALUES (%s, 'x', %s, %s) RETURNING id", (cid, status, version))["id"]


def _chunk(conn, doc_id, text="Nhân viên nghỉ phép 12 ngày.", ord_=0):
    return _one(conn, "INSERT INTO kb_chunk (document_id, ord, text) VALUES (%s, %s, %s) "
                      "RETURNING id", (doc_id, ord_, text))["id"]


def _audience(conn, doc_id, *, kind="all", value="", tenant=TENANT):
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_document_audience (document_id, tenant_id, kind, value) "
                    "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    (doc_id, tenant, kind, value))
    conn.commit()


def _seed(conn, *, status="ready", version=1, audience_kind="all", audience_value="",
          text="Nhân viên nghỉ phép 12 ngày."):
    """One ready doc + one chunk + an audience row. Returns (doc_id, chunk_id)."""
    cid = _collection(conn)
    doc = _document(conn, cid, status=status, version=version)
    chunk = _chunk(conn, doc, text=text)
    conn.commit()
    _audience(conn, doc, kind=audience_kind, value=audience_value)
    return doc, chunk


def _answer(doc, chunk, body="Nghỉ 12 ngày."):
    return CachedAnswer(
        body=body, verdict="answered", tier="T2", scope=None,
        citations=({"chunk_id": chunk, "document_id": doc, "doc_code": "QĐ-1"},),
        contact="hr@frt.vn",
    )


def _put(conn, fake, doc, chunk, *, question="nghỉ phép năm được mấy ngày?",
         scope_id=None, body="Nghỉ 12 ngày."):
    return ac.put(conn, tenant_id=TENANT, question=question, scope_id=scope_id,
                  answer=_answer(doc, chunk, body=body), verified_and_guarded=True)


def _get(conn, *, question="nghỉ phép năm được mấy ngày?", scope_id=None,
         groups=(), roles=()):
    return ac.get(conn, tenant_id=TENANT, question=question, scope_id=scope_id,
                  groups=list(groups), roles=list(roles))


# ── key stability (pure, no DB) ───────────────────────────────────────────────
def test_lookup_key_is_stable_and_discriminating():
    q = ac.normalize_question("Nghỉ phép năm?")
    assert q == ac.normalize_question("  nghỉ  phép năm  ")  # case/ws/punct folded
    k = ac.lookup_key(TENANT, q, None)
    assert k == ac.lookup_key(TENANT, q, None)              # deterministic
    assert k != ac.lookup_key(TENANT, q, 5)                 # scope forks the key
    assert k != ac.lookup_key("t2", q, None)                # tenant forks the key
    assert k != ac.lookup_key(TENANT, ac.normalize_question("thai sản?"), None)


def test_make_key_is_order_independent_and_version_tagged():
    a = CitedChunk(1, 10, 1, "h1")
    b = CitedChunk(2, 10, 1, "h2")
    q = ac.normalize_question("nghỉ phép?")
    assert ac.make_key(TENANT, q, None, [a, b]) == ac.make_key(TENANT, q, None, [b, a])
    # a changed chunk version ⇒ a different signature (R-1 version-tagged)
    assert ac.make_key(TENANT, q, None, [a]) != ac.make_key(
        TENANT, q, None, [CitedChunk(1, 10, 2, "h1")])


# ── hit / miss ─────────────────────────────────────────────────────────────────
def test_put_then_get_is_a_hit(pg_conn, fake):
    doc, chunk = _seed(pg_conn)
    assert _put(pg_conn, fake, doc, chunk) is True
    hit = _get(pg_conn)
    assert hit is not None
    assert hit.body == "Nghỉ 12 ngày." and hit.verdict == "answered"
    assert hit.cited_chunk_ids == (chunk,)
    assert hit.citations[0]["chunk_id"] == chunk


def test_cold_lookup_is_a_miss(pg_conn, fake):
    _seed(pg_conn)
    assert _get(pg_conn, question="câu chưa từng hỏi") is None


# ── R-3: version change / superseded ⇒ stale (and evicted) ────────────────────
def test_doc_version_bump_is_stale(pg_conn, fake):
    doc, chunk = _seed(pg_conn)
    _put(pg_conn, fake, doc, chunk)
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET version = version + 1 WHERE id = %s", (doc,))
    pg_conn.commit()
    before = ac.ANSWER_CACHE_TOTAL.labels(result="stale", kind="exact")._value.get()
    assert _get(pg_conn) is None
    assert ac.ANSWER_CACHE_TOTAL.labels(result="stale", kind="exact")._value.get() == before + 1
    # stale ⇒ entry dropped: a second get is a plain miss, not stale again
    assert _get(pg_conn) is None


def test_chunk_text_change_is_stale(pg_conn, fake):
    doc, chunk = _seed(pg_conn)
    _put(pg_conn, fake, doc, chunk)
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_chunk SET text = 'Nhân viên nghỉ phép 15 ngày.' WHERE id = %s",
                    (chunk,))
    pg_conn.commit()
    assert _get(pg_conn) is None  # md5(text) differs ⇒ stale


def test_superseded_doc_is_stale(pg_conn, fake):
    doc, chunk = _seed(pg_conn)
    _put(pg_conn, fake, doc, chunk)
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET status = 'superseded' WHERE id = %s", (doc,))
    pg_conn.commit()
    assert _get(pg_conn) is None


# ── R-2: per-asker ACL re-check ────────────────────────────────────────────────
def test_user_without_audience_gets_acl_miss(pg_conn, fake):
    doc, chunk = _seed(pg_conn, audience_kind="group", audience_value="finance")
    _put(pg_conn, fake, doc, chunk)
    # User A is in finance ⇒ hit.
    assert _get(pg_conn, groups=["finance"]) is not None
    # User B is in hr ⇒ the cited chunk is invisible ⇒ acl_miss, NOT served.
    before = ac.ANSWER_CACHE_TOTAL.labels(result="acl_miss", kind="exact")._value.get()
    assert _get(pg_conn, groups=["hr"]) is None
    assert ac.ANSWER_CACHE_TOTAL.labels(result="acl_miss", kind="exact")._value.get() == before + 1
    # acl_miss must NOT drop the entry — user A still gets a hit afterwards.
    assert _get(pg_conn, groups=["finance"]) is not None


# ── put safety contract ─────────────────────────────────────────────────────────
def test_put_refuses_non_answered(pg_conn, fake):
    doc, chunk = _seed(pg_conn)
    bad = CachedAnswer(body="x", verdict="verify_failed", tier="T2",
                       citations=({"chunk_id": chunk, "document_id": doc},))
    with pytest.raises(ValueError):
        ac.put(pg_conn, tenant_id=TENANT, question="q", scope_id=None,
               answer=bad, verified_and_guarded=True)


def test_put_refuses_without_guard_flag(pg_conn, fake):
    doc, chunk = _seed(pg_conn)
    with pytest.raises(ValueError):
        ac.put(pg_conn, tenant_id=TENANT, question="q", scope_id=None,
               answer=_answer(doc, chunk), verified_and_guarded=False)


def test_put_without_cited_chunks_does_not_cache(pg_conn, fake):
    ans = CachedAnswer(body="x", verdict="answered", tier="T2", citations=())
    assert ac.put(pg_conn, tenant_id=TENANT, question="q", scope_id=None,
                  answer=ans, verified_and_guarded=True) is False


# ── G1 schema bump: a pre-fix (v2) entry is NEVER read ───────────────────────
def test_a_v2_shaped_entry_is_not_read(pg_conn, fake):
    """kb-dialog-quality G1 retired the v2 entry shape, whose ``reply`` field held
    the persona-WRAPPED display text (opener + body + closer of whatever
    conversation composed it first). Replaying one repeats a greeting in a thread
    that already had its own, so a v2 payload must be invisible to the reader —
    both through ``from_json`` and through a full ``get``.

    Red when ``ANSWER_SCHEMA_VERSION`` is put back to 2: the stale wrapped reply is
    decoded and served again.
    """
    doc, chunk = _seed(pg_conn)
    versions = ac.fetch_chunk_versions(pg_conn, TENANT, [chunk])
    v2_payload = json.dumps({
        "reply": "Câu này Tím trả lời liền được:\n\nNghỉ 12 ngày.",
        "verdict": "answered", "tier": "T2", "scope": None,
        "citations": [{"chunk_id": chunk, "document_id": doc}],
        "contact": "", "cited_chunk_ids": [chunk],
        "chunk_versions": [v.to_dict() for v in versions],
        "created_at": 0.0, "signature": "", "schema": 2,
    }, ensure_ascii=False)

    assert CachedAnswer.from_json(v2_payload) is None, "v2 shape must decode as absent"

    # Written under the CURRENT lookup key (the harshest case: the key is findable,
    # only the payload is old) ⇒ still a miss, not a frame-carrying replay.
    norm = ac.normalize_question("nghỉ phép năm được mấy ngày?")
    fake.setex(ac.lookup_key(TENANT, norm, None), 60, v2_payload)
    assert _get(pg_conn) is None
    assert ac.CACHE_SCHEMA_VERSION == rk.ANSWER_SCHEMA_VERSION >= 3


# ── R-3: explicit document eviction ─────────────────────────────────────────────
def test_evict_documents_drops_entry(pg_conn, fake):
    doc, chunk = _seed(pg_conn)
    _put(pg_conn, fake, doc, chunk)
    assert _get(pg_conn) is not None
    assert ac.evict_documents(TENANT, [doc]) == 1
    assert _get(pg_conn) is None


# ── R-17: every write carries a TTL; the reverse index is bounded ────────────
def test_every_write_has_a_positive_ttl(pg_conn, fake):
    doc, chunk = _seed(pg_conn)
    assert _put(pg_conn, fake, doc, chunk) is True
    lk = ac.lookup_key(TENANT, ac.normalize_question("nghỉ phép năm được mấy ngày?"), None)
    dk = ac._doc_index_key(TENANT, doc)
    # the answer entry AND its reverse-index SET both carry a positive TTL (R-17 —
    # no key may live forever).
    assert fake.ttls.get(lk, 0) > 0
    assert fake.ttls.get(dk, 0) > 0


def test_reverse_index_is_bounded(pg_conn, fake, monkeypatch):
    """R-17: a doc cited by many distinct cached answers keeps a SIZE-CAPPED reverse
    index — it can never grow into an unbounded bigkey. Cap tightened for the test;
    the real cap is redis_keys.MAX_REVERSE_INDEX_MEMBERS."""
    monkeypatch.setattr(rk, "MAX_REVERSE_INDEX_MEMBERS", 3, raising=False)
    doc, chunk = _seed(pg_conn)
    for i in range(12):
        assert _put(pg_conn, fake, doc, chunk, question=f"câu hỏi số {i}?") is True
    dk = ac._doc_index_key(TENANT, doc)
    assert fake.scard(dk) <= 3, "doc→keys reverse index must stay bounded"


# ── fail-safe: Redis down ⇒ miss, never raise ───────────────────────────────────
def test_redis_down_behaves_as_miss(pg_conn, monkeypatch):
    monkeypatch.setattr(ac, "_redis", lambda: None)
    doc, chunk = _seed(pg_conn)
    # put is a no-op (no Redis), get is a miss, evict is 0 — none raise.
    assert ac.put(pg_conn, tenant_id=TENANT, question="q", scope_id=None,
                  answer=_answer(doc, chunk), verified_and_guarded=True) is False
    assert _get(pg_conn) is None
    assert ac.evict_documents(TENANT, [doc]) == 0


def test_disabled_by_setting(pg_conn, fake, monkeypatch):
    from services.api.config import settings

    monkeypatch.setattr(settings, "answer_cache_enabled", False, raising=False)
    doc, chunk = _seed(pg_conn)
    assert ac.put(pg_conn, tenant_id=TENANT, question="q", scope_id=None,
                  answer=_answer(doc, chunk), verified_and_guarded=True) is False
    assert _get(pg_conn) is None


# ── R-4: semantic hit (behind the flag, default OFF) ─────────────────────────────
def _patch_embed(monkeypatch, mapping):
    from services.runtime.ai import answer_cache_semantic as sem

    def fake_embed(text):
        return mapping.get(text)

    monkeypatch.setattr(sem, "_embed", fake_embed)


def test_semantic_hit_when_enabled(pg_conn, fake, monkeypatch):
    from services.api.config import settings

    monkeypatch.setattr(settings, "answer_cache_semantic_enabled", True, raising=False)
    q_stored = "nghỉ phép năm được mấy ngày?"
    q_similar = "một năm nghỉ phép bao nhiêu ngày?"
    # Near-identical vectors (cosine ≈ 1.0 ≥ τ 0.97); a different question is far.
    _patch_embed(monkeypatch, {
        q_stored: [1.0, 0.02, 0.0],
        q_similar: [0.999, 0.03, 0.0],
    })
    doc, chunk = _seed(pg_conn)
    assert _put(pg_conn, fake, doc, chunk, question=q_stored) is True
    before = ac.ANSWER_CACHE_TOTAL.labels(result="hit", kind="semantic")._value.get()
    hit = _get(pg_conn, question=q_similar)   # no exact entry ⇒ semantic path
    assert hit is not None and hit.body == "Nghỉ 12 ngày."
    assert ac.ANSWER_CACHE_TOTAL.labels(result="hit", kind="semantic")._value.get() == before + 1


def test_semantic_miss_when_far(pg_conn, fake, monkeypatch):
    from services.api.config import settings

    monkeypatch.setattr(settings, "answer_cache_semantic_enabled", True, raising=False)
    q_stored = "nghỉ phép năm được mấy ngày?"
    q_other = "quy trình tạo mã pin?"
    _patch_embed(monkeypatch, {q_stored: [1.0, 0.0, 0.0], q_other: [0.0, 1.0, 0.0]})
    doc, chunk = _seed(pg_conn)
    _put(pg_conn, fake, doc, chunk, question=q_stored)
    assert _get(pg_conn, question=q_other) is None  # cosine 0 < τ ⇒ no semantic hit


def test_semantic_off_by_default(pg_conn, fake, monkeypatch):
    q_stored = "nghỉ phép năm được mấy ngày?"
    q_similar = "một năm nghỉ phép bao nhiêu ngày?"
    _patch_embed(monkeypatch, {q_stored: [1.0, 0.0, 0.0], q_similar: [1.0, 0.0, 0.0]})
    doc, chunk = _seed(pg_conn)
    _put(pg_conn, fake, doc, chunk, question=q_stored)
    # semantic disabled (default) ⇒ a non-exact question is a plain miss
    assert _get(pg_conn, question=q_similar) is None
