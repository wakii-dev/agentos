"""What a machine's INSTALLED Cowork build understands — and what that unlocks (spec
``cowork-folder-transfer`` D-5, D-13; ADR-0113).

A *capability* is what a person approved; a *feature* is what the build can parse and run.
They must stay apart: the pack and job contracts refuse unknown members, so one field an
old host does not know (``allowlist.upload_hosts``) makes it refuse the whole pack — and
then deny every job. The host therefore announces its features after it attaches, and the
server sends the new field and the new job kinds only to a machine that announced them.
A machine that never announced gets exactly the pack it got before this module existed.

``upload_hosts`` — the hosts a file may be sent to without asking per file — is declared by
the tenant's administrator (``tenant_config``) and reaches a machine only inside its signed
pack, through :func:`with_upload_hosts`, the one place that decides who gets it.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from .capabilities import CAPABILITY_FILE_UPLOAD, DeviceCapabilityError, permits

logger = logging.getLogger("agentos.runtime.devices.features")

#: The host can list a folder, send its files and move the sent ones.
FEATURE_FOLDER_TRANSFER = "folder_transfer"
FEATURE_VALUES: tuple[str, ...] = (FEATURE_FOLDER_TRANSFER,)

#: Job kinds a host runs only since that feature: never leased to a machine without it.
FOLDER_KINDS: frozenset[str] = frozenset({"file_list", "file_upload", "file_move"})

#: ``tenant_config`` key: a JSON array of exact hosts.
TENANT_KEY_UPLOAD_HOSTS = "devices.upload_hosts"
MAX_UPLOAD_HOSTS = 20
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"^{_LABEL}(?:\.{_LABEL})+(?::([0-9]{{1,5}}))?$")


class DeviceFeatureError(ValueError):
    """A declaration the server refuses (bad host, too many)."""


def known_features(announced: object) -> list[str]:
    """The announced features this server knows, sorted. A newer host may name more: those
    are dropped, not refused — it must still be able to attach to an older server."""
    if not isinstance(announced, (list, tuple)):
        return []
    return sorted({f for f in announced if isinstance(f, str)} & set(FEATURE_VALUES))


def may_run(device: dict, kind: str) -> bool:
    """May this machine be handed a job of ``kind``: approved for it AND able to run it."""
    try:
        allowed = permits(device.get("capabilities"), kind)
    except DeviceCapabilityError:  # a kind this build does not know
        return False
    return allowed and (kind not in FOLDER_KINDS
                        or FEATURE_FOLDER_TRANSFER in known_features(device.get("features")))


def announce(store: Any, connection: Any, *, device_id: str, features: object) -> bool:
    """Record what the machine's build understands. True when that changed (its pack must
    then be re-signed). The caller has already checked the machine belongs to the caller."""
    wanted = known_features(features)
    row = store._fetchone(
        connection, "SELECT features FROM edge_devices WHERE device_id = ? FOR UPDATE",
        (device_id,))
    if row is None or known_features(dict(row)["features"]) == wanted:
        return False
    store._exec(
        connection,
        "UPDATE edge_devices SET features = ?, updated_at = NOW() WHERE device_id = ?",
        (store._json(wanted), device_id))
    logger.info("device features device=%s features=%s", device_id, wanted)
    return True


def clean_upload_hosts(raw: object) -> list[str]:
    """Validate an administrator's list: exact DNS hosts, optional port. No scheme, path,
    wildcard, bare name or IP literal — the list is the only thing standing between a file
    and the network, so a value that needs interpreting is refused, never repaired."""
    if not isinstance(raw, (list, tuple)):
        raise DeviceFeatureError("Danh sách máy chủ nhận file phải là một mảng chuỗi.")
    hosts: set[str] = set()
    for item in raw:
        host = item.strip().lower() if isinstance(item, str) else ""
        match = _HOST.match(host) if len(host) <= 253 else None
        numeric = bool(match) and host.split(":", 1)[0].rsplit(".", 1)[-1].isdigit()
        port = int(match.group(1)) if match and match.group(1) else 443
        if not match or numeric or not 1 <= port <= 65535:
            raise DeviceFeatureError(
                f"Máy chủ nhận file không hợp lệ: {item!r}. Chỉ nhận tên miền đầy đủ, "
                "không kèm https:// hay đường dẫn.")
        hosts.add(host.removesuffix(":443"))
    if len(hosts) > MAX_UPLOAD_HOSTS:
        raise DeviceFeatureError(f"Tối đa {MAX_UPLOAD_HOSTS} máy chủ nhận file.")
    return sorted(hosts)


def upload_hosts(store: Any, tenant_id: str) -> list[str]:
    """The tenant's declared hosts. An unreadable value is ``[]`` — every upload is then
    refused with ``upload_host_miss``, which an administrator can see and fix."""
    from ..tenant_config_store import get_value

    raw = get_value(store, tenant_id, TENANT_KEY_UPLOAD_HOSTS)
    if not raw:
        return []
    try:
        return clean_upload_hosts(json.loads(raw))
    except (ValueError, DeviceFeatureError) as exc:
        logger.warning("tenant %s: %s is unreadable, no upload host in force: %s",
                       tenant_id, TENANT_KEY_UPLOAD_HOSTS, exc)
        return []


def set_upload_hosts(store: Any, tenant_id: str, raw: object) -> list[str]:
    """Validate and store the list. The caller re-signs the packs it affects."""
    from ..tenant_config_store import set_value

    hosts = clean_upload_hosts(raw)
    set_value(store, tenant_id, TENANT_KEY_UPLOAD_HOSTS, json.dumps(hosts))
    return hosts


def with_upload_hosts(store: Any, connection: Any, pack: dict) -> dict:
    """``pack`` plus ``allowlist.upload_hosts`` when its scope is ONE machine that announced
    the feature, was approved for ``file.upload``, and whose tenant declared a host.
    Anything else returns ``pack`` itself, untouched."""
    device_id = (pack.get("scope") or {}).get("device_id")
    if not device_id:
        return pack
    row = store._fetchone(
        connection, "SELECT features, capabilities FROM edge_devices WHERE device_id = ?",
        (device_id,))
    device = dict(row) if row is not None else {}
    if (FEATURE_FOLDER_TRANSFER not in known_features(device.get("features"))
            or CAPABILITY_FILE_UPLOAD not in (device.get("capabilities") or [])):
        return pack
    hosts = upload_hosts(store, pack["tenant_id"])
    if not hosts:
        return pack
    return {**pack, "allowlist": {**pack["allowlist"], "upload_hosts": hosts}}


__all__ = [
    "DeviceFeatureError", "FEATURE_FOLDER_TRANSFER", "FEATURE_VALUES", "FOLDER_KINDS",
    "MAX_UPLOAD_HOSTS", "TENANT_KEY_UPLOAD_HOSTS", "announce", "clean_upload_hosts",
    "known_features", "may_run", "set_upload_hosts", "upload_hosts", "with_upload_hosts",
]
