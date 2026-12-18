"""Filters + facets of the approvals list (spec approvals-filter R-12 / R-13, #2179).

Harness component: **Validation** (a malformed filter is refused loud, never ignored) over
the read side of **Governance** (the filter runs on the rows the caller may already see and
can only NARROW them).

``GET /approvals`` applies ONE pure predicate, :func:`approval_matches`, right after the
visibility pipeline (tenant, cross-tenant merge, ``_only_assigned``) and before the
per-row enrichment, so no row reaches a caller through a path that skipped it.
``GET /approvals/facets`` reads the same visible rows through :func:`approval_facets`, so
the option lists never name a project / decider of an approval the caller cannot see.

Groups AND together; the values of one group OR. The ticket facts come from the read-only
``payload.ticket_view`` block (read defensively, like the portal's ``ticketViewOf``): a row
without one has no priority and, unless ``payload.mail_view.ticket_key`` is a Jira key, no
project; the reserved :data:`NONE_TOKEN` selects such rows so they never vanish silently.
The ``ticket`` search (case-insensitive substring) reads ``ticket_view.{issue_key,title,
issue_keys}``, ``mail_view.{ticket_key,subject}`` and ``payload.{title,summary}`` (what the
portal shows as the card's title); never the description or ``captured_at``. Generic for
every workflow; knows no use case (G0).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated, Any, Iterable, Mapping, Sequence

from fastapi import Query

from services.runtime.approval_ticket import ISSUE_KEY_RE  # a Jira key; project = part before "-"

#: In ``priority`` / ``project``: "the approval has no value" (mixable with real values).
NONE_TOKEN = "__none__"
#: Longest ``ticket`` search text accepted (longer ⇒ 422).
MAX_TICKET_LEN = 100
#: ``sort`` values accepted (anything else ⇒ 422); an absent / blank ``sort`` keeps the historical order.
SORT_ORDERS = ("newest", "oldest")


@dataclass(frozen=True)
class FilterParams:
    """A validated filter. ``priorities`` is case-folded, ``projects`` upper-cased (either
    may hold :data:`NONE_TOKEN`), ``ticket`` case-folded; an empty value = group off."""

    priorities: frozenset[str] = frozenset()
    projects: frozenset[str] = frozenset()
    deciders: frozenset[str] = frozenset()
    created_from: datetime | None = None
    created_to: datetime | None = None
    ticket: str = ""
    #: Display order (approvals-filter-v2 R-5): ``None`` = absent = the historical order. NOT a filter.
    sort: str | None = None

    @property
    def active(self) -> bool:
        return bool(self.priorities or self.projects or self.deciders or self.ticket
                    or self.created_from is not None or self.created_to is not None)

    def apply(self, rows: list[dict]) -> list[dict]:
        """``rows`` narrowed to the matching ones (the very list when no filter is on)."""
        return [r for r in rows if approval_matches(r, self)] if self.active else rows

    def select(self, rows: list[dict]) -> list[dict]:
        """``rows`` filtered, THEN put in the asked display order (approvals-filter-v2 R-5). Run on
        the visible rows, i.e. after the cross-tenant merge. No ``sort`` = the historical order."""
        from ._approval_sort import sort_approvals  # lazy: that module reads instant_of from here

        return sort_approvals(self.apply(rows), self.sort)


# ── reading a row ─────────────────────────────────────────────────────────────

def _text(value: Any) -> str | None:
    """A non-blank string (trimmed), else ``None`` — the portal's ``ticketFieldValue``."""
    return (value.strip() or None) if isinstance(value, str) else None


def _ticket_view(row: Mapping[str, Any]) -> Mapping[str, Any]:
    payload = row.get("payload")
    view = payload.get("ticket_view") if isinstance(payload, Mapping) else None
    return view if isinstance(view, Mapping) else {}


def _payload(row: Mapping[str, Any]) -> Mapping[str, Any]:
    payload = row.get("payload")
    return payload if isinstance(payload, Mapping) else {}


def _mail_view(row: Mapping[str, Any]) -> Mapping[str, Any]:
    """``payload.mail_view`` (a send-mail approval's read-only block), ``{}`` when absent or
    not an object — same defensive read as :func:`_ticket_view`."""
    view = _payload(row).get("mail_view")
    return view if isinstance(view, Mapping) else {}


def _issue_keys_of(view: Mapping[str, Any]) -> list[str]:
    """``ticket_view.issue_keys`` (a batch approval's ticket set): only a list is read, and
    only its non-blank strings; any other type yields nothing."""
    keys = view.get("issue_keys")
    if not isinstance(keys, list):
        return []
    return [k for k in map(_text, keys) if k is not None]


def priority_of(row: Mapping[str, Any]) -> str | None:
    return _text(_ticket_view(row).get("priority"))


def project_of(row: Mapping[str, Any]) -> str | None:
    """Upper-cased prefix of ``ticket_view.issue_key``; when that is absent or not shaped like
    ``ABC-123``, of ``mail_view.ticket_key`` if that one is. ``None`` otherwise."""
    for key in (_text(_ticket_view(row).get("issue_key")),
                _text(_mail_view(row).get("ticket_key"))):
        if key is not None and ISSUE_KEY_RE.fullmatch(key) is not None:
            return key.partition("-")[0].upper()
    return None


def instant_of(value: Any) -> datetime | None:
    """``value`` as an aware datetime (a naive one is read as UTC); ``None`` if unreadable."""
    if isinstance(value, datetime):
        at = value
    else:
        text = _text(value)
        if text is None:
            return None
        try:
            at = datetime.fromisoformat(text)
        except ValueError:
            return None
    return at if at.tzinfo is not None else at.replace(tzinfo=timezone.utc)


# ── the filter ────────────────────────────────────────────────────────────────

def _group_hit(key: str | None, wanted: frozenset[str]) -> bool:
    """``key`` (already normalised; ``None`` = no value) satisfies one OR-group."""
    if not wanted:
        return True
    return (NONE_TOKEN if key is None else key) in wanted


def approval_matches(row: Mapping[str, Any], params: FilterParams) -> bool:
    """Does ``row`` pass every active group of ``params``?"""
    priority = priority_of(row)
    if not _group_hit(None if priority is None else priority.casefold(), params.priorities):
        return False
    if not _group_hit(project_of(row), params.projects):
        return False
    if params.deciders and row.get("decided_by") not in params.deciders:
        return False
    if params.created_from is not None or params.created_to is not None:
        at = instant_of(row.get("created_at"))
        if at is None:  # no readable date can't be shown to be inside the range
            return False
        if params.created_from is not None and at < params.created_from:
            return False
        if params.created_to is not None and at > params.created_to:
            return False
    if params.ticket:
        view = _ticket_view(row)
        haystack = [_text(view.get(k)) or "" for k in ("issue_key", "title")]
        haystack.extend(_issue_keys_of(view))
        mail, payload = _mail_view(row), _payload(row)
        haystack.extend(_text(mail.get(k)) or "" for k in ("ticket_key", "subject"))
        haystack.extend(_text(payload.get(k)) or "" for k in ("title", "summary"))
        if not any(params.ticket in h.casefold() for h in haystack):
            return False
    return True


# ── the facets ────────────────────────────────────────────────────────────────

def approval_facets(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Option lists for the filter UI, over ``rows`` (the caller's visible approvals; never
    filtered by the current selection, so an option can't shrink away while chosen)."""
    priorities: dict[str, str] = {}  # case-folded → first-seen casing
    projects: set[str] = set()
    deciders: set[str] = set()
    no_priority = no_project = False
    for row in rows:
        priority = priority_of(row)
        if priority is None:
            no_priority = True
        else:
            priorities.setdefault(priority.casefold(), priority)
        project = project_of(row)
        if project is None:
            no_project = True
        else:
            projects.add(project)
        who = row.get("decided_by")
        if isinstance(who, str) and who.strip():
            deciders.add(who)
    return {
        "priorities": sorted(priorities.values(), key=lambda s: (s.casefold(), s)),
        "projects": sorted(projects),
        "deciders": sorted(deciders, key=lambda s: (s.casefold(), s)),
        "has_no_priority": no_priority,
        "has_no_project": no_project,
    }


# ── the query parameters ──────────────────────────────────────────────────────

def _group(values: Sequence[str] | None, fold: Any) -> frozenset[str]:
    out: set[str] = set()
    for raw in values or ():
        text = _text(raw)
        if text is not None:
            out.add(NONE_TOKEN if text.casefold() == NONE_TOKEN else fold(text))
    return frozenset(out)


def _query_instant(name: str, raw: str | None, bad: dict[str, str]) -> datetime | None:
    text = _text(raw)
    if text is None:
        return None
    try:
        at = datetime.fromisoformat(text)
    except ValueError:
        bad[name] = "not_iso_datetime"
        return None
    if at.tzinfo is None:
        bad[name] = "missing_utc_offset"
        return None
    return at


def _invalid(fields: dict[str, str]) -> Exception:
    from .errors import workflow_problem

    return workflow_problem(
        "VALIDATION_ERROR",
        detail="Bộ lọc phiếu duyệt chưa hợp lệ — xem lý do ở từng tham số.",
        detail_en="The approvals filter is not valid — see each parameter.",
        resolution="Sửa các tham số được liệt kê rồi gửi lại.",
        resolution_en="Fix the listed parameters and send again.",
        scope="approvals", phase="list", field=next(iter(fields)),
        extensions={"fields": fields, "reason": "filter_invalid"})


def parse_filter_params(*, priority: Sequence[str] | None = None,
                        project: Sequence[str] | None = None,
                        decided_by: Sequence[str] | None = None,
                        created_from: str | None = None, created_to: str | None = None,
                        ticket: str | None = None, sort: str | None = None) -> FilterParams:
    """Validate the raw query values; raises the canonical 422 ``VALIDATION_ERROR`` problem
    (``fields`` = parameter → reason) for a datetime that is not ISO-8601 with an offset,
    ``created_from`` after ``created_to``, a ``ticket`` over :data:`MAX_TICKET_LEN`, or a ``sort``
    that is not one of :data:`SORT_ORDERS` (blank = absent)."""
    bad: dict[str, str] = {}
    start = _query_instant("created_from", created_from, bad)
    end = _query_instant("created_to", created_to, bad)
    if start is not None and end is not None and start > end:
        bad["created_to"] = "before_created_from"
    if ticket is not None and len(ticket) > MAX_TICKET_LEN:
        bad["ticket"] = "too_long"
    order = _text(sort)
    if order is not None and order not in SORT_ORDERS:
        bad["sort"] = "unknown_value"
    if bad:
        raise _invalid(bad)
    return FilterParams(
        priorities=_group(priority, str.casefold),
        projects=_group(project, str.upper),
        deciders=frozenset(v for v in (decided_by or ()) if _text(v) is not None),
        created_from=start, created_to=end,
        ticket=(_text(ticket) or "").casefold(), sort=order)


#: A repeatable query parameter (``?priority=High&priority=Low``) — a real ``None`` default,
#: so the route is also callable directly (tests do) without FastAPI marker objects.
QueryList = Annotated[list[str] | None, Query()]


__all__ = ["FilterParams", "MAX_TICKET_LEN", "NONE_TOKEN", "QueryList", "SORT_ORDERS", "approval_facets",
           "approval_matches", "instant_of", "parse_filter_params", "priority_of", "project_of"]
