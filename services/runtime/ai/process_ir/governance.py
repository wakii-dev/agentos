"""Deterministic governance defaults of the Process IR (spec teach-compose-v2 R-8, D-9, R-13).

Harness mapping (rules §0): **Governance** (what may become an approval, a report, a message,
a period parameter is decided by rules over the person's own words — never by "the model
said so") + **Security** (a recipient comes only from an instruction line and passes the
tenant's ``notify_recipient_policy``; nothing is grounded by a pasted cell).

Each rule fixes one root-cause group of the MEAS5 analysis at its own layer:

* **F — notify** (:func:`ground_notifications`): a notification is kept only when its
  evidence sentence names a channel of the channel registry (DATA, passed in — never a word
  list here); when the instructions name a registered channel and no notification was
  extracted (LLM variance) one is composed from that clause — grounded in the person's words.
* **B — no invented approval** (:func:`ground_approvals`): only an ``approve`` intent is an
  approval (``enums.KEPT_APPROVAL_INTENTS``); an approval evidenced only by a sample cell, or
  whose words are the send request (its span contains or sits inside a notification span
  AND names a registered channel), or are exactly an output's words, is dropped.
* **C — no invented report** (:func:`ground_outputs`): an output exists only when one was
  extracted; nothing here (or anywhere in v2) adds a default deliverable; an output whose
  every span is the send request (same test as B) is that sentence, not a file request.
* **G — period** (:func:`ground_period_params`): the run period is read by
  ``_period_grammar.read_period`` first; a "từ … đến …" (from … to …) clause naming it always
  yields the D-5 ``date_from`` / ``date_to`` pair; otherwise the person's date params get the
  period as their relative default (one ⇒ start, two ⇒ start/end); when no param is
  date-typed, the param whose evidence quotes the period phrase is that date (re-typed).

Every change is reported as an :class:`~.validate.IrIssue` (``dropped`` / ``adjusted``) so
the composer can audit it. Pure, no LLM, no I/O.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Mapping, Sequence

from ...notify_recipient_policy import RecipientPolicy, count_refused
from .._analysis_grounding import emails_in
from .._device_params import _period_range
from .._op_grounding import fold
from .._period_grammar import read_period, readings
from .enums import KEPT_APPROVAL_INTENTS, ApprovalIntent
from .validate import (
    ADJUSTED,
    DROPPED,
    IrIssue,
    clause_spans,
    nfc,
    sentence_spans,
    turn_parts,
    turn_spans,
)

#: A from–to construct on one clause ("từ ngày – đến ngày", "from … to …") — grammar of the
#: range itself, not a phrase table of periods.
_FROM_TO_RE = re.compile(r"\btừ\b.{0,80}?\bđến\b|\bfrom\b.{0,80}?\bto\b", re.IGNORECASE)
_DATE_TYPES = frozenset({"date", "datetime"})


def _issue(code: str, eid: str, action: str, **detail: Any) -> IrIssue:
    return IrIssue(code, eid, None, action, detail)


def _within(inner: tuple[int, int, int], outer: tuple[int, int, int]) -> bool:
    return inner[0] == outer[0] and outer[1] <= inner[1] and inner[2] <= outer[2]


def _channel_in(text: str, channels: Mapping[str, Sequence[str]]) -> list[str]:
    folded = f" {fold(text)} "
    return [ch for ch, phrases in channels.items()
            if any(f" {fold(p)} " in folded for p in phrases if fold(p))]


# ── F: notifications ─────────────────────────────────────────────────────────────────

def _recipients(raw: Sequence[Any], said: str, policy: RecipientPolicy, eid: str
                ) -> tuple[list[str], list[IrIssue]]:
    """Emails written on an instruction line AND allowed by the tenant policy; a label
    that is not an address is not resolvable here (the run owner is always told). The
    caller adds the addresses written in the notification's own evidence sentence."""
    said_emails = set(emails_in(said))
    kept: list[str] = []
    refused = unsaid = labels = 0
    for item in raw:
        found = emails_in(item)
        if not found:
            labels += 1
        for email in found:
            if email not in said_emails:
                unsaid += 1
            elif not policy.allows(email):
                refused += 1
            elif email not in kept:
                kept.append(email)
    count_refused("compose", refused)
    issues = [_issue(code, eid, DROPPED, count=n) for code, n in (
        ("recipient_not_in_instruction", unsaid), ("recipient_outside_policy", refused),
        ("recipient_not_an_address", labels)) if n]
    return kept, issues


def ground_notifications(ir: dict[str, Any], turns: Sequence[str], *,
                         channels: Mapping[str, Sequence[str]],
                         recipient_policy: RecipientPolicy) -> list[IrIssue]:
    """Rule F (module docstring). Mutates ``ir["notifications"]``."""
    said_all = "\n".join(p[0] for p in (turn_parts(turns, i) for i in range(len(turns))) if p)
    kept: list[dict[str, Any]] = []
    issues: list[IrIssue] = []
    for ntf in ir.get("notifications") or []:
        eid = ntf.get("id", "")
        sentences = [p[0][a:b] for t, s, e in turn_spans(ntf)
                     if (p := turn_parts(turns, t))
                     for a, b in sentence_spans(p[0]) if a < e and s < b]
        channel = ntf.get("channel")
        if channel not in channels:
            issues.append(_issue("channel_unknown", eid, DROPPED, channel=str(channel)))
            continue
        if not any(channel in _channel_in(s, channels) for s in sentences):
            issues.append(_issue("channel_not_in_evidence", eid, DROPPED, channel=channel))
            continue
        ntf = dict(ntf)
        # G-N: the addresses the person wrote in the send sentence itself are recipients
        # even when the model listed only a label ("tổ bảo vệ") — instruction text, R-13.
        written = [e for s in sentences for e in emails_in(s)]
        ntf["recipients"], rec_issues = _recipients(
            [*(ntf.get("recipients") or []), *written], said_all, recipient_policy, eid)
        issues += rec_issues
        kept.append(ntf)
    covered = {ch: [sp for n in kept if n["channel"] == ch for sp in turn_spans(n)]
               for ch in channels}
    # A source whose OWN words name the channel ("tải file từ nhóm FPT Chat") says where the
    # data comes from — that clause is not a send request (review Pass 2: no invented notify).
    for src in ir.get("sources") or []:
        for sp in turn_spans(src):
            for ch in _channel_in(_span_text(turns, sp), channels):
                covered[ch].append(sp)
    for turn in range(len(turns)):
        parts = turn_parts(turns, turn)
        for a, b in clause_spans(parts[0]) if parts else []:
            for ch in _channel_in(parts[0][a:b], channels):
                if any(t == turn and s < b and a < e for t, s, e in covered[ch]):
                    continue
                ntf = {"id": _free_id(ir, kept, f"ntf_{ch}"), "channel": ch,
                       "recipients": [],
                       "evidence": [{"turn": turn, "quote": parts[0][a:b], "start": a,
                                     "end": b}]}
                ntf["recipients"], rec_issues = _recipients(
                    emails_in(parts[0][a:b]), said_all, recipient_policy, ntf["id"])
                issues += rec_issues + [_issue("notification_from_channel_phrase", ntf["id"],
                                               ADJUSTED, channel=ch)]
                covered[ch].append((turn, a, b))
                kept.append(ntf)
    ir["notifications"] = kept
    return issues


def _free_id(ir: Mapping[str, Any], extra: Sequence[Mapping[str, Any]], base: str) -> str:
    taken = {e.get("id") for section in ("sources", "steps", "outputs", "notifications",
                                         "approvals", "params")
             for e in ir.get(section) or [] if isinstance(e, Mapping)}
    taken |= {e.get("id") for e in extra}
    base = re.sub(r"[^a-z0-9_]", "_", base.lower())
    candidate, n = base, 2
    while candidate in taken:
        candidate, n = f"{base}_{n}", n + 1
    return candidate


# ── B: approvals ─────────────────────────────────────────────────────────────────────

def _span_text(turns: Sequence[str], span: tuple[int, int, int]) -> str:
    parts = turn_parts(turns, span[0])
    return parts[0][span[1]:span[2]] if parts else ""


def _is_send_words(span: tuple[int, int, int], send: Sequence[tuple[int, int, int]],
                   turns: Sequence[str], channels: Mapping[str, Sequence[str]]) -> bool:
    """``span`` is the send request: it contains, or sits inside, a notification span AND
    its own words name a registered channel (so a file / approval clause that merely shares
    a sentence with the message is not mistaken for it)."""
    return any(_within(span, s) or _within(s, span) for s in send) \
        and bool(_channel_in(_span_text(turns, span), channels))


def ground_approvals(ir: dict[str, Any], turns: Sequence[str],
                     channels: Mapping[str, Sequence[str]]) -> list[IrIssue]:
    """Rule B (module docstring). Run AFTER :func:`ground_notifications`."""
    send = [sp for el in ir.get("notifications") or [] for sp in turn_spans(el)]
    outputs = {sp for el in ir.get("outputs") or [] for sp in turn_spans(el)}
    kept, issues = [], []
    for apr in ir.get("approvals") or []:
        eid = apr.get("id", "")
        intent = apr.get("intent", ApprovalIntent.APPROVE.value)
        if intent not in {i.value for i in KEPT_APPROVAL_INTENTS}:
            issues.append(_issue("approval_intent_not_approve", eid, DROPPED,
                                 intent=str(intent)))
            continue
        spans = turn_spans(apr)
        if not spans:
            issues.append(_issue("approval_not_in_instruction", eid, DROPPED))
            continue
        own = [sp for sp in spans if sp not in outputs
               and not _is_send_words(sp, send, turns, channels)]
        if not own:
            issues.append(_issue("approval_is_send_sentence", eid, DROPPED))
            continue
        kept.append(apr)
    ir["approvals"] = kept
    return issues


# ── C: outputs ───────────────────────────────────────────────────────────────────────

def ground_outputs(ir: dict[str, Any], turns: Sequence[str],
                   channels: Mapping[str, Sequence[str]]) -> list[IrIssue]:
    """Rule C (module docstring). Never adds an output."""
    send = [sp for el in ir.get("notifications") or [] for sp in turn_spans(el)]
    kept, issues = [], []
    for out in ir.get("outputs") or []:
        spans = turn_spans(out)
        if not spans:
            issues.append(_issue("output_not_in_instruction", out.get("id", ""), DROPPED))
        elif all(_is_send_words(sp, send, turns, channels) for sp in spans):
            issues.append(_issue("output_is_send_sentence", out.get("id", ""), DROPPED))
        else:
            kept.append(out)
    ir["outputs"] = kept
    return issues


# ── G: period params ─────────────────────────────────────────────────────────────────

def _period_clause(turns: Sequence[str], period: Mapping[str, str]
                   ) -> tuple[int, int, int, bool] | None:
    """``(turn, start, end, from_to)`` of the first sentence naming ``period``."""
    for turn in range(len(turns)):
        parts = turn_parts(turns, turn)
        for a, b in sentence_spans(parts[0]) if parts else []:
            sentence = parts[0][a:b]
            if any(r and (r["start"], r["end"]) == (period["start"], period["end"])
                   for _, r in readings(sentence)):
                return turn, a, b, bool(_FROM_TO_RE.search(sentence))
    return None


def ground_period_params(ir: dict[str, Any], turns: Sequence[str]) -> list[IrIssue]:
    """Rule G (module docstring). Mutates ``ir["params"]``."""
    instructions = [p[0] for p in (turn_parts(turns, i) for i in range(len(turns))) if p]
    period, _ = read_period(instructions)
    clause = _period_clause(turns, period) if period else None
    if not period or not clause:
        return []
    turn, a, b, from_to = clause
    evidence = {"turn": turn, "quote": turn_parts(turns, turn)[0][a:b], "start": a, "end": b}
    params = [p for p in ir.get("params") or [] if isinstance(p, dict)]
    dates = [p for p in params if isinstance(p.get("param"), dict)
             and p["param"].get("type") in _DATE_TYPES and p["param"].get("mode") != "iterate"]
    retyped = set()
    if not dates:  # the param quoting the period phrase IS the period, whatever its type
        dates = _quoting_period(params, turns, period["phrase"])
        retyped = {id(p) for p in dates}
    if from_to:
        pair = _period_range(period)
        wanted = [{"id": f"prm_{p['key']}", "param": p, "evidence": [dict(evidence)]}
                  for p in pair]
        if [d["param"] for d in dates] == pair:
            return []
        others = [p for p in params if p not in dates]
        for w in wanted:
            w["id"] = _free_id({"params": others}, [], w["id"])
        ir["params"] = others + wanted
        return [_issue("period_pair_from_grammar", w["id"], ADJUSTED,
                       replaced=len(dates), phrase=period["phrase"]) for w in wanted]
    sides = {1: ("start",), 2: ("start", "end")}.get(len(dates), ())
    issues = []
    for param, side in zip(dates, sides):
        default = {"relative": period[side]}
        if id(param) in retyped:
            was = param["param"].get("type")
            param["param"] = {**param["param"], "type": "date", "enum_values": None,
                              "mode": "relative", "default": default}
            issues.append(_issue("period_param_retyped", param.get("id", ""), ADJUSTED,
                                 side=side, phrase=period["phrase"], was=was))
        elif param["param"].get("mode") != "relative" or param["param"].get("default") != default:
            param["param"] = {**param["param"], "mode": "relative", "default": default}
            issues.append(_issue("period_default_from_grammar", param.get("id", ""),
                                 ADJUSTED, side=side, phrase=period["phrase"]))
    return issues


def _quoting_period(params: Sequence[dict[str, Any]], turns: Sequence[str], phrase: str
                    ) -> list[dict[str, Any]]:
    """Non-date, non-iterate params whose located instruction evidence contains the period
    phrase the grammar read (x1 G-P: the model typed "tháng trước" as ``text``)."""
    want = fold(phrase)
    return [p for p in params if isinstance(p.get("param"), dict)
            and p["param"].get("mode") != "iterate" and want
            and any(want in fold(_span_text(turns, sp)) for sp in turn_spans(p))]


# ── entry ────────────────────────────────────────────────────────────────────────────

def apply_governance(ir: Mapping[str, Any], *, turns: Sequence[str],
                     channels: Mapping[str, Sequence[str]],
                     recipient_policy: RecipientPolicy | None = None
                     ) -> tuple[dict[str, Any], list[IrIssue]]:
    """F → B → C → G on a copy of ``ir``. ``recipient_policy`` ``None`` = closed (no extra
    recipient; the run owner is always notified). ``channels`` = the channel registry
    (channel id → phrases naming it), data owned by ``services/notifications``."""
    out = copy.deepcopy(dict(ir))
    policy = recipient_policy or RecipientPolicy.closed()
    turns = [nfc(t) for t in turns]
    issues = ground_notifications(out, turns, channels=channels, recipient_policy=policy)
    issues += ground_approvals(out, turns, channels)
    issues += ground_outputs(out, turns, channels)
    issues += ground_period_params(out, turns)
    return out, issues


__all__ = ["apply_governance", "ground_approvals", "ground_notifications", "ground_outputs",
           "ground_period_params"]
