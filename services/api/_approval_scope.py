"""Who may SEE a decided approval and a failed-run row (spec
``approvals-rejected-block-failed-runs`` R-6 / D-4).

Harness component: **Governance** (the read side of a decision). The PENDING tab keeps its
own rule untouched (``_approval_visibility.only_assigned`` — the read twin of the decide
gate). A DECIDED approval (approved / rejected / cancelled) is history, so it follows a
different, narrower rule:

* admin: everything (tenant isolation is applied upstream, before this module);
* a holder of ``approvals.view_domain`` who LEADS or AUDITS the domain of the run's
  process (``workflows.domain``; else the pinned definition's ``domain``): that domain;
* anyone else: only the approvals they decided themselves (``decided_by`` = their sub).

A failed-run row (``auto_run_failures``) follows the same domain rule on its own
``domain`` column, plus "the ticket's Monitor": the row's ``monitor_email`` equals the
viewer's email (case-insensitive). A row that has NO ``monitor_email`` is also seen by every
member of its domain (any rank in ``principal_pairs``, ``approvals.view_domain`` not needed;
approval-ux-wave-3 C-2); re-run / mark-handled (``can_act``) is NOT widened by that. A person's
domains and ranks come from ``authz_evaluator.principal_pairs`` — the one authz scope (never a
second role→domain table). Unknown domain ⇒ only admin and the decider / Monitor see the row
(fail-closed); a service principal is never opened by domain.

Pure functions plus ONE batched read (:func:`domains_of_runs`); no route knows a role name.
Generic for every workflow: it knows no use case (rules G0 / P1.2).
"""
from __future__ import annotations

from typing import Any, Callable, Iterable, Mapping, Sequence

from ..runtime.workers.membership import fetch_rows, is_admin

VIEW_DOMAIN_PERMISSION = "approvals.view_domain"
FAILED_RUNS_ACT_PERMISSION = "approvals.failed_runs.act"
#: Ranks (``legacy_role_map`` skill_type) that read the decided approvals of a domain.
_VIEW_RANKS = frozenset({"lead", "auditor"})
_LEAD_RANKS = frozenset({"lead"})

_RUN_DOMAIN_SQL = """
    SELECT r.run_id, COALESCE(wf.domain, '') AS domain
    FROM runs r
    LEFT JOIN workflows wf ON wf.id = r.workflow_id
    WHERE r.run_id = ANY(%(run_ids)s::text[])
"""


# ── seams (patched in tests, like ``routes_feedback._allowed``) ──────────────

def _allowed(p: Any, permission: str) -> bool:
    from .authz_evaluator import authorize

    return authorize(p, permission).allow


def _pairs(p: Any) -> set[tuple[str, str]]:
    from .authz_evaluator import principal_pairs

    return principal_pairs(p)


# ── the viewer ───────────────────────────────────────────────────────────────

def _norm(value: Any) -> str:
    return str(value or "").strip().lower()


def _domains(p: Any, ranks: frozenset[str]) -> frozenset[str]:
    """Domains ``p`` holds at one of ``ranks``; none without ``approvals.view_domain`` and
    none for a service principal (it is scoped by worker binding, not by domain)."""
    if getattr(p, "is_service", False) or not _allowed(p, VIEW_DOMAIN_PERMISSION):
        return frozenset()
    return frozenset(d for d in (_norm(dom) for dom, rank in _pairs(p) if rank in ranks) if d)


def view_domains(p: Any) -> frozenset[str]:
    """Domains whose decided approvals + failed-run rows ``p`` may read (lead / auditor)."""
    return _domains(p, _VIEW_RANKS)


def member_domains(p: Any) -> frozenset[str]:
    """Domains ``p`` belongs to at ANY rank (``authz_evaluator.principal_pairs``) — no
    ``approvals.view_domain`` needed; none for a service principal. Used only for the failed-run
    rows nobody monitors (C-2)."""
    if getattr(p, "is_service", False):
        return frozenset()
    return frozenset(d for d in (_norm(dom) for dom, _rank in _pairs(p)) if d)


def lead_domains(p: Any) -> frozenset[str]:
    """Domains ``p`` LEADS (the auditor rank reads but never releases)."""
    return _domains(p, _LEAD_RANKS)


def _decided_by(p: Any, approval: Mapping[str, Any]) -> bool:
    sub = str(getattr(p, "username", "") or "").strip()
    return bool(sub) and str(approval.get("decided_by") or "").strip() == sub


# ── the domain of a run's process ────────────────────────────────────────────

def domains_of_runs(store: Any, run_ids: Iterable[Any]) -> dict[str, str]:
    """``{run_id: domain}`` (lower-case, ``""`` = unknown) — ONE statement for the batch.

    The domain is ``workflows.domain`` of the run's process; a process that leaves it empty
    falls back to the ``domain`` its pinned definition declares (one definition load per
    such run). A definition that cannot be loaded leaves the domain unknown and logs, so one
    broken run hides its own row from a lead instead of failing the whole list."""
    ids = [str(r) for r in dict.fromkeys(run_ids) if str(r or "").strip()]
    if not ids:
        return {}
    out = {str(r["run_id"]): _norm(r.get("domain"))
           for r in fetch_rows(store, _RUN_DOMAIN_SQL, {"run_ids": ids})}
    for run_id in ids:
        if not out.get(run_id):
            out[run_id] = _definition_domain(store, run_id)
    return out


def _definition_domain(store: Any, run_id: str) -> str:
    """The pinned definition's domain — the SAME helper the failed-run rows are written with
    (``auto_run_failure.run_domain``, review P3-1), so a lead sees both by one rule."""
    from ..runtime.auto_run_failure import run_domain

    return run_domain(store, run_id)


# ── decided approvals (D-4) ──────────────────────────────────────────────────

def scope_decided(store: Any, p: Any, rows: Sequence[dict]) -> list[dict]:
    """The decided ``rows`` ``p`` may see, in their original order (rows are not copied)."""
    rows = list(rows)
    if not rows or is_admin(p):
        return rows
    mine = [_decided_by(p, r) for r in rows]
    domains = view_domains(p) if not all(mine) else frozenset()
    if not domains:
        return [r for r, own in zip(rows, mine) if own]
    by_run = domains_of_runs(store, (r.get("run_id") for r, own in zip(rows, mine) if not own))
    return [r for r, own in zip(rows, mine)
            if own or by_run.get(str(r.get("run_id") or ""), "") in domains]


def scope_rows(store: Any, p: Any, rows: Sequence[dict],
               pending_filter: Callable[[list[dict]], list[dict]]) -> list[dict]:
    """``rows`` ``p`` may see: PENDING ones through ``pending_filter`` (the unchanged
    ``only_assigned`` rule), every other status through :func:`scope_decided`; original order."""
    pending = [r for r in rows if r.get("status") == "pending"]
    decided = [r for r in rows if r.get("status") != "pending"]
    kept = {str(r.get("approval_id")): r
            for r in (*(pending_filter(pending) if pending else ()),
                      *scope_decided(store, p, decided))}
    return [kept[k] for k in (str(r.get("approval_id")) for r in rows) if k in kept]


def can_release(p: Any, approval: Mapping[str, Any], domain: str,
                *, leads: frozenset[str] | None = None) -> bool:
    """May ``p`` open the scan block of this rejected approval (OQ-6)? Admin, a LEAD of the
    run's domain, or the person who rejected it; an auditor and anyone else may not.
    ``leads`` = :func:`lead_domains` when the caller already computed it for a batch."""
    if is_admin(p) or _decided_by(p, approval):
        return True
    dom = _norm(domain)
    return bool(dom) and dom in (lead_domains(p) if leads is None else leads)


# ── failed-run rows (D-4) ────────────────────────────────────────────────────

def _is_monitor(p: Any, row: Mapping[str, Any]) -> bool:
    if getattr(p, "is_service", False):
        return False
    email, monitor = _norm(getattr(p, "email", "")), _norm(row.get("monitor_email"))
    return bool(email) and email == monitor


def _seen_before_c2(p: Any, row: Mapping[str, Any], domains: frozenset[str] | None) -> bool:
    """The rule BEFORE approval-ux-wave-3 C-2: admin; lead / auditor of the row's domain; or the
    ticket's Monitor. ``can_act`` keeps asking exactly this."""
    if is_admin(p):
        return True
    dom = _norm(row.get("domain"))
    if dom and dom in (view_domains(p) if domains is None else domains):
        return True
    return _is_monitor(p, row)


def failed_run_visible(p: Any, row: Mapping[str, Any], *, domains: frozenset[str] | None = None,
                       members: frozenset[str] | None = None) -> bool:
    """May ``p`` see this ``auto_run_failures`` row? Admin; lead / auditor of its domain; the
    ticket's Monitor; and, ONLY while the row has NO ``monitor_email`` (nobody to hand it to),
    anyone who belongs to its domain at any rank (:func:`member_domains`) — C-2. A row without
    a domain opens to nobody new. ``domains`` = :func:`view_domains` and ``members`` =
    :func:`member_domains` when computed once for a batch."""
    if _seen_before_c2(p, row, domains):
        return True
    dom = _norm(row.get("domain"))
    if not dom or _norm(row.get("monitor_email")):
        return False
    return dom in (member_domains(p) if members is None else members)


def can_act(p: Any, row: Mapping[str, Any], *, domains: frozenset[str] | None = None,
            members: frozenset[str] | None = None) -> bool:
    """May ``p`` re-run / mark handled this failed-run row (OQ-6)? They must see it AS BEFORE
    C-2 (the domain-member view is read-only: ``members`` is accepted and ignored so a batch
    caller passes one set to both) and be admin or hold ``approvals.failed_runs.act``."""
    return _seen_before_c2(p, row, domains) and (
        is_admin(p) or _allowed(p, FAILED_RUNS_ACT_PERMISSION))


__all__ = [
    "FAILED_RUNS_ACT_PERMISSION", "VIEW_DOMAIN_PERMISSION", "can_act", "can_release",
    "domains_of_runs", "failed_run_visible", "lead_domains", "member_domains", "scope_decided",
    "scope_rows", "view_domains",
]
