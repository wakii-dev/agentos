"""Wire the verified-answer cache + singleflight + FAQ-promote into the KB cascade.

This is the Stage-2 wiring of the Stage-1 libraries (:mod:`answer_cache`,
:mod:`singleflight`) into :mod:`kb_answer` / :mod:`kb_answer_stages`. It lives in
its OWN module because ``kb_answer_stages`` is at the 500-LOC budget — and because
the cascade files should read as the ORDER of decisions, not the cache mechanics.

Harness mapping (``.kiro/steering/rules.md`` §0): this is an **Orchestration**
optimisation (fewer LLM calls) that keeps every T2 invariant intact —

* **read** (``cache_read`` → :func:`answer_cache.get`) re-proves per-asker ACL
  (R-2) + source-version freshness (R-3) on every hit, so a replay is never served
  to someone who cannot see the evidence, nor from a superseded source;
* **emit** (``emit_hit``) produces the SAME frames a fresh T2 answer emits (one
  ``delta`` + one ``done``) through the one :func:`kb_answer_frames.emit_done`
  door — same persistence, same tier metric — only the ``tier`` is ``T2_cache``
  (the FE renders by ``verdict``/``reply``/``citations``, never ``tier``). The
  persona FRAME is re-applied per hit from the asking conversation's prior
  replies, because the stored artifact is the frame-less body (G1);
* **singleflight** (:func:`compose_singleflight`) collapses N concurrent identical
  misses onto ONE composer call (R-5); the shared value is a :class:`ComposeOutcome`
  with NO per-caller fields, so each caller still emits its own ``turn_id`` frame;
* **write** (:func:`cache_write`) stores ONLY a Verifier + output-guard certified
  ``answered`` turn (R-1), and only its ``body`` — never a persona-wrapped reply;
* **promote** (:func:`note_hit`) counts answered hits per key in a rolling window
  and, at the threshold, surfaces a ``kb_faq`` CANDIDATE through the publish gate
  (R-7) for human review.

The cache ``scope_id`` is the PRE-retrieval ``requested`` scope (stable at both
read and write); the stored *display* scope is the resolved one. Everything is
fail-safe: Redis down ⇒ miss/no-op, never an exception that could take a turn down.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Callable

from . import answer_cache as ac
from . import kb_answer_citations as citations_mod
from . import kb_answer_frames as frames
from . import kb_display
from . import kb_formulations as formulations
from . import kb_scope as scope_mod
from .singleflight import singleflight

logger = logging.getLogger("agentos.runtime.ai.kb_answer_cache")

#: :class:`ComposeOutcome` kinds — the four terminal shapes T2 compose can take.
ANSWERED = "answered"
NO_ANSWER = "no_answer"
VERIFY_FAILED = "verify_failed"
GUARD_BLOCKED = "guard_blocked"


@dataclass(frozen=True)
class ComposeOutcome:
    """Result of ONE T2 compute (``_compose_once``), shareable across singleflight
    callers because it carries NO per-caller identity (``turn_id``/``message_id``
    are added by each caller's :func:`kb_answer_frames.emit_done`).

    * ``ANSWERED`` → ``reply`` + ``body`` + ``citations`` + ``contact`` +
      ``cited_chunk_ids`` (for the cache write).
    * ``NO_ANSWER`` / ``VERIFY_FAILED`` / ``GUARD_BLOCKED`` → ``reason`` for the
      backlog; the display copy is a deterministic constant rebuilt by the emitter.

    Two text fields, on purpose (kb-dialog-quality G1):

    ``reply``
        the display text for **the caller that composed it** — persona-WRAPPED,
        so it carries that conversation's opener/closer. Per-caller by nature.
    ``body``
        the same verified display text with **no frame at all**. This is the only
        one that may be cached (:func:`cache_write`) or re-framed for another
        thread, because the frame is a function of the conversation, not of the
        answer.

    ⚠ ``reply`` is therefore NOT safe to replay to a different caller. The live T2
    path does not share outcomes (``kb_answer_stages.compose`` calls
    ``kb_answer_progressive.stream_compose`` directly, so every outcome is produced
    by the turn that emits it); whoever restores :func:`compose_singleflight` on
    that path must re-wrap ``body`` per follower instead of replaying ``reply``.
    """

    kind: str
    reply: str = ""
    body: str = ""
    citations: tuple[dict[str, Any], ...] = ()
    contact: str = ""
    cited_chunk_ids: tuple[int, ...] = ()
    reason: str = ""

    def to_json(self) -> str:
        return json.dumps({
            "kind": self.kind, "reply": self.reply, "body": self.body,
            "citations": list(self.citations),
            "contact": self.contact, "cited_chunk_ids": list(self.cited_chunk_ids),
            "reason": self.reason,
        }, ensure_ascii=False, default=str)

    @classmethod
    def from_json(cls, raw: str) -> "ComposeOutcome | None":
        try:
            d = json.loads(raw)
        except (TypeError, ValueError):
            return None
        if not isinstance(d, dict) or "kind" not in d:
            return None
        return cls(
            kind=str(d["kind"]), reply=str(d.get("reply") or ""),
            body=str(d.get("body") or ""),
            citations=tuple(d.get("citations") or ()),
            contact=str(d.get("contact") or ""),
            cited_chunk_ids=tuple(int(x) for x in d.get("cited_chunk_ids") or ()),
            reason=str(d.get("reason") or ""),
        )


# ── settings seam ─────────────────────────────────────────────────────────────
def _setting(name: str, default: Any) -> Any:
    from services.api.config import settings

    return getattr(settings, name, default)


# ── scope key (pre-retrieval, stable) ─────────────────────────────────────────
def cache_scope_id(requested: scope_mod.RequestedScope) -> int | None:
    """The ``scope_id`` for the cache key: the scope KNOWN before retrieval (R-30
    bases). Stable at read AND write, so a repeat of the same question keys the
    same entry. ``None`` for an open question — the per-asker ACL re-check on
    ``get`` is what then keeps one asker's answer from reaching another.

    ⚠ R-3 (do not "optimise" this): retrieval widened to the asker's ANCESTOR
    CHAIN (:func:`kb_topic_closure.retrieval_scope_ids`), but this key stays the
    asker's OWN scope. Two employees in SIBLING units share an ancestor and
    therefore share part of their evidence pool, yet their pools are not equal —
    each also sees its own unit's documents. Keying on an ancestor id would serve
    one unit's answer to the other (silent-wrong at the applicability boundary).
    If sharing between scopes is ever wanted, the key must become a hash of the
    WHOLE chain, never a single ancestor id (spec §Design 1.3).
    """
    return requested.scope.id if requested.scope else None


# ── eligibility: ONE function decides whether this turn may touch the cache ───
def cache_eligible(turn: Any, *, section_id: int | None, mock: bool) -> bool:
    """May this turn READ or WRITE the verified-answer cache? (R-2)

    ONE decision, used by both sides — the read before retrieval and the write-back
    after T2 — so the two can never disagree (a turn that must not be SERVED from
    the cache must not FEED it either: its answer is only correct inside this
    thread). Three reasons to stay out:

    ``section_id``
        the user answered an R-31 ask-back, so the answer comes from ONE chosen
        section — not a reusable answer to the question as asked.
    ``mock``
        the keyless developer path; deterministic, not user-facing.
    a topic ANCHOR (:func:`kb_followup_topic.anchor`)
        the turn is a FOLLOW-UP inside an established thread (TD-0453, HR #16):
        "ai được hưởng chính sách này" means whatever the thread last settled, and
        the cache key is ``(tenant, normalised question, scope)`` — it carries no
        anchor, so a cached answer composed under a DIFFERENT subject would be
        replayed verbatim. That is silent-wrong at the worst place: the employee
        cannot see that the subject changed under them. OQ-1 (B, 2026-10-17) chose
        "skip the cache" over "put the anchor in the key": an anchored turn is
        already answered from the thread's own documents (R-4 narrowing), so the
        entry it would key is not reusable by anyone else anyway.

    Costs no query: the anchor comes from the transcript rows
    ``kb_answer_stages.history_rows`` already memoised for this turn.
    """
    if section_id is not None or mock:
        return False
    from . import kb_followup_topic as followup

    found = followup.anchor(turn)
    if found is None:
        return True
    logger.info("kb turn %s: follow-up on an established topic — answer cache "
                "bypassed (R-2)", getattr(turn, "turn_id", "?"))
    return False


# ── read ──────────────────────────────────────────────────────────────────────
def cache_read(turn: Any, *, scope_id: int | None) -> "ac.CachedAnswer | None":
    """R-1/R-2/R-3 read on the post-rewrite standalone question. ``None`` on
    miss/stale/acl_miss/disabled (all fail-safe inside :func:`answer_cache.get`).

    Keys on the RESOLVED formulation (:func:`kb_formulations.resolved_question`),
    not on what the employee typed, and that is a correctness requirement rather
    than a hit-rate choice: "Còn Điện thì sao?" means a different question in every
    thread, so an entry keyed on those words would be replayed to someone who meant
    something else. The thread-dependent part of the meaning is exactly what the
    rewrite resolved away (and a follow-up on an established TOPIC does not touch
    the cache at all — :func:`cache_eligible`).
    """
    return ac.get(
        turn.conn, tenant_id=turn.tenant_id, question=formulations.resolved_question(turn),
        scope_id=scope_id, groups=turn.groups, roles=turn.roles,
    )


def _resolution_from_scope(scope: dict[str, Any] | None) -> scope_mod.ScopeResolution | None:
    """Rebuild a minimal :class:`ScopeResolution` from a stored ``as_option()`` dict
    so :func:`emit_done` renders the cached answer's ``scope`` byte-identically. Only
    ``id``/``label`` are needed (that is all ``as_option`` carries)."""
    if not scope:
        return None
    try:
        row = scope_mod.ScopeRow(
            id=int(scope["id"]), tenant_id=None, business_unit=None,
            label=str(scope.get("label") or ""),
        )
    except (KeyError, TypeError, ValueError):
        return None
    return scope_mod.ScopeResolution(scope_mod.STATUS_RESOLVED, scope=row, options=(row,))


def emit_hit(turn: Any, hit: "ac.CachedAnswer", *, scope_id: int | None,
             prior_replies: Sequence[str]) -> Iterator[dict[str, Any]]:
    """Emit the SAME frames a fresh T2 answered turn emits — one ``delta`` then one
    authoritative ``done`` — through :func:`emit_done` (same persistence + tier
    metric), with tier ``T2_cache`` and verdict ``answered`` (R-1). After the answer
    is delivered, record the hit for FAQ promotion (R-7), best-effort.

    The persona frame is applied HERE, not read from the entry (kb-dialog-quality
    G1): the stored artifact is the frame-less ``hit.body``, and the ONE display
    door (:func:`kb_display.display_reply`, R-10) decides this THREAD's
    opener/closer from what Tím already said in it (``prior_replies``) — and drops
    a frame line the stored body carried, so a replay cannot greet twice. That is
    what stops a replay from greeting a conversation that already had its greeting
    — the whole point of the frame being a function of the conversation.
    ``prior_replies`` has NO default so a new call site cannot quietly skip the
    plumbing and reintroduce the defect (fail-loud, rules.md §0 invariant 4); it
    comes from the caller because ``kb_answer_stages`` imports this module (an
    import cycle the other way).

    One string is built and used for BOTH frames, so ``done.reply`` is byte-identical
    to the streamed delta text, exactly as the composer path guarantees.
    """
    reply = kb_display.display_reply(
        hit.body, turn_id=turn.turn_id, question=formulations.resolved_question(turn),
        prior_replies=prior_replies)
    resolution = _resolution_from_scope(hit.scope)
    yield {"event": "delta", "data": {"text": reply}}
    yield frames.emit_done(
        turn, reply=reply, verdict=frames.VERDICT_ANSWERED, tier=frames.TIER_CACHE,
        resolution=resolution, citations=list(hit.citations), contact=hit.contact,
    )
    note_hit(turn, hit, scope_id=scope_id)


# ── singleflight the T2 compute (R-5) ─────────────────────────────────────────
def compose_singleflight(
    turn: Any, *, scope_id: int | None, compute: Callable[[], ComposeOutcome],
    visible_chunk_ids: set[int],
) -> ComposeOutcome:
    """Run ``compute`` (the T2 LLM compose + verifier + output guard) at most once
    across concurrent callers of the same ``(question, scope)`` key, sharing the
    :class:`ComposeOutcome` (R-5). Falls back to a direct ``compute`` when the key
    cannot be built or the shared value cannot be decoded (never a double-charge of
    correctness — only ever an extra composer call in a degraded edge).

    ``visible_chunk_ids`` is the set of chunk ids THIS asker could actually retrieve
    (their ACL-filtered candidate set). The singleflight key omits groups/roles —
    exactly like the stored cache key — so a different-permission asker CAN collide
    here; serving a FOLLOWER the leader's ANSWERED reply + citations would leak
    evidence they cannot see (the per-asker ACL re-check that protects the stored
    cache ``get`` does not run on this hot path). So an answered shared outcome is
    kept only when every cited chunk is in ``visible_chunk_ids``; otherwise this asker
    recomputes on its own evidence (R-2). The leader — and any same-permission
    follower — pass cheaply, since their cited chunks are a subset of their own hits.
    """
    try:
        key = ac.lookup_key(
            turn.tenant_id, ac.normalize_question(formulations.resolved_question(turn)), scope_id)
    except Exception as exc:  # noqa: BLE001 — key build must never break a turn
        logger.debug("kb_answer_cache: lookup_key failed, composing directly: %s", exc)
        return compute()
    wait_s = float(_setting("singleflight_wait_s", 60.0))
    outcome = singleflight(
        key, compute, wait_s=wait_s,
        serialize=lambda o: o.to_json(), deserialize=ComposeOutcome.from_json,
        redis=ac._redis(),
    )
    if not isinstance(outcome, ComposeOutcome):
        return compute()
    if (outcome.kind == ANSWERED and outcome.cited_chunk_ids
            and not set(outcome.cited_chunk_ids) <= set(visible_chunk_ids)):
        logger.info("kb_answer_cache: singleflight share cites chunk(s) invisible to "
                    "this asker — recomposing on own evidence (R-2)")
        return compute()
    return outcome


# ── write (R-1): only a certified answered turn ───────────────────────────────
def cache_write(
    turn: Any, outcome: ComposeOutcome, *, scope_id: int | None,
    resolution: scope_mod.ScopeResolution | None,
) -> None:
    """Store a Verifier + output-guard certified ``answered`` turn (R-1). The key
    scope is the pre-retrieval ``scope_id``; the stored *display* scope is the
    resolved one. No-op for any non-answered outcome. Fail-safe inside
    :func:`answer_cache.put` (Redis down / unresolvable chunk ⇒ ``False``).

    Stores ``outcome.body`` — the verified display text WITHOUT the persona frame
    (kb-dialog-quality G1). Never ``outcome.reply``: that one carries THIS
    conversation's opener/closer, and replaying it into other threads is exactly
    the defect this fixes. An answered outcome with an empty ``body`` means the
    compose path stopped carrying it, so nothing is cached and the gap is logged at
    ERROR rather than silently re-caching a frame (the answer itself has already
    been delivered — failing the turn here would retract a correct answer).
    """
    if outcome.kind != ANSWERED:
        return
    if not citations_mod.valid_citations(list(outcome.citations)):
        # T-11: ``emit_done`` holds this turn (no source) — never cache it either.
        logger.warning("kb_answer_cache: answered outcome has no valid citation — not cached")
        return
    from . import kb_answer_calc as calc_mod   # lazy: only this write needs it

    if calc_mod.proven_calcs(turn):
        # #2871: a ``kb_calc`` total was shown in this body. A replay runs neither
        # the judge nor the display switch, so such a body is never stored —
        # switching the display off (or tightening the judge) then needs no cache
        # rotation to take effect.
        logger.info("kb_answer_cache: body carries a computed kb_calc total — not cached")
        return
    if not outcome.body.strip():
        logger.error("kb_answer_cache: answered outcome carries no frame-less body "
                     "— not cached (ComposeOutcome.body plumbing missing?)")
        return
    scope_opt = (resolution.scope.as_option()
                 if resolution is not None and resolution.scope is not None else None)
    answer = ac.CachedAnswer(
        body=outcome.body, verdict=frames.VERDICT_ANSWERED, tier=frames.TIER_COMPOSER,
        scope=scope_opt, citations=tuple(outcome.citations), contact=outcome.contact,
    )
    ac.put(
        turn.conn, tenant_id=turn.tenant_id, question=formulations.resolved_question(turn),
        scope_id=scope_id, answer=answer, verified_and_guarded=True,
        cited_chunk_ids=outcome.cited_chunk_ids or None,
    )


# ── FAQ promotion (R-7): count answered hits, surface a candidate at the floor ─
def _promote_key(tenant_id: str, question: str, scope_id: int | None) -> str:
    return "promote:" + ac.lookup_key(tenant_id, ac.normalize_question(question), scope_id)


def note_hit(turn: Any, hit: "ac.CachedAnswer", *, scope_id: int | None) -> None:
    """Increment the rolling answered-hit counter for this key; at
    ``faq_promote_min_hits`` surface a ``kb_faq`` CANDIDATE once (R-7). Entirely
    best-effort: a Redis or promote fault must never affect the delivered answer."""
    try:
        client = ac._redis()
        if client is None:
            return
        min_hits = int(_setting("faq_promote_min_hits", 5))
        window_days = int(_setting("faq_promote_window_days", 30))
        key = _promote_key(turn.tenant_id, formulations.resolved_question(turn), scope_id)
        n = int(client.incr(key))
        if n == 1:
            client.expire(key, max(1, window_days) * 86400)
    except Exception as exc:  # noqa: BLE001 — counter is best-effort
        logger.debug("kb_answer_cache: promote counter failed: %s", exc)
        return
    if n != min_hits:   # promote exactly once, at the floor (find_existing is the backstop)
        return
    _promote(turn, hit)


def _promote(turn: Any, hit: "ac.CachedAnswer") -> None:
    """Create the candidate FAQ, SAVEPOINT-isolated so a promote failure can never
    poison the turn's transaction (the answer has already been delivered)."""
    if not hit.citations:
        return
    top = hit.citations[0]
    document_id = top.get("document_id")
    if not document_id:
        return
    section_path = str(top.get("section_path") or "")
    conn = turn.conn
    try:
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT kb_cache_promote")
    except Exception as exc:  # noqa: BLE001 — if we cannot savepoint, do not risk the turn
        logger.debug("kb_answer_cache: promote savepoint failed: %s", exc)
        return
    try:
        from services.runtime.knowledge import faq_promote

        faq_id = faq_promote.promote_cached_question(
            conn, turn.tenant_id, question=formulations.resolved_question(turn),
            document_id=int(document_id), section_path=section_path)
        with conn.cursor() as cur:
            cur.execute("RELEASE SAVEPOINT kb_cache_promote")
        if faq_id is not None:
            logger.info("kb cache-promote: tenant=%s doc=%s → candidate faq %s",
                        turn.tenant_id, document_id, faq_id)
    except Exception as exc:  # noqa: BLE001 — promote is best-effort; never break the turn
        logger.warning("kb cache-promote failed tenant=%s doc=%s: %s",
                       turn.tenant_id, document_id, exc)
        try:
            with conn.cursor() as cur:
                cur.execute("ROLLBACK TO SAVEPOINT kb_cache_promote")
        except Exception:  # noqa: BLE001 — cleanup only
            logger.debug("kb_answer_cache: promote rollback failed", exc_info=True)


__all__ = [
    "ANSWERED", "GUARD_BLOCKED", "NO_ANSWER", "VERIFY_FAILED",
    "ComposeOutcome", "cache_eligible", "cache_read", "cache_scope_id",
    "cache_write", "compose_singleflight", "emit_hit", "note_hit",
]
