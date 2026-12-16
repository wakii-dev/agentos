"""What a stored chat card says to THIS viewer, NOW (spec chat-inline-approval R-2 / R-4).

Harness component: **Governance**. A run message is stored once, but an approval card's
``can_decide`` depends on who reads it and when: stored, it would go stale (a role change, a
decision made in ``/approvals``) and could reach another viewer. So the transcript never
holds it: this module overlays the live answer on the way out, on the ``done`` frame and on
``GET /kb/conversations/{id}``, from the ``approvals`` row and from the gates of ``decide``
itself (``routes_approvals.decide_refusal``), never a copy of them.

* An ``approval`` card is rebuilt from its live row, so a settled one shows its final state
  and who decided on reload, with ``can_decide: false`` and no reason.
* A ``run_status`` card of a ``run_follow`` message follows the run's live phase, or "chờ
  duyệt" would stay on screen after the decision, including while the run waits for the
  approver's PAT (``awaiting_login``). Its reason stays with the guard-cleared result message.
* A ``run_follow`` message whose run NOW waits on an approval it has no card for gets that card:
  a row is written once (``kb_run_message.write``), and nothing writes when a run parks, so a row
  written before the park (the relay window closed, the parent's run-end hook wrote it, a second
  approval of the same run) would otherwise leave the person waiting with no button. A message
  the guard held stays without one, as it was composed.

Fail-closed: a gate that cannot answer gives a read-only card, and the transcript still opens.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Iterable, Mapping

from .auth import Principal

logger = logging.getLogger("agentos.api.kb_chat_viewer")

_GONE = "Phiếu này không còn hiệu lực."
_UNKNOWN = "Em chưa kiểm được quyền của anh chị với phiếu này, anh chị thử tải lại trang."
_NOT_SHOWN = "Phiếu này không nằm trong danh sách duyệt của anh chị."
_SIGNED = "Anh chị đã ký phiếu này, phiếu đang chờ thêm người duyệt."
_AWAITING_APPROVAL = "awaiting_approval"
_AWAITING_LOGIN = "awaiting_login"
#: ``kb_run_message.write``: the verdict of a message the output guard refused.
HELD_VERDICT = "abstained"


def _has_signed(row: Mapping[str, Any], principal: Principal) -> bool:
    """Approving a second time is a no-op (``store.compute_decision``), so the button would offer
    nothing. Changing one's mind is still the route's to allow, from ``/approvals``."""
    return any(isinstance(s, Mapping) and s.get("decision") == "approved"
               and s.get("approver") == principal.username for s in row.get("signatures") or ())


def _hidden(live: Mapping[str, Any]) -> dict[str, Any]:
    """The card of a PENDING approval the viewer does not see in /approvals (C-3): its ids and
    state only — no approver, no time, no comment — read-only, with a reason."""
    from services.runtime.ai.chat_cards import approval, approval_for_viewer

    bare = approval(approval_id=str(live["approval_id"]), run_id=str(live["run_id"]),
                    state=str(live["state"]))
    return approval_for_viewer(bare, can_decide=False, blocked_reason=_NOT_SHOWN)


def _approval_card(card: Mapping[str, Any], principal: Principal, store: Any) -> dict[str, Any]:
    from services.runtime.ai.chat_card_schema import APPROVAL_STATES
    from services.runtime.ai.chat_cards import approval_for_viewer, approval_from_row

    from ._approval_visibility import visible_to
    from .routes_approvals import decide_refusal

    approval_id = str(card.get("approval_id") or "")
    try:
        row = store.get_approval(approval_id)
        if not row or str(row.get("status") or "") not in APPROVAL_STATES:
            return approval_for_viewer(card, can_decide=False, blocked_reason=_GONE)
        live = approval_from_row(row)
        if live["state"] != "pending":
            return approval_for_viewer(live, can_decide=False, blocked_reason=None)
        if not visible_to(store, principal, [row]):  # C-3: not in this person's list ⇒ no content
            return _hidden(live)
        refusal = decide_refusal(store, approval_id, principal)
        if refusal is None and _has_signed(row, principal):
            refusal = _SIGNED
    except Exception:  # noqa: BLE001 — fail-closed: a read-only card, never a broken chat
        logger.warning("approval %s: viewer gate failed", approval_id, exc_info=True)
        return approval_for_viewer(card, can_decide=False, blocked_reason=_UNKNOWN)
    return approval_for_viewer(live, can_decide=refusal is None, blocked_reason=refusal)


def asker_may_decide(store: Any, principal: Principal) -> Callable[[Mapping[str, Any]], bool]:
    """``chat_run_chain.walk``'s ``may_decide`` for ``principal`` (#2372): the run's pending
    approval passes the decide route's own gates (``decide_refusal``). Fail-closed."""
    from services.runtime.ai.chat_run_chain import pending_approval

    from .routes_approvals import decide_refusal

    def check(run: Mapping[str, Any]) -> bool:
        try:
            row = pending_approval(store, str(run.get("run_id") or ""))
            return bool(row) and decide_refusal(store, str(row["approval_id"]), principal) is None
        except Exception:  # noqa: BLE001 — unknown ⇒ not shown
            logger.warning("run %s: borrowed approval gate failed", run.get("run_id"),
                           exc_info=True)
            return False

    return check


def viewer_cards(cards: Iterable[Mapping[str, Any]], principal: Principal, *,
                 store: Any) -> list[dict[str, Any]]:
    """``cards`` with every ``approval`` card answered for ``principal``; the rest as is."""
    return [_approval_card(c, principal, store) if c.get("card") == "approval" else dict(c)
            for c in cards]


def _live_status(card: dict[str, Any], store: Any) -> dict[str, Any]:
    from services.runtime.ai.chat_cards import rejected_text, run_status

    try:
        run = store.get_run(str(card.get("run_id") or ""))
    except Exception:  # noqa: BLE001 — the stored card is still a true statement of its time
        logger.warning("run %s: live status not read", card.get("run_id"), exc_info=True)
        return card
    phase = str((run or {}).get("status") or "")
    if not phase:
        return card
    wait_kind = wait_for = None
    if phase == _AWAITING_LOGIN:  # #2418: why it waits / who must sign in — or the PAT guide shows
        wait_kind, wait_for = _login_wait(str(card["run_id"]), store)
    if phase == card.get("phase") and (phase != _AWAITING_LOGIN or (
            card.get("wait_kind") == wait_kind and card.get("wait_for") == wait_for)):
        return card
    recheck = None
    if phase == "degraded":  # #2953: a business stop is not «dừng giữa chừng»
        from services.runtime.ai.chat_run_followup import recheck_of_run

        try:
            recheck = recheck_of_run(store, run or {})
        except Exception:  # noqa: BLE001 — unknown ⇒ the plain text, never a raise into the transcript
            logger.warning("run %s: recheck not read", card.get("run_id"), exc_info=True)
    return run_status(run_id=str(card["run_id"]), workflow_id=str(card.get("workflow_id") or ""),
                      phase=phase, step_index=int(card.get("step_index") or 0), recheck=recheck,
                      steps_total=int(card.get("steps_total") or 0),
                      step_id=card.get("step_id"), wait_kind=wait_kind, wait_for=wait_for,
                      # the wait text is run_status's own (session / another person's session)
                      status_text="" if wait_kind else rejected_text(run or {}))


def _login_wait(run_id: str, store: Any) -> tuple[str | None, str | None]:
    """``session_resume.login_wait`` — the same rule the live relay uses (#2374 / #2418).
    Unknown ⇒ ``(None, None)``: the generic card, never a raise into the transcript."""
    from services.runtime.session_resume import login_wait

    try:
        return login_wait(store, run_id)
    except Exception:  # noqa: BLE001
        logger.warning("run %s: login wait not read", run_id, exc_info=True)
        return None, None


def _with_parked_approval(cards: list[dict[str, Any]], run_id: str, principal: Principal,
                          store: Any) -> list[dict[str, Any]]:
    """``cards`` + the run's pending approval when it waits on one no card shows (docstring).
    Reads only when the live status says so and no card is pending already."""
    from services.runtime.ai.chat_cards import approval_from_row

    from ._approval_visibility import visible_run_approval

    waiting = any(c.get("card") == "run_status" and c.get("run_id") == run_id
                  and c.get("phase") == _AWAITING_APPROVAL for c in cards)
    if not waiting or any(c.get("card") == "approval" and c.get("state") == "pending"
                          for c in cards):
        return cards
    try:
        row = visible_run_approval(store, principal, run_id)  # C-3: only a card they see
        card = approval_from_row(row) if row else None
    except Exception:  # noqa: BLE001 — the status card already says it waits; no button, no crash
        logger.warning("run %s: pending approval not read", run_id, exc_info=True)
        return cards
    return [*cards, _approval_card(card, principal, store)] if card else cards


def _with_live_state(message: Mapping[str, Any], principal: Principal, store: Any
                     ) -> dict[str, Any]:
    step = message.get("next_step")
    if not isinstance(step, Mapping) or not isinstance(step.get("cards"), list):
        return dict(message)
    cards = viewer_cards(step["cards"], principal, store=store)
    if step.get("kind") == "run_follow":
        run_id = str(step.get("run_id") or "")
        cards = [_live_status(c, store) if c.get("card") == "run_status"
                 and c.get("run_id") == run_id else c for c in cards]
        if message.get("verdict") != HELD_VERDICT:
            cards = _with_parked_approval(cards, run_id, principal, store)
            message = _restated(message, step, cards, run_id)
    return {**message, "next_step": {**step, "cards": cards}}


def _restated(message: Mapping[str, Any], step: Mapping[str, Any], cards: list[dict[str, Any]],
              run_id: str) -> Mapping[str, Any]:
    """#2961: the text of a ``run_follow`` follows the live status card, so «Đang chạy…» does not
    outlive the run. ``next_step`` (kind / phase, the Portal's poll input) is left as stored."""
    from services.runtime.ai.chat_card_schema import TERMINAL_RUN_PHASES
    from services.runtime.ai.chat_run_followup import restate_follow

    def status_of(items):
        return next((c for c in items if c.get("card") == "run_status"
                     and c.get("run_id") == run_id), None)

    live, kept = status_of(cards), status_of(step.get("cards") or [])
    stored = str(step.get("phase") or "")
    # the card's own sentence changed: another phase, or the same wait for another person (#2418)
    if live is None or kept is None or not stored or not isinstance(message.get("content"), str) \
            or live.get("status_text") == kept.get("status_text"):
        return message
    return {**message, "content": restate_follow(
        message["content"], stored_phase=stored, live_text=str(live.get("status_text") or ""),
        drop_promise=live.get("phase") in TERMINAL_RUN_PHASES)}


def with_viewer_state(messages: Iterable[Mapping[str, Any]], principal: Principal
                      ) -> list[dict[str, Any]]:
    """The transcript page as ``principal`` should see it. Messages without run cards cost no
    read and come back unchanged."""
    from .routes_approvals import _get_store

    rows = list(messages)
    if not any(isinstance(m.get("next_step"), Mapping) and m["next_step"].get("cards")
               for m in rows):
        return [dict(m) for m in rows]
    try:
        store = _get_store()
        return [_with_live_state(m, principal, store) for m in rows]
    except Exception:  # noqa: BLE001 — fail-closed: a stored card has no can_decide, so read-only
        logger.warning("transcript viewer overlay failed", exc_info=True)
        return [dict(m) for m in rows]


__all__ = ["viewer_cards", "with_viewer_state"]
