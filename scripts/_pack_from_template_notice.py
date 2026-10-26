"""Personal-data notice approval of ``--finish`` (factory TD-2035, Changelog 2026-10-24).

The spec rule: a templated notice (catalog L2 write — comment, attachment, mail, message,
new ticket) is free to send, but "có PII thì workflow phải có duyệt". Which data a
workflow carries is AUTHORED (overlay ``data_classes``), so the rule applies at finish
time, after the overlay is merged:

* the workflow's classes are personal / sensitive (``runtime.data_classes.category_of``);
* a step's library definition calls a catalog L2 write (``dwf_catalog.gated_writes``
  with ``personal=True``, the same rule ``pack_lint`` checks);
* no ENFORCED approval is upstream of it (``mcp_gate.enforced_approval_upstream``, the
  gate's own rule: an always-true guard or the write's own guard);

⇒ an approval step is inserted right before the write (it takes the write's place in
the chain), guarded like the write (skipped exactly when the write is), so the person
sees the notice the run is about to send. Its role is the workflow's approver: the
authored ``approver_role`` of the workflow, else the one role of the workflow's own
approval steps (person steps excluded); none ⇒ ``FinishError`` (a human decides).
Copy comes from the generator config (``personal_notice_approval``). No exemption: the
spec names none.
"""
from __future__ import annotations

from services.runtime.data_classes import PERSONAL_CATEGORIES, category_of
from services.runtime.tools.mcp_gate import ENFORCED_APPROVAL_GUARD, enforced_approval_upstream

SECTION = "personal_notice_approval"
#: Overlay workflow key: the approver of the generated notice approvals.
APPROVER_ROLE = "approver_role"
SUFFIX = "_notice_approval"


def _role(wf: dict, error) -> str:
    authored = wf.get(APPROVER_ROLE)
    if authored:
        return str(authored)
    roles = sorted({str(s.get("approver_role")) for s in wf["definition"]["steps"]
                    if s.get("type") == "approval" and not s.get("degrade_when_skipped")
                    and s.get("approver_role")})
    if len(roles) != 1:
        raise error(f"{wf['id']}: a personal-data notice needs an approval but the workflow "
                    f"has {len(roles)} approver role(s) {roles} — author workflow "
                    f"'{APPROVER_ROLE}' in the overlay")
    return roles[0]


def _is_notice(step: dict, defs: dict, catalog) -> bool:
    ref = step.get("skill_ref") or {}
    d = defs.get((ref.get("skill_id"), ref.get("version")))
    if d is None or not d.mcp_server:
        return False
    tools = {d.mcp_server: list(d.tools)}
    return bool(catalog.gated_writes(tools, personal=True)) and not catalog.gated_writes(tools)


def gate_personal_notices(wf: dict, library: list, catalog, cfg: dict, error) -> list[str]:
    """In place on one merged workflow (module doc); returns the inserted step ids."""
    if category_of(wf.get("data_classes")) not in PERSONAL_CATEGORIES:
        wf.pop(APPROVER_ROLE, None)
        return []
    spec = cfg.get(SECTION) or {}
    defs = {(d.skill_id, d.version): d for d in library}
    steps = wf["definition"]["steps"]
    inserted: list[str] = []
    i = 0
    while i < len(steps):
        write = steps[i]
        if not _is_notice(write, defs, catalog) or enforced_approval_upstream(steps, write):
            i += 1
            continue
        sid = f"{write['id']}{SUFFIX}"
        if any(s["id"] == sid for s in steps):
            raise error(f"{wf['id']}: step id {sid!r} already exists")
        title = str(spec["summary"]).format(step=write.get("title") or write["id"])
        approval = {"approver_role": _role(wf, error),
                    "depends_on": list(write.get("depends_on") or []),
                    "guard": str(write.get("guard") or "").strip() or ENFORCED_APPROVAL_GUARD,
                    "id": sid,
                    "payload": {"approver_hint": str(spec["approver_hint"]), "summary": title,
                                "notice": dict(write.get("params") or {})},
                    "title": title, "type": "approval"}
        if write.get("source_ref"):
            approval["source_ref"] = write["source_ref"]
        write["depends_on"] = [sid]
        steps.insert(i, approval)
        inserted.append(sid)
        i += 2
    wf.pop(APPROVER_ROLE, None)
    return inserted


__all__ = ["APPROVER_ROLE", "SECTION", "gate_personal_notices"]
