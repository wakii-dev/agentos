"""Owner connections of the steps a source edit ADDS (spec ``workflow-source-edit`` AD-11).

A step that calls a ``skill_owner_secret`` server needs a binding per usage before the
publish gate lets it through, and a binding is only written for a usage of the workflow's
current version (``mcp_credentials.bind_credential``). A source edit publishes in one
transaction, so its new usages would never be bindable. ``reuse_credentials`` closes
that: the caller names, per NEW usage, a usage of the running version whose active
connection the new one reuses. The write is ``bind_credential`` itself (harness
**Governance**: its owner rule, expiry, consent scope and audit), inside the edit's
transaction; no connection the workflow does not already use can come in this way.
"""
from __future__ import annotations

from typing import Any

from .auth import Principal, tenant_of
from .errors import AppException, permission_denied, workflow_problem

#: The permission of ``PUT /mcp/credentials/workflows/{id}/usages/{usage_id}``.
BIND_PERMISSION = "mcp.credential.manage"
MAX_REUSE = 64


def _problem(wf_id: str, vi: str, en: str) -> AppException:
    return workflow_problem(
        "VALIDATION_ERROR", scope="workflow", resource_id=wf_id, field="reuse_credentials",
        detail=vi, detail_en=en,
        resolution="Chỉ nêu bước mới gọi hệ thống, và lấy kết nối từ một bước đang chạy "
                   "đã gắn kết nối cho cùng máy chủ kết nối.",
        resolution_en="Name only new steps that call a system, and reuse the connection "
                      "of a running step bound to the same server.")


def _pairs(definition: dict) -> set[tuple[str, str]]:
    from services.runtime.tools.mcp_credentials_resolve import definition_usages

    return {(u["usage_id"], u["server_key"]) for u in definition_usages(definition)}


def plan_reuse(cur, p: Principal, *, tenant_id: str, wf_id: str, running: dict,
               compiled: dict, mapping: dict[str, str]) -> list[dict[str, Any]]:
    """``[{usage_id, server_key, from_usage, credential_id}]`` for ``mapping``; reads only.

    Refuses (422) a key that is not a usage this edit adds and a source that is not a
    bound usage of the running version; 403 without the bind permission; and whatever
    ``bind_credential`` would refuse (``assert_bindable``), so a dry run tells the truth.
    A step whose server is chosen at run time is bound for each of its new servers the
    source has a connection for; the publish gate stays the judge of the rest."""
    from services.runtime.tools.mcp_credentials import CredentialRefused, assert_bindable
    from services.runtime.tools.mcp_credentials_ddl import TABLE_BINDINGS

    from ._mcp_credentials_view import refusal_problem

    if not mapping:
        return []
    from .authz_evaluator import authorize

    if not authorize(p, BIND_PERMISSION).allow:
        raise permission_denied(BIND_PERMISSION)
    if len(mapping) > MAX_REUSE:
        raise _problem(wf_id, f"reuse_credentials có hơn {MAX_REUSE} bước.",
                       f"reuse_credentials names more than {MAX_REUSE} steps.")
    before = _pairs(running)
    added = _pairs(compiled) - before
    plan: list[dict[str, Any]] = []
    for usage_id, from_usage in sorted(mapping.items()):
        servers = sorted(s for u, s in added if u == usage_id)
        if not servers:
            raise _problem(
                wf_id, f"Bước {usage_id!r} không phải bước mới gọi hệ thống trong bản sửa "
                       "này; bước đã có thì gắn kết nối ở màn Kết nối như thường lệ.",
                f"Step {usage_id!r} is not a new system call of this edit; bind an "
                "existing step the usual way.")
        found = 0
        for server_key in servers:
            if (from_usage, server_key) not in before:
                continue
            cur.execute(
                f"SELECT credential_id FROM {TABLE_BINDINGS} WHERE tenant_id = %s AND "
                "workflow_id = %s AND usage_id = %s AND server_key = %s AND "
                "status = 'active'", (tenant_id, wf_id, from_usage, server_key))
            row = cur.fetchone()
            if row is None:
                continue
            found += 1
            cred = str(row["credential_id"] if isinstance(row, dict) else row[0])
            try:
                assert_bindable(cur.connection, tenant_id=tenant_id, workflow_id=wf_id,
                                server_key=server_key, credential_id=cred,
                                actor=p.username, is_admin=p.is_admin)
            except CredentialRefused as exc:
                raise refusal_problem(exc) from exc
            plan.append({"usage_id": usage_id, "server_key": server_key,
                         "from_usage": from_usage, "credential_id": cred})
        if not found:
            raise _problem(
                wf_id, f"Bước {from_usage!r} của bản đang chạy không có kết nối đang gắn "
                       f"cho máy chủ {', '.join(servers)} để bước {usage_id!r} dùng lại.",
                f"Step {from_usage!r} of the running version has no active connection for "
                f"{', '.join(servers)} that step {usage_id!r} could reuse.")
    return plan


def apply_reuse(conn, cur, p: Principal, *, tenant_id: str, wf_id: str, version_id: str,
                plan: list[dict[str, Any]]) -> None:
    """Bind ``plan`` through ``bind_credential``, no commit. The new version is made the
    row's current one first: that is the definition ``bind_credential`` reads its usages
    from (``set_published`` writes the same pointer right after)."""
    from services.runtime.tools.mcp_credentials import CredentialRefused, bind_credential

    from ._mcp_credentials_view import refusal_problem
    from .routes_mcp_credentials import _vault

    if not plan:
        return
    cur.execute("UPDATE workflows SET current_version_id = %s WHERE id = %s AND "
                "tenant_id IS NOT DISTINCT FROM %s", (version_id, wf_id, tenant_id))
    acting = tenant_of(p) if tenant_of(p) != tenant_id else None
    for item in plan:
        try:
            bind_credential(
                conn, _vault(), tenant_id=tenant_id, workflow_id=wf_id,
                usage_id=item["usage_id"], server_key=item["server_key"],
                credential_id=item["credential_id"], actor=p.username,
                is_admin=p.is_admin, _commit=False, acting_tenant=acting)
        except CredentialRefused as exc:
            raise refusal_problem(exc) from exc


def missing_after(store, conn, cur, *, pack: dict, tenant_id: str | None, wf_id: str,
                  compiled: dict, plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the publish gate would still refuse for ``compiled`` once ``plan`` is bound:
    ``[{usage_id, server_key, reason, message}]``. Writes nothing (the usage strategies
    the gate reads are seeded and rolled back in a SAVEPOINT)."""
    from services.runtime.tools.mcp_credential_gate import CredentialNotReady, missing_for
    from services.runtime.workforce_seed.writers import _seed_usage_strategies

    if not tenant_id:
        return []
    cur.execute("SAVEPOINT source_edit_credentials")
    try:
        _seed_usage_strategies(store, conn, pack, tenant_id, wf_id, compiled)
        try:
            missing = missing_for(conn, tenant_id=tenant_id, workflow_id=wf_id,
                                  definition=compiled)
        except CredentialNotReady as exc:
            missing = exc.missing
    finally:
        cur.execute("ROLLBACK TO SAVEPOINT source_edit_credentials")
        cur.execute("RELEASE SAVEPOINT source_edit_credentials")
    planned = {(i["usage_id"], i["server_key"]) for i in plan}
    return [{k: m.get(k) for k in ("usage_id", "server_key", "reason", "message")}
            for m in missing if (m.get("usage_id"), m.get("server_key")) not in planned]


__all__ = ["BIND_PERMISSION", "MAX_REUSE", "apply_reuse", "missing_after", "plan_reuse"]
