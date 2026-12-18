"""Is the profile file (or its folder, or the token cache) private to the signed-in user?

POSIX: the mode bits, 0600 for a file and no group/other write on the folder. Windows (#3385)
has no mode bits: ``os.stat`` reports 0666 (0444 when read-only) whatever the
access list says, and ``chmod`` cannot narrow it. So the 0600/0700 rule of the profile is
checked on the access list (DACL) itself, fail-closed: a folder or file is private only when
every entry that grants access names the user, the logon session of this very process (a
process of an agent or a service adds it to every file it creates, #3389), SYSTEM or the
Administrators group (those two can read every file of the machine anyway). Anything else - another account, Users, Everyone,
no access list at all, an entry type this module does not read, an access list it cannot
read - is a refusal. Stdlib only (``ctypes`` on advapi32), no subprocess.
"""

from __future__ import annotations

import ctypes
import os
import stat
from pathlib import Path

WINDOWS = os.name == "nt"

SYSTEM_SID = "S-1-5-18"
ADMINISTRATORS_SID = "S-1-5-32-544"

ACCESS_ALLOWED_ACE_TYPE = 0x0
ACCESS_DENIED_ACE_TYPE = 0x1
INHERIT_ONLY_ACE = 0x08          # applies to children only, not to this object

# (ace_type, ace_flags, sid) as read from the access list; ``None`` = no access list at all
Ace = tuple[int, int, "str | None"]


def acl_problem(aces: list[Ace] | None, mine: set[str]) -> tuple[str | None, list[str]]:
    """Why ``aces`` is not private to ``mine`` (the user's SID and the process's logon SID),
    and the other SIDs that may open it; ``(None, [])`` when it is private. Pure: the rule."""
    if aces is None:
        return "it has no access list, so every account can open it", []
    allowed = set(mine) | {SYSTEM_SID, ADMINISTRATORS_SID}
    others: list[str] = []
    for ace_type, ace_flags, sid in aces:
        if ace_flags & INHERIT_ONLY_ACE or ace_type == ACCESS_DENIED_ACE_TYPE:
            continue
        if ace_type != ACCESS_ALLOWED_ACE_TYPE:
            return f"its access list holds an entry of type {ace_type} this check cannot read", []
        if sid not in allowed:
            others.append(sid or "?")
    others = sorted(set(others))
    if others:
        return "other accounts can open it (" + ", ".join(others) + ")", others
    return None, []


def fix_hint(path: Path, *, folder: bool, remove: list[str] = ()) -> str:
    """The icacls line: drop inherited entries, grant only the user, and remove the entries
    set on the file itself (``/grant:r`` alone leaves those)."""
    grant = "(OI)(CI)F" if folder else "F"
    drop = "".join(f" /remove *{sid}" for sid in remove if sid.startswith("S-"))
    return f'icacls "{path}" /inheritance:r /grant:r "%USERNAME%:{grant}"{drop}'


def locate(name: str, skill_dir: Path, home_dir: Path) -> tuple[Path, Path]:
    """The profile file and its token cache: first ``<skill>/.env.<name>`` with the cache
    beside it (git ignores ``.env.*``; the skill's own .gitignore too, wherever it is
    copied), else the older ``~/.config/agentos-api/<name>.env``."""
    local = skill_dir / f".env.{name}"
    if local.is_file():
        return local, skill_dir / f".env.{name}.token.json"
    return home_dir / f"{name}.env", home_dir / f"{name}.token.json"


def problem(path: Path, *, folder: bool = False) -> str | None:
    """Why ``path`` is not private, with the command that fixes it; ``None`` when it is."""
    if WINDOWS:
        why, others = private_problem(path)
        hint = fix_hint(path, folder=folder, remove=others)
        return f"is not private: {why} (run: {hint})" if why else None
    mode = stat.S_IMODE(path.stat().st_mode)
    if folder:
        return (f"has mode {mode:04o}: group or others can write to it (run: chmod 700 {path})"
                if mode & 0o022 else None)
    return (f"has mode {mode:04o}; it must be 0600 (run: chmod 600 {path})"
            if mode & 0o077 else None)


# ── reading the access list (Windows only) ───────────────────────────────────

class _Acl(ctypes.Structure):
    _fields_ = [("AclRevision", ctypes.c_ubyte), ("Sbz1", ctypes.c_ubyte),
                ("AclSize", ctypes.c_ushort), ("AceCount", ctypes.c_ushort),
                ("Sbz2", ctypes.c_ushort)]


class _AceHeader(ctypes.Structure):
    _fields_ = [("AceType", ctypes.c_ubyte), ("AceFlags", ctypes.c_ubyte),
                ("AceSize", ctypes.c_ushort)]


class _SidAndAttributes(ctypes.Structure):
    _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", ctypes.c_ulong)]


class _TokenGroups(ctypes.Structure):
    _fields_ = [("GroupCount", ctypes.c_ulong), ("Groups", _SidAndAttributes * 1)]


_SE_FILE_OBJECT = 1
_DACL_SECURITY_INFORMATION = 0x4
_PROTECTED_DACL_SECURITY_INFORMATION = 0x80000000
_TOKEN_QUERY = 0x8
_TOKEN_USER, _TOKEN_GROUPS = 1, 2
_SE_GROUP_LOGON_ID = 0xC0000000
_SDDL_REVISION_1 = 1
_SID_OFFSET = 8                   # ACE_HEADER (4) + ACCESS_MASK (4), then the SID


def _dlls():
    from ctypes import wintypes as w
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    vp = ctypes.c_void_p
    adv.GetNamedSecurityInfoW.argtypes = [w.LPCWSTR, ctypes.c_int, w.DWORD, ctypes.POINTER(vp),
                                          ctypes.POINTER(vp), ctypes.POINTER(vp),
                                          ctypes.POINTER(vp), ctypes.POINTER(vp)]
    adv.GetNamedSecurityInfoW.restype = w.DWORD
    adv.GetAce.argtypes = [vp, w.DWORD, ctypes.POINTER(vp)]
    adv.GetAce.restype = w.BOOL
    adv.ConvertSidToStringSidW.argtypes = [vp, ctypes.POINTER(w.LPWSTR)]
    adv.ConvertSidToStringSidW.restype = w.BOOL
    adv.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    adv.OpenProcessToken.restype = w.BOOL
    adv.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, vp, w.DWORD,
                                        ctypes.POINTER(w.DWORD)]
    adv.GetTokenInformation.restype = w.BOOL
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        w.LPCWSTR, w.DWORD, ctypes.POINTER(vp), ctypes.POINTER(w.DWORD)]
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = w.BOOL
    adv.GetSecurityDescriptorDacl.argtypes = [vp, ctypes.POINTER(w.BOOL), ctypes.POINTER(vp),
                                              ctypes.POINTER(w.BOOL)]
    adv.GetSecurityDescriptorDacl.restype = w.BOOL
    adv.SetNamedSecurityInfoW.argtypes = [w.LPWSTR, ctypes.c_int, w.DWORD, vp, vp, vp, vp]
    adv.SetNamedSecurityInfoW.restype = w.DWORD
    k32.GetCurrentProcess.restype = w.HANDLE
    k32.CloseHandle.argtypes = [w.HANDLE]
    k32.LocalFree.argtypes = [vp]
    k32.LocalFree.restype = vp
    return adv, k32


def _sid_text(adv, k32, psid) -> str:
    from ctypes import wintypes as w
    out = w.LPWSTR()
    if not adv.ConvertSidToStringSidW(psid, ctypes.byref(out)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return out.value or ""
    finally:
        k32.LocalFree(ctypes.cast(out, ctypes.c_void_p))


def _token_info(adv, k32, token, cls: int):
    from ctypes import wintypes as w
    need = w.DWORD()
    adv.GetTokenInformation(token, cls, None, 0, ctypes.byref(need))
    buf = ctypes.create_string_buffer(need.value)
    if not adv.GetTokenInformation(token, cls, buf, need, ctypes.byref(need)):
        raise ctypes.WinError(ctypes.get_last_error())
    return buf


def own_sids() -> tuple[str, set[str]]:
    """The user's SID, and every SID that is this process's own: the user and the logon
    session(s) of its token."""
    from ctypes import wintypes as w
    adv, k32 = _dlls()
    token = w.HANDLE()
    if not adv.OpenProcessToken(k32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        buf = _token_info(adv, k32, token, _TOKEN_USER)
        user = _sid_text(adv, k32, ctypes.c_void_p.from_buffer(buf).value)  # User.Sid first
        buf = _token_info(adv, k32, token, _TOKEN_GROUPS)
        count = _TokenGroups.from_buffer(buf).GroupCount
        groups = (_SidAndAttributes * count).from_buffer(buf, _TokenGroups.Groups.offset)
        logon = {_sid_text(adv, k32, g.Sid) for g in groups
                 if g.Attributes & _SE_GROUP_LOGON_ID == _SE_GROUP_LOGON_ID}
        return user, {user, *logon}
    finally:
        k32.CloseHandle(token)


def restrict(path: Path) -> None:
    """Windows: give a file this client just created an explicit, protected access list
    (the user, SYSTEM, Administrators) instead of the process's default one. No-op elsewhere
    (there the file is born 0600)."""
    if not WINDOWS:
        return
    from ctypes import wintypes as w
    adv, k32 = _dlls()
    user, _ = own_sids()
    sd, dacl = ctypes.c_void_p(), ctypes.c_void_p()
    sddl = f"D:P(A;;FA;;;{user})(A;;FA;;;SY)(A;;FA;;;BA)"
    if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl, _SDDL_REVISION_1, ctypes.byref(sd), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        present, defaulted = w.BOOL(), w.BOOL()
        if not adv.GetSecurityDescriptorDacl(sd, ctypes.byref(present), ctypes.byref(dacl),
                                             ctypes.byref(defaulted)):
            raise ctypes.WinError(ctypes.get_last_error())
        err = adv.SetNamedSecurityInfoW(
            str(path), _SE_FILE_OBJECT,
            _DACL_SECURITY_INFORMATION | _PROTECTED_DACL_SECURITY_INFORMATION,
            None, None, dacl, None)
        if err:
            raise ctypes.WinError(err)
    finally:
        k32.LocalFree(sd)


def read_aces(path: Path) -> list[Ace] | None:
    adv, k32 = _dlls()
    dacl, sd = ctypes.c_void_p(), ctypes.c_void_p()
    err = adv.GetNamedSecurityInfoW(str(path), _SE_FILE_OBJECT, _DACL_SECURITY_INFORMATION,
                                    None, None, ctypes.byref(dacl), None, ctypes.byref(sd))
    if err:
        raise ctypes.WinError(err)
    try:
        if not dacl.value:
            return None
        aces: list[Ace] = []
        for i in range(_Acl.from_address(dacl.value).AceCount):
            pace = ctypes.c_void_p()
            if not adv.GetAce(dacl, i, ctypes.byref(pace)):
                raise ctypes.WinError(ctypes.get_last_error())
            head = _AceHeader.from_address(pace.value)
            sid = None
            if head.AceType in (ACCESS_ALLOWED_ACE_TYPE, ACCESS_DENIED_ACE_TYPE):
                sid = _sid_text(adv, k32, ctypes.c_void_p(pace.value + _SID_OFFSET))
            aces.append((head.AceType, head.AceFlags, sid))
        return aces
    finally:
        k32.LocalFree(sd)


def private_problem(path: Path) -> tuple[str | None, list[str]]:
    """Why ``path`` is not private to the signed-in Windows user, and the other SIDs; ``(None,
    [])`` when it is. An access list that cannot be read is a problem too (fail-closed)."""
    if os.name != "nt":
        raise RuntimeError("private_file.private_problem is for Windows only")
    try:
        return acl_problem(read_aces(path), own_sids()[1])
    except OSError as exc:
        return f"its access list cannot be read ({exc})", []
