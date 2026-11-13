"""Pairing: the 10-minute, single-use bootstrap token (ADR-0066 §3).

Harness component (rules §0): **Governance** (who may link a machine) +
**Security** (the token is a bearer secret and is stored hashed).

The shape, and why it is two steps
----------------------------------
A machine cannot present a user token before a person has signed in on it, so
linking is a two-step exchange, re-written clean-room from OpenClaw's pairing:

1. ``POST /devices/pairings`` — the signed-in person asks for a pairing. The
   server mints a **bootstrap token**, stores only its ``sha256``, and returns a
   ``rai-cowork://pair?code=…`` deep link. The plaintext exists in that link and
   nowhere else, so reading the database cannot replay a pairing.
2. ``POST /devices/enroll`` — the machine redeems the token together with its
   **public** key and a signature proving it holds the private half. The token is
   consumed in the same transaction that creates the device row.

Three properties that are the whole point
-----------------------------------------
* **Single use.** :func:`consume` flips ``issued`` → ``consumed`` with the status
  in the ``WHERE`` clause, so two machines racing on one token produce exactly
  one device (ADR-0066 test list: "bootstrap token dùng 2 lần ⇒ từ chối").
* **Short-lived.** ``expires_at`` is checked in SQL, not in Python, so a clock a
  caller controls cannot extend it.
* **Bound to the person who asked.** The pairing carries ``user_sub``; enrolment
  additionally runs under that person's Keycloak token and the two must match.
  A leaked deep link is therefore not enough to attach a machine to somebody
  else's identity.

A token is NOT a credential (ADR-0066 §3: "token bootstrap ≠ credential máy").
It redeems into one, once, and can grant no more than the capabilities the
person requested when they asked for it.
"""
from __future__ import annotations

import logging
from typing import Any

from . import config as device_config
from .capabilities import DeviceCapabilityError, normalise_capabilities
from .ids import (
    PAIRING_ID_RE, mint_pairing_id, mint_pairing_token, token_fingerprint,
)

logger = logging.getLogger("agentos.runtime.devices.pairings")

#: Most still-redeemable (``issued`` and not yet expired) pairings one person may
#: hold in one tenant at a time (TD-0526). Linking a machine needs one; a few
#: more covers re-clicking "link" or setting up two laptops side by side inside
#: one TTL window. Above that it is a script or a stuck client minting bearer
#: tokens, and each one is a live 10-minute way in — so the request is refused
#: (``conflict`` → 409), never silently granted. Expired or consumed pairings do
#: not count, so the cap clears itself within one TTL. A constant, not config:
#: nobody has a reason to tune it per deployment (rules §13.1.6).
MAX_OPEN_PAIRINGS_PER_USER = 5

#: Columns every read returns, with the derived "is it still redeemable?" flag
#: computed in SQL (`NOW()` is the database's clock, not the caller's).
_READ_COLUMNS = (
    "pairing_id, tenant_id, user_sub, display_name, requested_caps, status, "
    "expires_at, consumed_at, device_id, created_at, "
    "(status = 'issued' AND expires_at > NOW()) AS redeemable"
)


class DevicePairingError(RuntimeError):
    """A refused pairing operation.

    ``reason`` is a bounded category the HTTP layer maps to a status code:
    ``invalid`` → 400, ``not_found`` → 404, ``conflict`` → 409,
    ``forbidden`` → 403.
    """

    def __init__(self, message: str, *, reason: str = "invalid") -> None:
        self.reason = reason
        super().__init__(message)


def _row(record: Any) -> dict:
    return dict(record) if record is not None else {}


def issue(
    store: Any,
    connection: Any,
    *,
    tenant_id: str,
    user_sub: str,
    display_name: str,
    requested_caps: object = None,
) -> dict:
    """Mint a pairing. Returns the row **plus** ``token`` and ``deep_link``.

    ``token`` is the only time the plaintext is available; the caller puts it in
    the response and then forgets it. It is deliberately NOT part of
    :func:`get` — a later read of this pairing cannot recover it.

    Capabilities are normalised here so the pairing records exactly what will be
    approved. Widening later is a new request, never a silent escalation
    (ADR-0066 §3).
    """
    if not tenant_id:
        raise DevicePairingError("Không xác định được đơn vị (tenant).")
    if not user_sub:
        raise DevicePairingError("Không xác định được người dùng.")
    name = (display_name or "").strip()[:128]
    if not name:
        raise DevicePairingError(
            "Hãy đặt tên cho máy này để nhận ra nó trong danh sách.")
    try:
        caps = normalise_capabilities(requested_caps)
    except DeviceCapabilityError as exc:
        raise DevicePairingError(str(exc)) from exc

    open_row = _row(store._fetchone(
        connection,
        "SELECT COUNT(*) AS n FROM edge_pairings "
        "WHERE tenant_id = ? AND user_sub = ? "
        "AND status = 'issued' AND expires_at > NOW()",
        (tenant_id, user_sub),
    ))
    if int(open_row.get("n") or 0) >= MAX_OPEN_PAIRINGS_PER_USER:
        raise DevicePairingError(
            f"Đang có {MAX_OPEN_PAIRINGS_PER_USER} mã liên kết chưa dùng. "
            "Hãy dùng một mã đã tạo hoặc đợi chúng hết hạn rồi thử lại.",
            reason="conflict")

    token = mint_pairing_token()
    pairing_id = mint_pairing_id()
    ttl_minutes = device_config.pairing_ttl_minutes()
    store._exec(
        connection,
        "INSERT INTO edge_pairings "
        "(pairing_id, tenant_id, user_sub, display_name, token_hash, "
        " requested_caps, status, expires_at) "
        "VALUES (?,?,?,?,?,?, 'issued', NOW() + make_interval(mins => ?))",
        (pairing_id, tenant_id, user_sub, name, token_fingerprint(token),
         store._json(list(caps)), ttl_minutes),
    )
    record = get(store, connection, pairing_id=pairing_id, tenant_id=tenant_id)
    logger.info("device pairing issued id=%s tenant=%s ttl_min=%s caps=%s",
                pairing_id, tenant_id, ttl_minutes, list(caps))
    return {**record, "token": token, "deep_link": device_config.deep_link(token)}


def get(
    store: Any, connection: Any, *, pairing_id: str, tenant_id: str,
    user_sub: str | None = None,
) -> dict:
    """One pairing, scoped. Never returns ``token_hash``."""
    if not PAIRING_ID_RE.match(pairing_id or ""):
        raise DevicePairingError("Mã liên kết không hợp lệ.", reason="not_found")
    sql = (f"SELECT {_READ_COLUMNS} FROM edge_pairings "
           "WHERE pairing_id = ? AND tenant_id = ?")
    params: list[Any] = [pairing_id, tenant_id]
    if user_sub is not None:
        sql += " AND user_sub = ?"
        params.append(user_sub)
    record = _row(store._fetchone(connection, sql, tuple(params)))
    if not record:
        raise DevicePairingError("Không tìm thấy mã liên kết.", reason="not_found")
    return record


def consume(
    store: Any,
    connection: Any,
    *,
    token: str,
    tenant_id: str,
    user_sub: str,
) -> dict:
    """Redeem a token, once. Returns the pairing row that was consumed.

    The whole decision is one ``UPDATE … WHERE status = 'issued' AND expires_at >
    NOW()`` that returns the row it changed: whether the token is unknown,
    already used, expired, or someone else's is then read from the *unchanged*
    row rather than from a separate read-then-write that two machines could race
    through together.

    ``device_id`` is attached afterwards by :func:`attach_device`, inside the
    same transaction as the enrolment — so a consumed pairing always names the
    machine it produced, and a rolled-back enrolment also rolls back the
    consumption.
    """
    if not isinstance(token, str) or not token.strip():
        raise DevicePairingError("Thiếu mã liên kết (pairing token).",
                                 reason="not_found")
    fingerprint = token_fingerprint(token.strip())
    updated = _row(store._fetchone(
        connection,
        "UPDATE edge_pairings SET status = 'consumed', consumed_at = NOW() "
        "WHERE token_hash = ? AND tenant_id = ? AND user_sub = ? "
        "  AND status = 'issued' AND expires_at > NOW() "
        f"RETURNING {_READ_COLUMNS}",
        (fingerprint, tenant_id, user_sub),
    ))
    if updated:
        logger.info("device pairing consumed id=%s", updated["pairing_id"])
        return updated

    # Nothing changed. Say WHY, from the stored row — but never reveal that a
    # token belongs to a different person: for the caller that is simply an
    # unusable token, exactly like one that never existed.
    existing = _row(store._fetchone(
        connection,
        "SELECT pairing_id, tenant_id, user_sub, status, "
        "(expires_at <= NOW()) AS expired FROM edge_pairings "
        "WHERE token_hash = ?",
        (fingerprint,),
    ))
    if not existing or existing.get("tenant_id") != tenant_id \
            or existing.get("user_sub") != user_sub:
        raise DevicePairingError(
            "Mã liên kết không dùng được. Hãy tạo lại từ Portal.",
            reason="not_found")
    if existing.get("status") == "consumed":
        raise DevicePairingError(
            "Mã liên kết này đã được dùng. Hãy tạo mã mới để liên kết máy khác.",
            reason="conflict")
    if existing.get("expired"):
        raise DevicePairingError(
            f"Mã liên kết đã hết hạn (hiệu lực {device_config.pairing_ttl_minutes()} "
            "phút). Hãy tạo lại từ Portal.",
            reason="conflict")
    raise DevicePairingError(
        f"Mã liên kết không còn hiệu lực (trạng thái: {existing.get('status')}).",
        reason="conflict")


def attach_device(
    store: Any, connection: Any, *, pairing_id: str, device_id: str,
) -> None:
    """Record which machine a consumed pairing produced (audit lineage)."""
    store._exec(
        connection,
        "UPDATE edge_pairings SET device_id = ? WHERE pairing_id = ?",
        (device_id, pairing_id),
    )


def expire_overdue(store: Any, connection: Any, *, tenant_id: str) -> int:
    """Mark past-deadline pairings ``expired``. Returns how many.

    Cosmetic only — :func:`consume` already refuses an overdue token in SQL — but
    it keeps the roster honest for anyone reading the table, and it is the one
    place that transition is spelled.
    """
    cursor = store._exec(
        connection,
        "UPDATE edge_pairings SET status = 'expired' "
        "WHERE tenant_id = ? AND status = 'issued' AND expires_at <= NOW()",
        (tenant_id,),
    )
    return int(getattr(cursor, "rowcount", 0) or 0)


def list_open(
    store: Any, connection: Any, *, tenant_id: str, user_sub: str, limit: int = 20,
) -> list[dict]:
    """The caller's still-redeemable pairings, newest first."""
    return [dict(r) for r in store._fetchall(
        connection,
        f"SELECT {_READ_COLUMNS} FROM edge_pairings "
        "WHERE tenant_id = ? AND user_sub = ? AND status = 'issued' "
        "  AND expires_at > NOW() ORDER BY created_at DESC LIMIT ?",
        (tenant_id, user_sub, max(1, min(int(limit), 100))),
    )]


__all__ = [
    "MAX_OPEN_PAIRINGS_PER_USER",
    "DevicePairingError",
    "attach_device",
    "consume",
    "expire_overdue",
    "get",
    "issue",
    "list_open",
]
