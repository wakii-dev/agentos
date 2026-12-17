"""Ticket info on an approval card, one place for both engines (spec ams-approval-card-ticket-info).

Harness component: **Governance** (the approver sees the ticket they decide on) with
**Orchestration** as the caller (the Temporal activity and the in-process handler both build
the card payload through :func:`enrich_card`).

An AMS approval whose run carries a ticket key gets ``payload.ticket_view`` =
``{issue_key, title, priority, reporter, status, monitor?, description?, captured_at}``
(six short fields clipped, ``description`` clipped to :data:`DESCRIPTION_MAX`; never comments,
attachments or links). Source order (D-2), the first that has content wins:

1. ``declared``    the author's own ``ticket_view`` (kept; its ``captured_at`` is dropped);
2. ``step_output`` the output of an already-run ``jira_get_issue`` step of this run;
3. ``run_card``    the ``ticket_view`` of another approval of the same run, same key;
4. ``jira_read``   ONE fresh read through an injected ``reader`` (T-5 supplies it, owner credential
   only; ``None`` here ⇒ skipped);
5. ``key_only``    ``{issue_key}`` (never blocks the card).

``captured_at`` is the SERVER's UTC time on every branch that has a ticket_view (AD-12). Also sets
the card title: the workflow's name with its run-mode tag (:func:`workflow_title`, spec
ams-workflow-name-prefix R-8), or the domain's title template when it has one
(:func:`render_title_template`, R-9); without a name, the step's own title when the payload has none (R-4).
When the title becomes the workflow's name, ``payload.step_label`` = the step's static title
(:func:`default_title`) so cards of one run stay apart (#3287). Fail-soft: enrichment never raises out
of :func:`enrich_card` (an approval must not fail to exist). Nothing of a ticket's content is ever
logged or used as a metric label (R-8). Top-level imports are stdlib only (config and the
definition loader are imported lazily).
"""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Awaitable, Callable, Mapping

logger = logging.getLogger("agentos.runtime.approval_ticket")

#: Same shape ``services/api/_approval_filters`` matches a ticket key with (full match).
ISSUE_KEY_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*-[0-9]+")
#: Closed list of run-input names that carry the ticket key (D-3 b); ``ticket.key`` = nested.
TICKET_KEY_INPUTS: tuple[str, ...] = ("issue_key", "ticket_key", "ticket.key")
DESCRIPTION_MAX = 2000
TITLE_MAX = 200
SHORT_MAX = 100
DEFAULT_TITLE_MAX = 120
ISSUE_KEYS_MAX = 200  # same defensive bound as the UI reader
#: Hard cap for the fresh Jira read (AD-10): the activity has a 30 s budget.
READ_TIMEOUT_S = 8.0

SRC_DECLARED, SRC_STEP_OUTPUT, SRC_RUN_CARD = "declared", "step_output", "run_card"
SRC_JIRA_READ, SRC_KEY_ONLY = "jira_read", "key_only"
_SHORT_FIELDS = ("title", "priority", "reporter", "status", "monitor")
_TITLE_PREFIX = "Lấy duyệt:"
_JIRA_GET_ISSUE = "jira_get_issue"


class TicketReadFailed(Exception):
    """Raised by a reader: ``reason`` ∈ no_server | not_owner_server | no_usage | auth | timeout | error."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


#: ``await reader(ticket_key)`` → the raw ``jira_get_issue`` output (or ``None``); raises
#: :class:`TicketReadFailed`. Built per card by :func:`_reader_for` (T-5 fills it in).
Reader = Callable[[str], Awaitable[Mapping[str, Any] | None]]


# ── pure helpers ───────────────────────────────────────────────────────────────────────
def clip_description(value: Any) -> str | None:
    """R-9 / AD-13: ≤ 2000 chars (the "…" included), cut at a line boundary when one lies in the
    second half; ``None`` for a non-string or blank value."""
    if not isinstance(value, str):
        return None
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return None
    if len(text) <= DESCRIPTION_MAX:
        return text
    head = text[:DESCRIPTION_MAX - 1]
    cut = head.rfind("\n")
    if cut >= DESCRIPTION_MAX // 2:
        head = head[:cut]
    return head.rstrip() + "…"


def _short(value: Any, limit: int) -> str:
    """A scalar → trimmed string clipped to ``limit``; ``{name|displayName}`` objects → that name."""
    if isinstance(value, Mapping):
        value = value.get("name") or value.get("displayName")
    if value is None or isinstance(value, (bool, dict, list, tuple, set)):
        return ""
    return str(value).strip()[:limit]


def default_title(step: Mapping[str, Any] | None) -> str | None:
    """R-4: the step's own static ``title`` made fit as a card title, else ``None`` (no
    title, or one still holding a ``${…}`` reference)."""
    raw = (step or {}).get("title")
    if not isinstance(raw, str):
        return None
    text = re.sub(r"\s+", " ", raw).strip()
    if text.startswith(_TITLE_PREFIX):
        text = text[len(_TITLE_PREFIX):].strip()
    if not text or "${" in text:
        return None
    return text[:DEFAULT_TITLE_MAX].rstrip() or None


#: Run-mode tags an AMS card title keeps in front of the workflow name (spec
#: ams-workflow-name-prefix R-8). Closed list: any other ``[…]`` (a ticket key…) is dropped.
MODE_TAGS: tuple[str, ...] = ("AUTO ASSIGN", "MANUAL ASSIGN", "MANUAL", "AUTO REMIND")
_MODE_TAG_RE = re.compile(r"^\s*\[(" + "|".join(re.escape(t) for t in MODE_TAGS) + r")\]")


def _is_question(text: Any) -> bool:
    return isinstance(text, str) and text.rstrip().endswith("?")


def workflow_title(workflow_name: Any, *tag_sources: Any) -> str | None:
    """R-8: ``"[TAG] <workflow name>"`` (``TAG`` = the first :data:`MODE_TAGS` heading one of
    ``tag_sources``), or the bare name; ``None`` when the name is blank (caller falls back) or
    the card's own title (the first source) is a question — kept as written (AD-7)."""
    if not isinstance(workflow_name, str):
        return None
    if any(_is_question(src) for src in tag_sources[:1]):
        return None  # the card ASKS the user (a chat confirm): keep its own words
    name = re.sub(r"\s+", " ", workflow_name).strip()
    if not name or "${" in name:
        return None
    tag = next((m.group(1) for src in tag_sources
                if isinstance(src, str) and (m := _MODE_TAG_RE.match(src))), None)
    return (f"[{tag}] {name}" if tag else name)[:TITLE_MAX].rstrip()


_PLACEHOLDER_RE = re.compile(r"\{([a-z_]+)\}")
_JOIN = " - "


def render_title_template(template: Any, **values: Any) -> str | None:
    """R-9 (D-12): fill a title template. A segment = text up to and including the first
    ``" - "`` after a placeholder; a placeholder with no value drops its whole segment.
    ``None`` when ``workflow_name`` is blank or templated (caller falls back)."""
    name = values.get("workflow_name")
    if not isinstance(template, str) or not isinstance(name, str):
        return None
    name = re.sub(r"\s+", " ", name).strip()
    if not name or "${" in name:
        return None
    values = {**values, "workflow_name": name}
    parts = _PLACEHOLDER_RE.split(template)  # literal, placeholder, literal, ...
    out, seg, keep = [], parts[0], True
    for i in range(1, len(parts), 2):
        val = values.get(parts[i])
        val = str(val).strip() if val is not None else ""
        seg, keep = seg + val, bool(val)
        lit = parts[i + 1]
        cut = lit.find(_JOIN)
        head, rest = (lit, "") if cut < 0 else (lit[:cut + len(_JOIN)], lit[cut + len(_JOIN):])
        if keep:
            out.append(seg + head)
        seg = rest
    text = re.sub(r"\s+", " ", "".join(out) + seg).strip()
    if text.endswith(_JOIN.strip()):
        text = text[:-1].rstrip()
    return text[:TITLE_MAX].rstrip() or None


def ticket_key_of(inputs: Mapping[str, Any] | None) -> str | None:
    """The ticket key of a run's inputs (first of :data:`TICKET_KEY_INPUTS` that is a valid key)."""
    for name in TICKET_KEY_INPUTS:
        cur: Any = inputs or {}
        if name in (inputs or {}):
            cur = (inputs or {})[name]
        else:
            for part in name.split("."):
                cur = cur.get(part) if isinstance(cur, Mapping) else None
        if isinstance(cur, str) and ISSUE_KEY_RE.fullmatch(cur.strip()):
            return cur.strip()
    return None


def view_from_issue(issue: Any, key: str) -> dict[str, Any]:
    """The ticket_view (without ``captured_at``) of one ``jira_get_issue`` output. Flat shape
    (aegis ``jira``: ``summary``, ``reporter_name``…) first; ``description`` also from the nested
    ``fields.description`` (sample server). Only strings are taken for the description."""
    src = issue if isinstance(issue, Mapping) else {}
    reporter = src.get("reporter_name") if "reporter_name" in src else src.get("reporter")
    view: dict[str, Any] = {
        "issue_key": key,
        "title": _short(src.get("summary"), TITLE_MAX),
        "priority": _short(src.get("priority"), SHORT_MAX),
        "reporter": _short(reporter, SHORT_MAX),
        "status": _short(src.get("status"), SHORT_MAX),
    }
    monitor = _short(src.get("monitor_name"), SHORT_MAX)
    if monitor:
        view["monitor"] = monitor
    desc = clip_description(src.get("description"))
    if desc is None and isinstance(src.get("fields"), Mapping):
        desc = clip_description(src["fields"].get("description"))
    if desc:
        view["description"] = desc
    return view


def _has_content(view: Any) -> bool:
    """D-5 boundary 1: ≥1 non-blank string field (``captured_at`` excluded) or non-empty issue_keys."""
    if not isinstance(view, Mapping):
        return False
    keys = view.get("issue_keys")
    if isinstance(keys, (list, tuple)) and any(isinstance(k, str) and k.strip() for k in keys):
        return True
    return any(isinstance(v, str) and v.strip() for k, v in view.items() if k != "captured_at")


def _clean_declared(view: Mapping[str, Any]) -> dict[str, Any]:
    """The author's block: ``captured_at`` dropped, description clipped, short fields clipped."""
    out = {k: v for k, v in view.items() if k not in ("captured_at", "description")}
    for name in _SHORT_FIELDS:
        if isinstance(out.get(name), str):
            out[name] = out[name].strip()[:TITLE_MAX if name == "title" else SHORT_MAX]
    if "issue_keys" in out:  # a resolved ``${…*.key}`` list: keep only short strings, bounded
        keys = out["issue_keys"]
        out["issue_keys"] = ([k.strip()[:SHORT_MAX] for k in keys if isinstance(k, str) and k.strip()]
                             [:ISSUE_KEYS_MAX] if isinstance(keys, (list, tuple)) else [])
    desc = clip_description(view.get("description"))
    if desc:
        out["description"] = desc
    return out


def _utcnow_iso() -> str:
    from services.time_utils import utc_now_iso  # the one UTC-ISO implementation
    return utc_now_iso(timespec="seconds")


# ── sources 2 and 3 ────────────────────────────────────────────────────────────────────
def _is_get_issue_step(step: Mapping[str, Any]) -> bool:
    inputs = step.get("inputs") if isinstance(step.get("inputs"), Mapping) else {}
    ref = step.get("skill_ref") if isinstance(step.get("skill_ref"), Mapping) else {}
    return ((step.get("activity") == "mcp_call" and inputs.get("tool") == _JIRA_GET_ISSUE)
            or str(ref.get("skill_id") or "").endswith(_JIRA_GET_ISSUE))


def _asks_for_key(step: Mapping[str, Any], key: str, output: Mapping[str, Any]) -> bool:
    """Does this ``jira_get_issue`` step's output belong to ``key``? The output's own ``key`` /
    ``issue_key`` decides; if it has none, the step's argument must be the literal key or a
    ``${<ticket key input>}`` reference (the pack form)."""
    own = output.get("key") or output.get("issue_key")
    if isinstance(own, str) and own.strip():
        return own.strip().casefold() == key.casefold()
    inputs = step.get("inputs") if isinstance(step.get("inputs"), Mapping) else {}
    args = inputs.get("arguments") or step.get("params") or {}
    arg = args.get("issue_key") if isinstance(args, Mapping) else None
    if not isinstance(arg, str):
        return False
    m = re.fullmatch(r"\$\{([^}?]+)\??\}", arg.strip())
    if m:
        return m.group(1).split(".")[0] in {n.split(".")[0] for n in TICKET_KEY_INPUTS}
    return arg.strip().casefold() == key.casefold()


def _from_step_output(store: Any, run_id: str, definition: Mapping[str, Any], key: str):
    steps = [s for s in (definition.get("steps") or ()) if isinstance(s, Mapping)
             and _is_get_issue_step(s)]
    if not steps:
        return None
    ran = {str(r.get("step_id")): r for r in store.list_steps(run_id) or ()
           if r.get("status") == "succeeded"}
    for step in steps:
        row = ran.get(str(step.get("id")))
        out = (row or {}).get("outputs") if row else None
        if isinstance(out, Mapping) and _asks_for_key(step, key, out):
            return view_from_issue(out, key)
    return None


def _from_run_card(store: Any, run_id: str, key: str):
    for appr in store.list_approvals(run_id=run_id) or ():
        payload = appr.get("payload") or appr.get("payload_json")
        view = payload.get("ticket_view") if isinstance(payload, Mapping) else None
        if (isinstance(view, Mapping) and _has_content(view)
                and str(view.get("issue_key") or "").casefold() == key.casefold()):
            return _clean_declared(view)
    return None


# ── source 4 (injection seam) ──────────────────────────────────────────────────────────
def _reader_for(store: Any, run: Mapping[str, Any], run_id: str, step_id: str | None,
                definition: Mapping[str, Any]) -> Reader | None:
    """The fresh-Jira reader for this card (source 4), or ``None`` when the run has no tenant.
    Owner credential only (``approval_ticket_read``); every refusal is a :class:`TicketReadFailed`."""
    if not str(run.get("tenant_id") or "").strip():
        return None
    from services.runtime.approval_ticket_read import build_reader
    return build_reader(store, run, run_id, step_id, definition)


async def _read_fresh(reader: Reader, key: str, *, run_id: str, step_id: str | None,
                      workflow: str) -> dict[str, Any] | None:
    from services.runtime.metrics.ops_metrics import APPROVAL_TICKET_READ_FAILED_TOTAL as failed
    reason = "error"
    try:
        issue = await asyncio.wait_for(reader(key), timeout=READ_TIMEOUT_S)
        if isinstance(issue, Mapping) and issue:
            return view_from_issue(issue, key)
        reason = "error"  # an empty answer counts as a failed read (closed reason list)
    except TicketReadFailed as exc:
        reason = exc.reason or "error"
    except asyncio.TimeoutError:
        reason = "timeout"
    except Exception:  # noqa: BLE001 - a failed read degrades to key only, never blocks the card
        reason = "error"
    failed.labels(reason=reason, workflow=workflow).inc()
    logger.warning("approval %s step %s: ticket read gave nothing (reason=%s)",
                   run_id, step_id, reason)
    return None


# ── the entry point ────────────────────────────────────────────────────────────────────
async def enrich_card(store: Any, run_id: str, payload: Mapping[str, Any] | None, *,
                      step: Mapping[str, Any] | None = None, step_id: str | None = None,
                      reader: Reader | None = None,
                      definition: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """``payload`` + ``ticket_view`` (+ default ``title``) for an AMS approval card.

    ``step`` = the approval step (its static ``title`` feeds R-4); ``reader`` overrides the
    source-4 reader (tests; default :func:`_reader_for`); ``definition`` skips the definition
    lookup. Never raises: any failure returns ``payload`` as it came (counted ``reason="error"``)."""
    base = dict(payload or {})
    try:
        return await _enrich(store, run_id, base, step or {}, step_id, reader, definition)
    except Exception:  # noqa: BLE001 - enrichment must never stop an approval from existing
        logger.warning("approval %s step %s: ticket enrichment failed", run_id, step_id,
                       exc_info=False)
        _count_failed("error", _workflow_label(None))
        return dict(payload or {})


def _workflow_label(run: Mapping[str, Any] | None) -> str:
    return str((run or {}).get("workflow_id") or "").strip() or "unknown"


def _count_failed(reason: str, workflow: str) -> None:
    from services.runtime.metrics.ops_metrics import APPROVAL_TICKET_READ_FAILED_TOTAL
    APPROVAL_TICKET_READ_FAILED_TOTAL.labels(reason=reason, workflow=workflow).inc()


async def _enrich(store, run_id, base, step, step_id, reader, definition) -> dict[str, Any]:
    from services.api.config_integrations import (
        get_approval_ticket_domains, get_approval_ticket_read_enabled)
    from services.runtime.metrics.ops_metrics import APPROVAL_TICKET_VIEW_TOTAL

    run = store.get_run(run_id) or {}
    key = ticket_key_of(run.get("inputs") or run.get("inputs_json"))
    if definition is None:
        from services.runtime.workflow_versions.runtime_load import definition_for_activity
        definition, _src = definition_for_activity(
            store, str(run.get("workflow_id") or ""), run_id=run_id)
    definition = definition if isinstance(definition, Mapping) else {}
    domain = str(definition.get("domain") or "").strip().lower()
    if not domain or domain not in get_approval_ticket_domains():
        return base  # HR / Marketing: untouched (AD-2)
    declared = base.get("ticket_view")
    if not step and step_id:  # Temporal activity passes only step_id: look the step up (R-4)
        step = next((s for s in (definition.get("steps") or ())
                     if isinstance(s, Mapping) and str(s.get("id")) == str(step_id)), {})
    # R-8 (ams-workflow-name-prefix): the card title is the workflow's name, keeping a run-mode
    # tag; it replaces the author's text too (no ticket key, no step wording in the title).
    template = None
    if not _is_question(base.get("title")):  # AD-7 first: a question keeps its words
        from services.api.config_integrations import get_approval_title_templates
        template = get_approval_title_templates().get(domain)
    if (title := (template and render_title_template(
            template, ticket_key=key, workflow_name=definition.get("name")))
            or workflow_title(definition.get("name"), base.get("title"), step.get("title"))):
        # R-9 template (AMS: "[KEY] - name", no tag) else the R-8 name with its run-mode tag.
        base["title"] = title
        # #3287 R-8: every card of a run now shares the workflow's name; the step's own static
        # title tells them apart (shown under the title). Absent when the step has none.
        if step_label := default_title(step):
            base["step_label"] = step_label
    elif not str(base.get("title") or "").strip() and (title := default_title(step)):
        base["title"] = title  # R-4 fallback: a definition without a name
    if key is None and not _has_content(declared):
        return base  # no ticket in this run and nothing declared: nothing to show (D-3 b)
    workflow = _workflow_label(run)

    view: dict[str, Any] | None = None
    source = SRC_KEY_ONLY
    if _has_content(declared):  # also a set declared without a run key (W1-03 issue_keys)
        view, source = _clean_declared(declared), SRC_DECLARED
    if view is None and key is not None:
        if (v := _from_step_output(store, run_id, definition, key)) is not None:
            view, source = v, SRC_STEP_OUTPUT
        elif (v := _from_run_card(store, run_id, key)) is not None:
            view, source = v, SRC_RUN_CARD
        elif get_approval_ticket_read_enabled():
            rd = reader if reader is not None else _reader_for(
                store, run, run_id, step_id, definition)
            if rd is not None and (v := await _read_fresh(
                    rd, key, run_id=run_id, step_id=step_id, workflow=workflow)) is not None:
                view, source = v, SRC_JIRA_READ
    if view is None:
        view = {"issue_key": key}
    view["captured_at"] = _utcnow_iso()  # AD-12: always the server's, never the author's
    base["ticket_view"] = view
    APPROVAL_TICKET_VIEW_TOTAL.labels(source=source, workflow=workflow).inc()

    return base


__all__ = ["ISSUE_KEY_RE", "TICKET_KEY_INPUTS", "DESCRIPTION_MAX", "Reader", "TicketReadFailed",
           "MODE_TAGS", "clip_description", "default_title", "enrich_card", "render_title_template",
           "ticket_key_of",
           "view_from_issue", "workflow_title"]
