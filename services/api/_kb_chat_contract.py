"""The FE↔BE wire contract of the KB chat routes (what goes out, what comes in).

Split out of :mod:`services.api.routes_kb_chat` so that file stays a list of
routes inside its 400-LOC guardrail (rules.md §6.2). Everything here is a pure
move of what the handlers already did, plus ONE rule that is now enforced instead
of only documented (:func:`forbid_offset_params`) and ONE null→zero-value fix on
the terminal frame (:data:`DONE_DEFAULTS`).

What it owns:

* :data:`DONE_FIELDS` / :data:`DONE_DEFAULTS` / :func:`done_payload` — the pinned
  ``done`` frame: its field set and the value each field takes when a producer
  left it out (FE type ``KbDone`` in ``ui-v2/src/lib/kbTypes.ts``);
* :func:`own_conversation` — the R-09 ownership check (404, never 403);
* :func:`forbid_offset_params` — ``docs/conventions/api-contract.md`` §3 reserves
  ``?page=`` / ``?offset=`` / ``?per_page=`` precisely so they "fail loudly".
  FastAPI drops query params a handler does not declare, so a client paging with
  ``?offset=50`` silently received page 1 again and quietly lost every row past
  the first page (TD-0346);
* :func:`cursor_errors` — the single :class:`InvalidCursor` → 400 translation, so
  both pagers answer a forged cursor with the same envelope;
* :func:`conversation_detail` — the transcript envelope (conversation + ONE page
  of its messages).

Runtime imports stay INSIDE the functions, like the route module they came from:
``services.runtime.ai`` pulls the LLM service on package import, which an API
process should not pay for at import time.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import HTTPException, Request

from .auth import Principal

#: ``done.data`` keys that go on the wire — the pinned FE↔BE contract.
#: ``conversation_id``/``message_id`` let the FE keep the URL and attach feedback
#: without re-reading the transcript (T-23); ``standalone_question`` is the R-29
#: rewrite (null when none) and ``clarify_options`` the R-31 closed choices.
DONE_FIELDS = (
    "reply", "verdict", "tier", "intent", "scope", "scope_options", "citations",
    "contact", "turn_id", "conversation_id", "message_id", "standalone_question",
    "clarify_options", "cards", "calc_runs",
)

#: The value each ``done`` field takes when the producer did not fill it — the
#: SAME zero values ``kb_answer_frames.emit_done`` emits, so one tier skipping a
#: key cannot change the TYPE the FE sees. A collection that ran nothing is empty,
#: not unknown; ``None`` is kept only where the contract really is nullable (no
#: scope, no persisted row, no rewrite, and — for a turn rejected at the admission
#: door — no conversation). Tuples, not lists: a module-level default must not be
#: mutable shared state (``json.dumps`` writes them as ``[]`` either way).
DONE_DEFAULTS: dict[str, Any] = {
    "reply": "", "verdict": None, "tier": None, "intent": None, "scope": None,
    "scope_options": (), "citations": (), "contact": "", "turn_id": None,
    "conversation_id": None, "message_id": None, "standalone_question": None,
    "clarify_options": (),
    # Spec tax-reconciliation-onboarding R-1: validated ``chat_card`` union items
    # for a turn the Intent Gateway answered (confirm / run_status / clarify /
    # next_steps / held). A KB answer carries none.
    "cards": (),
    # #2863: the PROVEN ``kb_calc`` runs behind the code-built calculation block
    # (``kb_answer_calc.calc_runs``) — for the golden scorer; the FE ignores it.
    "calc_runs": (),
}


def done_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Project a terminal frame onto :data:`DONE_FIELDS`, filling what the producer
    left out with the CONTRACT's own zero value — never ``null``.

    ONE projection for every ``done`` frame: the full-turn one from
    ``kb_answer_frames.emit_done`` and the short "busy" one from
    :mod:`services.api.admission`, which runs nothing and so fills only the four
    keys it can honestly know. Projecting with a bare ``.get(k)`` used to put
    ``null`` into ``citations`` / ``scope_options`` / ``clarify_options`` /
    ``contact``, which the FE type declares non-null (TD-0347) — the FE survived
    only because every read site happened to carry a ``?? []``.
    """
    return {k: data.get(k, DONE_DEFAULTS[k]) for k in DONE_FIELDS}


#: Query parameters api-contract §3 forbids for list endpoints: offset paging is
#: unstable while rows are being written (every answered turn bumps a
#: conversation's ``updated_at`` and appends two messages, so a fixed offset both
#: repeats and skips rows). The names are reserved so a client that tries gets a
#: 400 it can read, instead of a page it silently misreads.
FORBIDDEN_PAGE_PARAMS = ("page", "offset", "per_page")


def forbid_offset_params(request: Request) -> None:
    """400 when the caller tried offset pagination (api-contract §3)."""
    used = [name for name in FORBIDDEN_PAGE_PARAMS if name in request.query_params]
    if not used:
        return
    raise HTTPException(400, {
        "error": "OFFSET_PAGINATION_UNSUPPORTED",
        "detail": f"không hỗ trợ phân trang theo {', '.join(used)} — "
                  "dùng con trỏ (cursor / before)",
    })


@contextmanager
def cursor_errors() -> Iterator[None]:
    """Map a cursor this server did not mint to 400 — never a silent page 1.

    A silent fallback would make a client bug look like missing history, which is
    exactly the kind of silent-wrong a boundary must refuse (rules.md §0).
    """
    from services.runtime.ai.kb_conversation_page import InvalidCursor

    try:
        yield
    except InvalidCursor as exc:
        raise HTTPException(400, {"error": "INVALID_CURSOR",
                                  "detail": "con trỏ phân trang không hợp lệ"}) from exc


def own_conversation(
    conn: Any, tenant_id: str, conversation_id: str, p: Principal,
) -> dict[str, Any]:
    """Load a conversation the caller OWNS, else 404 (R-09).

    404 (not 403) on someone else's id: a conversation id is opaque, so telling
    the caller it exists would leak that another employee asked something.
    """
    from services.runtime.ai import kb_answer_store as store

    row = store.get_conversation(conn, tenant_id, conversation_id)
    if row is None or row.get("user_sub") != p.username:
        raise HTTPException(404, {"error": "CONVERSATION_NOT_FOUND"})
    return row


def conversation_detail(
    conn: Any, tenant_id: str, row: dict[str, Any], page: dict[str, Any],
) -> dict[str, Any]:
    """Transcript envelope: the conversation + ONE page of its messages.

    ``page`` is what :func:`~services.runtime.ai.kb_answer_store.list_message_page`
    returned, so ``messages`` is oldest-first and ``older_cursor`` / ``has_older``
    describe the page BEFORE it (TD-0343 — the window starts at the newest end).
    """
    from services.runtime.ai.kb_conversation_page import INTERNAL_MESSAGE_COLUMNS

    messages = [{k: v for k, v in m.items() if k not in INTERNAL_MESSAGE_COLUMNS}
                for m in page["messages"]]
    scope = None
    if row.get("scope_id"):
        from ._kb_db import get_scope

        found = get_scope(conn, tenant_id, int(row["scope_id"]))
        if found:
            scope = {"id": found["id"], "label": found["label"]}
    return {
        "id": row["id"], "title": row["title"], "status": row["status"],
        "scope": scope, "created_at": row["created_at"],
        "updated_at": row["updated_at"], "messages": messages,
        "older_cursor": page["older_cursor"], "has_older": page["has_older"],
    }


__all__ = [
    "DONE_DEFAULTS", "DONE_FIELDS", "FORBIDDEN_PAGE_PARAMS", "conversation_detail",
    "cursor_errors", "done_payload", "forbid_offset_params", "own_conversation",
]
