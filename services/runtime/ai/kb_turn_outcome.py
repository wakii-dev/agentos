"""Every KB turn leaves exactly ONE terminal outcome (R-6, wave 2).

Spec ``kb-quality-wave-2`` §Design D-1 · harness component 6 (Observability).

**The defect (N6 / E-13).** 13 of the 347 real turns left a user row, **no**
assistant row and **no** ``kb_unanswered`` row — the employee asked, the turn
died mid-flight (client navigated away, SSE dropped, the task was cancelled, an
unexpected exception), and nothing recorded that it had ever happened.
``ai_invocations`` proved it: exactly ``334 = 347 - 13`` ``guard.input`` calls.
Those turns were invisible to every quality number we have, which is the worst
property a measurement can have — the failures that silently vanish are the ones
nobody fixes.

**The fix.** The outcome is written in a ``finally``, on the turn's **own user
row** (``kb_message.outcome`` / ``outcome_reason``, added by
``migrations/kb_quality_wave2``), so it cannot depend on a reply being produced.
An aborted turn is exactly the turn that never produces an assistant row, which
is why the column could not live there (stage-1 schema handoff §3).

R-6's audit is then literally its own wording::

    SELECT count(*) FROM kb_message WHERE role = 'user' AND outcome IS NULL;   -- = 0

backed by ``idx_kb_message_turn_open``.

**Shape of the fix.** :func:`recording` wraps the cascade generator instead of
adding bookkeeping to each of its ~12 exit points. One wrapper sees every
terminal frame, every exception AND ``GeneratorExit`` (``yield from`` propagates
``close()`` into it), so no tier can forget to report and the cascade file keeps
one call. The write is **write-once** (``AND outcome IS NULL``): a replay or a
double-submit can never overwrite how a turn actually ended.

**R-1 (spec ``kb-harness-hardening``).** The same wrapper shape answers the
neighbouring defect: a turn killed by a FAILED HARNESS LEG (retrieval, embedding,
DB, the LLM out of retries) was reported to the employee as "chưa tìm thấy văn
bản" and filed in ``kb_unanswered`` — our own outage counted as a hole in the
corpus, and invisible in every quality number. :func:`shielding` converts a
CLASSIFIED leg failure (:func:`infra_stage`) into the surface's "đang bận" frame
with verdict :data:`OUTCOME_INFRA_ERROR`, no backlog row, and the leg recorded on
``agentos_kb_infra_error_total{stage}`` + ``kb_message.outcome_reason``.

**R-13 (same spec).** The per-turn STATISTICS dimensions (:func:`dimensions`) are
the other thing a finished turn records about itself, so they are derived here and
written through the one ``kb_message`` door.
"""
from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

from . import metrics as _ai_metrics

from services.runtime.migrations.kb_harness_hardening import INFRA_ERROR

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: ``kb_message.outcome`` for a turn that produced no terminal frame. The
#: vocabulary is owned by the migration (``kb_quality_wave2.TURN_OUTCOMES`` =
#: the 5 verdicts + ``aborted``) and enforced by ``kb_message_outcome_chk``; a
#: finished turn's outcome IS its verdict, which is why only this one extra value
#: exists.
OUTCOME_ABORTED = "aborted"

#: ``kb_message.outcome`` **and** ``.verdict`` for a turn a failed harness leg
#: ended (R-1). Imported from the migration that owns BOTH CHECK vocabularies, so
#: the writer and the database cannot drift apart.
OUTCOME_INFRA_ERROR = INFRA_ERROR

#: The harness legs a turn-ending infrastructure failure can come from. Mirrored —
#: as a literal, so the scrape path stays import-light — by
#: ``knowledge.metrics.INFRA_STAGES``, which bounds the metric's label space; a
#: test pins the two together.
STAGE_RETRIEVAL = "retrieval"
STAGE_EMBEDDING = "embedding"
STAGE_RERANK = "rerank"
STAGE_DB = "db"
STAGE_LLM = "llm"
INFRA_STAGES = (STAGE_RETRIEVAL, STAGE_EMBEDDING, STAGE_RERANK, STAGE_DB, STAGE_LLM)

#: Machine reasons. ``turn_aborted`` = the consumer closed the stream (the E-13
#: class). ``turn_failed`` = an exception escaped the cascade. Deliberately NOT
#: the migration's ``backfill_from_assistant`` / ``backfill_no_assistant``, which
#: mean "derived from history, not observed" (stage-1 schema handoff §3).
REASON_ABORTED = "turn_aborted"
REASON_FAILED = "turn_failed"

def infra_reason(stage: str) -> str:
    """``kb_message.outcome_reason`` for an :data:`OUTCOME_INFRA_ERROR` turn: WHICH
    leg failed, derived from the stage so the reason code and the metric label can
    never name different things."""
    return f"infra_{stage}"


#: Where :func:`shielding` parks that reason for :func:`recording` to write. A plain
#: instance attribute on the turn, exactly as ``kb_answer_stages._HISTORY_ATTR`` and
#: ``kb_followup_topic._ANCHOR_ATTR`` do it: the field belongs on ``KbTurn``, but
#: that dataclass lives in ``kb_answer_frames``, which sits at its LOC budget. The
#: lifetime is the turn's, so nothing leaks between turns.
_INFRA_ATTR = "_kb_infra_reason"

#: Same parking shape for the R-7 verification note (:func:`park_verification`).
_VERIFY_ATTR = "_kb_verify_note"

#: Hard cap on that note. ``outcome_reason`` is a TEXT column read by operators and
#: by the next wave's measurement query, not a log sink.
VERIFY_NOTE_CHARS = 160


def park_verification(turn: Any, *, reason: str, offences: Any = (),
                      outcome: str = "", shadow: str = "") -> str:
    """Park WHY a turn failed verification, for :func:`recording` to persist (R-7).

    Stage-0 §c.1 measured the hole this closes: 55 real ``verify_failed`` turns
    carry 4 distinct templated refusals and 0 citations, so R-7's "measure the
    conjunction set on real turns before enabling it" could not be computed at all.

    **Structure only — never answer text.** The note carries the failure reason, how
    many offences there were, the (line, sentence) coordinates of the first few, and
    the prune's outcome label. It deliberately does NOT carry the offending
    sentence: by this point the streamed answer has had its redaction sentinels
    RESTORED to the employee's real values (``gateway.stream_unredact``), so
    persisting it would write PII into a column nobody treats as sensitive (§4,
    §13.5). The sentence itself stays where it already is — the WARNING log line —
    and the turn id in this row is how a human joins the two.

    Returns the note (bounded to :data:`VERIFY_NOTE_CHARS`) and parks it; a turn
    that never fails verification parks nothing, so ``outcome_reason`` stays NULL
    for every normal turn exactly as before.
    """
    located = [f"{o.line_index}.{o.sentence_index}" for o in tuple(offences)[:4]
               if getattr(o, "line_index", -1) >= 0]
    parts = [f"verify_failed:{reason}", f"offences={len(tuple(offences))}"]
    if located:
        parts.append("at=" + ",".join(located))
    if outcome:
        parts.append(f"salvage={outcome}")
    if shadow:
        parts.append(f"shadow={shadow}")
    note = ";".join(parts)[:VERIFY_NOTE_CHARS]
    setattr(turn, _VERIFY_ATTR, note)
    return note


#: #2835 — an ANSWERED turn where a calculation was attempted and no proven total
#: shipped: the verdict stays ``answered`` (owner Q2: no new verdict), the gap line is
#: shown, and this reason makes the gap measurable on ``kb_message.outcome_reason``.
REASON_CALC_NOT_COMPUTED = "calc_not_computed"


def park_calc_gap(turn: Any, *, stage: str, said: bool = True, detail: str = "") -> str:
    """Count the missing total; when it was SAID to the employee (``said``), also
    park :data:`REASON_CALC_NOT_COMPUTED` (+ ``:detail``, #2884) for :func:`recording`.
    A question that only looks like a calculation (``said=False``) is counted and
    nothing else — its turn is a plain ``answered``."""
    from services.runtime.knowledge.metrics_extra import KB_CALC_NOT_COMPUTED

    try:
        KB_CALC_NOT_COMPUTED.labels(stage=stage).inc()
    except Exception:  # noqa: BLE001 — metrics are best-effort, never fatal
        logger.debug("kb calc gap metric emit failed", exc_info=True)
    if not said:
        return ""
    note = f"{REASON_CALC_NOT_COMPUTED}:{detail}" if detail else REASON_CALC_NOT_COMPUTED
    setattr(turn, _VERIFY_ATTR, note[:VERIFY_NOTE_CHARS])
    return note[:VERIFY_NOTE_CHARS]


#: #2867/#2871 — an ANSWERED turn where a computed total was WITHHELD because its
#: formula could not be fully checked (the gap line is what the employee saw).
REASON_CALC_UNIT_DOUBT = "calc_unit_doubt"


def park_calc_doubt(turn: Any, kinds: Any) -> str:
    """Count each doubt ``kind`` and park ``calc_unit_doubt:<kinds>`` for
    :func:`recording` — that total was NOT shown, and the row says which check
    could not judge it.

    Overwrites the turn's note (last writer wins), on purpose: it runs right after
    :func:`park_calc_gap` and refines ``calc_not_computed`` into the reason for the
    gap. :func:`park_verification` writes only before a ``VERIFY_FAILED`` return (no
    block is built after it)."""
    from services.runtime.knowledge.metrics_extra import KB_CALC_UNIT_DOUBT

    for kind in kinds:
        try:
            KB_CALC_UNIT_DOUBT.labels(kind=kind).inc()
        except Exception:  # noqa: BLE001 — metrics are best-effort, never fatal
            logger.debug("kb calc unit doubt metric emit failed", exc_info=True)
    note = f"{REASON_CALC_UNIT_DOUBT}:{','.join(kinds)}"[:VERIFY_NOTE_CHARS]
    setattr(turn, _VERIFY_ATTR, note)
    return note


#: #2871 — an ANSWERED turn where a ``kb_calc`` total passed every check and was
#: withheld ONLY because showing is switched off (``AGENTOS_KB_CALC_DISPLAY``).
REASON_CALC_DISPLAY_OFF = "calc_display_off"


def park_calc_withheld(turn: Any, reasons: Any) -> str:
    """Count every ``kb_calc`` run this turn kept and did not show (bounded
    ``reason``); when one of them is ``display_off`` park
    :data:`REASON_CALC_DISPLAY_OFF` — the row then says "a checked total existed",
    which is the number the owner needs before switching the display back on. Runs
    last (after :func:`park_calc_gap` / :func:`park_calc_doubt`), so it wins the note."""
    from services.runtime.knowledge.metrics_extra import KB_CALC_WITHHELD

    for reason in reasons:
        try:
            KB_CALC_WITHHELD.labels(reason=reason).inc()
        except Exception:  # noqa: BLE001 — metrics are best-effort, never fatal
            logger.debug("kb calc withheld metric emit failed", exc_info=True)
    if "display_off" not in reasons:
        return ""
    setattr(turn, _VERIFY_ATTR, REASON_CALC_DISPLAY_OFF)
    return REASON_CALC_DISPLAY_OFF


class InfraFailure(Exception):
    """A harness LEG could not run (R-1) — raised AT the leg, so the stage is
    observed rather than guessed from a generic exception type.

    ``stage`` ∈ :data:`INFRA_STAGES`. An exception rather than a return value
    because every leg sits several frames below the cascade and the intervening
    code has nothing useful to do with the news; :func:`shielding` is the one place
    that turns it into the terminal frame the employee sees.
    """

    def __init__(self, stage: str, cause: object = "") -> None:
        self.stage = stage
        super().__init__(f"kb infra failure in {stage}: {cause}" if cause
                         else f"kb infra failure in {stage}")


TURN_OUTCOME = _ai_metrics.KB_TURN_OUTCOME  # declared once in ai/metrics.py (T-3)
TURN_OUTCOME_LOST = _ai_metrics.KB_TURN_OUTCOME_LOST  # declared once in ai/metrics.py (T-3)

_UPDATE = (
    "UPDATE kb_message SET outcome = %s, outcome_reason = %s "
    "WHERE id = %s AND tenant_id = %s AND role = 'user' AND outcome IS NULL"
)


def record(
    conn: Any, tenant_id: str, message_id: str | None, *,
    outcome: str, reason: str | None = None,
) -> bool:
    """Write the terminal outcome on one USER row. Idempotent; never raises.

    Write-once by predicate (``AND outcome IS NULL``), so the first observation
    of a turn's end is the one that stands.

    ``reason`` stays NULL for a turn that ended normally — its outcome IS its
    verdict and needs no explanation. A non-NULL reason therefore means "this
    turn did not finish" (:data:`REASON_ABORTED` / :data:`REASON_FAILED`), "a
    harness leg failed" (:func:`infra_reason`, R-1) or "derived, not observed"
    (the migration's ``backfill_*`` codes).

    Why it is allowed to swallow: this runs in a ``finally``, often while another
    exception is in flight or during ``GeneratorExit`` teardown. Raising here
    would REPLACE the real failure with a bookkeeping error — and an observability
    write must never be the reason a turn fails. It is therefore fail-loud in the
    only way that is safe at this point: ``agentos_kb_turn_outcome_lost_total``
    plus an ERROR log, so a lost outcome shows up as the R-6 gap it is instead of
    passing silently.

    One retry after a rollback: on the abort path the pooled connection can be
    sitting in a transaction the aborted statement left broken, where every
    statement fails until it is rolled back. Everything worth keeping is already
    committed at this point (``insert_message`` commits the user row, and
    ``emit_done`` commits the assistant row), so the rollback discards nothing.
    """
    if not message_id:
        return False
    params = (outcome, reason, message_id, tenant_id)
    for attempt in (1, 2):
        try:
            with conn.cursor() as cur:
                cur.execute(_UPDATE, params)
                written = cur.rowcount
            conn.commit()
            if written:
                TURN_OUTCOME.labels(outcome=outcome).inc()
            return bool(written)
        except Exception as exc:  # noqa: BLE001 — see docstring (finally-safe)
            if attempt == 1:
                try:
                    conn.rollback()
                except Exception:  # noqa: BLE001 — cleanup only
                    logger.debug("kb outcome: rollback failed", exc_info=True)
                continue
            TURN_OUTCOME_LOST.inc()
            logger.error("kb message %s: terminal outcome NOT persisted (%s=%s): %s",
                         message_id, outcome, reason, exc)
    return False


def infra_stage(exc: BaseException) -> str | None:
    """Which harness leg failed, or ``None`` when ``exc`` is not an infra failure.

    Only PRECISE types are classified. A generic ``RuntimeError`` / ``ValueError``
    stays UNCLASSIFIED and keeps today's loud behaviour on purpose: calling a code
    bug "hệ thống đang bận" would bury it in the one number R-1 exists to create.

    * :class:`InfraFailure` — the leg that raised names its own stage (embedding);
    * :class:`psycopg.Error` — every SQL statement a turn runs (both retrieval
      legs, the intent kNN, the transcript writes) belongs to this one driver, so
      the driver's base class IS the DB leg;
    * :class:`LLMUnavailableError` — the gateway is out of retries (its subclass
      ``BreakerOpenError``, the breaker being open, is the same outcome here).

    The rerank tier is deliberately absent: it never raises into a turn
    (:func:`knowledge.rerank.rerank_hits` returns the fused RRF order on ANY
    failure), which is the controlled degradation R-1 requires to still answer.
    :data:`STAGE_RERANK` exists for an :class:`InfraFailure` a future hard-failing
    reranker would raise, so it could not fold into ``other``.
    """
    import psycopg

    from .llm_errors import LLMUnavailableError

    if isinstance(exc, InfraFailure):
        return exc.stage if exc.stage in INFRA_STAGES else STAGE_RETRIEVAL
    if isinstance(exc, LLMUnavailableError):
        return STAGE_LLM
    if isinstance(exc, psycopg.Error):
        return STAGE_DB
    return None


def _infra_frame(turn: Any, stage: str) -> dict[str, Any]:
    """The terminal frame for a failed leg: the surface's busy copy + the metric.

    Built through the ONE ``done`` door (:func:`kb_answer_frames.emit_done`), so the
    assistant row, the tier metric and the frame shape are exactly every other
    tier's — and NOT through ``refuse``, which is what keeps an outage out of
    ``kb_unanswered`` (R-1: an outage is not a documentation gap).

    Copy and tier are the ones the admission door already uses for "em đang bận"
    (``kb_persona.GUARD_BUSY_REPLY`` / ``admission.BUSY_TIER``): to the employee
    backpressure and an outage are the same honest "try again", and they are told
    apart by the VERDICT, which is what the statistics need.
    """
    from services.api.admission import BUSY_TIER
    from services.runtime.knowledge import metrics_extra as kb_metrics

    from . import kb_answer_frames as frames
    from . import kb_persona

    kb_metrics.record_infra_error(stage)
    setattr(turn, _INFRA_ATTR, infra_reason(stage))
    return frames.emit_done(turn, reply=kb_persona.GUARD_BUSY_REPLY,
                            verdict=OUTCOME_INFRA_ERROR, tier=BUSY_TIER, contact="")


def shielding(
    turn: Any, frames: Iterator[dict[str, Any]],
) -> Iterator[dict[str, Any]]:
    """Pass ``frames`` through; end the turn politely when a LEG fails (R-1).

    Wrapped INSIDE :func:`recording`, so the turn's own user row ends up with
    ``outcome='infra_error'`` + the leg in ``outcome_reason`` instead of the
    ``aborted`` / ``turn_failed`` an escaping exception used to leave — i.e. the
    outage is in the statistics as an outage.

    A classified failure is CONSUMED (the generator ends normally after yielding
    the frame) rather than re-raised: the employee has already been told, in the
    surface's own words, and re-raising would additionally produce the route's
    torn-stream ``error`` frame on top of a complete ``done`` frame. Everything
    else — including ``GeneratorExit`` and every unclassified exception —
    propagates untouched, so a code bug still fails loudly.
    """
    try:
        yield from frames
    except GeneratorExit:
        raise  # the consumer went away: an ABORT, not an outage
    except BaseException as exc:
        stage = infra_stage(exc)
        if stage is None:
            raise
        logger.error("kb turn %s: infrastructure failure in %s (%s): %s",
                     getattr(turn, "turn_id", "?"), stage, type(exc).__name__, exc,
                     exc_info=True)
        yield _infra_frame(turn, stage)


def dimensions(
    turn: Any, citations: Any,
) -> tuple[int | None, tuple[str, ...]]:
    """R-13 statistics dimensions of this turn: ``(category_id, department_codes)``.

    Deterministic, never a guess:

    * the CATEGORY is the business category of the FIRST cited source document —
      ``kb_document.category_id``, read tenant-scoped (a document this tenant
      cannot see reads nothing). An FAQ citation carries its SOURCE document
      (``kb_answer_frames.citation_from_faq``), so T1 and T2 answer this the same
      way, and a refusal cites nothing ⇒ ``None``. First citation wins because
      that is the passage the answer leads with.
    * the DEPARTMENTS are the asker's SSO codes off the verified principal
      (``KbTurn.department_codes``) — codes, never names (R-13).

    Lives HERE and not in :mod:`kb_answer_store` for the reason that module's own
    docstring gives for ``kb_conversation_page`` / ``kb_feedback_store``: it sits at
    its LOC budget. This is the per-turn OBSERVABILITY record either way (harness
    component 6), which is what this module owns; the write stays behind the single
    ``kb_message`` door.

    Best-effort on the READ: a category lookup that fails leaves the dimension
    unknown rather than discarding a delivered answer (the row write is itself
    best-effort at this point — ``kb_answer_frames.emit_done``).
    """
    codes = tuple(getattr(turn, "department_codes", ()) or ())
    document_id = next((c["document_id"] for c in citations or ()
                        if isinstance(c, dict) and c.get("document_id") is not None),
                       None)
    if document_id is None:
        return None, codes
    try:
        with turn.conn.cursor() as cur:
            cur.execute(
                "SELECT d.category_id FROM kb_document d "
                "JOIN kb_collection col ON col.id = d.collection_id "
                "WHERE d.id = %s AND col.tenant_id = %s",
                (int(document_id), turn.tenant_id))
            row = cur.fetchone()
        found = (row or {}).get("category_id")
    except Exception as exc:  # noqa: BLE001 — a dimension must not cost the answer
        logger.warning("kb turn %s: category dimension unavailable: %s",
                       getattr(turn, "turn_id", "?"), exc)
        return None, codes
    return (int(found) if found is not None else None), codes


def recording(
    turn: Any, frames: Iterator[dict[str, Any]], *, message_id: str | None,
) -> Iterator[dict[str, Any]]:
    """Pass ``frames`` through, then record how the turn ended (R-6).

    The outcome of a finished turn is the verdict of its ``done`` frame — the one
    frame every tier emits through ``kb_answer_frames.emit_done``, so the mapping
    needs no per-tier table and a new tier is covered for free. No ``done`` frame
    means the turn never reached a terminal state:

    * ``GeneratorExit`` — the consumer closed the stream (the E-13 class: the
      employee navigated away, the SSE connection dropped, the task was
      cancelled) ⇒ :data:`REASON_ABORTED`;
    * any other exception escaping the cascade ⇒ :data:`REASON_FAILED` (the
      ``error_no_reply`` class, which also leaves no assistant row).

    The generator contract is preserved exactly: frames are yielded untouched, in
    order, and no exception is swallowed — both handlers re-raise, and the write
    itself happens in ``finally``.
    """
    verdict: str | None = None
    failed = False
    try:
        for frame in frames:
            if frame.get("event") == "done":
                got = (frame.get("data") or {}).get("verdict")
                verdict = str(got) if got else verdict
            yield frame
    except GeneratorExit:
        raise  # the consumer went away: an ABORT, not a failure
    except BaseException:
        failed = True
        raise
    finally:
        outcome = verdict or OUTCOME_ABORTED
        reason = None
        if not verdict:
            reason = REASON_FAILED if failed else REASON_ABORTED
            logger.warning("kb turn %s: no terminal frame (%s)",
                           getattr(turn, "turn_id", "?"), reason)
        elif outcome == OUTCOME_INFRA_ERROR:
            # The one FINISHED outcome that needs an explanation: which leg failed
            # (parked on the turn by :func:`shielding`, R-1).
            reason = getattr(turn, _INFRA_ATTR, None)
        else:
            # R-7: a turn the verifier refused explains WHY in structure (parked by
            # :func:`park_verification`). An ANSWERED turn carries a note only for its
            # computed part: ``calc_not_computed`` (:func:`park_calc_gap`) or
            # ``calc_unit_doubt:<kinds>`` (:func:`park_calc_doubt`, #2867 — the answer
            # shipped). So a non-NULL reason means "read this row", not "it failed":
            # filter on ``outcome`` for failures. ``None`` for every other turn.
            reason = getattr(turn, _VERIFY_ATTR, None)
        record(turn.conn, turn.tenant_id, message_id,
               outcome=outcome, reason=reason)


__all__ = [
    "INFRA_STAGES", "OUTCOME_ABORTED", "OUTCOME_INFRA_ERROR", "REASON_ABORTED",
    "REASON_CALC_DISPLAY_OFF", "REASON_CALC_NOT_COMPUTED", "REASON_CALC_UNIT_DOUBT", "park_calc_withheld", "REASON_FAILED", "park_calc_doubt", "park_calc_gap", "STAGE_DB", "STAGE_EMBEDDING", "STAGE_LLM", "STAGE_RERANK",
    "STAGE_RETRIEVAL", "TURN_OUTCOME", "TURN_OUTCOME_LOST", "VERIFY_NOTE_CHARS",
    "InfraFailure", "dimensions", "infra_reason", "infra_stage", "park_verification",
    "record", "recording", "shielding",
]
