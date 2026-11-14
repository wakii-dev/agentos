"""Cross-tenant staff — "nhân viên dùng chung" (spec cross-tenant-staff, ADR-0106).

Harness component (rules.md G0): **Governance** (who may work in which tenant: a lead of
the person's HOME tenant decides, revoking takes effect on the next call) + **Security**
(which credential a call may read — fail-closed) + **Observability** (audit + metric on
every grant, revoke and cross-tenant use).

This is the ONE module that reads or writes ``cross_tenant_staff_grants``. The run-time read
in the TARGET tenant reads a row whose ``tenant_id`` is the HOME tenant on purpose (RLS is
declarative, TD-0437); every read here filters ``person_sub`` + ``target_tenant`` +
``status``. Nothing is cached (D-5): :func:`access` hits the table on every call.

Departments (D-10, AD-6): a manager's departments are the prefixes (before the first dot) of
the lead roles of ``people.cross_tenant.manage`` they hold — ``ams.lead`` → ``ams``,
``finance.tax_lead`` → ``finance``; a person is in department ``d`` when they hold any role
``d.*``. No ``department`` attribute is read. Scope is evaluated against the person's
CURRENT roles (AD-7), never against ``dept_key`` stored at grant time (audit only).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable, Literal
from uuid import uuid4

TABLE = "cross_tenant_staff_grants"
ID_PREFIX = "xts_"
MANAGE_PERMISSION = "people.cross_tenant.manage"
#: ``session_worker_binding.bound_by`` of a worker bound to a HOME PAT by a grant.
BOUND_BY_PREFIX = "xts:"
SOURCES = ("lead", "migration")
MIGRATION_ACTOR = "system:migration"
#: Where the fix lives — the R-7 sentences point here.
SCREEN_LABEL = "Nhân sự của phòng"

_COLUMNS = ("id, tenant_id, person_sub, target_tenant, status, dept_key, source, "
            "granted_by, granted_at, revoked_by, revoked_at, revoke_note")


class GrantRefused(ValueError):
    """A grant/revoke request that cannot be honoured (``code`` maps to 422 / 404)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Grant:
    id: str
    tenant_id: str
    person_sub: str
    target_tenant: str
    status: str
    dept_key: str
    source: str
    granted_by: str
    granted_at: Any
    revoked_by: str | None
    revoked_at: Any
    revoke_note: str | None
    #: Newest ``people.cross_tenant.used`` of this grant (OQ-12); filled by
    #: :func:`list_for_lead` only, ``None`` = never used (or not read).
    last_used_at: Any = None

    @classmethod
    def of(cls, row: Any) -> "Grant":
        r = dict(row)
        return cls(**{k: r.get(k) for k in cls.__dataclass_fields__})

    def to_dict(self) -> dict[str, Any]:
        out = {k: getattr(self, k) for k in self.__dataclass_fields__}
        for k in ("granted_at", "revoked_at", "last_used_at"):
            if isinstance(out[k], datetime):
                out[k] = out[k].isoformat()
        return out


@dataclass(frozen=True)
class Access:
    """``state``: ``active`` (may work there now), ``revoked`` (had a grant, it was
    revoked, none live), ``none`` (never granted)."""

    state: Literal["active", "revoked", "none"]
    grant: Grant | None = None

    @property
    def active(self) -> bool:
        return self.state == "active"


# ── departments ──────────────────────────────────────────────────────────────

def _lead_roles() -> tuple[str, ...]:
    from services.api._people_permissions import LEAD_ROLES  # one list (AD-6)

    return LEAD_ROLES


def dept_keys(roles: Iterable[str]) -> set[str]:
    """Departments a manager leads: prefix of each held lead role (``ams.lead`` → ``ams``)."""
    leads = set(_lead_roles())
    return {r.split(".", 1)[0] for r in (str(x or "") for x in roles) if r in leads}


def in_scope(manager_roles: Iterable[str], is_admin: bool, person_roles: Iterable[str]) -> bool:
    """May this manager see / grant / revoke for this person? Admin ⇒ every person of the
    home tenant; otherwise the person holds a role ``<dept>.*`` of a department the manager
    leads. Same home tenant is the caller's check (chain). One rule for list + write."""
    if is_admin:
        return True
    depts = dept_keys(manager_roles)
    return any("." in r and r.split(".", 1)[0] in depts
               for r in (str(x or "") for x in person_roles))


def home_identity(sub: str) -> tuple[set[str], str] | None:
    """``(roles, home tenant)`` of ``sub`` from THE user directory, ``None`` when no such
    enabled user. ``DirectoryUnavailableError`` propagates (fail-loud, never "no roles")."""
    from services.runtime.dataset_read_access import _current_identity

    return _current_identity(sub)


# ── reads ────────────────────────────────────────────────────────────────────

def _rows(conn, sql: str, params: tuple) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def access(conn, *, person_sub: str, target_tenant: str) -> Access:
    """The person's standing in ``target_tenant`` NOW (no cache, D-5)."""
    if not (person_sub or "").strip() or not (target_tenant or "").strip():
        return Access("none")
    rows = _rows(conn, f"SELECT {_COLUMNS} FROM {TABLE} WHERE person_sub = %s "
                 "AND target_tenant = %s ORDER BY (status = 'active') DESC, "
                 "COALESCE(revoked_at, granted_at) DESC LIMIT 1", (person_sub, target_tenant))
    if not rows:
        return Access("none")
    grant = Grant.of(rows[0])
    return Access("active" if grant.status == "active" else "revoked", grant)


def target_tenants(conn, *, person_sub: str) -> list[str]:
    """Tenants ``person_sub`` may work in now through a grant (home not implied)."""
    if not (person_sub or "").strip():
        return []
    return [str(r["target_tenant"]) for r in _rows(
        conn, f"SELECT DISTINCT target_tenant FROM {TABLE} WHERE person_sub = %s "
        "AND status = 'active' ORDER BY target_tenant", (person_sub,))]


def last_used(conn, grants: Iterable[Grant]) -> dict[str, Any]:
    """``{grant_id: newest use}`` from the audit trail :func:`record_use` writes once per
    call (event ``people.cross_tenant.used`` in the RUN tenant, keyed by ``grant_id``). One
    query for the whole list; a grant never used is absent."""
    gs = list(grants)
    if not gs:
        return {}
    rows = _rows(conn, "SELECT payload_json->>'grant_id' AS grant_id, MAX(created_at) AS at "
                 "FROM audit_events WHERE event_type = 'people.cross_tenant.used' "
                 "AND tenant_id = ANY(%s) AND payload_json->>'grant_id' = ANY(%s) GROUP BY 1",
                 (sorted({g.target_tenant for g in gs}), [g.id for g in gs]))
    return {str(r["grant_id"]): r["at"] for r in rows}


def list_for_lead(conn, *, home_tenant: str, people: Iterable[str]) -> dict[str, list[Grant]]:
    """Every grant (all statuses, newest first) of ``people`` recorded by ``home_tenant``,
    each with ``last_used_at`` (OQ-12)."""
    from dataclasses import replace

    subs = [p for p in dict.fromkeys(str(x or "") for x in people) if p]
    out: dict[str, list[Grant]] = {s: [] for s in subs}
    if not subs:
        return out
    grants = [Grant.of(row) for row in _rows(
        conn, f"SELECT {_COLUMNS} FROM {TABLE} WHERE tenant_id = %s "
        "AND person_sub = ANY(%s) ORDER BY granted_at DESC, id", (home_tenant, subs))]
    used = last_used(conn, grants)
    for g in grants:
        out.setdefault(g.person_sub, []).append(replace(g, last_used_at=used.get(g.id)))
    return out


def get_grant(conn, *, home_tenant: str, grant_id: str) -> Grant:
    rows = _rows(conn, f"SELECT {_COLUMNS} FROM {TABLE} WHERE tenant_id = %s AND id = %s",
                 (home_tenant, grant_id))
    if not rows:
        raise GrantRefused("unknown_grant", "Không có quyền làm việc này trong đơn vị.")
    return Grant.of(rows[0])


def selectable_tenants(conn, *, home_tenant: str) -> list[str]:
    """Target tenants a lead may pick: active tenants minus home minus the hub (OQ-9)."""
    from ..tools.mcp_credentials_group import active_tenants
    from .ho_access import HO_TENANT

    return [t for t in active_tenants(conn) if t not in (home_tenant, HO_TENANT)]


# ── writes ───────────────────────────────────────────────────────────────────

def _audit(cur, *, tenant_id: str, actor: str, event_type: str, payload: dict) -> None:
    from ..tools.mcp_credentials import _audit as write_audit  # the one audit-row writer

    write_audit(cur, tenant_id=tenant_id, actor=actor, event_type=event_type, payload=payload)


def _audit_both(cur, grant: Grant, *, actor: str, event_type: str, extra: dict) -> None:
    payload = {"grant_id": grant.id, "person_sub": grant.person_sub,
               "home_tenant": grant.tenant_id, "target_tenant": grant.target_tenant,
               "source": grant.source, "dept_key": grant.dept_key, **extra}
    for tenant in (grant.tenant_id, grant.target_tenant):
        _audit(cur, tenant_id=tenant, actor=actor, event_type=event_type, payload=payload)


def _live(conn, *, person_sub: str, target_tenant: str) -> Grant | None:
    found = access(conn, person_sub=person_sub, target_tenant=target_tenant)
    return found.grant if found.active else None


def grant(conn, *, home_tenant: str, person_sub: str, target_tenant: str, actor: str,
          dept_key: str = "", source: str = "lead") -> tuple[Grant, bool]:
    """Allow ``person_sub`` (home ``home_tenant``) to work in ``target_tenant``.

    Returns ``(grant, created)``; an existing live grant is returned as-is (idempotent, no
    second audit — and the caller sends no second notification, AD-8). Refuses
    (:class:`GrantRefused`) an unknown/inactive tenant, the home tenant, or the hub."""
    from .ho_access import HO_TENANT

    person_sub, target_tenant = (person_sub or "").strip(), (target_tenant or "").strip()
    if not person_sub or not home_tenant or not (actor or "").strip():
        raise GrantRefused("invalid", "Thiếu người được cấp, đơn vị gốc hoặc người cấp.")
    if source not in SOURCES:
        raise GrantRefused("invalid", f"Nguồn {source!r} không hợp lệ.")
    if target_tenant == home_tenant:
        raise GrantRefused("home_tenant", "Đơn vị được làm việc trùng đơn vị gốc của người này.")
    if target_tenant == HO_TENANT:
        raise GrantRefused("hub_tenant", f"Không cấp quyền làm việc ở hội sở {HO_TENANT!r}.")
    if target_tenant not in selectable_tenants(conn, home_tenant=home_tenant):
        raise GrantRefused("unknown_tenant",
                           f"Đơn vị {target_tenant!r} không tồn tại hoặc đã ngừng.")
    existing = _live(conn, person_sub=person_sub, target_tenant=target_tenant)
    if existing is not None:
        return existing, False
    import psycopg

    grant_id = f"{ID_PREFIX}{uuid4().hex[:20]}"
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO {TABLE} (id, tenant_id, person_sub, target_tenant, dept_key, "
                "source, granted_by) VALUES (%s, %s, %s, %s, %s, %s, %s) "
                f"RETURNING {_COLUMNS}",
                (grant_id, home_tenant, person_sub, target_tenant, dept_key or "", source,
                 actor))
            row = Grant.of(cur.fetchone())
            _audit_both(cur, row, actor=actor, event_type="people.cross_tenant.granted",
                        extra={})
        conn.commit()
    except psycopg.errors.UniqueViolation:
        conn.rollback()  # a concurrent grant won the partial unique index — read it back
        won = _live(conn, person_sub=person_sub, target_tenant=target_tenant)
        if won is None:
            raise
        return won, False
    return row, True


def _unbind_grant_workers(conn, vault: Any, grant: Grant) -> list[str]:
    """Drop the bindings of TARGET-tenant workers on the person's HOME PAT vault keys (the
    identity path binds them with ``bound_by = 'xts:<grant_id>'``). Through the vault API
    only (``bound_workers`` / ``unbind_worker``); a worker's tenant comes from ``workers``."""
    from ..tools.mcp_credentials_ddl import TABLE_CREDENTIALS

    refs = [str(r["vault_ref"]) for r in _rows(
        conn, f"SELECT vault_ref FROM {TABLE_CREDENTIALS} WHERE tenant_id = %s "
        "AND owner_sub = %s AND credential_kind = 'pat' AND vault_ref IS NOT NULL",
        (grant.tenant_id, grant.person_sub))]
    if not refs:
        return []
    target_workers = {str(r["worker_id"]) for r in _rows(
        conn, "SELECT worker_id FROM workers WHERE tenant_id = %s", (grant.target_tenant,))}
    dropped: list[str] = []
    for ref in refs:
        for worker_id in vault.bound_workers(ref):
            if worker_id in target_workers:
                vault.unbind_worker(ref, worker_id)
                dropped.append(worker_id)
    return dropped


def _cloned_pats(conn, grant: Grant) -> list[str]:
    from ..tools.mcp_credentials_ddl import TABLE_CREDENTIALS

    return [str(r["id"]) for r in _rows(
        conn, f"SELECT id FROM {TABLE_CREDENTIALS} WHERE tenant_id = %s AND owner_sub = %s "
        "AND group_id IS NOT NULL AND status <> 'revoked' ORDER BY id",
        (grant.target_tenant, grant.person_sub))]


def revoke(conn, vault: Any, *, home_tenant: str, grant_id: str, actor: str,
           note: str = "") -> tuple[Grant, list[dict[str, Any]]]:
    """Revoke a grant of ``home_tenant`` NOW (D-5). Returns ``(grant, revoked_credentials)``.

    Besides the row: the target-tenant workers this grant bound to the person's home PAT
    are unbound, and the person's CLONED group PATs in the target tenant (registered with
    the old "Tôi làm việc ở nhiều đơn vị" tick) are revoked — otherwise the per-tenant PAT
    read would keep serving them and "revoked takes effect now" would be false (R-13 (4)).
    Already revoked ⇒ returned unchanged (idempotent). Unknown / another tenant's ⇒
    ``GrantRefused('unknown_grant')``."""
    from ..tools.mcp_credentials import revoke_credential

    current = get_grant(conn, home_tenant=home_tenant, grant_id=grant_id)
    if current.status != "active":
        return current, []
    note = (note or "").strip()[:500]
    with conn.cursor() as cur:
        cur.execute(f"UPDATE {TABLE} SET status = 'revoked', revoked_by = %s, "
                    "revoked_at = NOW(), revoke_note = %s WHERE tenant_id = %s AND id = %s "
                    f"AND status = 'active' RETURNING {_COLUMNS}",
                    (actor, note or None, home_tenant, grant_id))
        row = cur.fetchone()
        if row is None:  # a concurrent revoke won
            conn.rollback()
            return get_grant(conn, home_tenant=home_tenant, grant_id=grant_id), []
        revoked = Grant.of(row)
        _audit_both(cur, revoked, actor=actor, event_type="people.cross_tenant.revoked",
                    extra={"note": note})
    conn.commit()
    _unbind_grant_workers(conn, vault, revoked)
    out: list[dict[str, Any]] = []
    for cred_id in _cloned_pats(conn, revoked):
        # AD-9: is_admin=True is passed from HERE ONLY. The one route that reaches this
        # function already checked people.cross_tenant.manage AND in_scope(lead, person);
        # revoke_credential's own gate allows only the owner or an admin otherwise.
        unbound = revoke_credential(conn, vault, tenant_id=revoked.target_tenant,
                                    credential_id=cred_id, actor=actor, is_admin=True,
                                    acting_tenant=home_tenant)
        out.append({"tenant_id": revoked.target_tenant, "id": cred_id,
                    "bindings_revoked": unbound})
    return revoked, out


# ── sentences (one place, every path) ────────────────────────────────────────

def refused_message(person: str, run_tenant: str, home_tenant: str) -> str:
    """R-7: the person's home tenant differs from the run's and no grant was ever given."""
    return (f"Anh/chị {person} thuộc đơn vị {home_tenant} nên chưa được làm việc ở đơn vị "
            f"{run_tenant}; quy trình không dùng mã truy cập hay phiên của người khác. "
            f"Cách sửa: nhờ lead đơn vị {home_tenant} cấp quyền làm việc ở {run_tenant} tại "
            f"{SCREEN_LABEL}, rồi chạy lại quy trình.")


def revoked_message(grant: Grant) -> str:
    """R-4: the grant existed and was revoked — names who and when."""
    when = grant.revoked_at.isoformat() if isinstance(grant.revoked_at, datetime) else (
        str(grant.revoked_at or ""))
    note = f", ghi chú: {grant.revoke_note}" if grant.revoke_note else ""
    return (f"Anh/chị {grant.person_sub} đã bị gỡ quyền làm việc ở đơn vị "
            f"{grant.target_tenant} (bởi {grant.revoked_by or '?'}, lúc {when}{note}). "
            f"Nhờ lead đơn vị {grant.tenant_id} cấp lại tại {SCREEN_LABEL} nếu cần.")


def denied_message(found: Access, *, person: str, run_tenant: str, home_tenant: str) -> str:
    """The R-4 or R-7 sentence for a non-active :class:`Access`."""
    if found.state == "revoked" and found.grant is not None:
        return revoked_message(found.grant)
    return refused_message(person, run_tenant, home_tenant)


# ── observability ────────────────────────────────────────────────────────────

def count(kind: str, outcome: str) -> None:
    from ..metrics.ops_metrics import CROSS_TENANT_STAFF_USE_TOTAL

    CROSS_TENANT_STAFF_USE_TOTAL.labels(kind=kind, outcome=outcome).inc()


def record_use(conn, *, grant: Grant, kind: str, run_id: str | None, step_id: str | None,
               server_key: str, tool_name: str) -> None:
    """R-8: one ``people.cross_tenant.used`` event in the RUN tenant + the metric. Never a
    token or secret (only ids)."""
    payload = {"grant_id": grant.id, "person_sub": grant.person_sub,
               "home_tenant": grant.tenant_id, "server_key": server_key,
               "tool_name": tool_name, "kind": kind, "run_id": run_id, "step_id": step_id}
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO audit_events (run_id, actor, event_type, payload_json, created_at, "
            "tenant_id) VALUES (%s, %s, 'people.cross_tenant.used', %s::jsonb, NOW(), %s)",
            (run_id or None, grant.person_sub, json.dumps(payload), grant.target_tenant))
    conn.commit()
    count(kind, "used")


__all__ = [
    "Access", "BOUND_BY_PREFIX", "Grant", "GrantRefused", "ID_PREFIX", "MANAGE_PERMISSION",
    "MIGRATION_ACTOR", "SCREEN_LABEL", "SOURCES", "TABLE", "access", "count",
    "denied_message", "dept_keys", "get_grant", "grant", "home_identity", "in_scope",
    "last_used",
    "list_for_lead", "record_use", "refused_message", "revoke", "revoked_message",
    "selectable_tenants", "target_tenants",
]
