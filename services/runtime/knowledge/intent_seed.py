"""Seed + grow the T0 intent-example table (spec R-13, T-11; ADR-0048).

``kb_answer_router.route_intent`` is a kNN over ``kb_intent_example``. An EMPTY table
makes every question fall through to :data:`~services.runtime.ai.kb_answer_router.
INTENT_POLICY` — which is the fail-safe direction (retrieve + gate + verify) but means
the router does no work at all, and a greeting burns a full retrieval (TD-0265). This
module fills the table.

**Where seeding happens, and why (documented choice, T-11).** Not in a migration:
migrations are tenant-agnostic DDL, while intent examples are per-tenant DATA that
also need an embedding from the configured provider — a migration would have to
enumerate tenants and load the embedding model inside DDL. Not lazily on the first
chat turn either: that would put a model load + N inserts on a user's request path.

Instead it runs **inside the derive activity on the Temporal worker**, right after FAQ
generation (:mod:`services.runtime.activities.kb_derive`): a tenant that has ingested a
document is exactly a tenant that is about to be asked questions, the worker already
has the embedding provider warm, and it is off the request path. It is idempotent
(``ON CONFLICT (tenant_id, intent, text) DO NOTHING``), so every ingest re-asserts the
seed set cheaply and :func:`ensure_intent_seed` can also be called from a backfill
script or an admin endpoint without special-casing.

Two sources of examples:

* a small **hand-written seed set** (``origin='seed'``) for the intents that cannot be
  derived from documents — smalltalk, the Phase-2 action intent, and out-of-scope;
* **generated** examples (``origin='generated'``) from the questions of PUBLISHED FAQ
  rows, labelled ``policy_question``. Those questions are already gate-approved search
  keys (R-24), so reusing them costs nothing and tracks the corpus automatically.

Embeddings use ``kind='query'`` — the router embeds the user's question the same way,
and e5 similarity is only meaningful when both sides carry the same instruction prefix.

**Two vectors per row** since spec kb-harness-wave-3 R-15 (closes TD-0468/TD-0475):
``embedding`` of the example as written (accented) and ``embedding_folded`` of
``kb_scope.fold(text)``, which is what the DB's GENERATED ``text_folded`` column
mirrors (``migrations/kb_intent_folded``). A question typed without diacritics is then
scored folded-against-folded instead of across two surfaces. The upsert is
``ON CONFLICT … DO UPDATE SET embedding_folded = EXCLUDED.embedding_folded WHERE
embedding_folded IS NULL``, so the pass is still idempotent (0 rows on a complete
tenant) and an already-seeded corpus grows its folded vectors on the next ingest
instead of needing a one-off script.
"""
from __future__ import annotations

import logging
from typing import Any, Iterable, Sequence

from services.runtime.knowledge.kb_acl_predicates import row_active

logger = logging.getLogger(__name__)

ORIGIN_SEED = "seed"
ORIGIN_GENERATED = "generated"

#: Cap on generated examples per tenant per run — the kNN only needs coverage, and an
#: unbounded table would slow every turn's nearest-neighbour scan.
MAX_GENERATED = 300

#: Hand-written Vietnamese seeds for the intents no document can produce.
#: Short, unambiguous, and deliberately NOT policy questions: a false
#: ``out_of_scope`` would refuse an answerable question, so these must not look like
#: one. The labels are exactly ``kb_answer_router.INTENTS`` members.
#:
#: Each group is a CLASS, never a transcript. The 2026-10-12 failures are the TESTS
#: (``test_kb_intent_routing.py``), so the exemplars must generalise to them without
#: containing them — a seed copied verbatim from the failing question would make the
#: golden green while leaving the class broken (rules.md §3.2).
SEED_EXAMPLES: dict[str, tuple[str, ...]] = {
    "smalltalk": (
        "xin chào", "chào bạn", "hello", "hi bạn", "cảm ơn bạn", "thanks nhé",
        "bạn là ai", "bạn giúp được gì", "bạn tên gì", "ok cảm ơn", "tạm biệt",
        "chào buổi sáng",
        # Venting / small favours. Measured 2026-10-12: without these, "kể anh 1
        # câu chuyện cười được không, nay làm việc áp lực quá" scored smalltalk
        # 0.841 (below the 0.88 short-circuit bar) and fell through to retrieval,
        # which refused it with the "no document found" copy AND filed it as a
        # documentation gap. With them it scores 0.891 ⇒ smalltalk.
        "kể chuyện cười cho vui", "nói chuyện với em chút đi",
        "hôm nay anh mệt quá", "công việc dạo này áp lực lắm",
        "buồn quá không muốn làm gì", "động viên anh vài câu đi",
        "em có biết kể chuyện vui không", "chán quá em ơi",
        "stress quá làm sao bây giờ", "nay làm việc căng thẳng quá",
    ),
    "action:leave_request": (
        "cho tôi xin nghỉ phép ngày mai", "đăng ký nghỉ phép giúp tôi",
        "tạo đơn xin nghỉ phép", "tôi muốn nộp đơn nghỉ phép tuần sau",
        "gửi đơn nghỉ không lương", "xin nghỉ 2 ngày từ thứ năm",
        "huỷ đơn nghỉ phép của tôi", "tôi muốn đăng ký làm thêm giờ",
    ),
    "out_of_scope": (
        "thời tiết hôm nay thế nào", "giá bitcoin bao nhiêu",
        "kết quả bóng đá tối qua", "dịch câu này sang tiếng Anh",
        "viết cho tôi một bài thơ", "gợi ý quán ăn trưa gần đây",
        "tối nay có phim gì hay", "chỉ đường tới sân bay",
        # General world knowledge — geography, history, public figures. An OPEN
        # class, so these only RAISE the class' score (measured
        # 2026-10-12: "hoàng sa là của nước nào em" 0.794 → 0.849 — still BELOW
        # the 0.88 short-circuit bar, which deliberately did not move, see
        # ``kb_answer_router`` above ``BACKLOG_INTENTS``). The real backstops for
        # this class stay the content guard (politics/religion) and the evidence gate.
        "thủ đô nước Pháp là gì", "quần đảo đó thuộc nước nào",
        "ai là tổng thống nước Mỹ", "dân số Việt Nam bao nhiêu người",
        "núi Everest cao bao nhiêu mét", "ai phát minh ra bóng đèn",
        "đảo này là của quốc gia nào", "sông nào dài nhất thế giới",
        "chiến tranh thế giới thứ hai kết thúc năm nào",
        "tỉnh nào có diện tích lớn nhất",
    ),
    # INFORMATIONAL procedure questions. ``sync_from_published_faq`` only teaches
    # the router the wording of FAQ questions, which are written as policy prose —
    # so "log nghỉ phép ở đâu" sat closer to the IMPERATIVE action examples
    # (0.890) than to anything policy (0.869) and was refused as an unsupported
    # action. These make the informational phrasing a first-class policy example
    # (measured: policy 0.923 ⇒ wins). ``asks_for_information`` in the router is
    # the deterministic half of the same fix.
    "policy_question": (
        "tạo đơn nghỉ phép ở đâu", "nộp đơn nghỉ phép thế nào",
        "quy trình xin nghỉ phép ra sao", "đăng ký nghỉ phép trên hệ thống nào",
        "xem số ngày phép còn lại ở đâu", "log nghỉ phép trên hệ thống nào",
        "thủ tục xin nghỉ không lương gồm những gì",
        "đơn xin nghỉ phép nộp cho ai duyệt",
    ),
}

_INSERT_SQL = """
    INSERT INTO kb_intent_example
           (tenant_id, intent, text, origin, embedding, embedding_folded)
    VALUES (%(tenant)s, %(intent)s, %(text)s, %(origin)s,
            %(vec)s::vector, %(vec_folded)s::vector)
    ON CONFLICT (tenant_id, intent, text) DO UPDATE
       SET embedding_folded = COALESCE(kb_intent_example.embedding_folded,
                                       EXCLUDED.embedding_folded),
           status = 'active'
     WHERE kb_intent_example.embedding_folded IS NULL
        OR kb_intent_example.status <> 'active'
"""


def _valid_intents() -> tuple[str, ...]:
    from services.runtime.ai.kb_answer_router import INTENTS

    return INTENTS


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(str(float(v)) for v in vector) + "]"


def _pending(conn: Any, tenant_id: str,
             pairs: Sequence[tuple[str, str]]) -> list[tuple[str, str]]:
    """Which ``(intent, text)`` pairs still need writing for this tenant.

    A pair is pending when the row is ABSENT **or** when it predates R-15 and carries
    no ``embedding_folded`` — the second case is the backfill: every ingest re-asserts
    the seed set, so an existing corpus grows its folded vectors without a one-off
    script. (A row missing the ACCENTED ``embedding`` is not this module's job: the
    one owner of "rebuild a vector column" is ``knowledge/reembed``, which rebuilds
    NULL vectors too — a second backfill path here would be a second rule.)

    Checked BEFORE embedding so a re-run of an already-complete tenant costs one
    SELECT instead of an embedding batch (this runs on every ingest).
    """
    if not pairs:
        return []
    with conn.cursor() as cur:
        cur.execute(
            "SELECT intent, text FROM kb_intent_example "
            "WHERE tenant_id = %s AND embedding_folded IS NOT NULL "
            f"  AND {row_active('kb_intent_example')} "
            "  AND (intent, text) IN "
            "      (SELECT * FROM unnest(%s::text[], %s::text[]))",
            (tenant_id, [p[0] for p in pairs], [p[1] for p in pairs]))
        have = {(str(r["intent"]), str(r["text"])) for r in cur.fetchall()}
    return [p for p in pairs if p not in have]


def _insert_examples(conn: Any, tenant_id: str, pairs: Sequence[tuple[str, str]],
                     origin: str) -> int:
    """Embed + insert the given pairs on BOTH surfaces. Returns rows written.

    Each example is embedded twice: as written (accented, → ``embedding``) and folded
    through :func:`services.runtime.ai.kb_scope.fold` (→ ``embedding_folded``), which
    is the SAME folder the GENERATED ``text_folded`` column mirrors in SQL and the
    router folds a question with. One provider call for both surfaces.
    """
    from services.runtime.ai.kb_scope import fold

    from .ingest import _embed_batch

    todo = _pending(conn, tenant_id, pairs)
    if not todo:
        return 0
    texts = [text for _intent, text in todo]
    try:
        vectors = _embed_batch(texts + [fold(t) for t in texts], kind="query")
    except (RuntimeError, ValueError, OSError) as exc:
        # No embedding ⇒ no usable example (the router filters embedding IS NOT NULL).
        # Skip rather than insert dead rows; the next ingest retries.
        logger.warning("intent seed: embedding failed (%s) — %d examples skipped",
                       type(exc).__name__, len(todo))
        return 0
    added = 0
    with conn.cursor() as cur:
        for i, (intent, text) in enumerate(todo):
            cur.execute(_INSERT_SQL, {
                "tenant": tenant_id, "intent": intent, "text": text,
                "origin": origin, "vec": _vector_literal(vectors[i]),
                "vec_folded": _vector_literal(vectors[len(todo) + i])})
            added += cur.rowcount or 0
    return added


def ensure_intent_seed(conn: Any, tenant_id: str,
                       examples: dict[str, Iterable[str]] | None = None) -> int:
    """Insert the hand-written seed set for ``tenant_id``. Idempotent.

    Returns the number of rows WRITTEN — inserted, or back-filled with the folded
    vector they predate (0 on a tenant whose seed set is already complete on both
    surfaces). Caller commits.
    """
    valid = _valid_intents()
    pairs: list[tuple[str, str]] = []
    for intent, texts in (examples or SEED_EXAMPLES).items():
        if intent not in valid:
            raise ValueError(
                f"intent {intent!r} không thuộc tập nhãn đóng của router {valid}")
        for text in texts:
            cleaned = " ".join(str(text).split())
            if cleaned:
                pairs.append((intent, cleaned))
    added = _insert_examples(conn, tenant_id, pairs, ORIGIN_SEED)
    if added:
        logger.info("intent seed: +%d seed examples for tenant=%s", added, tenant_id)
    return added


def sync_from_published_faq(conn: Any, tenant_id: str, *,
                            limit: int = MAX_GENERATED) -> int:
    """Grow ``policy_question`` examples from PUBLISHED FAQ questions (+ paraphrases).

    Only ``published`` rows contribute: a rejected or retracted FAQ must not teach the
    router that its wording is a policy question. Caller commits.
    """
    from services.runtime.ai.kb_answer_router import INTENT_POLICY

    with conn.cursor() as cur:
        cur.execute(
            "SELECT question, paraphrases FROM kb_faq "
            "WHERE tenant_id = %s AND status = 'published' AND NOT needs_review "
            "ORDER BY updated_at DESC, id DESC LIMIT %s",
            (tenant_id, max(1, int(limit))))
        rows = [dict(r) for r in cur.fetchall()]
    seen: set[str] = set()
    pairs: list[tuple[str, str]] = []
    for row in rows:
        candidates = [row.get("question")]
        paraphrases = row.get("paraphrases")
        if isinstance(paraphrases, (list, tuple)):
            candidates.extend(p for p in paraphrases if isinstance(p, str))
        for raw in candidates:
            text = " ".join(str(raw or "").split())
            if text and text not in seen:
                seen.add(text)
                pairs.append((INTENT_POLICY, text))
    added = _insert_examples(conn, tenant_id, pairs[:max(1, int(limit))],
                             ORIGIN_GENERATED)
    if added:
        logger.info("intent seed: +%d generated examples from FAQ for tenant=%s",
                    added, tenant_id)
    return added


def bootstrap(conn: Any, tenant_id: str) -> dict[str, int]:
    """Seed + sync in one call (what the derive activity runs). Caller commits."""
    return {"seeded": ensure_intent_seed(conn, tenant_id),
            "generated": sync_from_published_faq(conn, tenant_id)}


__all__ = [
    "MAX_GENERATED", "ORIGIN_GENERATED", "ORIGIN_SEED", "SEED_EXAMPLES", "bootstrap",
    "ensure_intent_seed", "sync_from_published_faq",
]
