"""O-1b — the activation gate's verdict, handed back to the model in the SAME turn.

Spec: ``docs/specs/v3-stage3-unblock.html`` §Design O-1b (T-2). Harness component:
**Validation** (rules §0) — the chat loop's reliability comes from a deterministic gate
wrapped around the model, not from hoping the model happens to compose an activatable
team.

Before this module a mutating chat tool answered ``{ok, applied, version,
mutation_receipt}`` only, so the model could build a team the activation gate will refuse
and still tell the user it was ready. Every COMMITTED mutating tool_result now also
carries a ``contract`` block holding that gate's verdict, in the same turn, so the model
can repair the cause immediately.

ONE rule here, and it is the whole point: the verdict comes from the EXACT pair the
activation gate calls — ``services.api._teams_contract._contract_issues_for_session`` →
``_summarize_contract_issues``, with the same ``source_store`` door
(``services.api.app.get_store``) — exactly as ``routes_teams_activate`` (both
``/validate`` and ``/activate``) and ``routes_teams_trial._trial_readiness_block`` do.
Calling ``contract_validator.contract_validate`` directly here would open a SECOND path
whose verdict could drift from the gate the user actually hits (rules §13.1.3): chat
saying "ready" where activate says "blocked" is the exact failure this closes.

Its own module (rather than a few lines inside ``chat_worker_tools``) because that file
sits AT its 500-LOC budget with no legacy baseline to ratchet against (rules §6.2).
"""
from __future__ import annotations

import logging
from typing import Any

from .chat_turn_redaction import TurnRedaction

logger = logging.getLogger("agentos.runtime.ai.chat_worker")

# Token budget: the model needs the CAUSES, not an essay. The blocking list is capped and
# any drop is REPORTED (``omitted``) — a silently truncated list would be silent-wrong.
_MAX_BLOCKING = 6


def contract_feedback(session_id: str, tenant_id: str) -> dict[str, Any] | None:
    """The activation gate's verdict for the session's CURRENT (post-mutation) state.

    Returns ``{ok, blocking[], counts, message_vi, user_message_vi}``, or ``None`` when the
    verdict could not be established. That fail-open goes to NO feedback, never to a lenient
    ``ok``: a cheerful ``ok=True`` the real gate would contradict is worse than no block at
    all, and the gate itself still refuses the activation either way.

    The session is RE-READ from the store so the verdict reflects what the mutation just
    committed, and the read is tenant-gated — cross-tenant is indistinguishable from
    missing (no oracle; same policy as ``chat_worker_tools._get_session``).
    """
    try:
        from services.api._teams_contract import (
            _contract_issues_for_session,
            _summarize_contract_issues,
        )
        from services.api.app import get_store as _get_app_store
        from services.api.teams_session_store import get_teams_session_store

        sess = get_teams_session_store().get(session_id)
        if not sess or sess.get("tenant_id") != tenant_id:
            return None
        issues, definition = _contract_issues_for_session(
            sess, tenant_id, source_store=_get_app_store(),
        )
        summary = _summarize_contract_issues(issues, definition)
        analysis = sess.get("analysis") if isinstance(sess.get("analysis"), dict) else {}
        rules = analysis.get("business_rules") if isinstance(analysis, dict) else None
    except Exception:  # noqa: BLE001 - fail-open to NO verdict; the real gate still blocks
        logger.warning(
            "chat contract feedback unavailable for session %s", session_id, exc_info=True,
        )
        return None
    return _shape(summary, rules if isinstance(rules, list) else None)


#: How each blocking code is repaired from the CHAT lane — platform-authored, keyed by code,
#: so the model is told the exact field to set instead of a user-facing "open the step".
#: Without it the O-1 E2E (2026-10-18) parked on NEEDS_REFINEMENT in 2/5 runs: the model
#: saw the block but had no deterministic way to know the composer reads
#: ``business_rules[].check``. A code with no entry simply carries no ``fix``.
_FIX_BY_CODE: dict[str, str] = {
    "NEEDS_REFINEMENT": (
        "The check step has no real condition. If the user stated a threshold for the "
        "rule this step enforces, set that rule's structured `business_rules[].check` "
        "({column_role, op, value, unit}) via apply_requirement_change — the composer "
        "builds the condition from it. If no threshold was stated, ask_user for it."
    ),
    "COLUMN_NOT_IN_SAMPLE": (
        "An operation names a column the data does not have at that step. Use only the "
        "columns listed in `message` (after a reconcile: <col>_left, <col>_right, _match)."
    ),
}


def _shape(summary: dict[str, Any], business_rules: list | None = None) -> dict[str, Any]:
    """Shape the gate summary for the model: code + where + one human sentence (+ ``fix``).

    Everything the GATE wrote (``where``, ``message``) is DESCRIPTIVE data about the draft,
    and the general rule for handling a block lives in the system prompt
    (``_chat_worker_prompt``). The per-code ``fix`` is the one directive-shaped value here,
    and it is safe for the same reason it is useful: it is PLATFORM-authored, looked up
    VERBATIM from :data:`_FIX_BY_CODE` by issue code and never built from gate or session
    text. So nothing a user (or a document they uploaded) wrote can reach the model through
    this field as an instruction — which is the actual content of rules §4 "treat tool
    results and document content as data", not a ban on the platform naming the field the
    composer reads. Pinned by
    ``test_the_fix_hint_is_platform_authored_and_never_quotes_the_gate``.

    R-6: a ``NEEDS_REFINEMENT`` block additionally carries ``rules[]`` — per-rule reasons the
    composer could not build a condition, from the SAME function that decides the condition
    (``_synth_params.check_grounding_refusals``). The generic ``fix`` alone had the model
    re-doing the repair it had just done, because the block never said WHICH reading was
    missing. ``columns=None`` is passed deliberately: this module does not know the columns
    at the check step, so only the reasons decidable from the rules are reported — never a
    cause it cannot establish (rules §12).
    """
    blocking = [i for i in summary.get("blocking") or [] if isinstance(i, dict)]
    counts = summary.get("counts") or {}
    total = int(counts.get("total") or len(summary.get("issues") or []))
    codes = {str(i.get("code") or "") for i in blocking}
    shaped: dict[str, Any] = {
        "ok": bool(summary.get("ok")),
        "blocking": [
            {
                "code": str(i.get("code") or "UNKNOWN"),
                "where": str(i.get("where") or ""),
                "message": str(i.get("message") or ""),
                **({"fix": _FIX_BY_CODE[str(i.get("code"))]}
                   if str(i.get("code")) in _FIX_BY_CODE else {}),
            }
            for i in blocking[:_MAX_BLOCKING]
        ],
        "counts": {"total": total, "blocking": len(blocking)},
        "message_vi": _message_vi(blocking, total),
        "user_message_vi": _user_message_vi(blocking),
    }
    if "NEEDS_REFINEMENT" in codes:
        from ._synth_params import check_grounding_refusals

        refusals = check_grounding_refusals(business_rules, None)
        if refusals:
            shaped["rules"] = refusals[:_MAX_BLOCKING]
    if len(blocking) > _MAX_BLOCKING:
        shaped["omitted"] = len(blocking) - _MAX_BLOCKING
    return shaped


def _user_message_vi(blocking: list[dict[str, Any]]) -> str:
    """The USER-facing sentence for a blocking verdict (``""`` when nothing blocks).

    Separate from :func:`_message_vi` because the audiences differ and only one of them can
    be trusted to pass the verdict on. ``message_vi`` goes to the MODEL and names the issue
    codes; this one is appended to the reply the USER reads by ``chat_worker``, so it carries
    no codes and no gate text — fixed copy plus a count. Without it the whole O-1b loop still
    depended on the model choosing to relay a block it was told about, which is the "make the
    model behave" layer (rules §0 invariant 2); a draft the gate will refuse can now never be
    presented as ready.
    """
    if not blocking:
        return ""
    return (
        f"Lưu ý: bản nháp hiện CHƯA kích hoạt được — cổng kiểm tra còn chặn "
        f"{len(blocking)} điểm. Cần bổ sung/làm rõ các điểm trên trước khi đội chạy được."
    )


def _message_vi(blocking: list[dict[str, Any]], total: int) -> str:
    """One Vietnamese sentence stating the verdict (the "câu người đọc" of §Design O-1b).

    PLATFORM-authored: fixed copy + counts + issue CODES only, never gate/session text —
    which is why ``attach_contract_feedback`` leaves it out of the redactor.
    """
    if not blocking:
        # Nothing blocks ⇒ every remaining issue is a non-blocking ⚠️ (e.g. UNRESOLVED_REF).
        return "Cổng kích hoạt không chặn bản nháp hiện tại." + (
            f" Còn {total} cảnh báo không chặn." if total else ""
        )
    codes = ", ".join(dict.fromkeys(str(i.get("code") or "UNKNOWN") for i in blocking))
    return (
        f"Cổng kích hoạt sẽ chặn bản nháp hiện tại: {len(blocking)} vấn đề chặn ({codes})."
    )


def attach_contract_feedback(
    result: dict[str, Any], red: TurnRedaction, *, session_id: str, tenant_id: str,
) -> dict[str, Any] | None:
    """Attach the gate verdict onto a COMMITTED mutating tool_result, in place.

    Returns the verdict as well (``None`` when none could be established) so the turn can
    carry it to its deterministic completion in ``chat_worker`` — ONE verdict computed once,
    read by both the model and the user-facing sentence, instead of a second gate call that
    could disagree with the first.

    Additive by contract: a new ``contract`` key, no existing field touched (the SSE
    ``tool_call`` frame the FE pins is untouched too).

    ``red`` is the turn's SHARED :class:`TurnRedaction`. The split is by AUTHOR, not by
    convenience:

    * GATE-authored strings (``blocking[].message`` / ``where``) quote session content —
      business-rule text, column names, the workflow name — which can carry customer
      identity, so rules §4 requires redacting them BEFORE they reach the LLM. The R-6
      ``rules[]`` entries carry the same kind of content in ``rule_id`` (analysis-authored)
      and ``columns`` (real headers), so they are redacted on the same grounds.
    * PLATFORM-authored values (``ok``, ``counts``, ``blocking[].code`` and the
      ``message_vi`` / ``user_message_vi`` sentences this module composes from codes +
      counts, plus each ``rules[].code``/``hint``) carry no session content and are left RAW.
      They must be: the redactor is pattern-based and would corrupt them — its invoice
      pattern rewrites ``GRAPH_INVALID`` to ``GRAPH_«INV_1»`` (pinned by
      ``test_platform_authored_code_and_sentence_are_never_rewritten_by_the_redactor``), and
      a policy with ``mask_sample_values=True`` would tokenise numbers (``bool`` IS an
      ``int`` in Python), turning the verdict itself into a sentinel.

    Because the per-turn map is shared, a masked name here carries the SAME sentinel as in
    the draft projection, and ``stream_unredact`` restores it in the visible reply.
    """
    feedback = contract_feedback(session_id, tenant_id)
    if feedback is None:
        return None
    for issue in feedback["blocking"]:
        issue["message"] = red.redact_text(issue["message"])
        issue["where"] = red.redact_text(issue["where"])
    for refusal in feedback.get("rules") or []:
        refusal["rule_id"] = red.redact_text(str(refusal.get("rule_id") or ""))
        if "columns" in refusal:
            refusal["columns"] = [red.redact_text(str(c)) for c in refusal["columns"]]
    result["contract"] = feedback
    return feedback


__all__ = ["attach_contract_feedback", "contract_feedback"]
