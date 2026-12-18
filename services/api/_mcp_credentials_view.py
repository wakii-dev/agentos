"""Read models + error mapping for ``routes_mcp_credentials`` (mcp-enabler T-7, R-6/R-7/R-11).

Split from the router (code-health §6.2, routes ≤ 400 LOC). Nothing here decides
readiness on its own: the per-usage verdict is ``mcp_credentials_resolve
.missing_credentials`` — the ONE rule the run-time hub and the publish gate also ask —
and this module only lays it out per usage / per workflow for the Portal.

No function here reads or returns a secret or a vault reference: credential rows are
the metadata ``mcp_credentials.list_credentials`` returns (``_META_COLS``).
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from ..runtime.tools.mcp_credentials import (
    AUTO_COMMENT_CONSENT_VERSION, PERSONAL_PAT_CONSENT_VERSION,
)
from .errors import workflow_problem

logger = logging.getLogger("agentos.api.mcp_credentials_view")

#: Version of the consent sentence the owner accepts before a PAT is stored (R-6). The
#: Portal sends the version it SHOWED; a different one is refused (stale screen).
#: This one is for a PAT a digital worker presents on its owner's behalf
#: (``skill_owner_secret``, bound per usage).
CONSENT_TEXT_VERSION = "mcp-owner-consent-v1"
CONSENT_TEXT = (
    "Tôi cho phép nhân viên số của tôi dùng mã truy cập này để gọi hệ thống {server} "
    "thay tôi, chỉ trong các bước tôi gắn kết nối. Tôi có thể thu hồi bất cứ lúc nào; "
    "mọi lượt dùng đều được ghi nhật ký."
)
#: The personal-PAT consent (TD-2089, wording approved by B 2026-10-28): a PAT presented
#: as the person who runs or approves a step (``runner_pat`` / ``approver_pat``, R-11).
PERSONAL_CONSENT_TEXT_VERSION = PERSONAL_PAT_CONSENT_VERSION  # the writer owns the value
PERSONAL_CONSENT_TEXT = (
    "Tôi cho phép AgentOS dùng mã truy cập cá nhân này để gọi hệ thống {server} thay mặt "
    "tôi, chỉ khi tôi chạy hoặc duyệt một bước quy trình. AgentOS chỉ làm được những gì "
    "chính tôi được phép làm trên {server}, và không dùng mã này cho người khác. Tôi có "
    "thể thu hồi bất cứ lúc nào; mọi lượt dùng đều được ghi nhật ký."
)
OWNER_CONSENT = {"version": CONSENT_TEXT_VERSION, "text": CONSENT_TEXT}
PERSONAL_CONSENT = {"version": PERSONAL_CONSENT_TEXT_VERSION, "text": PERSONAL_CONSENT_TEXT}

#: Consent for an UNATTENDED auto comment attributed to this person per item (spec
#: ams-w1-03-monitor-pat-auto R-3): the digital worker may present this PAT to comment AS
#: the person on a ticket they monitor, even when the person is not the one running the
#: step. Distinct from PERSONAL_CONSENT (which is "only when I run/approve") — a PAT stored
#: under THAT consent is never used here (``mcp_person_pat.item_actor_identity``).
AUTO_COMMENT_CONSENT_TEXT_VERSION = AUTO_COMMENT_CONSENT_VERSION  # the writer owns the value
AUTO_COMMENT_CONSENT_TEXT = (
    "Tôi cho phép nhân viên số dùng mã truy cập này để tự động ghi comment trên {server} "
    "đứng tên tôi cho các ticket tôi phụ trách (giám sát), kể cả khi không phải tôi là "
    "người chạy bước đó. Nhân viên số chỉ làm được những gì chính tôi được phép làm trên "
    "{server}. Tôi có thể thu hồi bất cứ lúc nào; mọi lượt dùng đều được ghi nhật ký."
)
AUTO_COMMENT_CONSENT = {"version": AUTO_COMMENT_CONSENT_TEXT_VERSION,
                        "text": AUTO_COMMENT_CONSENT_TEXT}

_PHASE = {"scope": "mcp_credentials", "phase": "connections",
          "phase_label": "Kết nối của tôi", "phase_label_en": "My connections"}

#: ``CredentialRefused.code`` → canonical problem code. Unknown codes stay 422.
_REFUSAL_CODE = {
    "forbidden": "PERMISSION_DENIED",
    "not_owner_credential": "PERMISSION_DENIED",
    "unknown_workflow": "WORKFLOW_NOT_FOUND",
    "credential_revoked": "RESOURCE_CONFLICT",
    "credential_not_active": "RESOURCE_CONFLICT",
}


def refusal_problem(exc) -> Exception:
    """A refused credential write (``CredentialRefused``) → canonical problem. The
    message is the writer's Vietnamese sentence (it never carries a secret)."""
    message = str(exc).split(": ", 1)[-1]
    return workflow_problem(
        _REFUSAL_CODE.get(exc.code, "VALIDATION_ERROR"), detail=message,
        detail_en=f"Credential request refused: {exc.code}",
        resolution="Kiểm tra lại kết nối, hạn dùng và quyền của bạn rồi thử lại.",
        resolution_en="Check the connection, its expiry and your rights, then retry.",
        step_name="Kết nối của tôi", step_name_en="My connections",
        field=exc.code, **_PHASE)


def unavailable_problem(exc) -> Exception:
    """The server is not set up to receive an owner credential (no header declared)."""
    return workflow_problem(
        "CONFIGURATION_REQUIRED", detail=str(exc),
        detail_en=f"MCP server not configured for owner credentials ({exc.reason}).",
        resolution="Nhờ quản trị khai header nhận thông tin xác thực cho máy chủ này.",
        resolution_en="Ask an admin to declare the credential header of this server.",
        step_name="Kết nối của tôi", step_name_en="My connections",
        field=exc.reason, **_PHASE)


def input_problem(field: str, detail: str) -> Exception:
    """A missing/invalid request field — raised by the route itself so the 422 body never
    echoes the request (FastAPI's validation error would include the PAT as ``input``)."""
    return workflow_problem(
        "VALIDATION_ERROR", detail=detail, detail_en=f"Invalid field: {field}",
        resolution="Điền đủ thông tin rồi gửi lại.", resolution_en="Fill in the form again.",
        step_name="Kết nối của tôi", step_name_en="My connections", field=field, **_PHASE)


def iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


def credential_out(row: dict) -> dict[str, Any]:
    """The wire shape of one credential: metadata only, ISO timestamps."""
    keys = ("id", "tenant_id", "owner_sub", "server_key", "label", "status", "expires_at",
            "consent_at", "consent_text_version", "rotation_reminded_at", "created_by",
            "created_at", "updated_at", "revoked_at", "revoked_by",
            # vendor connections (mcp-external-gateway T-8): opaque vendor ids, no secret
            "credential_kind", "account_kind", "account_ref", "credential_system",
            "group_id")  # spec cross-tenant-person-pat: rows of one multi-tenant registration
    return {k: iso(row.get(k)) for k in keys}


def owner_secret_servers(conn, tenant_id: str) -> dict[str, dict[str, Any]]:
    """``{server_key: {server_key, display_name, enabled}}`` of the tenant's
    ``skill_owner_secret`` servers — the only ones a person registers a PAT for."""
    from ..runtime.tools.mcp_credentials_resolve import owner_secret_server_keys
    from ..runtime.tools.mcp_schema_ddl import TABLE_SERVERS

    keys = sorted(owner_secret_server_keys(conn, tenant_id))  # AD-S5-1: per usage
    with conn.cursor() as cur:
        cur.execute(f"SELECT server_key, display_name, enabled, zone, credential_system "
                    f"FROM {TABLE_SERVERS} "
                    "WHERE tenant_id = %s AND server_key = ANY(%s) ORDER BY server_key",
                    (tenant_id, keys))
        rows = [dict(r) for r in cur.fetchall()]
    return {r["server_key"]: {"server_key": r["server_key"],
                              "display_name": r["display_name"] or r["server_key"],
                              "enabled": bool(r["enabled"]),
                              # external = a vendor (connected by OAuth, not a pasted PAT)
                              "zone": r["zone"],
                              # R-12: a credential of any server of this system serves it
                              "credential_system": r["credential_system"]} for r in rows}


def registrable_servers(conn, tenant_id: str) -> dict[str, dict[str, Any]]:
    """The servers "Kết nối của tôi" offers a PAT for (spec mcp-aegis-jira-confluence
    R-12): every PAT-taking server (``pat_server_keys``), with the servers that share one
    ``credential_system`` collapsed to ONE entry — the representative (shortest key) — so
    a person registers one PAT per system. Same item shape as :func:`owner_secret_servers`
    + ``credential_system``."""
    from ..runtime.tools.mcp_credentials_resolve import pat_server_keys
    from ..runtime.tools.mcp_schema_ddl import TABLE_SERVERS

    keys = sorted(pat_server_keys(conn, tenant_id))
    with conn.cursor() as cur:
        cur.execute(f"SELECT server_key, display_name, enabled, zone, credential_system "
                    f"FROM {TABLE_SERVERS} WHERE tenant_id = %s AND server_key = ANY(%s) "
                    "ORDER BY length(server_key), server_key", (tenant_id, keys))
        rows = [dict(r) for r in cur.fetchall()]
    consents = _consents(conn, tenant_id, rows)
    auto = _auto_servers(conn, tenant_id, rows)
    out: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()
    for r in rows:
        system = r["credential_system"]
        if system and system in seen:
            continue
        seen.add(system or "")
        out[r["server_key"]] = {"server_key": r["server_key"],
                                "display_name": r["display_name"] or r["server_key"],
                                "enabled": bool(r["enabled"]), "zone": r["zone"],
                                "credential_system": system,
                                "consent": consents[r["server_key"]],
                                "auto_consent": (dict(AUTO_COMMENT_CONSENT)
                                                 if r["server_key"] in auto else None)}
    return dict(sorted(out.items()))


def _consents(conn, tenant_id: str, rows: list[dict]) -> dict[str, dict[str, str]]:
    """``{server_key: consent}`` for PAT-taking server rows (TD-2089): the owner consent
    when any usage reaches the server — or another server of its ``credential_system``,
    which shares the one PAT (R-12) — with ``skill_owner_secret``; else the personal-PAT
    consent (only ``runner_pat`` / ``approver_pat`` reach it). A system reached both
    ways keeps the owner text, i.e. today's behaviour for it. ``item_actor_pat`` does NOT
    change this required text — its consent is an OPT-IN on top (:func:`_auto_servers`)."""
    from ..runtime.tools.mcp_credentials_resolve import owner_secret_server_keys

    owner = owner_secret_server_keys(conn, tenant_id)
    owner_systems = _systems_of(rows, owner)
    return {r["server_key"]: dict(OWNER_CONSENT if r["server_key"] in owner
                                  or r.get("credential_system") in owner_systems
                                  else PERSONAL_CONSENT) for r in rows}


def _systems_of(rows: list[dict], keys: set[str]) -> set[str]:
    return {r["credential_system"] for r in rows
            if r.get("credential_system") and r["server_key"] in keys}


def _auto_servers(conn, tenant_id: str, rows: list[dict]) -> set[str]:
    """Server keys of ``rows`` reached — directly or through their ``credential_system``
    (one shared PAT, R-12) — by an ``item_actor_pat`` usage: they OFFER the optional
    auto-comment consent (spec ams-w1-03-monitor-pat-auto R-3: an opt-in checkbox; not
    ticked ⇒ the PAT works exactly as before, never used unattended)."""
    from ..runtime.tools.mcp_credentials_resolve import item_actor_server_keys

    auto = item_actor_server_keys(conn, tenant_id)
    systems = _systems_of(rows, auto)
    return {r["server_key"] for r in rows
            if r["server_key"] in auto or r.get("credential_system") in systems}


def _pat_rows(conn, tenant_id: str) -> list[dict]:
    from ..runtime.tools.mcp_credentials_resolve import pat_server_keys
    from ..runtime.tools.mcp_schema_ddl import TABLE_SERVERS

    with conn.cursor() as cur:
        cur.execute(f"SELECT server_key, credential_system FROM {TABLE_SERVERS} "
                    "WHERE tenant_id = %s AND server_key = ANY(%s)",
                    (tenant_id, sorted(pat_server_keys(conn, tenant_id))))
        return [dict(r) for r in cur.fetchall()]


def server_consent(conn, tenant_id: str, server_key: str) -> dict[str, str]:
    """The consent a PAT for ``server_key`` must carry — the one GET showed for it. A
    server that takes no PAT gets the owner text (the writer refuses it anyway)."""
    return _consents(conn, tenant_id, _pat_rows(conn, tenant_id)).get(
        server_key, dict(OWNER_CONSENT))


def check_consent(conn, tenant_id: str, fields: dict[str, Any]) -> str:
    """The accepted consent version for ``fields["server_key"]`` (from
    :func:`secret_fields`), or a ``consent_required`` 422 when the Portal sent another
    one (stale screen, or the other credential kind's text)."""
    expected = server_consent(conn, tenant_id, fields["server_key"])["version"]
    if (fields["consent"] == AUTO_COMMENT_CONSENT_TEXT_VERSION and fields["server_key"]
            in _auto_servers(conn, tenant_id, _pat_rows(conn, tenant_id))):
        # The opt-in (R-3) is ticked ON TOP of the required text the screen also showed.
        return AUTO_COMMENT_CONSENT_TEXT_VERSION
    if fields["consent"] != expected:
        raise input_problem("consent_required",
                            "Hãy đọc và đồng ý văn bản ủy quyền đang hiển thị.")
    return expected


async def registered(row: dict) -> dict[str, Any]:
    """After a PAT is registered/replaced: resume this person's runs parked waiting for a
    PAT of that system (R-11 a — the EXISTING post-login resume path, keyed
    ``mcp-pat:<system>``), then the credential's wire shape. Never fails the write."""
    from ..runtime.tools.mcp_person_pat import system_of, wait_source
    from .app import get_store
    from .routes_sessions_resume import _tenants_of, resume_shifts_awaiting_login

    store = get_store()
    try:
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            system = system_of(conn, tenant_id=row["tenant_id"], server_key=row["server_key"])
        # cross-tenant-staff R-11: a PAT registered at HOME also clears the PAT waits of the
        # tenants the person holds a live grant for (the home PAT now serves them, R-5).
        for tenant in _tenants_of(store, row["owner_sub"], home=row["tenant_id"]):
            await resume_shifts_awaiting_login(
                store, tenant_id=tenant, actor=row["owner_sub"],
                source_system=wait_source(system), session_key="")
    except Exception as exc:  # noqa: BLE001 - the PAT is stored; a parked run stays resolvable
        logger.warning("PAT wait resume failed (credential=%s): %s", row.get("id"),
                       type(exc).__name__)
    return credential_out(row)


def workflow_row(conn, *, tenant_id: str | None, workflow_id: str) -> dict | None:
    """The workflow + its effective owner (worker owner, else workflow owner — the
    writers' rule) + the definition the gate reads (current version, else draft).
    ``tenant_id=None`` = admin oversight (no tenant predicate)."""
    sql = ("SELECT w.id, w.tenant_id, w.name, w.worker_id, "
           "COALESCE(NULLIF(wk.owner_sub, ''), NULLIF(w.owner_sub, '')) AS owner, "
           "COALESCE(v.definition_json, w.definition_json) AS definition "
           "FROM workflows w LEFT JOIN workers wk ON wk.worker_id = w.worker_id "
           "LEFT JOIN workflow_versions v ON v.id = w.current_version_id WHERE w.id = %s")
    params: tuple = (workflow_id,)
    if tenant_id is not None:
        sql += " AND w.tenant_id = %s"
        params = (workflow_id, tenant_id)
    with conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return dict(row) if row is not None else None


def _bindings(conn, *, tenant_id: str, workflow_id: str) -> dict[tuple[str, str], dict]:
    from ..runtime.tools.mcp_credentials_ddl import TABLE_BINDINGS

    with conn.cursor() as cur:
        cur.execute(f"SELECT usage_id, server_key, credential_id, status, bound_by, bound_at "
                    f"FROM {TABLE_BINDINGS} WHERE tenant_id = %s AND workflow_id = %s",
                    (tenant_id, workflow_id))
        return {(r["usage_id"], r["server_key"]): dict(r) for r in cur.fetchall()}


def workflow_readiness(conn, wf: dict, *, servers: dict[str, dict],
                       show_ids: bool) -> dict[str, Any]:
    """Per-usage state of every owner-credential usage of one workflow.

    ``status`` is ``"ready"`` or one of ``USAGE_REASONS`` — exactly what
    ``missing_credentials`` says. ``credential_id`` is shown to the owner/admin only.
    """
    from ..runtime.tools.mcp_credentials_resolve import (
        STRATEGY,
        definition_usages,
        missing_credentials,
        usage_strategies,
    )

    definition = wf.get("definition") or {}
    tenant_id = wf["tenant_id"]
    # AD-S5-1: only the usages THIS workflow makes with an owner credential.
    owned = {k for k, v in usage_strategies(conn, tenant_id=tenant_id,
                                             workflow_id=wf["id"]).items() if v == STRATEGY}
    missing = {(m["usage_id"], m["server_key"]): m for m in missing_credentials(
        conn, tenant_id=tenant_id, workflow_id=wf["id"], definition=definition)}
    bound = _bindings(conn, tenant_id=tenant_id, workflow_id=wf["id"])
    usages: list[dict[str, Any]] = []
    for usage in definition_usages(definition):
        key = (usage["usage_id"], usage["server_key"])
        if usage["server_key"] not in servers or usage["server_key"] not in owned:
            continue
        gap = missing.get(key)
        binding = bound.get(key) or {}
        active = binding.get("status") == "active"
        usages.append({
            "usage_id": usage["usage_id"], "server_key": usage["server_key"],
            "server_name": servers[usage["server_key"]]["display_name"],
            "credential_system": servers[usage["server_key"]].get("credential_system"),
            "skill_id": usage.get("skill_id"),
            "status": gap["reason"] if gap else "ready",
            "message": gap["message"] if gap else None,
            "credential_id": binding.get("credential_id") if (show_ids and active) else None,
            "bound_at": iso(binding.get("bound_at")) if active else None,
        })
    return {"workflow_id": wf["id"], "workflow_name": wf.get("name") or wf["id"],
            "worker_id": wf.get("worker_id"), "owner_sub": wf.get("owner"),
            "ready": all(u["status"] == "ready" for u in usages), "usages": usages}


def worker_workflows(conn, *, tenant_id: str, worker_id: str) -> list[dict]:
    """The worker's LIVE workflows in the tenant. An archived workflow (soft delete,
    ``status='archived'``) never runs, so its missing connections are not the worker's gap
    (#2941): it counts neither in the per-entity ``ready`` badge nor in the listed flows."""
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM workflows WHERE tenant_id = %s AND worker_id = %s "
                    "AND status <> 'archived' ORDER BY id", (tenant_id, worker_id))
        ids = [r["id"] for r in cur.fetchall()]
    rows = [workflow_row(conn, tenant_id=tenant_id, workflow_id=i) for i in ids]
    return [r for r in rows if r is not None]


def worker_row(conn, *, tenant_id: str | None, worker_id: str) -> dict | None:
    sql = "SELECT worker_id, tenant_id, display_name, owner_sub FROM workers WHERE worker_id = %s"
    params: tuple = (worker_id,)
    if tenant_id is not None:
        sql += " AND tenant_id = %s"
        params = (worker_id, tenant_id)
    with conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return dict(row) if row is not None else None


def credential_workflows(conn, *, tenant_id: str, credential_id: str) -> list[str]:
    """Workflows with an ACTIVE binding on this credential — read BEFORE a revoke, so the
    revoke can re-sync (disarm) exactly their triggers afterwards."""
    from ..runtime.tools.mcp_credentials_ddl import TABLE_BINDINGS

    with conn.cursor() as cur:
        cur.execute(f"SELECT DISTINCT workflow_id FROM {TABLE_BINDINGS} WHERE tenant_id = %s "
                    "AND credential_id = %s AND status = 'active' ORDER BY workflow_id",
                    (tenant_id, credential_id))
        return [r["workflow_id"] for r in cur.fetchall()]


def secret_fields(body: Any, *, need_server: bool) -> dict[str, Any]:
    """Validate the PAT-carrying register/rotate body by hand (the route docstring says
    why: FastAPI's 422 would echo the PAT). ``tenant`` (register only) is the optional
    target tenant of an HO-shared worker instance (X1) — checked by the route."""
    if not isinstance(body, dict):
        raise input_problem("body", "Yêu cầu không hợp lệ.")
    secret = body.get("secret")
    if not isinstance(secret, str) or not secret.strip():
        raise input_problem("secret", "Thiếu mã truy cập.")
    raw_expiry = body.get("expires_at")
    try:
        expires_at = datetime.fromisoformat(str(raw_expiry).replace("Z", "+00:00"))
    except ValueError as exc:
        raise input_problem("expires_at", "Hạn dùng không hợp lệ.") from exc
    out: dict[str, Any] = {"secret": secret, "expires_at": expires_at}
    if need_server:
        server_key = body.get("server_key")
        if not isinstance(server_key, str) or not server_key.strip():
            raise input_problem("server_key", "Chọn hệ thống cần kết nối.")
        version = body.get("consent_text_version")
        if version not in (CONSENT_TEXT_VERSION, PERSONAL_CONSENT_TEXT_VERSION,
                           AUTO_COMMENT_CONSENT_TEXT_VERSION):
            raise input_problem("consent_required",
                                "Hãy đọc và đồng ý văn bản ủy quyền đang hiển thị.")
        label, tenant = body.get("label") or "", body.get("tenant")
        if tenant is not None and not isinstance(tenant, str):
            raise input_problem("tenant", "Đơn vị không hợp lệ.")
        # which of the two versions this server needs is checked by the route once the
        # acting tenant is known (:func:`check_consent`)
        out.update(server_key=server_key.strip(), tenant=tenant or None,
                   label=label if isinstance(label, str) else "",
                   consent=version)
    return out


def bind_candidates(conn, wf: dict, servers: dict, *, viewer: Any = None) -> list[dict]:
    """The workflow owner's ACTIVE credentials in the workflow's tenant — plus, for a
    platform admin ``viewer``, the admin's OWN ones: exactly the set
    ``mcp_credentials.may_bind_credential`` accepts (spec approver-executor-split R-11).
    The run-time resolver joins credential and binding on tenant."""
    from ..runtime.tools.mcp_credentials import list_credentials
    from ..runtime.tools.mcp_credentials_resolve import serves_server

    admin_sub = viewer.username if getattr(viewer, "is_admin", False) else None
    owners = list(dict.fromkeys(s for s in (wf.get("owner"), admin_sub) if s))
    rows = [r for o in owners
            for r in list_credentials(conn, tenant_id=wf["tenant_id"], owner_sub=o)]
    return [credential_out(r) for r in rows
            if r["status"] == "active"
            and any(serves_server(r["server_key"], r.get("credential_system"), key,
                                  (s or {}).get("credential_system"))
                    for key, s in servers.items())
            and r.get("consent_text_version") != PERSONAL_CONSENT_TEXT_VERSION]


def resync_after_binding(store, workflow_ids) -> None:
    """After a bind / bulk bind / unbind COMMIT: re-arm (or disarm) the workflows'
    triggers now, through the ONE arming path (``triggers.arming.resync_triggers`` —
    a trigger is its own usage, so binding it is what lets it arm). Never raises; a
    workflow without triggers costs one query and no Temporal connection."""
    from ..runtime.triggers.arming import resync_triggers

    ids = list(dict.fromkeys(i for i in workflow_ids if i))
    if ids:
        resync_triggers(store, ids)


__all__ = [
    "CONSENT_TEXT",
    "CONSENT_TEXT_VERSION",
    "OWNER_CONSENT",
    "PERSONAL_CONSENT",
    "PERSONAL_CONSENT_TEXT",
    "PERSONAL_CONSENT_TEXT_VERSION",
    "check_consent",
    "credential_out",
    "bind_candidates",
    "credential_workflows",
    "input_problem",
    "iso",
    "owner_secret_servers",
    "refusal_problem",
    "registered",
    "registrable_servers",
    "resync_after_binding",
    "secret_fields",
    "server_consent",
    "unavailable_problem",
    "worker_row",
    "worker_workflows",
    "workflow_readiness",
    "workflow_row",
]
