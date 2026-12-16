"""What a linked machine is allowed to do — one closed vocabulary.

A *capability* is what the machine was approved for; a *job kind* is what a step
asks it to do. They are deliberately different vocabularies (said out loud in
`edge-job.schema.json`: "this is a different vocabulary from a device
*capability*"), so this module also owns the one mapping between them —
`required_capability`. Without that mapping the check would be spelled once in
the activity and again in the gateway and again on the machine, and the three
copies would drift.

Closed set, fail-loud
---------------------
An unknown capability string is an **error**, not an ignored entry. ADR-0066 §3
is explicit that widening a machine's surface must be a new, visible request and
never a silent escalation; the cheapest way to honour that is to refuse to store
a word the server does not understand. `normalise_capabilities` therefore
rejects, de-duplicates and sorts — so the stored array is canonical and two
enrolments of the same machine compare equal.

Who approves what (ADR-0066 §2, B 2026-10-14)
---------------------------------------------
`screen` and `desktop_action` are **the user's own decision on their own
machine**: they are in `USER_APPROVABLE` and need no IT involvement, but they are
still audited and still capped by the tenant policy pack. Managing *someone
else's* machine is the `devices.manage` permission instead, which is an IT role
and lives in the HTTP layer, not here.
"""
from __future__ import annotations

#: Every capability the platform knows. Dotted names for the filesystem pair
#: mirror the DDL comment on `edge_devices.capabilities`
#: (`["replay_web","file.read",…]`) — that column is the one in production use,
#: so its spelling is the one that is canonical.
CAPABILITY_REPLAY_WEB = "replay_web"
CAPABILITY_RECORD_WEB = "record_web"
CAPABILITY_FILE_READ = "file.read"
CAPABILITY_FILE_WRITE = "file.write"
#: Send a file of a granted folder to a host the signed pack names (ADR-0113). Its own
#: word: being allowed to READ a folder never meant its content may leave the company.
CAPABILITY_FILE_UPLOAD = "file.upload"
CAPABILITY_SCREEN = "screen"
CAPABILITY_DESKTOP_ACTION = "desktop_action"

CAPABILITY_VALUES: tuple[str, ...] = (
    CAPABILITY_REPLAY_WEB,
    CAPABILITY_RECORD_WEB,
    CAPABILITY_FILE_READ,
    CAPABILITY_FILE_WRITE,
    CAPABILITY_FILE_UPLOAD,
    CAPABILITY_SCREEN,
    CAPABILITY_DESKTOP_ACTION,
)

#: Capabilities a person may approve for their own machine without IT.
USER_APPROVABLE: frozenset[str] = frozenset(CAPABILITY_VALUES)

#: Granted when a machine enrols without naming anything: the two browser
#: capabilities BYOT exists for. Filesystem, screen and desktop automation are
#: **not** here — they are side effects a person opts into explicitly.
#:
#: Sorted, like every other stored grant: `normalise_capabilities` canonicalises
#: an explicit list, so the default has to come out of the same mould or "the
#: stored array is canonical" would hold for one enrolment path and not the other.
DEFAULT_CAPABILITIES: tuple[str, ...] = tuple(sorted((
    CAPABILITY_REPLAY_WEB,
    CAPABILITY_RECORD_WEB,
)))

#: Job kind (`edge-job.schema.json#/$defs/EdgeJobKind`) → the capability the
#: machine must hold. Complete by construction: `jobs.py` asserts that every
#: kind in the contract vocabulary has an entry here, so adding a kind without
#: deciding what it is allowed to do fails the test suite.
_KIND_TO_CAPABILITY: dict[str, str] = {
    "replay_web": CAPABILITY_REPLAY_WEB,
    "record_web": CAPABILITY_RECORD_WEB,
    "file_read": CAPABILITY_FILE_READ,
    "file_write": CAPABILITY_FILE_WRITE,
    "desktop_action": CAPABILITY_DESKTOP_ACTION,
    # Spec teach-recorded-workflow-e2e: the three run-less browser kinds open the
    # person's browser exactly like a replay does (a test replay, a login check, the
    # sign-in page), so they need the same grant — no new capability to approve.
    "replay_test": CAPABILITY_REPLAY_WEB,
    "session_probe": CAPABILITY_REPLAY_WEB,
    "open_login": CAPABILITY_REPLAY_WEB,
    # Spec cowork-folder-transfer: names and sizes need no more than reading; moving a
    # sent file inside the same folder is a write; sending it out is its own grant.
    "file_list": CAPABILITY_FILE_READ,
    "file_upload": CAPABILITY_FILE_UPLOAD,
    "file_move": CAPABILITY_FILE_WRITE,
}


class DeviceCapabilityError(ValueError):
    """A capability the server does not know, or one the machine lacks."""


def normalise_capabilities(requested: object) -> tuple[str, ...]:
    """Validate, de-duplicate and sort a requested capability list.

    `None` / an empty list means "the defaults" rather than "nothing", because a
    machine that enrols with no capabilities at all could not run the browser
    work it was linked for — an empty grant would read as a mysterious policy
    denial later instead of a decision anybody made.

    Raises `DeviceCapabilityError` on a non-list, a non-string member, or a word
    outside `CAPABILITY_VALUES`.
    """
    if requested is None:
        return DEFAULT_CAPABILITIES
    if not isinstance(requested, (list, tuple)):
        raise DeviceCapabilityError(
            "Danh sách quyền của máy phải là một mảng chuỗi.")
    if len(requested) == 0:
        return DEFAULT_CAPABILITIES

    unknown: list[str] = []
    accepted: set[str] = set()
    for item in requested:
        if not isinstance(item, str):
            raise DeviceCapabilityError(
                "Danh sách quyền của máy phải là một mảng chuỗi.")
        name = item.strip()
        if name in CAPABILITY_VALUES:
            accepted.add(name)
        else:
            unknown.append(name)
    if unknown:
        raise DeviceCapabilityError(
            f"Quyền không hợp lệ: {sorted(unknown)}. "
            f"Chỉ nhận: {list(CAPABILITY_VALUES)}.")
    return tuple(sorted(accepted))


def required_capability(kind: str) -> str:
    """The capability a job of this kind needs. Unknown kind → fail loud."""
    try:
        return _KIND_TO_CAPABILITY[kind]
    except KeyError as exc:
        raise DeviceCapabilityError(
            f"Loại việc không hợp lệ: {kind!r}. "
            f"Chỉ nhận: {sorted(_KIND_TO_CAPABILITY)}.") from exc


def permits(granted: object, kind: str) -> bool:
    """Does this machine's granted set allow a job of `kind`?

    A malformed stored value (not a list) is treated as "no" — a corrupt grant
    denies rather than opening everything.
    """
    needed = required_capability(kind)
    if not isinstance(granted, (list, tuple)):
        return False
    return needed in {item for item in granted if isinstance(item, str)}


__all__ = [
    "CAPABILITY_DESKTOP_ACTION",
    "CAPABILITY_FILE_READ",
    "CAPABILITY_FILE_UPLOAD",
    "CAPABILITY_FILE_WRITE",
    "CAPABILITY_RECORD_WEB",
    "CAPABILITY_REPLAY_WEB",
    "CAPABILITY_SCREEN",
    "CAPABILITY_VALUES",
    "DEFAULT_CAPABILITIES",
    "DeviceCapabilityError",
    "USER_APPROVABLE",
    "normalise_capabilities",
    "permits",
    "required_capability",
]
