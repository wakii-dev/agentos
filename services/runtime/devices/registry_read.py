"""The roster's read side: one machine, a page of machines, the BYOT lookup and
the gateway's auth read.

Split out of :mod:`registry` (TD-0528, rules §6.2 size budget) with no behaviour
change — :mod:`registry` re-exports every name here, so ``registry.get_device``
and ``from .registry import DeviceRegistryError`` keep working. The shared
pieces both halves need (:class:`DeviceRegistryError`, the column list, the
presence TTL) live here because the write side imports the read side, never the
reverse.

Every function takes an open connection (the caller owns the transaction) and
every statement is parameterised (`?` → `%s` in `Store._exec`).
"""
from __future__ import annotations

from typing import Any

from .ids import is_device_id

#: A machine is "online" when its last heartbeat is newer than this. The gateway
#: heartbeats on a short timer, so a minute is several missed beats — long enough
#: to ride out a proxy hiccup, short enough that a closed laptop stops being
#: offered work promptly. Server-side only: the column is the source of truth, so
#: a machine cannot claim to be online by asserting it.
PRESENCE_TTL_SECONDS = 60

#: Columns every read returns. Listed once so the HTTP shape cannot drift
#: between "my machines" and "the tenant's machines". `pubkey_ed25519` is NOT
#: here: only the gateway's auth path needs it (`device_auth_material`), and a
#: list endpoint has no business shipping key material to a browser.
_READ_COLUMNS = (
    "device_id, tenant_id, user_sub, display_name, pubkey_fp, credential_kid, "
    "os_info, capabilities, status, last_seen_at, created_at, revoked_at, "
    "revoked_by, revoke_reason, "
    "(last_seen_at IS NOT NULL AND last_seen_at > NOW() - make_interval(secs => ?)) "
    "AS online"
)


class DeviceRegistryError(RuntimeError):
    """A refused roster operation.

    `reason` is a bounded category so the HTTP layer can map it to a status code
    without parsing the message: `invalid` → 400, `conflict` → 409,
    `not_found` → 404, `forbidden` → 403.
    """

    def __init__(self, message: str, *, reason: str = "invalid") -> None:
        self.reason = reason
        super().__init__(message)


def _row(record: Any) -> dict:
    return dict(record) if record is not None else {}


def get_device(
    store: Any, connection: Any, *, device_id: str, tenant_id: str,
    user_sub: str | None = None,
) -> dict:
    """One machine, scoped. `user_sub` given → it must be that person's machine.

    Out-of-scope reads are a 404, not a 403: whether a given id exists in another
    person's roster is itself information.
    """
    if not is_device_id(device_id):
        raise DeviceRegistryError("Mã máy không hợp lệ.", reason="not_found")
    sql = (f"SELECT {_READ_COLUMNS} FROM edge_devices "
           "WHERE device_id = ? AND tenant_id = ?")
    params: list[Any] = [PRESENCE_TTL_SECONDS, device_id, tenant_id]
    if user_sub is not None:
        sql += " AND user_sub = ?"
        params.append(user_sub)
    record = _row(store._fetchone(connection, sql, tuple(params)))
    if not record:
        raise DeviceRegistryError("Không tìm thấy máy.", reason="not_found")
    return record


#: The values ``edge_devices.status`` can hold — the same set the contract
#: publishes as ``DeviceStatus``. Listed here because the read path filters on
#: it and an unknown value must be refused rather than returning an empty page
#: that reads as "this person has no machines".
STATUS_VALUES: tuple[str, ...] = ("pending", "active", "revoked", "expired")


def list_devices(
    store: Any, connection: Any, *, tenant_id: str, user_sub: str | None = None,
    include_revoked: bool = False, status: str | None = None,
    limit: int = 100, cursor: str | None = None,
) -> list[dict]:
    """The machines in scope, newest first.

    `user_sub=None` is the tenant-wide view and the HTTP layer only passes it for
    a caller holding `devices.manage`; the default is one person's own roster.

    `status` is the contract's `DeviceStatus` filter and is exact: asking for
    `revoked` returns revoked machines, so it overrides the default exclusion
    rather than silently intersecting with it (`?status=revoked` returning
    nothing would be the worst of both answers).

    `cursor` is the `created_at` of the last row of the previous page (keyset,
    not an offset): rows strictly older than it are returned. An unparseable
    cursor is refused rather than ignored — silently returning page 1 when a
    client asked for page 2 is how a list surface loses rows.
    """
    sql = f"SELECT {_READ_COLUMNS} FROM edge_devices WHERE tenant_id = ?"
    params: list[Any] = [PRESENCE_TTL_SECONDS, tenant_id]
    if user_sub is not None:
        sql += " AND user_sub = ?"
        params.append(user_sub)
    if status is not None:
        if status not in STATUS_VALUES:
            raise DeviceRegistryError(
                f"Trạng thái máy không hợp lệ: {status!r}. "
                f"Chỉ nhận: {list(STATUS_VALUES)}.")
        sql += " AND status = ?"
        params.append(status)
    elif not include_revoked:
        sql += " AND status <> 'revoked'"
    if cursor:
        from datetime import datetime

        try:
            after = datetime.fromisoformat(str(cursor))
        except ValueError as exc:
            raise DeviceRegistryError(
                "Con trỏ phân trang không hợp lệ.") from exc
        sql += " AND created_at < ?"
        params.append(after)
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(max(1, min(int(limit), 500)))
    return [dict(r) for r in store._fetchall(connection, sql, tuple(params))]


def active_devices_for(
    store: Any, connection: Any, *, tenant_id: str, user_sub: str,
    online_only: bool = True,
) -> list[dict]:
    """The machines that may run work for this person, freshest heartbeat first.

    This is the BYOT lookup: `user_sub` comes from `runs.initiator`, never from a
    step's inputs, so a workflow definition cannot name somebody else's laptop.
    """
    sql = (f"SELECT {_READ_COLUMNS} FROM edge_devices "
           "WHERE tenant_id = ? AND user_sub = ? AND status = 'active'")
    params: list[Any] = [PRESENCE_TTL_SECONDS, tenant_id, user_sub]
    if online_only:
        sql += " AND last_seen_at IS NOT NULL AND last_seen_at > NOW() - make_interval(secs => ?)"
        params.append(PRESENCE_TTL_SECONDS)
    sql += " ORDER BY last_seen_at DESC NULLS LAST"
    return [dict(r) for r in store._fetchall(connection, sql, tuple(params))]


def device_auth_material(store: Any, connection: Any, *, device_id: str) -> dict:
    """`{device_id, tenant_id, user_sub, pubkey_ed25519, pubkey_fp,
    credential_kid, status, capabilities}`.

    The gateway's authentication read, and the ONLY read that returns key
    material. Not tenant-scoped on purpose: the gateway has a device id from the
    connecting machine and no tenant yet — the row is what tells it which tenant
    and which person this socket belongs to.

    `credential_kid` is the `jti` of the device credential currently in force.
    The gateway refuses a credential whose `jti` differs, which is what makes
    re-enrolment and revocation take effect immediately rather than at the
    credential's own expiry — and it is the value an `EdgeFrameRevoke` names so
    the machine knows which sealed secrets to wipe (ADR-0066 §5).
    """
    if not is_device_id(device_id):
        raise DeviceRegistryError("Mã máy không hợp lệ.", reason="not_found")
    record = _row(store._fetchone(
        connection,
        "SELECT device_id, tenant_id, user_sub, pubkey_ed25519, pubkey_fp, "
        "credential_kid, status, capabilities FROM edge_devices "
        "WHERE device_id = ?",
        (device_id,),
    ))
    if not record:
        raise DeviceRegistryError("Không tìm thấy máy.", reason="not_found")
    return record


__all__ = [
    "PRESENCE_TTL_SECONDS",
    "STATUS_VALUES",
    "DeviceRegistryError",
    "active_devices_for",
    "device_auth_material",
    "get_device",
    "list_devices",
]
