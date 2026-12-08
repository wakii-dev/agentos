"""Persistence for KB conversations, messages and the unanswered backlog.

ONE module is the DOOR to every ``kb_conversation`` / ``kb_message`` /
``kb_unanswered`` statement so the answer cascade (runtime) and the chat routes
(API) cannot drift into two dialects of the same table (spec R-09, ADR-0050 §5);
the two keyset pagers' SELECTs sit behind these doors in :mod:`kb_conversation_page`,
the ``feedback`` write + KB-admin review reads in :mod:`kb_feedback_store` (R-9),
and the R-13 dimension DERIVATION in :mod:`kb_turn_outcome` — all split out because
this module sits at its 500-LOC budget, each column still having ONE writer.

Contract notes:

* every statement is parameterized and **tenant-scoped**; ownership (``user_sub``)
  is checked by the caller's query, never assumed;
* ``user_sub`` holds ``Principal.username``, not the token ``sub`` (TD-0272, ADR-0056);
* ``kb_unanswered.question_redacted`` stores the REDACTED question — the backlog
  is read by KB admins, so the raw text must never land there (ADR-0050 §5);
* conversations are soft-closed via ``status``, never deleted (infrastructure
  rule: no hard delete).
"""
from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Sequence

from . import kb_contact, kb_conversation_page

logger = logging.getLogger("agentos.runtime.ai.kb_answer_store")

#: Context window handed back to the model (R-09 "cửa sổ ngữ cảnh giới hạn").
HISTORY_WINDOW = 6
#: How far back a CONVERSATION-WIDE fact may be read (kb-dialog-quality G1). The
#: persona's frame policy asks "has Tím greeted in this thread yet?" — a question
#: about the whole conversation, which :data:`HISTORY_WINDOW` (the model's last-6
#: window) cannot answer: from the 4th turn on, the first answer (the one carrying
#: the greeting) has already left that window, so the policy concluded "first
#: answer" and greeted again (observed on a 12-turn thread, 2026-10-12).
#: 50 messages ≈ 25 turns, which covers a long HR chat while keeping ONE bounded
#: read per turn (:func:`kb_answer_stages.history_rows` memoizes it, and the model
#: window is then trimmed from the same rows — no second query).
FRAME_LOOKBACK = 50
#: Default page size for the conversation list / message read.
LIST_LIMIT = 50
#: Hard ceiling for a caller-supplied ``limit`` (ADR-0007): a query parameter must
#: not be able to pull an unbounded transcript / backlog in one request.
MAX_LIST_LIMIT = 500


def _clamp(limit: Any) -> int:
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return LIST_LIMIT
    return max(1, min(value, MAX_LIST_LIMIT))
#: ``kb_conversation.title`` is derived from the first question — bounded so a
#: pasted wall of text cannot bloat the row.
TITLE_CHARS = 120


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


# ── verdict vocabulary (schema bridge — see docstring) ───────────────────────

#: Every verdict the cascade can persist. ``needs_clarify`` arrived with R-31,
#: ``infra_error`` with ``kb-harness-hardening`` R-1 (a failed harness leg, which
#: must never read as "no document says so"). The authoritative DDL is
#: ``migrations.knowledge_policy_kb.VERDICTS`` widened by
#: ``migrations.kb_harness_hardening.HARDENING_VERDICTS``; this tuple is what the
#: WRITER needs, and :func:`ensure_verdict_vocabulary` makes the two agree.
WRITABLE_VERDICTS = ("answered", "abstained", "verify_failed", "needs_scope",
                     "needs_clarify", "infra_error")

#: Verdicts the ORIGINAL (pre-R-31) CHECK already accepted, so a row carrying one
#: never needs the bridge and the normal path pays nothing. Listed EXPLICITLY: it is
#: a fact about already-deployed databases, not a slice of the current tuple — the
#: former ``WRITABLE_VERDICTS[:-1]`` reclassified ``needs_clarify`` as legacy the
#: moment a sixth verdict was appended.
_LEGACY_VERDICTS = frozenset(("answered", "abstained", "verify_failed", "needs_scope"))

_VERDICT_CONSTRAINT = "kb_message_verdict_check"


def ensure_verdict_vocabulary(conn: Any) -> None:
    """Widen ``kb_message_verdict_check`` to :data:`WRITABLE_VERDICTS` if needed.

    **Temporary bridge.** ``CREATE TABLE IF NOT EXISTS`` cannot alter the CHECK of
    an existing table, so a database created before R-31 rejects
    ``verdict = 'needs_clarify'`` and the ask-back's transcript row would be lost.
    Same guarded shape as ``migrations/status_checks.py``: skip when the
    definition already lists every value, otherwise DROP + re-ADD ``NOT VALID``
    (enforces new writes, never scans legacy rows).

    Called only for a verdict outside :data:`_LEGACY_VERDICTS`, so the normal path
    pays nothing. Deliberately NOT memoised in a module global: one process talks
    to several databases (per-test clones, and a pool that may be re-pointed), and
    a cached "already synced" would skip the check on a database that still needs
    it. The cost is one indexed catalog lookup on an ask-back turn.

    ``migrations/kb_harness_hardening`` now ships the full set under THIS constraint
    name, so on a migrated database ``missing`` is empty and this is a no-op lookup.
    """
    in_list = ", ".join(f"'{v}'" for v in WRITABLE_VERDICTS)  # static, code-controlled
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT pg_get_constraintdef(oid) AS def FROM pg_constraint "
                "WHERE conname = %s AND conrelid = 'kb_message'::regclass",
                (_VERDICT_CONSTRAINT,),
            )
            row = cur.fetchone()
            definition = str((row or {}).get("def") or "")
            missing = [v for v in WRITABLE_VERDICTS if f"'{v}'" not in definition]
            if row is None or not missing:
                return
            # Bounded wait: the lock is exclusive, and a stuck DDL must never hold
            # up an answer turn (the insert would simply fail loudly instead).
            cur.execute("SET LOCAL lock_timeout = '3s'")
            cur.execute(f"ALTER TABLE kb_message DROP CONSTRAINT {_VERDICT_CONSTRAINT}")
            cur.execute(
                f"ALTER TABLE kb_message ADD CONSTRAINT {_VERDICT_CONSTRAINT} "
                f"CHECK (verdict IS NULL OR verdict IN ({in_list})) NOT VALID"
            )
            logger.info("kb_message verdict vocabulary widened (added %s)", missing)
        conn.commit()
    except Exception as exc:  # noqa: BLE001 — observe + continue; the INSERT decides
        # A concurrent process may have done it first, or the role may lack DDL
        # rights. Either way the following INSERT is the real test: it succeeds if
        # the vocabulary is fine and fails loudly if it is not.
        logger.warning("kb_message verdict vocabulary sync skipped (%s: %s)",
                       type(exc).__name__, exc)
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001 — cleanup only
            logger.debug("verdict vocabulary rollback failed", exc_info=True)


# ── conversations ────────────────────────────────────────────────────────────


def create_conversation(
    conn: Any, tenant_id: str, user_sub: str, *, title: str = "", scope_id: int | None = None,
) -> str:
    """Insert a conversation owned by ``user_sub``; returns its id. Commits."""
    conversation_id = new_id("kbc")
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_conversation (id, tenant_id, user_sub, title, scope_id) "
            "VALUES (%s, %s, %s, %s, %s)",
            (conversation_id, tenant_id, user_sub, (title or "")[:TITLE_CHARS], scope_id),
        )
    conn.commit()
    return conversation_id


def get_conversation(conn: Any, tenant_id: str, conversation_id: str) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, tenant_id, user_sub, title, scope_id, status, created_at, updated_at "
            "FROM kb_conversation WHERE id = %s AND tenant_id = %s",
            (conversation_id, tenant_id),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def list_conversations(
    conn: Any, tenant_id: str, user_sub: str, *, limit: int = LIST_LIMIT,
    cursor: str | None = None,
) -> dict[str, Any]:
    """One keyset PAGE of the caller's OWN conversations, newest first (R-09).

    ``{"conversations": [...], "next_cursor": str | None, "has_more": bool}``. The
    read itself (keyset predicate + opaque cursor) lives in
    :mod:`services.runtime.ai.kb_conversation_page` — this stays the single door
    the API imports for ``kb_conversation`` reads (module contract above).
    """
    return kb_conversation_page.list_page(
        conn, tenant_id, user_sub, limit=limit, cursor=cursor)


def set_conversation_scope(
    conn: Any, tenant_id: str, conversation_id: str, scope_id: int | None,
) -> None:
    """Record the user's applicability choice on the conversation (ADR-0054 §2:
    "lựa chọn ghi vào hội thoại, luôn hiển thị, đổi được bất kỳ lúc nào")."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_conversation SET scope_id = %s, updated_at = NOW() "
            "WHERE id = %s AND tenant_id = %s",
            (scope_id, conversation_id, tenant_id),
        )
    conn.commit()


def touch_conversation(
    conn: Any, tenant_id: str, conversation_id: str, *, title: str = "",
) -> None:
    """Bump ``updated_at``; set the title from the first question when still empty."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_conversation SET updated_at = NOW(), "
            "       title = CASE WHEN title = '' THEN %s ELSE title END "
            "WHERE id = %s AND tenant_id = %s",
            ((title or "")[:TITLE_CHARS], conversation_id, tenant_id),
        )
    conn.commit()


# ── messages ─────────────────────────────────────────────────────────────────


def insert_message(
    conn: Any, tenant_id: str, conversation_id: str, *, role: str, content: str,
    citations: Sequence[dict[str, Any]] | None = None, verdict: str | None = None,
    tier: str | None = None, intent: str | None = None, scope_id: int | None = None,
    standalone_question: str | None = None,
    clarify_options: Sequence[dict[str, Any]] | None = None,
    next_step: dict[str, Any] | None = None,
    category_id: int | None = None, department_codes: Sequence[str] | None = None,
    turn_state: dict[str, Any] | None = None,
) -> str:
    """Append one message row; returns its id. Commits.

    ``citations`` / ``clarify_options`` / ``next_step`` are JSONB in the exact shape of the
    SSE ``done`` frame (ONE shape, two readers; ``next_step`` TD-0426, assistant rows only).
    ``standalone_question`` is the R-29 rewrite (NULL when none was needed). ``category_id``
    / ``department_codes`` are the R-13 dimensions (:func:`kb_turn_outcome.dimensions`); an
    empty code list is NULL (``kb_message_department_codes_chk``). ``turn_state`` (D-8,
    #2817) is read back only by :func:`kb_conversation_state.state_from_rows`; empty ⇒ NULL.
    """
    if role not in ("user", "assistant"):
        raise ValueError(f"kb_message.role phải là 'user' hoặc 'assistant', nhận {role!r}")
    if verdict and verdict not in WRITABLE_VERDICTS:
        raise ValueError(f"kb_message.verdict không hợp lệ: {verdict!r}")
    if verdict and verdict not in _LEGACY_VERDICTS:
        ensure_verdict_vocabulary(conn)
    message_id = new_id("kbm")
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_message (id, conversation_id, tenant_id, role, content, "
            "citations, verdict, tier, intent, scope_id, standalone_question, "
            "clarify_options, next_step, category_id, department_codes, turn_state) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (message_id, conversation_id, tenant_id, role, content,
             json.dumps(list(citations or []), ensure_ascii=False, default=str),
             verdict, tier, intent, int(scope_id) if scope_id else None,
             (standalone_question or "").strip() or None,
             json.dumps(list(clarify_options), ensure_ascii=False, default=str)
             if clarify_options else None,
             json.dumps(next_step, ensure_ascii=False, default=str) if next_step else None,
             int(category_id) if category_id else None, list(department_codes or ()) or None,
             json.dumps(turn_state, ensure_ascii=False, default=str) if turn_state else None),
        )
    conn.commit()
    return message_id


def list_messages(
    conn: Any, tenant_id: str, conversation_id: str, *, limit: int = LIST_LIMIT,
    newest: bool = False,
) -> list[dict[str, Any]]:
    """Oldest-first message window. ``newest=True`` keeps the LAST ``limit`` rows
    (still oldest-first): a history window must hold the turn being answered."""
    return kb_conversation_page.message_page(
        conn, tenant_id, conversation_id, limit=_clamp(limit), newest=newest)["messages"]


def list_message_page(
    conn: Any, tenant_id: str, conversation_id: str, *, limit: int = LIST_LIMIT,
    before: str | None = None,
) -> dict[str, Any]:
    """One keyset PAGE of a transcript, NEWEST page first (TD-0343): ``{messages
    (oldest-first), older_cursor, has_older}``. The route proves ownership first;
    the cursor only moves the window inside ONE conversation."""
    return kb_conversation_page.message_page(
        conn, tenant_id, conversation_id, limit=_clamp(limit), before=before)


def count_ask_backs(
    conn: Any, tenant_id: str, conversation_id: str, *, verdicts: Sequence[str],
) -> int:
    """Consecutive bot ask-backs since the last answered turn (R-31 budget).

    Walks the assistant rows newest-first and stops at the first verdict that is
    NOT an ask-back, so answering once resets the budget — the limit is "asked
    again 5 times in a row", not "asked 5 times ever".
    """
    wanted = {v for v in verdicts or () if v}
    if not wanted:
        return 0
    with conn.cursor() as cur:
        cur.execute(
            "SELECT verdict FROM kb_message "
            "WHERE conversation_id = %s AND tenant_id = %s AND role = 'assistant' "
            "ORDER BY created_at DESC, id DESC LIMIT %s",
            (conversation_id, tenant_id, MAX_LIST_LIMIT),
        )
        rows = cur.fetchall()
    count = 0
    for row in rows:
        if str(row["verdict"] or "") not in wanted:
            break
        count += 1
    return count


def sections_for_chunks(
    conn: Any, tenant_id: str, chunk_ids: Sequence[int],
) -> dict[int, int]:
    """``{chunk_id: section_id}`` for the given chunks — tenant-scoped.

    The retrieval contract (``knowledge.search``) returns ``section_path`` but not
    the section id, and the R-31 option list has to be stable across turns, so the
    id is read here. Read-only and joined through ``kb_collection``, so a chunk id
    from another tenant simply does not come back; chunks with no section (legacy
    ingest) are omitted, which makes the clarify rule skip them.
    """
    ids = sorted({int(c) for c in chunk_ids or () if c is not None})
    if not ids:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.id, c.section_id FROM kb_chunk c "
            "JOIN kb_document d ON d.id = c.document_id "
            "JOIN kb_collection col ON col.id = d.collection_id "
            "WHERE c.id = ANY(%s::bigint[]) AND col.tenant_id = %s "
            "  AND c.section_id IS NOT NULL",
            (ids, tenant_id),
        )
        return {int(r["id"]): int(r["section_id"]) for r in cur.fetchall()}


def trim_history_window(
    rows: Sequence[dict[str, Any]], *, window: int = HISTORY_WINDOW,
) -> list[dict[str, str]]:
    """Transcript rows → the model's bounded window ``[{role, content}]``. PURE.

    The three steps are exactly :func:`history_for_model`'s (drop blank rows, keep
    the last ``window``, then trim until the first row is a user turn — a Messages
    API requirement; refusal-only rows are kept, they are part of the conversation
    the user sees). Factored out so a caller that already holds the thread's rows
    (:func:`kb_answer_stages.history_rows`, which reads a wider
    :data:`FRAME_LOOKBACK` for the persona's frame policy) can derive the model
    window from them instead of issuing a second, narrower query.
    """
    msgs = [
        {"role": str(r["role"]), "content": str(r["content"] or "")}
        for r in rows if str((r or {}).get("content") or "").strip()
    ]
    msgs = msgs[-max(1, int(window)):]
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return msgs


def history_for_model(
    conn: Any, tenant_id: str, conversation_id: str, *, window: int = HISTORY_WINDOW,
) -> list[dict[str, str]]:
    """Last ``window`` turns as ``[{role, content}]``, trimmed so the first row is
    a user turn (Messages API requirement) and refusal-only rows are kept — they
    are part of the conversation the user sees."""
    rows = list_messages(conn, tenant_id, conversation_id,
                         limit=max(1, int(window)) * 4, newest=True)
    return trim_history_window(rows, window=window)


def get_message(conn: Any, tenant_id: str, message_id: str) -> dict[str, Any] | None:
    """Message + its conversation owner, for the feedback ownership check."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT m.id, m.conversation_id, m.role, c.user_sub "
            "FROM kb_message m JOIN kb_conversation c ON c.id = m.conversation_id "
            "WHERE m.id = %s AND m.tenant_id = %s",
            (message_id, tenant_id),
        )
        row = cur.fetchone()
    return dict(row) if row else None


# ── unanswered backlog + contact lookup ──────────────────────────────────────


def log_unanswered(
    conn: Any,
    tenant_id: str,
    *,
    question_redacted: str,
    reason: str,
    stopped_at_tier: str,
    intent: str,
    top_score: float | None = None,
) -> int | None:
    """Record a refusal in the backlog (ADR-0050 §5). Commits.

    ONE DOOR, so the "is this a documentation gap?" rule cannot be forgotten by a
    new tier. A row is written only when BOTH hold:

    * ``intent`` is in
      :data:`~services.runtime.ai.kb_answer_router.BACKLOG_INTENTS` — the employee
      asked a KNOWLEDGE question and we could not answer it. A greeting, a vent or
      a guard block means nothing is missing from the KB (measured 2026-10-12: 2 of
      4 rows from one test conversation were a joke request and a geography
      question). ``intent`` is REQUIRED, so a caller cannot opt out by omission.
    * the QUESTION is not off-corpus and not about the asker's own record (R-15,
      :mod:`~services.runtime.ai.kb_intent_guards`). The intent check alone cannot
      see those two: the router labels them ``policy_question`` whenever the kNN
      stays under its deliberately-high short-circuit bar, which is most of the
      time — measured on the retrieval bench 2026-10-16, EVERY ``out_of_scope``
      turn filed a documentation hole. ``kb_answer_frames.refuse`` classifies and
      skips first; this is the generic backstop for any other caller. A real
      content gap is untouched: "Long Châu có quy định nghỉ phép năm không"
      matches neither recogniser and is still filed.

    Best-effort otherwise: the reply has already been produced, so a backlog write
    failure must not retract a correct refusal. The failure is logged at ERROR (it
    is a lost improvement signal, not a user-visible fault) and ``None`` returned.
    """
    from .kb_answer_router import BACKLOG_INTENTS
    from .kb_intent_guards import asks_about_own_record, off_corpus_class

    if intent not in BACKLOG_INTENTS:
        logger.info("kb_unanswered skipped: intent=%s is not a documentation gap "
                    "(tenant=%s tier=%s)", intent, tenant_id, stopped_at_tier)
        return None
    off_corpus = off_corpus_class(question_redacted)
    if off_corpus or asks_about_own_record(question_redacted):
        logger.info("kb_unanswered skipped: question class=%s is not a "
                    "documentation gap (tenant=%s tier=%s)",
                    off_corpus or "own_record", tenant_id, stopped_at_tier)
        return None
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_unanswered (tenant_id, question_redacted, reason, "
                "stopped_at_tier, top_score) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (tenant_id, question_redacted, reason, stopped_at_tier,
                 float(top_score) if top_score is not None else None),
            )
            row_id = int(cur.fetchone()["id"])
        conn.commit()
        return row_id
    except Exception as exc:  # noqa: BLE001 — see docstring: never retract the refusal
        logger.error("kb_unanswered write failed (tenant=%s tier=%s): %s",
                     tenant_id, stopped_at_tier, exc)
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001 — cleanup only
            logger.debug("kb_unanswered rollback failed", exc_info=True)
        return None


def list_unanswered(
    conn: Any, tenant_id: str, *, limit: int = LIST_LIMIT, include_resolved: bool = False,
) -> list[dict[str, Any]]:
    """Backlog for the KB admin screen (R-07), newest first."""
    clause = "" if include_resolved else " AND resolved_at IS NULL"
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, question_redacted, reason, stopped_at_tier, top_score, "
            "       created_at, resolved_at FROM kb_unanswered "
            f"WHERE tenant_id = %s{clause} ORDER BY created_at DESC, id DESC LIMIT %s",
            (tenant_id, _clamp(limit)),
        )
        return [dict(r) for r in cur.fetchall()]


def owner_contact_for(conn: Any, tenant_id: str, document_ids: Sequence[int]) -> str:
    """The owner contact for ``document_ids`` — in CITATION ORDER, not id order (R-14).

    Still a door, because the ANSWERED path (``kb_answer_progressive``) hands it the
    answer's citations already in order; what changed is the RULE behind it. It used to
    be *"lowest document id wins"* — the corpus' ingest order, which answers "which
    document was uploaded first", never "whose subject is this" — and it is now the
    cascade of :func:`services.runtime.ai.kb_contact.resolve_contact`: the first CITED
    document that declares an owner → that leading document's category → the tenant's
    general contact. Fixing the rule HERE rather than at each call site is what stops a
    caller from keeping the old behaviour by accident.

    Returns the value only. A caller that must also SAY which basis it got (so a
    general contact is never mistaken for a department's own) calls
    :func:`kb_contact.resolve_contact` and reads ``Contact.basis``.
    """
    return kb_contact.resolve_contact(conn, tenant_id, citations=document_ids).value


__all__ = [
    "FRAME_LOOKBACK", "HISTORY_WINDOW", "LIST_LIMIT", "MAX_LIST_LIMIT", "TITLE_CHARS",
    "WRITABLE_VERDICTS",
    "count_ask_backs", "create_conversation", "ensure_verdict_vocabulary",
    "get_conversation", "get_message", "history_for_model",
    "insert_message", "list_conversations", "list_message_page", "list_messages",
    "list_unanswered", "log_unanswered", "new_id", "owner_contact_for",
    "sections_for_chunks", "set_conversation_scope",
    "touch_conversation", "trim_history_window",
]
