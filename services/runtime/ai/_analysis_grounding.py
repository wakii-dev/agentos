"""Grounding of the analysis fields that ADD steps to a team (spec
``teach-recorded-workflow-e2e`` R-2 / R-5 / R-9 / R-15, D-2 / D-3).

Harness mapping (rules §0): **Context** (a step exists because the person asked for it —
the model points at the words, the harness checks the words are really there) +
**Governance** (who is messaged and who must approve is never invented: an unrequested
approval or message is a step the person did not ask for, an invented address is a leak).

The analyzer (an LLM) proposes; this module decides deterministically:

* ``notify`` — the result is messaged to people only when the analysis says so
  (``notify.requested``) AND the person's text bears it out (the ``quote`` is in it, an
  address they wrote, or the message channel named). Extra recipients are kept only
  when their address is written in the text.
  A system "write" that is really "send the result over FPT Chat / a message" is the
  notify step, not a write into a company system (:func:`fold_notify_actions`).
* ``human_gates`` — an approval the person asked for carries a ``quote`` found in the
  text; an ungrounded quote is removed, so a read-only flow gets no approval it never
  asked for (writes keep theirs — ``_mcp_compose.compose_tail``).
* ``period`` — a recognised calendar phrase ("tháng trước", "tuần trước", "hôm qua", …)
  in the text becomes a relative date range the device steps' date fields default to
  (R-5, Q2). A fixed phrase table, no model.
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

from ._op_grounding import ground_operations, quote_in_text

#: Email addresses as written in a text (no user value is ever invented from it).
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

#: Words that name the platform's message channel (FPT Chat) in a step description.
NOTIFY_CHANNEL_MARKERS: tuple[str, ...] = (
    "fpt chat", "fptchat", "tin nhắn", "nhắn", "thông báo", "chat", "gửi cho", "báo cho",
)

#: Recognised relative periods → (start token, end token) of ``relative_date``'s grammar.
#: Longest phrase first so "tuần trước nữa" never reads as "tuần trước".
PERIOD_PHRASES: tuple[tuple[str, tuple[str, str]], ...] = (
    ("tháng trước", ("M-1:SOM", "M-1:EOM")),
    ("tháng vừa rồi", ("M-1:SOM", "M-1:EOM")),
    ("tháng vừa qua", ("M-1:SOM", "M-1:EOM")),
    ("last month", ("M-1:SOM", "M-1:EOM")),
    ("tuần trước", ("W-1:SOW", "W-1:EOW")),
    ("tuần vừa rồi", ("W-1:SOW", "W-1:EOW")),
    ("last week", ("W-1:SOW", "W-1:EOW")),
    ("hôm qua", ("D-1", "D-1")),
    ("ngày hôm trước", ("D-1", "D-1")),
    ("yesterday", ("D-1", "D-1")),
    ("năm trước", ("Y-1:SOY", "Y-1:EOY")),
    ("năm ngoái", ("Y-1:SOY", "Y-1:EOY")),
    ("last year", ("Y-1:SOY", "Y-1:EOY")),
)

_PORTAL_METHODS = frozenset({"portal", "web_ui", "browser", "browser_recording"})


def _fold(text: Any) -> str:
    """Case- and space-insensitive form (NFC, so a decomposed accent still matches)."""
    return " ".join(unicodedata.normalize("NFC", str(text or "")).casefold().split())


def emails_in(text: Any) -> list[str]:
    return list(dict.fromkeys(m.lower() for m in _EMAIL_RE.findall(str(text or ""))))


def _action_text(action: Mapping[str, Any]) -> str:
    return _fold(" ".join(str(action.get(k) or "") for k in ("name", "description")))


def is_notify_action(action: Any) -> bool:
    """A ``system_actions`` item that only sends the result as a message: no catalog tool,
    no form address, and its words name the message channel."""
    if not isinstance(action, Mapping) or action.get("tool") or action.get("target_url"):
        return False
    if str(action.get("access_method") or "").strip().lower() == "mcp":
        return False
    text = _action_text(action)
    return any(m in text for m in NOTIFY_CHANNEL_MARKERS)


def fold_notify_actions(analysis: dict[str, Any]) -> dict[str, Any]:
    """Move message-only "writes" into ``notify`` (requested, their addresses as recipients).
    Idempotent; returns ``analysis`` unchanged when there is none."""
    actions = analysis.get("system_actions")
    if not isinstance(actions, list) or not any(is_notify_action(a) for a in actions):
        return analysis
    folded = [a for a in actions if is_notify_action(a)]
    notify = dict(analysis.get("notify") or {}) if isinstance(analysis.get("notify"), dict) else {}
    recipients = [r for r in (notify.get("recipients") or []) if isinstance(r, str)]
    for action in folded:
        recipients += emails_in(" ".join(str(action.get(k) or "") for k in ("name", "description")))
        notify.setdefault("quote", str(action.get("description") or action.get("name") or ""))
    notify["requested"] = True
    notify["recipients"] = list(dict.fromkeys(recipients))
    return {**analysis, "notify": notify,
            "system_actions": [a for a in actions if not is_notify_action(a)]}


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
    """The first recognised period phrase in ``texts`` → ``{phrase, start, end}``."""
    for text in texts:
        folded = _fold(text)
        if not folded:
            continue
        for phrase, (start, end) in PERIOD_PHRASES:
            if phrase in folded:
                return {"phrase": phrase, "start": start, "end": end}
    return None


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


#: A header line as people paste it: ``<file>: a | b | c`` (an optional list marker in
#: front). ``|`` / tab separate cells for any label; ``;`` / ``,`` only when the label is a
#: file name (has an extension) — so a prose line "Bước 1: tải, lọc" is never a header.
_HEADER_LINE_RE = re.compile(r"^\s*(?:[-*•+]|\d{1,2}[.)])?\s*(?P<file>[^:\n]{1,120}?)\s*:\s*(?P<cells>.+)$")
_FILE_NAME_RE = re.compile(r"\.[A-Za-z0-9]{2,5}$")
_HEADER_CELL_MAX_WORDS = 8
_HEADER_CELL_MAX_CHARS = 80


def _header_cells(raw: str, *, file_like: bool) -> list[str]:
    for sep in ("|", "\t") + ((";", ",") if file_like else ()):
        if sep in raw:
            cells = [" ".join(c.strip().strip("`\"'“”").split()) for c in raw.split(sep)]
            cells = [c for c in cells if c]
            if len(cells) >= 2 and all(len(c) <= _HEADER_CELL_MAX_CHARS
                                       and len(c.split()) <= _HEADER_CELL_MAX_WORDS
                                       for c in cells):
                return cells
            return []
    return []


def written_headers(text: Any) -> list[dict[str, Any]]:
    """The header lines the person WROTE (``[{file, columns}]``), read structurally from
    each line of ``text`` — every cell is a verbatim piece of that line, nothing inferred.
    The composer binds each to a stream by its file name (``_column_ownership``)."""
    out: list[dict[str, Any]] = []
    for line in str(text or "").splitlines():
        m = _HEADER_LINE_RE.match(line)
        if not m:
            continue
        name = m.group("file").strip().strip("`\"'“”*")
        cells = _header_cells(m.group("cells"), file_like=bool(_FILE_NAME_RE.search(name)))
        if name and cells:
            out.append({"file": name, "columns": cells})
    return out


def ground_analysis(analysis: dict[str, Any], text: str, *,
                    prior: Mapping[str, Any] | None = None,
                    headers: Iterable[Any] | None = None) -> tuple[dict[str, Any], list[str]]:
    """Check the step-adding fields of a fresh analysis against the person's ``text``.

    Returns ``(analysis, events)``; each event names what was dropped and why (no user
    text in it). Never raises. The result carries ``grounding`` (:func:`is_grounded`):
    from then on the composer adds only the steps the person asked for. ``text`` is
    every word the person wrote (requirement + chat turns); ``prior`` the grounded analysis
    a chat turn refines (verified ops keep their verdict); ``headers`` the sample columns
    when known (``_op_grounding.ground_operations``)."""
    events: list[str] = []
    out = fold_notify_actions(dict(analysis))
    notify = out.get("notify")
    if isinstance(notify, dict):
        notify = dict(notify)
        kept = [e for r in notify.get("recipients") or [] for e in emails_in(r)
                if e in emails_in(text)]
        if len(kept) != len([r for r in notify.get("recipients") or [] if r]):
            events.append("grounding: notify recipient not written in the text — dropped")
        notify["recipients"] = kept
        # Evidence the person asked for a message: the quoted words, an address they
        # wrote, or the message channel named in their text. None of these ⇒ dropped.
        folded_text = _fold(text)
        evidence = (quote_in_text(notify.get("quote"), text) or bool(kept)
                    or any(m in folded_text for m in NOTIFY_CHANNEL_MARKERS))
        if notify.get("requested") is True and not evidence:
            notify["requested"] = False
            events.append("grounding: notify request not found in the text — dropped")
        out["notify"] = notify
    gates = []
    for gate in out.get("human_gates") or []:
        if isinstance(gate, dict) and gate.get("quote") and not quote_in_text(gate["quote"], text):
            gate = {k: v for k, v in gate.items() if k != "quote"}
            events.append("grounding: approval without a quote in the text — not requested")
        gates.append(gate)
    if "human_gates" in out:
        out["human_gates"] = gates
    out["grounding"] = {"version": GROUNDING_VERSION, "period": period_in([text])}
    written = written_headers(text)
    if written:
        out["grounding"]["headers"] = written
    sources = []
    for ds in out.get("data_sources") or []:
        if isinstance(ds, dict) and ds.get("role") != "output" and \
                str(ds.get("access_method") or "").strip().lower() in _PORTAL_METHODS:
            ds = {**ds, "access_method": "device_recording"}
            events.append("grounding: web page signed in by the person → device step (R-8)")
        sources.append(ds)
    if "data_sources" in out:
        out["data_sources"] = iterate_from_groups(sources)
    out, op_events = ground_operations(out, text, prior=prior, headers=headers)
    return out, events + op_events


__all__ = [
    "GROUNDING_VERSION", "NOTIFY_CHANNEL_MARKERS", "PERIOD_PHRASES", "analysis_period",
    "emails_in", "fold_notify_actions", "ground_analysis", "is_grounded", "is_notify_action",
    "iterate_from_groups",
    "notify_request", "period_in", "quote_in_text", "requested_gates", "written_headers",
]
