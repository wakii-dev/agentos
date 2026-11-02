"""The owning digital worker of a page-read plan's workflow (spec cowork-sheet-row-enrich
O1; B decision 2026-10-25) — chosen for the person, never asked.

Why: a published workflow must have an owner (``workflows.worker_id``, ADR-0058 · O-7;
gate ``migrations/workflow_owner_backfill.missing_owner_reason``), and the ONE activation
door that binds it is ``POST /teach/{session_id}/activate``
(``routes_teach.activate_taught_workflow``: require → assert assignable → activate → bind,
back to ``draft`` if the bind fails). A Cowork person who drops a sheet into the chat never
picks a worker, so :func:`personal_owner` picks one:

* the caller's own ACTIVE ``personal`` worker (``owner_sub`` = the caller, oldest first);
* none ⇒ one is created for them through the roster's own writer
  (``roster_store.ensure_personal_worker`` → ``create_worker``, the SQL behind
  ``POST /workers``), gated by the same permission that route requires (``workers.write``)
  and written to the same tenant (``ho_access.writable_tenant``). Two simultaneous starts
  of the same person serialise on the store's advisory lock and share ONE worker.

Name: plain Vietnamese "Trợ lý <tên gọi>" through the roster's persona rule
(``workers.persona_name``: "An " + 1..MAX_WORDS (6) capitalised words, globally unique —
a name the reader refuses is SKIPPED at every boot), e.g. "Nguyễn Thị Huyền" ⇒ "An Trợ Lý Huyền",
``finance.lead`` ⇒ "An Trợ Lý Finance". Another person already holding
that name ⇒ a short digest of (tenant, person) is glued on (``disambiguate_persona_name``).
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.ai.page_read_plan_owner")

#: The phrase the auto-created worker's name is built from (persona rule applied after):
#: "Trợ lý" + the person's GIVEN name — three words after "An", so the rule keeps it as
#: written ("An Trợ Lý Huyền") instead of gluing a full name into one CamelCase word.
NAME_PHRASE = "Trợ lý {who}"


def _given_name(principal: Any) -> str:
    """Vietnamese given name = the last word of the display name; else the first segment
    of the username (``finance.lead`` ⇒ "Finance")."""
    import re

    name = str(getattr(principal, "name", "") or "").split()
    token = name[-1] if name else str(getattr(principal, "username", "") or "")
    # A display name that is really a login ("finance.lead") ⇒ its first segment.
    first = next((part for part in re.split(r"[^\w]+", token) if part), "")
    return first[:1].upper() + first[1:]


def owner_name(principal: Any) -> str:
    """The persona name of the caller's auto-created worker (see the module docstring)."""
    from ..workers.persona_name import normalise_persona_name

    username = str(getattr(principal, "username", "") or "")
    return normalise_persona_name(NAME_PHRASE.format(who=_given_name(principal)),
                                  fallback=username)


def _disambiguator(tenant_id: str, owner_sub: str) -> str:
    return hashlib.sha256(f"{tenant_id}|{owner_sub}".encode()).hexdigest()[:6]


def personal_owner(principal: Any) -> str:
    """``worker_id`` of the caller's personal worker, created on first use.

    Raises the canonical ``PERMISSION_DENIED`` problem when the caller may not hold a
    worker (``workers.write``), and a ``DEPENDENCY_UNAVAILABLE`` problem when the roster
    refuses the write — nothing is activated in either case."""
    from services.api.app import get_store
    from services.api.auth import tenant_of
    from services.api.authz_evaluator import authorize
    from services.api.errors import permission_denied, workflow_problem

    from ..workers import ho_access, roster_store

    if not authorize(principal, "workers.write").allow:
        raise permission_denied("workers.write")
    owner_sub = str(getattr(principal, "username", "") or "")
    tenant = ho_access.writable_tenant(tenant_of(principal))
    try:
        worker_id, created = roster_store.ensure_personal_worker(
            get_store(), tenant_id=tenant, owner_sub=owner_sub,
            display_name=owner_name(principal),
            disambiguator=_disambiguator(tenant, owner_sub))
    except (roster_store.RosterError, ValueError) as exc:
        logger.error("no personal worker for %s (tenant=%s): %s", owner_sub, tenant, exc)
        detail = "Em chưa tạo được trợ lý phụ trách việc này nên chưa chạy."
        raise workflow_problem(
            "DEPENDENCY_UNAVAILABLE", detail=detail,
            detail_en="The owning digital worker could not be prepared, so nothing ran.",
            resolution="Thử lại sau ít phút; nếu vẫn lỗi, báo quản trị hệ thống.",
            resolution_en="Try again in a few minutes; if it persists, contact an admin.",
            scope="team_creation", phase="activate", phase_label="Kích hoạt",
            phase_label_en="Activate",
            extensions={"reason": "personal_worker_unavailable"}) from exc
    if created:
        logger.info("worker created %s for %s (tenant=%s, page-read plan owner)",
                    worker_id, owner_sub, tenant)
    return worker_id


__all__ = ["NAME_PHRASE", "owner_name", "personal_owner"]
