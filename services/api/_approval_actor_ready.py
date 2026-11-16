"""Is the person a per-item write is attributed to ready to act? (#2156, spec ams-w1-02-aegis
D-6 / R-11…R-14).

Harness components: **Validation** (the write's precondition is checked BEFORE the approver
commits) + **Governance** (the approval stays ``pending`` — the existing «Chờ duyệt» state —
until that person registers their PAT; nobody's PAT is borrowed).

A card row (``payload.planned_actions``, ``tools/approval_preview.describe_action``) of a
``item_actor_pat`` write carries ``actor_ref`` — the raw reference the call resolves (e.g. a
ticket's Monitor email). For a PENDING approval, every distinct ``(actor_ref, server)`` is
checked with THE one reading the call itself uses (``mcp_person_pat.actor_can_comment``):

* :func:`with_actor_readiness` — ``GET /approvals`` rows gain ``actor_readiness`` =
  ``{ready, missing: [{actor, system, system_label}]}``, computed on every read (never
  stored: a PAT registered later clears it on the next read, R-14). Absent when the card
  has no such row (other workflows, approvals created before this change — AD-W2-15).
* :func:`refuse_if_actor_not_ready` — ``POST /approvals/{id}/decide`` with ``approved``
  is refused (409 ``APPROVAL_ACTOR_NOT_READY``) BEFORE anything is written: no amendment,
  no decision, no signal (R-12). Rejecting is always allowed; an approval amended at
  decide time is not gated (the new acting person is only known once the run re-reads
  it — AD-W2-14; the run-time read still fails closed).

The directory not answering is not "missing" (AD-W2-13): that pair is skipped, the
run-time read stays fail-closed. Generic for every workflow; knows no use case (G0).
"""
from __future__ import annotations

from typing import Any, Mapping

#: The ``GET /approvals`` row key (read live, never persisted).
READINESS_KEY = "actor_readiness"
_PAT_ROW_ACTOR = "item"


def _pairs(appr: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """``(actor_ref, server, shown name)`` of each distinct PAT-attributed row of a PENDING
    approval; ``[]`` for any other approval or row (nothing to check)."""
    from services.runtime.tools.approval_preview import ACTOR_REF_KEY, PLANNED_KEY

    payload = appr.get("payload")
    if str(appr.get("status") or "") != "pending" or not isinstance(payload, Mapping):
        return []
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str, str]] = []
    for row in payload.get(PLANNED_KEY) or ():
        if not isinstance(row, Mapping) or row.get("actor") != _PAT_ROW_ACTOR:
            continue
        ref = str(row.get(ACTOR_REF_KEY) or "").strip()
        server = str(row.get("server") or "").strip()
        if not ref or not server or (ref, server) in seen:
            continue  # a blank actor is the for_each fallback's business, not the PAT's
        seen.add((ref, server))
        out.append((ref, server, str(row.get("actor_name") or "").strip() or ref))
    return out


def _tenant_of(store: Any, appr: Mapping[str, Any]) -> str:
    """The run's tenant — the one the card rows were resolved in (``plan_for_card``)."""
    run = (store.get_run(str(appr["run_id"])) or {}) if appr.get("run_id") else {}
    return str(run.get("tenant_id") or appr.get("tenant_id") or "")


def actor_gaps(store: Any, appr: Mapping[str, Any]) -> list[dict[str, str]] | None:
    """Who is not ready, ``[{actor, system, system_label}]`` (``[]`` = all ready); ``None``
    when the approval has nothing to check."""
    pairs = _pairs(appr)
    tenant_id = _tenant_of(store, appr) if pairs else ""
    if not pairs or not tenant_id:
        return None
    from services.runtime.keycloak_client import DirectoryUnavailableError
    from services.runtime.tools.mcp_person_pat import actor_can_comment, system_label, system_of

    missing: list[dict[str, str]] = []
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary, read-only
        for ref, server, shown in pairs:
            try:
                if actor_can_comment(conn, tenant_id=tenant_id, person=ref, server_key=server):
                    continue
            except DirectoryUnavailableError:
                continue  # AD-W2-13: unknown is not missing
            system = system_of(conn, tenant_id=tenant_id, server_key=server)
            gap = {"actor": shown, "system": system,
                   "system_label": system_label(conn, tenant_id=tenant_id, system=system)}
            if gap not in missing:  # two servers of one system ⇒ one PAT to register
                missing.append(gap)
    return missing


def with_actor_readiness(store: Any, rows: list[dict]) -> list[dict]:
    """``rows`` with :data:`READINESS_KEY` on each pending row that has something to check."""
    out: list[dict] = []
    for row in rows:
        gaps = actor_gaps(store, row)
        out.append(row if gaps is None
                   else {**row, READINESS_KEY: {"ready": not gaps, "missing": gaps}})
    return out


def _sentence(missing: list[dict[str, str]]) -> tuple[str, str]:
    people = ", ".join(f"{m['actor']} ({m['system_label']})" for m in missing)
    return (f"Chưa duyệt được: người đứng tên các lần ghi chưa đăng ký PAT kèm đồng ý tự động "
            f"ghi — {people}.",
            f"Cannot approve yet: the person the writes act as has no PAT with the unattended-"
            f"write consent — {people}.")


def refuse_if_actor_not_ready(store: Any, appr: Mapping[str, Any], approval_id: str, *,
                              status: str = "approved",
                              amendments: Mapping[str, Any] | None = None) -> None:
    """409 ``APPROVAL_ACTOR_NOT_READY`` when approving ``appr`` would act as someone with no
    usable PAT; a no-op for a rejection, an amended decision or nothing to check."""
    if status != "approved" or amendments:
        return
    missing = actor_gaps(store, appr)
    if not missing:
        return
    from services.runtime.tools.mcp_person_pat import CONNECTIONS_LABEL

    from .errors import workflow_problem

    detail, detail_en = _sentence(missing)
    raise workflow_problem(
        "APPROVAL_ACTOR_NOT_READY", detail=detail, detail_en=detail_en,
        resolution=(f"Nhờ người đó vào «{CONNECTIONS_LABEL}», đăng ký PAT và tick đồng ý tự "
                    "động ghi; phiếu vẫn ở «Chờ duyệt», đăng ký xong thì duyệt lại. Hoặc đổi "
                    "người đứng tên ở ô sửa của phiếu."),
        resolution_en=("Ask that person to open «My connections», register the PAT and tick "
                       "the unattended-write consent; the request stays pending — approve it "
                       "once that is done. Or change who it acts as in the request's fields."),
        scope="approvals", phase="approval", resource_id=approval_id,
        extensions={"reason": "actor_not_ready", "missing": missing})


__all__ = ["READINESS_KEY", "actor_gaps", "refuse_if_actor_not_ready", "with_actor_readiness"]
