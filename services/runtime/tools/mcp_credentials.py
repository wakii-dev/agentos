"""Owner credentials (PAT) and their binding to skill usages — the writers (mcp-enabler R-6/R-7).

Harness component (rules.md §0): **Security** (value only in the vault) + **Governance**
(only the workflow owner — or a tenant admin — binds; a credential binds only the
owner's own usages) + **Observability** (every write leaves an ``audit_events`` row that
carries ids, never the value).

Life cycle
==========
``register_credential`` (consent required) → ``bind_credential`` per usage, or
``bind_credential_for_server`` for every usage of one server inside one worker (still
one row per usage) → run time ``mcp_credentials_resolve.resolve_owner_credential`` →
``rotate_credential`` (same id, new value, bindings kept) / ``revoke_credential``
(credential + every binding using it) / ``unbind_credential``. Expiry:
``mark_expired_credentials`` + ``credentials_due_for_reminder`` for the scheduled job.
Owner change: the ``workers`` trigger revokes bindings (see ``mcp_credentials_ddl``).

The secret goes in through ``api_credentials.put_api_secret`` — the ONE vault door — and
is never returned by any function here (metadata only; no read-back API).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from ..api_credentials import op_ref, put_api_secret
from .mcp_credentials_ddl import TABLE_BINDINGS, TABLE_CREDENTIALS
from .mcp_schema_ddl import TABLE_SERVERS
from .mcp_credentials_resolve import (
    STRATEGY,
    credential_headers,
    credential_serves,
    definition_usages,
    pat_server_keys,
)

logger = logging.getLogger("agentos.runtime.tools.mcp_credentials")

#: Longest life one credential row may declare (spec OQ-9 still open: B to confirm the
#: maximum PAT age). A renewal is one ``rotate_credential`` call.
MAX_CREDENTIAL_DAYS = 365
#: Remind the owner this long before expiry (spec R-6: 7 days).
REMINDER_DAYS = 7
#: Vault namespace for owner credentials: ``api_cred:<tenant>:mcp_cred.<id>:token``.
VAULT_OP_PREFIX = "mcp_cred"
#: Consent of a PERSONAL PAT (TD-2089): presented only as the person who runs or approves
#: a step (``runner_pat`` / ``approver_pat``). Its wording forbids a digital worker using
#: it on the owner's behalf, so :func:`bind_credential` refuses to bind it to a usage.
PERSONAL_PAT_CONSENT_VERSION = "mcp-personal-pat-consent-v1"
#: Consent for an UNATTENDED per-item auto comment AS the person (spec
#: ams-w1-03-monitor-pat-auto R-3) — read only by ``mcp_person_pat.item_actor_identity``.
AUTO_COMMENT_CONSENT_VERSION = "mcp-auto-comment-consent-v1"
_VAULT_KIND = "token"

_META_COLS = ("id, tenant_id, owner_sub, server_key, label, "
              "CASE WHEN status = 'active' AND expires_at <= NOW() THEN 'expired' "
              "ELSE status END AS status, expires_at, consent_at, consent_text_version, "
              "rotation_reminded_at, created_by, created_at, updated_at, revoked_at, "
              "revoked_by, credential_kind, account_kind, account_ref, group_id, "
              # the system the credential serves (R-12) — Portal filters with it
              f"(SELECT s.credential_system FROM {TABLE_SERVERS} s "
              f"WHERE s.tenant_id = {TABLE_CREDENTIALS}.tenant_id "
              f"AND s.server_key = {TABLE_CREDENTIALS}.server_key) AS credential_system")


class CredentialRefused(ValueError):
    """A credential/binding write that must not happen. ``code`` is stable."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


def vault_op_ref(credential_id: str) -> str:
    return op_ref(VAULT_OP_PREFIX, credential_id)


def _one(cur, sql: str, params: tuple) -> dict | None:
    cur.execute(sql, params)
    row = cur.fetchone()
    return dict(row) if row is not None else None


def _audit(cur, *, tenant_id: str, actor: str, event_type: str, payload: dict,
           acting_tenant: str | None = None) -> None:
    """``acting_tenant`` = the actor's home tenant when the write lands in ANOTHER tenant
    (X1: the owner of an HO-shared worker family, or an admin) — ``None`` on the
    ordinary path, so the row then carries no extra field."""
    if acting_tenant:
        payload = {**payload, "acting_tenant": acting_tenant}
    cur.execute(
        "INSERT INTO audit_events (run_id, actor, event_type, payload_json, created_at, "
        "tenant_id) VALUES (NULL, %s, %s, %s::jsonb, NOW(), %s)",
        (actor, event_type, json.dumps(payload, default=str), tenant_id))


def _check_secret(secret: str) -> str:
    value = (secret or "").strip()
    if not value or any(ch in value for ch in "\r\n\x00") or len(value) > 4096:
        raise CredentialRefused("invalid_secret", "Mã truy cập trống hoặc không hợp lệ.")
    return value


def _check_expiry(expires_at: datetime) -> datetime:
    if not isinstance(expires_at, datetime) or expires_at.tzinfo is None:
        raise CredentialRefused("invalid_expiry", "Hạn dùng phải có múi giờ (UTC).")
    now = datetime.now(timezone.utc)
    if expires_at <= now:
        raise CredentialRefused("invalid_expiry", "Hạn dùng phải ở tương lai.")
    if expires_at > now + timedelta(days=MAX_CREDENTIAL_DAYS):
        raise CredentialRefused(
            "invalid_expiry", f"Hạn dùng tối đa {MAX_CREDENTIAL_DAYS} ngày.")
    return expires_at


def _require_actor(actor: str, owner_sub: str, *, is_admin: bool) -> None:
    if not (actor or "").strip():
        raise CredentialRefused("forbidden", "Thiếu người thao tác.")
    if actor != owner_sub and not is_admin:
        raise CredentialRefused(
            "forbidden", "Chỉ chủ sở hữu hoặc quản trị đơn vị được thao tác kết nối này.")


def register_credential(
    conn, vault: Any, *, tenant_id: str, owner_sub: str, server_key: str, secret: str,
    expires_at: datetime, consent_text_version: str, actor: str, label: str = "",
    is_admin: bool = False, acting_tenant: str | None = None, group_id: str | None = None,
) -> dict[str, Any]:
    """Store a new owner credential; returns its METADATA (never the value). ``group_id``
    ties the per-tenant rows of one cross-tenant registration (spec cross-tenant-person-pat)."""
    _require_actor(actor, owner_sub, is_admin=is_admin)
    if not (consent_text_version or "").strip():
        raise CredentialRefused("consent_required",
                                "Chủ sở hữu phải đồng ý văn bản ủy quyền trước khi lưu.")
    value, expires_at = _check_secret(secret), _check_expiry(expires_at)
    # AD-S5-1: a server takes a PAT when ANY usage of the tenant reaches it with
    # ``skill_owner_secret`` or a personal-PAT strategy (R-11; its default, or one
    # workflow's declaration).
    if server_key not in pat_server_keys(conn, tenant_id):
        raise CredentialRefused(
            "server_not_owner_secret",
            f"Máy chủ {server_key!r} không nhận kết nối của chủ sở hữu ({STRATEGY}).")
    credential_headers(conn, tenant_id=tenant_id, server_key=server_key)  # fail early
    cred_id = f"mcpc_{uuid4().hex[:16]}"
    vault_ref = put_api_secret(vault, tenant_id=tenant_id, op_ref=vault_op_ref(cred_id),
                               kind=_VAULT_KIND, secret=value, actor=owner_sub)
    with conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO {TABLE_CREDENTIALS} (id, tenant_id, owner_sub, server_key, "
            " vault_ref, label, expires_at, consent_at, consent_text_version, created_by, "
            " group_id) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), %s, %s, %s)",
            (cred_id, tenant_id, owner_sub, server_key, vault_ref, label.strip()[:120],
             expires_at, consent_text_version.strip(), actor, group_id))
        _audit(cur, tenant_id=tenant_id, actor=actor, event_type="mcp.credential.registered",
               payload={"credential_id": cred_id, "owner_sub": owner_sub,
                        "server": server_key, "expires_at": expires_at.isoformat(),
                        "consent_text_version": consent_text_version.strip(),
                        **({"group_id": group_id} if group_id else {})},
               acting_tenant=acting_tenant)
    conn.commit()
    return get_credential(conn, tenant_id=tenant_id, credential_id=cred_id)


def get_credential(conn, *, tenant_id: str, credential_id: str) -> dict[str, Any]:
    with conn.cursor() as cur:
        row = _one(cur, f"SELECT {_META_COLS} FROM {TABLE_CREDENTIALS} "
                   "WHERE tenant_id = %s AND id = %s", (tenant_id, credential_id))
    if row is None:
        raise CredentialRefused("unknown_credential", "Không có kết nối này.")
    return row


def list_credentials(conn, *, tenant_id: str, owner_sub: str | None = None) -> list[dict]:
    """Metadata only (no value, no vault reference), newest first."""
    sql = f"SELECT {_META_COLS} FROM {TABLE_CREDENTIALS} WHERE tenant_id = %s"
    params: list[Any] = [tenant_id]
    if owner_sub:
        sql += " AND owner_sub = %s"
        params.append(owner_sub)
    with conn.cursor() as cur:
        cur.execute(sql + " ORDER BY created_at DESC", tuple(params))
        return [dict(r) for r in cur.fetchall()]


def _owned_live(cur, *, tenant_id: str, credential_id: str) -> dict:
    row = _one(cur, f"SELECT id, owner_sub, server_key, vault_ref, status, credential_kind, "
               f"consent_text_version, (expires_at <= NOW()) AS expired FROM {TABLE_CREDENTIALS} "
               "WHERE tenant_id = %s AND id = %s FOR UPDATE", (tenant_id, credential_id))
    if row is None:
        raise CredentialRefused("unknown_credential", "Không có kết nối này.")
    return row


def rotate_credential(
    conn, vault: Any, *, tenant_id: str, credential_id: str, secret: str,
    expires_at: datetime, actor: str, is_admin: bool = False,
    acting_tenant: str | None = None,
) -> dict[str, Any]:
    """Replace the value (same id ⇒ every binding keeps working). Not for a revoked row.

    OWNER ONLY, admin included (review P2, spec R-11 c): a person's PAT is presented as THAT
    person (``runner_pat`` / ``approver_pat``, ledger ``identity_sub``), so a value someone
    else typed would act under their name. An admin may revoke (``revoke_credential``),
    never supply the value. ``is_admin`` is kept for the call shape only."""
    del is_admin  # rotation is never delegated — see docstring
    value, expires_at = _check_secret(secret), _check_expiry(expires_at)
    with conn.cursor() as cur:
        row = _owned_live(cur, tenant_id=tenant_id, credential_id=credential_id)
        if not (actor or "").strip() or actor != row["owner_sub"]:
            raise CredentialRefused("forbidden", "Chỉ chủ sở hữu được thay mã của kết nối "
                                    "này; quản trị chỉ thu hồi được.")
        if row["status"] == "revoked":
            raise CredentialRefused("credential_revoked",
                                    "Kết nối đã thu hồi — hãy đăng ký kết nối mới.")
        if row["credential_kind"] != "pat":  # a vendor connection renews by "Kết nối"
            raise CredentialRefused("vendor_connection",
                                    "Kết nối hãng ngoài được làm mới bằng nút \"Kết nối\" "
                                    "lại, không thay mã tay.")
        put_api_secret(vault, tenant_id=tenant_id, op_ref=vault_op_ref(credential_id),
                       kind=_VAULT_KIND, secret=value, actor=row["owner_sub"])
        cur.execute(
            f"UPDATE {TABLE_CREDENTIALS} SET status = 'active', expires_at = %s, "
            "rotation_reminded_at = NULL, updated_at = NOW() WHERE tenant_id = %s AND id = %s",
            (expires_at, tenant_id, credential_id))
        _audit(cur, tenant_id=tenant_id, actor=actor, event_type="mcp.credential.rotated",
               payload={"credential_id": credential_id, "expires_at": expires_at.isoformat()},
               acting_tenant=acting_tenant)
    conn.commit()
    return get_credential(conn, tenant_id=tenant_id, credential_id=credential_id)


def revoke_credential(
    conn, vault: Any, *, tenant_id: str, credential_id: str, actor: str,
    is_admin: bool = False, acting_tenant: str | None = None,
) -> int:
    """Revoke the credential AND every binding that uses it; returns bindings revoked."""
    with conn.cursor() as cur:
        row = _owned_live(cur, tenant_id=tenant_id, credential_id=credential_id)
        _require_actor(actor, row["owner_sub"], is_admin=is_admin)
        refresh_ref = _one(cur, f"SELECT refresh_vault_ref FROM {TABLE_CREDENTIALS} "
                           "WHERE tenant_id = %s AND id = %s", (tenant_id, credential_id))
        cur.execute(
            f"UPDATE {TABLE_CREDENTIALS} SET status = 'revoked', revoked_at = NOW(), "
            "revoked_by = %s, updated_at = NOW() WHERE tenant_id = %s AND id = %s",
            (actor, tenant_id, credential_id))
        cur.execute(
            f"UPDATE {TABLE_BINDINGS} SET status = 'revoked', revoked_at = NOW(), "
            "revoked_by = %s, revoke_reason = 'credential_revoked' "
            "WHERE tenant_id = %s AND credential_id = %s AND status = 'active'",
            (actor, tenant_id, credential_id))
        unbound = cur.rowcount
        _audit(cur, tenant_id=tenant_id, actor=actor, event_type="mcp.credential.revoked",
               payload={"credential_id": credential_id, "bindings_revoked": unbound},
               acting_tenant=acting_tenant)
    conn.commit()
    vault.revoke(row["vault_ref"], actor=actor, tenant_id=tenant_id)
    # a vendor connection (spec mcp-external-gateway T-8) also holds a refresh token
    if refresh_ref and refresh_ref["refresh_vault_ref"]:
        vault.revoke(refresh_ref["refresh_vault_ref"], actor=actor, tenant_id=tenant_id)
    return unbound


def _workflow(cur, *, tenant_id: str, workflow_id: str) -> dict:
    row = _one(cur, "SELECT w.id, w.worker_id, w.definition_json, v.definition_json AS "
               "version_def, COALESCE(NULLIF(wk.owner_sub, ''), NULLIF(w.owner_sub, '')) "
               "AS owner FROM workflows w LEFT JOIN workers wk ON wk.worker_id = w.worker_id "
               "LEFT JOIN workflow_versions v ON v.id = w.current_version_id "
               "WHERE w.id = %s AND w.tenant_id = %s", (workflow_id, tenant_id))
    if row is None:
        raise CredentialRefused("unknown_workflow", "Không có quy trình này trong đơn vị.")
    if not row["worker_id"] or not row["owner"]:
        raise CredentialRefused("no_owner", "Quy trình chưa có nhân viên số/chủ sở hữu.")
    return row


def may_bind_credential(credential_owner: str, *, workflow_owner: str, actor: str,
                        is_admin: bool) -> bool:
    """R-11 (approver-executor-split): the ONE bind rule. The workflow owner's own
    credential, or — for a platform admin — the admin's OWN credential (the admin
    configures the executor account independent of the owner). Never a third person's."""
    if credential_owner == workflow_owner:
        return True
    return bool(is_admin and (actor or "").strip() and credential_owner == actor)


def _bindable(conn, cur, wf: dict, *, tenant_id: str, server_key: str, credential_id: str,
              actor: str, is_admin: bool) -> dict:
    """The credential row, once every rule a binding of it to ``server_key`` in workflow
    ``wf`` must pass holds (the ONE set of rules; reads only)."""
    cred = _owned_live(cur, tenant_id=tenant_id, credential_id=credential_id)
    if not may_bind_credential(cred["owner_sub"], workflow_owner=wf["owner"],
                               actor=actor, is_admin=is_admin):
        raise CredentialRefused("not_owner_credential",
                                "Chỉ gắn được kết nối của chính chủ sở hữu quy trình "
                                "(quản trị: kết nối của chính mình).")
    if not credential_serves(conn, tenant_id=tenant_id, credential_server=cred["server_key"],
                             server_key=server_key):
        raise CredentialRefused("server_mismatch", "Kết nối không thuộc máy chủ này.")
    if cred["status"] != "active" or cred["expired"]:
        raise CredentialRefused("credential_not_active",
                                "Kết nối đã hết hạn hoặc bị thu hồi.")
    if cred.get("consent_text_version") == PERSONAL_PAT_CONSENT_VERSION:
        # TD-2089: the person consented to "only when I run or approve a step" — a
        # binding would let the worker present it on the owner's behalf.
        raise CredentialRefused(
            "consent_scope", "Mã này được đồng ý chỉ để dùng khi chính anh/chị chạy hoặc "
            "duyệt bước — hãy đăng ký lại mã với văn bản ủy quyền cho nhân viên số.")
    return cred


def assert_bindable(conn, *, tenant_id: str, workflow_id: str, server_key: str,
                    credential_id: str, actor: str, is_admin: bool = False) -> None:
    """Raise :class:`CredentialRefused` unless ``actor`` may bind this credential to a
    usage of ``server_key`` in the workflow: what :func:`bind_credential` checks, without
    the usage lookup and without writing (a preview of a version not yet current)."""
    with conn.cursor() as cur:
        wf = _workflow(cur, tenant_id=tenant_id, workflow_id=workflow_id)
        _require_actor(actor, wf["owner"], is_admin=is_admin)
        _bindable(conn, cur, wf, tenant_id=tenant_id, server_key=server_key,
                  credential_id=credential_id, actor=actor, is_admin=is_admin)


def bind_credential(
    conn, vault: Any, *, tenant_id: str, workflow_id: str, usage_id: str, server_key: str,
    credential_id: str, actor: str, is_admin: bool = False,
    skill_version: str | None = None, _commit: bool = True,
    acting_tenant: str | None = None,
) -> dict[str, Any]:
    """Bind one owner credential to ONE skill usage (replaces that usage's binding)."""
    with conn.cursor() as cur:
        wf = _workflow(cur, tenant_id=tenant_id, workflow_id=workflow_id)
        _require_actor(actor, wf["owner"], is_admin=is_admin)
        usage = next((u for u in definition_usages(wf["version_def"] or wf["definition_json"])
                      if u["usage_id"] == usage_id and u["server_key"] == server_key), None)
        if usage is None:
            raise CredentialRefused(
                "unknown_usage", f"Quy trình không có bước {usage_id!r} gọi {server_key!r}.")
        cred = _bindable(conn, cur, wf, tenant_id=tenant_id, server_key=server_key,
                         credential_id=credential_id, actor=actor, is_admin=is_admin)
        cur.execute(
            f"INSERT INTO {TABLE_BINDINGS} (tenant_id, workflow_id, usage_id, server_key, "
            " credential_id, worker_id, owner_sub, skill_id, skill_version, bound_by) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, workflow_id, usage_id, server_key) DO UPDATE SET "
            " credential_id = EXCLUDED.credential_id, worker_id = EXCLUDED.worker_id, "
            " owner_sub = EXCLUDED.owner_sub, skill_id = EXCLUDED.skill_id, "
            " skill_version = EXCLUDED.skill_version, bound_by = EXCLUDED.bound_by, "
            " bound_at = NOW(), status = 'active', revoked_at = NULL, revoked_by = NULL, "
            " revoke_reason = NULL",
            (tenant_id, workflow_id, usage_id, server_key, credential_id, wf["worker_id"],
             wf["owner"], usage.get("skill_id"), skill_version, actor))
        _audit(cur, tenant_id=tenant_id, actor=actor, event_type="mcp.credential.bound",
               payload={"credential_id": credential_id, "workflow_id": workflow_id,
                        "usage_id": usage_id, "server": server_key,
                        "skill_id": usage.get("skill_id"), "bound_by": actor,
                        "credential_owner": cred["owner_sub"]},
               acting_tenant=acting_tenant)
    # The vault's service read requires the worker to be bound to the key.
    vault.bind_worker(cred["vault_ref"], wf["worker_id"], bound_by=actor)
    if _commit:
        conn.commit()
    return {"workflow_id": workflow_id, "usage_id": usage_id, "server_key": server_key,
            "credential_id": credential_id, "skill_id": usage.get("skill_id")}


def bind_credential_for_server(
    conn, vault: Any, *, tenant_id: str, worker_id: str, server_key: str,
    credential_id: str, actor: str, is_admin: bool = False,
    acting_tenant: str | None = None,
) -> list[dict[str, Any]]:
    """Owner bulk action: bind to every usage of ``server_key`` in every workflow of the
    worker — still ONE row per usage (R-7, review Pass 1 P2). All-or-nothing."""
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM workflows WHERE tenant_id = %s AND worker_id = %s "
                    "ORDER BY id", (tenant_id, worker_id))
        workflow_ids = [r["id"] for r in cur.fetchall()]
        bound: list[dict[str, Any]] = []
        try:
            for wf_id in workflow_ids:
                wf = _workflow(cur, tenant_id=tenant_id, workflow_id=wf_id)
                for usage in definition_usages(wf["version_def"] or wf["definition_json"]):
                    if usage["server_key"] == server_key:
                        bound.append(bind_credential(
                            conn, vault, tenant_id=tenant_id, workflow_id=wf_id,
                            usage_id=usage["usage_id"], server_key=server_key,
                            credential_id=credential_id, actor=actor, is_admin=is_admin,
                            _commit=False, acting_tenant=acting_tenant))
        except Exception:  # guardrail-ignore: rollback then re-raise (no swallow)
            conn.rollback()
            raise
    conn.commit()
    return bound


def unbind_credential(conn, *, tenant_id: str, workflow_id: str, usage_id: str,
                      server_key: str, actor: str, is_admin: bool = False,
                      acting_tenant: str | None = None) -> bool:
    """Soft-delete one usage's binding. ``False`` when nothing active matched."""
    with conn.cursor() as cur:
        wf = _workflow(cur, tenant_id=tenant_id, workflow_id=workflow_id)
        _require_actor(actor, wf["owner"], is_admin=is_admin)
        cur.execute(
            f"UPDATE {TABLE_BINDINGS} SET status = 'revoked', revoked_at = NOW(), "
            "revoked_by = %s, revoke_reason = 'unbound' WHERE tenant_id = %s AND "
            "workflow_id = %s AND usage_id = %s AND server_key = %s AND status = 'active'",
            (actor, tenant_id, workflow_id, usage_id, server_key))
        changed = cur.rowcount > 0
        if changed:
            _audit(cur, tenant_id=tenant_id, actor=actor, event_type="mcp.credential.unbound",
                   payload={"workflow_id": workflow_id, "usage_id": usage_id,
                            "server": server_key},
               acting_tenant=acting_tenant)
    conn.commit()
    return changed


def mark_expired_credentials(conn) -> list[dict[str, Any]]:
    """Scheduled job: flip lapsed ``active`` rows to ``expired``; returns them."""
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE {TABLE_CREDENTIALS} SET status = 'expired', updated_at = NOW() "
            "WHERE status = 'active' AND expires_at <= NOW() "
            "RETURNING id, tenant_id, owner_sub, server_key")
        rows = [dict(r) for r in cur.fetchall()]
        for r in rows:
            _audit(cur, tenant_id=r["tenant_id"], actor="system:credential_expiry",
                   event_type="mcp.credential.expired",
                   payload={"credential_id": r["id"], "server": r["server_key"]})
    conn.commit()
    return rows


def credentials_due_for_reminder(conn, *, days: int = REMINDER_DAYS) -> list[dict]:
    """Active rows expiring within ``days`` and not yet reminded; stamps them so the
    owner is reminded once per value (``rotate_credential`` clears the stamp)."""
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE {TABLE_CREDENTIALS} SET rotation_reminded_at = NOW() "
            "WHERE status = 'active' AND rotation_reminded_at IS NULL "
            # a refreshable vendor token is renewed by the refresh job, not by its owner
            # (mcp-external-gateway T-8); a failed refresh is reported by that job
            "AND refresh_vault_ref IS NULL "
            "AND expires_at > NOW() AND expires_at <= NOW() + make_interval(days => %s) "
            "RETURNING id, tenant_id, owner_sub, server_key, label, expires_at", (days,))
        rows = [dict(r) for r in cur.fetchall()]
    conn.commit()
    return rows


__all__ = [
    "MAX_CREDENTIAL_DAYS",
    "AUTO_COMMENT_CONSENT_VERSION",
    "PERSONAL_PAT_CONSENT_VERSION",
    "REMINDER_DAYS",
    "VAULT_OP_PREFIX",
    "CredentialRefused",
    "bind_credential",
    "bind_credential_for_server",
    "credentials_due_for_reminder",
    "get_credential",
    "list_credentials",
    "may_bind_credential",
    "mark_expired_credentials",
    "register_credential",
    "revoke_credential",
    "rotate_credential",
    "unbind_credential",
    "vault_op_ref",
]
