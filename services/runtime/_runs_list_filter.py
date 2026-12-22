"""SQL predicates for ``Store.list_runs`` (spec ui-ux-polish-wave-1 R-B1..R-B3, R-B7).

Pure builders: each returns a parameterised ``?`` fragment (``PgStore._exec`` rewrites
``?`` → ``%s``) over the ``runs r LEFT JOIN workflows w`` shape of ``list_runs``. Every
column is table-qualified — ``workflows`` shares ``tenant_id`` & co. with ``runs``.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from services.runtime._engine_stub import EngineRemovedClass
NON_PERSON_INITIATORS = EngineRemovedClass


def owner_clause(username: str) -> tuple[str, list[Any]]:
    """"Whose run is it" (``run_owner``): the person who started it, or — for an
    unattended run (scheduler/system/…) — the owner of its workflow. The ONE fragment
    behind both the per-user scope (``initiator``) and the "mine" filter."""
    return ("(r.initiator = ? OR (COALESCE(TRIM(r.initiator), '') = ANY(?) AND "
            "COALESCE(NULLIF(w.owner_sub, ''), w.created_by) = ?))",
            [username, sorted(NON_PERSON_INITIATORS), username])


def escape_like(text: str) -> str:
    """Escape ``\\``, ``%``, ``_`` so a search term is matched literally."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def filter_clauses(*, since: datetime | None = None, statuses: Sequence[str] | None = None,
                   workflow_id: str | None = None, q: str | None = None,
                   mine_username: str | None = None) -> tuple[list[str], list[Any]]:
    """AND-able predicates + params for the optional list filters (none given ⇒ empty)."""
    clauses: list[str] = []
    params: list[Any] = []
    if since is not None:
        clauses.append("r.started_at >= ?")
        params.append(since)
    if statuses:
        clauses.append("r.status = ANY(?)")
        params.append(list(statuses))
    if workflow_id:
        clauses.append("r.workflow_id = ?")
        params.append(workflow_id)
    if q:
        like = f"%{escape_like(q)}%"
        clauses.append("(r.run_id ILIKE ? ESCAPE '\\' OR r.workflow_id ILIKE ? ESCAPE '\\' "
                       "OR w.name ILIKE ? ESCAPE '\\' OR r.initiator ILIKE ? ESCAPE '\\')")
        params += [like] * 4
    if mine_username is not None:
        sql, p = owner_clause(mine_username)
        clauses.append(sql)
        params += p
    return clauses, params


def scope_clauses(tenant_id: str | None, initiator: str | None) -> tuple[list[str], list[Any]]:
    """The hard-isolation predicates of ``Store.list_runs`` (tenant + owner), ONE fragment
    for the list and for every aggregate over the same rows (``_runs_overview``)."""
    clauses: list[str] = []
    params: list[Any] = []
    if tenant_id is not None:
        clauses.append("(r.tenant_id = ? OR r.tenant_id IS NULL OR r.tenant_id = '')")
        params.append(tenant_id)
    if initiator is not None:
        sql, p = owner_clause(initiator)
        clauses.append(sql)
        params += p
    return clauses, params
