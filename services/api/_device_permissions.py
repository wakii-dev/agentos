"""The ``devices.*`` permission catalog (spec ``v3-device-execution`` O-1/O-6).

Declared here as data; **registered** by `services/api/permissions.py`, which
stays the single registry of permission → default roles. Same shape as the
siblings `_workforce_permissions` / `_skill_permissions` /
`_lifecycle_permissions`, and for the same reason: an earlier version of one of
those spliced rows into `permissions.PERMISSIONS` at import time, which made two
callers see a different registry depending on import order. Data in, registration
owned by the registry, no import-time mutation.

Two keys, because there are exactly two postures (ADR-0066 §2, B 2026-10-14 §7):

* ``devices.link`` — link / list / revoke **your own** machine. Open to any
  authenticated role: pairing the laptop you are already signed in on is
  self-service, not a finance capability. The real boundary is ownership, which
  the handler enforces by scoping every query to the caller's ``user_sub``.
* ``devices.manage`` — see or revoke **someone else's** machine, and the
  tenant-wide roster. **IT only**, so the default is `platform.admin` alone and
  the row is admin-class (`admin_floor=True`): an admin can never be removed from
  the only permission that can retire a lost laptop belonging to someone else.

Note that `screen` and `desktop_action` are *not* gated here. B's decision is that
a person approves those on their own machine; they are capabilities on the
`edge_devices` row (see `services/runtime/devices/capabilities.py`), still audited
and still capped by the tenant policy pack. Routing them through an IT permission
would contradict that decision.
"""
from __future__ import annotations

from dataclasses import dataclass

#: IT-only default for the manage row.
MANAGE_DEFAULT_ROLES: tuple[str, ...] = ("platform.admin",)

DEVICES_LINK = "devices.link"
DEVICES_MANAGE = "devices.manage"


@dataclass(frozen=True)
class DevicePermissionSpec:
    """One declared permission: key, label, and how it resolves by default."""

    key: str
    label: str
    open_to_all: bool = False
    admin_floor: bool = False
    roles: tuple[str, ...] = ()


DEVICE_PERMISSION_SPECS: tuple[DevicePermissionSpec, ...] = (
    DevicePermissionSpec(
        DEVICES_LINK,
        "Liên kết và thu hồi máy của chính mình",
        open_to_all=True,
    ),
    DevicePermissionSpec(
        DEVICES_MANAGE,
        "Xem và thu hồi máy của người khác trong đơn vị (IT)",
        admin_floor=True,
        roles=MANAGE_DEFAULT_ROLES,
    ),
)

DEVICE_PERMISSIONS: dict[str, DevicePermissionSpec] = {
    spec.key: spec for spec in DEVICE_PERMISSION_SPECS
}

#: Every key this domain declares — the roster a conformance test iterates.
DEVICE_PERMISSION_KEYS: tuple[str, ...] = tuple(
    spec.key for spec in DEVICE_PERMISSION_SPECS
)


def device_permissions(permission_cls, all_roles: tuple[str, ...]) -> tuple:
    """Build the registry entries for ``permissions.py`` (handoff IR-D1).

    ``permission_cls`` is that module's ``Permission`` dataclass and
    ``all_roles`` its ``_ALL_ROLES`` snapshot — injected rather than imported so
    this module stays import-safe (no cycle with
    ``permissions`` → ``auth`` → ``require_permission``).
    """
    return tuple(
        permission_cls(
            spec.key,
            all_roles if spec.open_to_all else spec.roles,
            spec.label,
            admin_floor=spec.admin_floor,
            open_to_all=spec.open_to_all,
        )
        for spec in DEVICE_PERMISSION_SPECS
    )


def default_roles_for(key: str, all_roles: tuple[str, ...]) -> tuple[str, ...]:
    """The role set a key resolves to by default (open-to-all → every valid role)."""
    spec = DEVICE_PERMISSIONS[key]
    return tuple(all_roles) if spec.open_to_all else spec.roles


__all__ = [
    "DEVICES_LINK",
    "DEVICES_MANAGE",
    "DEVICE_PERMISSIONS",
    "DEVICE_PERMISSION_KEYS",
    "DEVICE_PERMISSION_SPECS",
    "DevicePermissionSpec",
    "default_roles_for",
    "device_permissions",
]
