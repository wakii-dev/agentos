"""R-6 — every KB turn leaves exactly ONE terminal outcome, abort included.

Spec ``kb-quality-wave-2`` R-6 (N6 / E-13): 13 of the 347 real turns left a user
row, no assistant row and no ``kb_unanswered`` row, so they were invisible to
every quality number. The outcome now lives on the turn's OWN user row
(``kb_message.outcome``, ``migrations/kb_quality_wave2``).

``aborted_turn_still_leaves_an_outcome`` is the red-when-removed test: delete the
``finally`` in :func:`kb_turn_outcome.recording` and the abandoned turn stops
being counted again.

Runs on real PostgreSQL (``pg_conn``) because the CHECK constraints
(``kb_message_outcome_chk`` / ``..._reason_chk``) are part of the contract being
tested — an in-memory double would accept values the database rejects.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_answer
from services.runtime.ai import kb_answer_store as kbstore
from services.runtime.ai import kb_turn_outcome as outcome
from services.runtime.migrations.kb_quality_wave2 import TURN_OUTCOMES

TENANT = "long_chau"
USER = "nv.longchau"


def _conversation(conn) -> str:
    return kbstore.create_conversation(conn, TENANT, USER, title="")


def _ask(conn, conversation_id: str, question: str = "nghỉ phép năm mấy ngày") -> str:
    return kbstore.insert_message(conn, TENANT, conversation_id, role="user",
                                  content=question)


def _row(conn, message_id: str) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT role, outcome, outcome_reason FROM kb_message "
                    "WHERE id = %s", (message_id,))
        return dict(cur.fetchone())


def _open_turns(conn) -> int:
    """R-6's audit, verbatim: user rows with no terminal outcome."""
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_message "
                    "WHERE role = 'user' AND outcome IS NULL AND tenant_id = %s",
                    (TENANT,))
        return int(cur.fetchone()["n"])


class _Turn:
    """Minimal ``KbTurn`` stand-in — :func:`recording` reads two attributes."""

    def __init__(self, conn) -> None:
        self.conn = conn
        self.tenant_id = TENANT
        self.turn_id = "kbt_test"


# ── the write ────────────────────────────────────────────────────────────────


def test_a_finished_turns_outcome_is_its_verdict(pg_conn):
    """The outcome of a finished turn IS the verdict of its ``done`` frame, so a
    new tier needs no mapping table. ``outcome_reason`` stays NULL: the outcome
    needs no explanation, which is what distinguishes an observed row from the
    migration's ``backfill_*`` ones."""
    message_id = _ask(pg_conn, _conversation(pg_conn))

    assert outcome.record(pg_conn, TENANT, message_id,
                          outcome=kb_answer.VERDICT_ANSWERED) is True
    assert _row(pg_conn, message_id) == {
        "role": "user", "outcome": "answered", "outcome_reason": None}


@pytest.mark.parametrize("value", TURN_OUTCOMES)
def test_every_outcome_in_the_vocabulary_is_writable(pg_conn, value):
    """The code and the CHECK constraint agree on the vocabulary — imported from
    the migration rather than re-declared, so they cannot drift."""
    message_id = _ask(pg_conn, _conversation(pg_conn))

    assert outcome.record(pg_conn, TENANT, message_id, outcome=value) is True
    assert _row(pg_conn, message_id)["outcome"] == value


def test_the_outcome_is_written_once(pg_conn):
    """Write-once by predicate: a replay or a double-submit can never overwrite
    how the turn actually ended (R-6 "cộng chống double-submit")."""
    message_id = _ask(pg_conn, _conversation(pg_conn))
    outcome.record(pg_conn, TENANT, message_id, outcome="answered")

    assert outcome.record(pg_conn, TENANT, message_id,
                          outcome="aborted",
                          reason=outcome.REASON_ABORTED) is False
    assert _row(pg_conn, message_id)["outcome"] == "answered"


def test_another_tenant_can_never_write_this_rows_outcome(pg_conn):
    """The UPDATE is tenant-scoped like every other read/write on the table."""
    message_id = _ask(pg_conn, _conversation(pg_conn))

    assert outcome.record(pg_conn, "fptshop", message_id, outcome="answered") is False
    assert _row(pg_conn, message_id)["outcome"] is None


def test_a_lost_outcome_is_counted_not_raised(pg_conn):
    """Fail-loud in the only way that is safe inside a ``finally``: an unknown id
    cannot raise (it would replace the real failure with a bookkeeping error) but
    it must not pass silently either — see ``agentos_kb_turn_outcome_lost_total``."""
    assert outcome.record(pg_conn, TENANT, "kbm_does_not_exist",
                          outcome="answered") is False
    assert outcome.record(pg_conn, TENANT, None, outcome="answered") is False


# ── the wrapper's three classifications ──────────────────────────────────────


def test_aborted_turn_still_leaves_an_outcome(pg_conn):
    """R-6 red-when-removed — the E-13 defect itself.

    The employee navigates away / the SSE connection drops: the consumer closes
    the generator, ``GeneratorExit`` reaches the wrapper, and NO assistant row is
    ever written. The turn must still be COUNTED.
    """
    message_id = _ask(pg_conn, _conversation(pg_conn))
    turn = _Turn(pg_conn)

    def cascade():
        yield {"event": "tool_call", "data": {"name": "knowledge.search"}}
        yield {"event": "done", "data": {"verdict": "answered"}}  # never reached

    stream = outcome.recording(turn, cascade(), message_id=message_id)
    assert next(stream)["event"] == "tool_call"
    stream.close()  # the consumer goes away mid-stream

    assert _row(pg_conn, message_id) == {
        "role": "user", "outcome": "aborted", "outcome_reason": "turn_aborted"}
    assert _open_turns(pg_conn) == 0  # R-6's audit query


def test_a_crashed_turn_is_recorded_as_aborted_with_its_own_reason(pg_conn):
    """The ``error_no_reply`` class also leaves no assistant row, and is told apart
    from a user abort by the reason code — the exception itself is re-raised."""
    message_id = _ask(pg_conn, _conversation(pg_conn))

    def cascade():
        yield {"event": "tool_call", "data": {}}
        raise RuntimeError("retrieval exploded")

    stream = outcome.recording(_Turn(pg_conn), cascade(), message_id=message_id)
    next(stream)
    with pytest.raises(RuntimeError, match="retrieval exploded"):
        next(stream)

    assert _row(pg_conn, message_id) == {
        "role": "user", "outcome": "aborted", "outcome_reason": "turn_failed"}


def test_a_completed_turn_records_the_done_verdict(pg_conn):
    message_id = _ask(pg_conn, _conversation(pg_conn))

    def cascade():
        yield {"event": "delta", "data": {"text": "…"}}
        yield {"event": "done", "data": {"verdict": "needs_clarify"}}

    assert len(list(outcome.recording(
        _Turn(pg_conn), cascade(), message_id=message_id))) == 2
    assert _row(pg_conn, message_id)["outcome"] == "needs_clarify"


def test_the_wrapper_passes_frames_through_untouched(pg_conn):
    """The generator contract must be preserved exactly — same objects, same order."""
    message_id = _ask(pg_conn, _conversation(pg_conn))
    frames = [{"event": "rewrite", "data": {}}, {"event": "delta", "data": {}},
              {"event": "done", "data": {"verdict": "answered"}}]

    got = list(outcome.recording(_Turn(pg_conn), iter(frames), message_id=message_id))

    assert got == frames
    assert all(a is b for a, b in zip(got, frames))


# ── wired into the cascade ───────────────────────────────────────────────────


def test_run_kb_turn_records_an_abandoned_turn(pg_conn, monkeypatch):
    """The wiring, not just the helper: a turn abandoned through the PUBLIC door
    (``run_kb_turn``, what the SSE route drives) is still counted.

    ``_turn_body`` is replaced so the test exercises the R-6 wrapper rather than
    retrieval — the cascade's own behaviour is covered by
    ``test_kb_answer_cascade.py``.
    """
    def body(turn, **_kwargs):
        yield {"event": "tool_call", "data": {"name": "knowledge.search"}}
        yield {"event": "done", "data": {"verdict": "answered"}}

    monkeypatch.setattr(kb_answer, "_turn_body", body)
    conversation_id = _conversation(pg_conn)

    stream = kb_answer.run_kb_turn(
        pg_conn, tenant_id=TENANT, user_sub=USER,
        conversation_id=conversation_id, question="nghỉ phép năm mấy ngày",
        groups=["kb.readers"], roles=["finance.operator"])
    assert next(stream)["event"] == "tool_call"
    stream.close()

    with pg_conn.cursor() as cur:
        cur.execute("SELECT outcome, outcome_reason FROM kb_message "
                    "WHERE conversation_id = %s AND role = 'user'",
                    (conversation_id,))
        row = dict(cur.fetchone())
    assert row == {"outcome": "aborted", "outcome_reason": "turn_aborted"}
    assert _open_turns(pg_conn) == 0
