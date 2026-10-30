"""The sentence a chip or a form ANSWERS — one rule for every chat surface (#1595).

Harness component: **Context** (ground slot filling in the person's own words).

A card reply (a chip pick, a submitted form) carries no sentence of its own: it
answers an earlier turn (``of_turn``) whose sentence is still the person's
request. Slot filling (``slot_derive`` in the gateway, ``derive_date`` in the form
builder) must read THAT sentence — "xin nghỉ phép thứ 3 tuần sau" — not the
workflow title the chip shows, or the dates the person already said are lost.

Which replies re-read it is decided from the answered turn's own audit row
(``intent_event``), never from the label's name:

* a FORM answers a ``missing`` turn — always its sentence;
* a CHIP re-reads the sentence when the chip is one of the router's READINGS of
  it: the turn ended in ``clarify`` (every option is a reading, the KB option
  included), or the label is in that turn's ranked candidates (``t0_top`` — the
  workflow chips after a KB answer). An authored follow-up chip after a run
  (``definition.next_steps``) is a NEW request, so it keeps its own title.

Degrade-to-resolvable: a missing row yields ``""`` — the caller falls back to the
title and the form simply asks (``source=default``); nothing is invented.
"""
from __future__ import annotations

from typing import Any

#: Decisions whose sentence is still waiting for the person's choice.
PENDING_DECISIONS: frozenset[str] = frozenset({"clarify", "missing"})


def _row(conn: Any, *, tenant_id: str, principal_sub: str, turn_id: str | None) -> dict:
    from services.runtime.intent.schema_ddl import TABLE_EVENT

    if conn is None or not turn_id:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT text_redacted, decision, t0_top FROM {TABLE_EVENT}"
            " WHERE tenant_id = %s AND turn_id = %s AND principal_sub = %s"
            " ORDER BY id DESC LIMIT 1",
            (tenant_id, str(turn_id), principal_sub))
        return dict(cur.fetchone() or {})


def prior_turn_text(conn: Any, *, tenant_id: str, principal_sub: str,
                    turn_id: str | None) -> str:
    """The (redacted) text of the person's OWN earlier turn — the sentence a form answers.

    A form asks only what is missing (access-request-chat-self-service R-2): the gateway
    re-derives the rest from that turn's ``intent_event`` text (``""`` if none); form values win.
    """
    return str(_row(conn, tenant_id=tenant_id, principal_sub=principal_sub,
                    turn_id=turn_id).get("text_redacted") or "")


def is_reading_of(row: dict, label: str) -> bool:
    """Is ``label`` one of the router's readings of the sentence in ``row``?"""
    if str(row.get("decision") or "") in PENDING_DECISIONS:
        return True
    ranked = row.get("t0_top") or ()
    return any(isinstance(c, dict) and c.get("label") == label for c in ranked)


def answered_turn_text(conn: Any, *, kind: str, label: str | None, tenant_id: str,
                       principal_sub: str, turn_id: str | None) -> str:
    """The sentence a ``chip`` / ``form`` reply carries into slot filling (``""`` ⇒ none)."""
    if kind not in ("chip", "form") or not turn_id:
        return ""
    row = _row(conn, tenant_id=tenant_id, principal_sub=principal_sub, turn_id=turn_id)
    if kind == "chip" and not is_reading_of(row, str(label or "")):
        return ""
    return str(row.get("text_redacted") or "")


__all__ = ["PENDING_DECISIONS", "answered_turn_text", "is_reading_of", "prior_turn_text"]
