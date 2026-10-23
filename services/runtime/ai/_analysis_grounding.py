"""Grounding of the analysis fields that ADD steps to a team (spec
``teach-recorded-workflow-e2e`` R-2 / R-5 / R-9 / R-15, D-2 / D-3).

Harness mapping (rules §0): **Context** (a step exists because the person asked for it —
the model points at the words, the harness checks the words are really there) +
**Governance** (who is messaged and who must approve is never invented: an unrequested
approval or message is a step the person did not ask for, an invented address is a leak).

The analyzer (an LLM) proposes; this module decides deterministically:

* ``notify`` — the result is messaged to people only when the analysis says so
  (``notify.requested``) AND the person's text bears it out (the ``quote`` is in it, or
  an allowed address they wrote). Extra recipients are kept only
  when their address is written in the text. "The text" is always the person's own
  INSTRUCTION lines (``_text_provenance.text_provenance``): an address or a request planted
  in pasted data (header lines, table / CSV rows, fenced / quoted blocks) is never
  evidence — such a recipient is dropped and counted (``grounding.provenance``).
  An address written as PROSE on an instruction line is structurally a request, so the
  tenant's RECIPIENT POLICY (governance data, ``notify_recipient_policy``) decides: an
  address outside the allowed domains is never proposed (dropped + counted
  ``grounding.recipient_policy``, no address text). The policy filters RECIPIENTS only —
  the request itself stands on its evidence (the quote found in the instruction lines,
  or an allowed address the person wrote), so the run owner is still told; an outside
  address alone is no evidence (review N / CMP-7: no channel-word shortcut).
  A request without that evidence is never composed — and never dropped silently: its
  missing / paraphrased quote is first a field the ONE repair turn asks the model to
  complete (``_job_analyzer_repair.gate_problems``); still unevidenced, the person is asked
  (``skill_labels.NOTIFY_CONFIRM_QUESTION`` in ``clarification_needed``,
  ``grounding.notify``, ``agentos_teach_notify_unevidenced_total``). A quote found only in
  pasted data is no request: dropped + counted (final-measure-2 N1/N2).
  A ``system_actions`` item is folded into the notify step only when it is the SAME
  request the notify already carries (:func:`fold_notify_actions` — structural, no word
  list): a recorded form submit or a tool write is never turned into a message, so its
  approval stays (review CMP-1).
* ``human_gates`` — an approval the person asked for carries a ``quote`` found in the
  text; an ungrounded quote is removed, so a read-only flow gets no approval it never
  asked for (writes keep theirs — ``_mcp_compose.compose_tail``).
* ``period`` — the ONE calendar period the instruction lines name ("tháng trước", "tuần
  trước nữa", "hôm qua", …) becomes a relative date range the device steps' date fields
  default to (R-5, Q2) — read by a small grammar (``_period_grammar``); a counted / plural
  or conflicting phrase is no default (``grounding.period_ambiguous``, review CMP-6).
* addresses — a source's / a recorded write's address (``target_url`` / ``url``) stays only
  when its host is written, exactly, on an instruction line (review CMP-8).
* ``prior`` (a chat refine) — a notify request, an approval quote, a recipient, a source
  address, the period and the written headers the PRIOR grounded analysis kept stay kept
  when re-emitted unchanged: their evidence may be an uploaded document this turn's text
  does not carry (review CMP-4).
* web pages the person signs into run on the person's machine — ``portal`` (server-side
  replay with a stored session) becomes ``device_recording`` (R-8: no stored password).
* ``detailed_operations`` — every operation carries the person's words (``quote``); a rule
  is built only with grounded parameters, else it is asked back (``_op_grounding`` — the
  same quote check as notify / approvals, one mechanism).

Pure + deterministic. Nothing here names a business process.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit

from prometheus_client import Counter

from ..notify_recipient_policy import RecipientPolicy, count_refused
from ._analysis_consensus import VOTES_KEY
from ._job_analyzer_output import coerce_booleans
from ._op_grounding import ground_operations, quote_in_text
from ._period_grammar import read_period
from ._text_provenance import header_line, text_provenance
from .skill_labels import NOTIFY_CONFIRM_QUESTION

#: A requested message the person's words do not bear out, by what happened to it: ``asked``
#: (the person gets :data:`NOTIFY_CONFIRM_QUESTION`) or ``data_only`` (its quote is in pasted
#: data — never a request). Either way no notify step is composed on the model's word alone.
NOTIFY_UNEVIDENCED_TOTAL = Counter(
    "agentos_teach_notify_unevidenced_total",
    "Requested notify steps without evidence in the person's words, by outcome",
    ["outcome"],
)

#: Email addresses as written in a text (no user value is ever invented from it).
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

#: A host name as written in a text (``admin.shop.vn``) — not the domain of an address.
_HOST_RE = re.compile(r"(?<![\w.@-])([a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*"
                      r"[a-z0-9])?)+)")
#: ``access_method`` values of a write that is executed as such (a tool / a recorded form).
_WRITE_METHODS = frozenset({"device_recording"})

_PORTAL_METHODS = frozenset({"portal", "web_ui", "browser", "browser_recording"})


def _fold(text: Any) -> str:
    """Case- and space-insensitive form (NFC, so a decomposed accent still matches)."""
    return " ".join(unicodedata.normalize("NFC", str(text or "")).casefold().split())


def _host_written(url: Any, text: str) -> bool:
    """True when the host of ``url`` (an http(s) address) is written in ``text`` as a whole
    host name — exact equality, never a substring (``a.vn`` is not ``data.vn``)."""
    try:
        host = (urlsplit(str(url or "").strip()).hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    written = {h.rstrip(".") for h in _HOST_RE.findall(_fold(text))}
    return bool(host) and host in written


def _ground_address(item: dict[str, Any], said: str, events: list[str], what: str,
                    prior: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """``item`` without the address keys (``target_url`` / ``url``) whose host the person
    did not write on an instruction line — unless ``prior`` (the same item, grounded
    earlier) already kept that very address."""
    out = item
    for key in ("target_url", "url"):
        url = item.get(key)
        if not url or _host_written(url, said) or (prior and prior.get(key) == url):
            continue
        out = {k: v for k, v in out.items() if k != key}
        events.append(f"grounding: {what} address not written by the person — dropped")
    return out


def emails_in(text: Any) -> list[str]:
    return list(dict.fromkeys(m.lower() for m in _EMAIL_RE.findall(str(text or ""))))


def is_notify_action(action: Any, notify: Any = None) -> bool:
    """A ``system_actions`` item that is the notify request emitted a second time: it
    cannot be executed as a write (no catalog tool, no form address, not a recorded form
    submit) AND its words and the requested notify's quote are the same request (one
    contains the other — ``quote_in_text``). Structural only: no channel-word list, so a
    real write is never rewritten into a message (review CMP-1)."""
    if not isinstance(action, Mapping) or action.get("tool") or action.get("target_url") \
            or action.get("url"):
        return False
    if str(action.get("access_method") or "").strip().lower() in _WRITE_METHODS:
        return False
    if not isinstance(notify, Mapping) or notify.get("requested") is not True:
        return False
    quote = str(notify.get("quote") or "")
    words = str(action.get("description") or action.get("name") or "")
    return bool(quote.strip() and words.strip()) and (
        quote_in_text(quote, words) or quote_in_text(words, quote))


def fold_notify_actions(analysis: dict[str, Any]) -> dict[str, Any]:
    """Drop the ``system_actions`` items that restate the requested notify
    (:func:`is_notify_action`); their addresses join the notify's recipients (still grounded
    and policy-checked like any recipient). Idempotent; ``analysis`` unchanged when none."""
    actions = analysis.get("system_actions")
    notify = analysis.get("notify")
    if not isinstance(actions, list) or not any(is_notify_action(a, notify) for a in actions):
        return analysis
    notify = dict(notify)
    recipients = [r for r in (notify.get("recipients") or []) if isinstance(r, str)]
    for action in actions:
        if is_notify_action(action, analysis.get("notify")):
            recipients += emails_in(" ".join(str(action.get(k) or "")
                                             for k in ("name", "description")))
    notify["recipients"] = list(dict.fromkeys(recipients))
    return {**analysis, "notify": notify, "system_actions": [
        a for a in actions if not is_notify_action(a, analysis.get("notify"))]}


#: Version of the grounding contract stamped on an analysis (``analysis["grounding"]``).
GROUNDING_VERSION = 1


def is_grounded(analysis: Mapping[str, Any]) -> bool:
    """True for an analysis that went through :func:`ground_analysis` — its ``notify`` /
    ``human_gates`` mean "what the person asked for". An analysis without the stamp (a
    legacy session, a fixture double) keeps the historic default: every named gate and a
    notify to the run owner."""
    return isinstance(analysis.get("grounding"), dict)


def notify_request(analysis: Mapping[str, Any]) -> dict[str, Any] | None:
    """``{"extras": [emails]}`` when the result is to be messaged, else ``None``."""
    folded = fold_notify_actions(dict(analysis))
    notify = folded.get("notify")
    if not is_grounded(folded) and not isinstance(notify, dict):
        return {"extras": []}  # legacy analysis: the historic owner notify
    if not isinstance(notify, dict) or notify.get("requested") is not True:
        return None
    extras: list[str] = []
    for item in notify.get("recipients") or []:
        extras += emails_in(item)
    return {"extras": list(dict.fromkeys(extras))}


def requested_gates(analysis: Mapping[str, Any], *, has_writes: bool) -> list[dict[str, Any]]:
    """The approvals to compose. A write keeps every gate (and gets a default one from
    ``compose_tail`` when none is named); a read-only flow keeps only the gates the person
    asked for — those carrying a ``quote``."""
    gates = [g for g in (analysis.get("human_gates") or []) if isinstance(g, dict)]
    if has_writes or not is_grounded(analysis):
        return gates
    return [g for g in gates if str(g.get("quote") or "").strip()]


def period_in(texts: Iterable[Any]) -> dict[str, str] | None:
    """The ONE period ``texts`` name → ``{phrase, start, end}``; ``None`` when none is
    named or the phrases do not read as exactly one period (``_period_grammar``)."""
    return read_period(texts)[0]


def analysis_period(analysis: Mapping[str, Any]) -> dict[str, str] | None:
    """The run period of the analysis: the stamp the analyzer grounded in the person's
    text, else a phrase the analysis itself carries (summary, sources, rules)."""
    stamped = (analysis.get("grounding") or {}).get("period") \
        if isinstance(analysis.get("grounding"), dict) else None
    if isinstance(stamped, dict) and stamped.get("start") and stamped.get("end"):
        return {k: str(stamped[k]) for k in ("phrase", "start", "end") if stamped.get(k)}
    texts: list[Any] = [analysis.get("summary")]
    for ds in analysis.get("data_sources") or []:
        if isinstance(ds, dict):
            texts += [ds.get("description"), ds.get("name")]
            texts += [p.get("label") for p in ds.get("params") or [] if isinstance(p, dict)]
    for br in analysis.get("business_rules") or []:
        if isinstance(br, dict):
            texts += [br.get("condition"), br.get("action")]
    return period_in(texts)


def iterate_from_groups(sources: list[Any]) -> list[Any]:
    """The legacy "one source per item" shape a MODEL writes (N device sources sharing a
    ``recording_group`` whose ``fixed_params`` differ in exactly ONE field) is the same
    download for each item: each member gets ``iterate`` on that field (row label = its
    name), so the composer folds the group into one map (``_device_map``). Anything else
    is left as written."""
    groups: dict[str, list[int]] = {}
    for i, ds in enumerate(sources):
        if isinstance(ds, dict) and ds.get("recording_group") and not ds.get("iterate") \
                and str(ds.get("access_method") or "") == "device_recording" \
                and isinstance(ds.get("fixed_params"), dict):
            groups.setdefault(str(ds["recording_group"]), []).append(i)
    out = list(sources)
    for members in groups.values():
        fixed = [sources[i]["fixed_params"] for i in members]
        keys = set().union(*fixed)
        varying = [k for k in sorted(keys) if len({str(f.get(k)) for f in fixed}) > 1]
        if len(members) < 2 or len(varying) != 1:
            continue
        key = varying[0]
        for i in members:
            ds = sources[i]
            value = ds["fixed_params"].get(key)
            if value in (None, ""):
                continue
            out[i] = {**ds, "fixed_params": {k: v for k, v in ds["fixed_params"].items()
                                             if k != key},
                      "iterate": {"key": key, "label": key, "values": [
                          {"label": str(ds.get("name") or value), "value": str(value)}]}}
    return out


def written_headers(text: Any) -> list[dict[str, Any]]:
    """The header lines the person WROTE (``[{file, columns}]``), read structurally from
    each line of ``text`` — every cell is a verbatim piece of that line, nothing inferred.
    The composer binds each to a stream by its file name (``_column_ownership``)."""
    lines = (header_line(line) for line in str(text or "").splitlines())
    return [{"file": name, "columns": cells} for name, cells in filter(None, lines)]


def _same_request(item: Any, prior_item: Any, keys: tuple[str, ...]) -> bool:
    """``item`` re-emits ``prior_item`` (the same values under ``keys``)."""
    return isinstance(item, Mapping) and isinstance(prior_item, Mapping) and all(
        item.get(k) == prior_item.get(k) for k in keys)


def _prior_of(prior: Mapping[str, Any] | None) -> dict[str, Any]:
    """What a grounded ``prior`` analysis kept: its notify, approval quotes, source
    addresses (by name), period and written headers — ``{}`` for none / ungrounded."""
    if not isinstance(prior, Mapping) or not is_grounded(prior):
        return {}
    notify = prior.get("notify") if isinstance(prior.get("notify"), Mapping) else {}
    grounding = prior.get("grounding") if isinstance(prior.get("grounding"), Mapping) else {}
    return {
        "notify": notify if notify.get("requested") is True else None,
        "recipients": {e for r in notify.get("recipients") or [] for e in emails_in(r)},
        "gate_quotes": {str(g.get("quote")) for g in prior.get("human_gates") or []
                        if isinstance(g, Mapping) and g.get("quote")},
        "sources": {str(d.get("name") or ""): d for d in prior.get("data_sources") or []
                    if isinstance(d, Mapping)},
        "actions": [a for a in prior.get("system_actions") or [] if isinstance(a, Mapping)],
        "period": grounding.get("period"), "headers": grounding.get("headers")}


def notify_quote_evidence(notify: Any, said: str, data: str) -> str:
    """Where a REQUESTED notify's ``quote`` is: ``"said"`` (on an instruction line),
    ``"data"`` (only in pasted data — never a request), ``"none"`` (missing or not the
    person's exact words — a field the model can complete, ``_job_analyzer_repair``);
    ``""`` when nothing is requested. One reading for the repair gate and the grounding."""
    if not isinstance(notify, Mapping) or notify.get("requested") is not True:
        return ""
    quote = notify.get("quote")
    if quote_in_text(quote, said):
        return "said"
    return "data" if quote_in_text(quote, data) else "none"


def _ground_notify(notify: dict[str, Any], said: str, data: str, policy: RecipientPolicy,
                   before: Mapping[str, Any], events: list[str]
                   ) -> tuple[dict, int, int, str]:
    """``(notify, recipients written only in pasted data, recipients refused, unevidenced)``
    — ``unevidenced`` is ``""``, ``"asked"`` or ``"data_only"`` (:data:`NOTIFY_UNEVIDENCED_TOTAL`).

    A recipient stays when the person wrote it on an instruction line (or the prior
    grounded analysis kept it) AND the tenant's policy allows its domain. The REQUEST
    stands on its own evidence — its quote on an instruction line, an allowed address the
    person wrote, or the prior grounded request re-emitted — so a refused address never
    takes the run owner's message with it (review N)."""
    named = [e for r in notify.get("recipients") or [] for e in emails_in(r)]
    said_emails = set(emails_in(said)) | set(before.get("recipients") or ())
    written = [e for e in named if e in said_emails]
    kept = [e for e in written if policy.allows(e)]
    refused = len(written) - len(kept)
    data_only = sum(1 for e in named if e not in written and e in emails_in(data))
    if data_only:
        events.append(f"grounding: {data_only} notify recipient(s) found only in pasted "
                      "data — dropped")
    if refused:
        events.append(f"grounding: {refused} notify recipient(s) outside the tenant's "
                      "recipient policy — dropped (the run owner is still notified)")
        count_refused("compose", refused)
    if len(written) + data_only != len([r for r in notify.get("recipients") or [] if r]):
        events.append("grounding: notify recipient not written in the text — dropped")
    carried = before.get("notify") is not None and _same_request(
        notify, before["notify"], ("requested", "quote"))
    where = notify_quote_evidence(notify, said, data)
    out = {**notify, "recipients": kept}
    unevidenced = ""
    if where and where != "said" and not (kept or carried):
        # Never composed on the model's word alone — and never lost silently: a request
        # whose quote is not the person's words (after the one repair turn) is ASKED; one
        # quoted only from pasted data is not a request (dropped + counted).
        out["requested"] = False
        unevidenced = "data_only" if where == "data" else "asked"
        events.append("grounding: notify request quoted only from pasted data — dropped"
                      if where == "data" else
                      "grounding: notify request not found in the person's words — asked")
        NOTIFY_UNEVIDENCED_TOTAL.labels(unevidenced).inc()
    return out, data_only, refused, unevidenced


def ground_analysis(analysis: dict[str, Any], text: str, *,
                    prior: Mapping[str, Any] | None = None,
                    headers: Iterable[Any] | None = None,
                    recipient_policy: RecipientPolicy | None = None,
                    ) -> tuple[dict[str, Any], list[str]]:
    """Check the step-adding fields of a fresh analysis against the person's ``text``.

    Returns ``(analysis, events)``; each event names what was dropped and why (no user
    text in it). Never raises. The result carries ``grounding`` (:func:`is_grounded`):
    from then on the composer adds only the steps the person asked for. ``text`` is
    every word the person wrote (requirement + chat turns); ``prior`` the grounded analysis
    a chat turn refines (what it kept stays kept when re-emitted unchanged — module
    docstring); ``headers`` the sample columns when known
    (``_op_grounding.ground_operations``); ``recipient_policy`` the tenant's allowed
    recipient domains (``notify_recipient_policy.for_tenant``) — ``None`` is the closed
    policy: no extra recipient is proposed (fail-closed, the owner is still told)."""
    events: list[str] = []
    # PROVENANCE: only the person's own instruction lines evidence a message, a recipient,
    # an approval, a period, an address or an operation — words inside pasted data (header
    # lines, table / sheet / CSV rows, fenced or quoted blocks) are data, never a request.
    prov = text_provenance(text)
    said = prov["instruction"]
    # GOVERNANCE: an address outside the tenant's recipient policy is never proposed (the
    # policy is the deterministic gate — prose injection looks like a request).
    policy = recipient_policy or RecipientPolicy.closed()
    before = _prior_of(prior)
    data_only = refused = 0
    unevidenced = ""
    # Both writer doors (analyzer, chat refine) pass here: a ``boolean`` field the endpoint
    # returned as JSON text is read by the schema, never guessed (final-measure-2 A1).
    out = fold_notify_actions(coerce_booleans(dict(analysis)))
    votes = out.pop(VOTES_KEY, None)               # k-sample consensus counts, if any
    if isinstance(out.get("notify"), dict):
        out["notify"], data_only, refused, unevidenced = _ground_notify(
            dict(out["notify"]), said, prov["data"], policy, before, events)
    if unevidenced == "asked":
        out["clarification_needed"] = list(dict.fromkeys(
            [*(out.get("clarification_needed") or []), NOTIFY_CONFIRM_QUESTION]))
    gates = []
    for gate in out.get("human_gates") or []:
        if isinstance(gate, dict) and gate.get("quote") and not quote_in_text(
                gate["quote"], said) and str(gate["quote"]) not in before.get("gate_quotes", ()):
            gate = {k: v for k, v in gate.items() if k != "quote"}
            events.append("grounding: approval without a quote in the person's words — "
                          "not requested")
        gates.append(gate)
    if "human_gates" in out:
        out["human_gates"] = gates
    period, ambiguous = read_period([said])
    if period is None and not ambiguous and isinstance(before.get("period"), dict):
        period = dict(before["period"])
    out["grounding"] = {"version": GROUNDING_VERSION, "period": period,
                        "provenance": {"data_lines": prov["data_lines"],
                                       "recipients_data_only": data_only},
                        "recipient_policy": {"source": policy.source, "refused": refused,
                                             "outside_addresses": len([
                                                 e for e in emails_in(said)
                                                 if not policy.allows(e)])}}
    if isinstance(votes, dict):
        out["grounding"]["consensus"] = votes
    if unevidenced:
        out["grounding"]["notify"] = {"unevidenced": unevidenced}
    if ambiguous:
        out["grounding"]["period_ambiguous"] = True
        events.append("grounding: the period named is not one period — no date default")
    # ``instructed``: the person also named the file on an instruction line (a header
    # that only the pasted line carries is a sample — ``_sample_sources``).
    written = [{**h, "instructed": quote_in_text(h["file"], said)}
               for h in written_headers(text)] or [h for h in before.get("headers") or []
                                                   if isinstance(h, dict)]
    if written:
        out["grounding"]["headers"] = written
    sources = []
    for ds in out.get("data_sources") or []:
        if isinstance(ds, dict) and ds.get("role") != "output" and \
                str(ds.get("access_method") or "").strip().lower() in _PORTAL_METHODS:
            ds = {**ds, "access_method": "device_recording"}
            events.append("grounding: web page signed in by the person → device step (R-8)")
        if isinstance(ds, dict):
            ds = _ground_address(ds, said, events, "source",
                                 before.get("sources", {}).get(str(ds.get("name") or "")))
        sources.append(ds)
    if "data_sources" in out:
        out["data_sources"] = iterate_from_groups(sources)
    if isinstance(out.get("system_actions"), list):
        out["system_actions"] = [_ground_address(a, said, events, "write", next(
            (p for p in before.get("actions") or [] if p.get("description") ==
             a.get("description")), None)) if isinstance(a, dict) else a
            for a in out["system_actions"]]
    out, op_events = ground_operations(out, text, prior=prior, headers=headers)
    return out, events + op_events


__all__ = [
    "GROUNDING_VERSION", "analysis_period", "emails_in", "fold_notify_actions",
    "NOTIFY_UNEVIDENCED_TOTAL", "ground_analysis", "is_grounded", "is_notify_action",
    "iterate_from_groups", "notify_quote_evidence", "notify_request", "period_in", "quote_in_text", "requested_gates", "written_headers",
]
