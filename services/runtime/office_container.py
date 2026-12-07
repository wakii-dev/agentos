"""Office file containers — which wrapper a file is, read from its structure only.

Spec file-password-check (T-1). Harness: **Validation** (a deterministic structural check,
fail loud on a malformed container) · **Security** (nothing is decrypted, decompressed or
read from a cell; only member / directory-entry NAMES are looked at, and they are never
logged). ONE place for the two callers: the ``file_protection`` op and the file ingest door
``tools/mcp_file_ingest.py`` (G5 DRY). Stdlib only.

* **zip** (``PK\\x03\\x04``) — an OOXML file (xlsx/docx…) is a zip with
  ``[Content_Types].xml``; :func:`zip_member_names` lists the members (the central directory,
  no member is decompressed).
* **CFB** (``D0 CF 11 E0 A1 B1 1A E1``, [MS-CFB] Compound File Binary Format) — a legacy
  ``.xls``/``.doc``, or an OOXML file Office encrypted with a password: [MS-OFFCRYPTO] wraps
  the encrypted package into a CFB with the streams ``EncryptionInfo`` + ``EncryptedPackage``
  (:func:`is_encrypted_ooxml`). :func:`cfb_entries` reads the header (512 bytes) → the FAT
  (header DIFAT + the DIFAT chain) → the directory sector chain → the UTF-16LE entry names.
  Every chain is bounded: a sector outside the file, a sector seen twice (a loop), more than
  :data:`MAX_DIR_ENTRIES` entries ⇒ :class:`ContainerError`, never a hang.
"""
from __future__ import annotations

import io
import struct
import zipfile

ZIP_MAGIC = b"PK\x03\x04"
CFB_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")
ENCRYPTED_PACKAGE = "EncryptedPackage"
ENCRYPTION_INFO = "EncryptionInfo"
#: Directory entries read at most (an encrypted OOXML file has fewer than 20).
MAX_DIR_ENTRIES = 4096
#: Zip members listed at most (an xlsx has tens to a few hundred).
MAX_ZIP_MEMBERS = 10_000

_HEADER_SIZE = 512
_DIR_ENTRY_SIZE = 128
_HEADER_DIFAT = 109
_ENDOFCHAIN = 0xFFFFFFFE
_FREESECT = 0xFFFFFFFF
_MAXREGSECT = 0xFFFFFFFA
_VERSIONS = {3: 9, 4: 12}  # major version → sector shift (512 / 4096-byte sectors)
#: Directory entry object types ([MS-CFB] 2.6.1).
CFB_STORAGE, CFB_STREAM, CFB_ROOT = 1, 2, 5


class ContainerError(ValueError):
    """Bytes that claim a container format but are not a well-formed one."""


def sniff(body: bytes) -> str | None:
    """``"cfb"`` | ``"zip"`` from the leading signature, else ``None``."""
    if body.startswith(CFB_MAGIC):
        return "cfb"
    if body.startswith(ZIP_MAGIC):
        return "zip"
    return None


def zip_member_names(body: bytes) -> list[str]:
    """The member names of a zip (central directory only, nothing decompressed)."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            infos = archive.infolist()
    except (zipfile.BadZipFile, ValueError, OSError, EOFError) as exc:
        raise ContainerError("zip hỏng") from exc
    if len(infos) > MAX_ZIP_MEMBERS:
        raise ContainerError(f"zip có hơn {MAX_ZIP_MEMBERS} mục")
    return [info.filename for info in infos]


class _Cfb:
    """The sector view of a CFB body (header fields + bounded sector reads)."""

    def __init__(self, body: bytes) -> None:
        if len(body) < _HEADER_SIZE or not body.startswith(CFB_MAGIC):
            raise ContainerError("CFB: thiếu header")
        major, byte_order, shift = struct.unpack_from("<HHH", body, 0x1A)
        if byte_order != 0xFFFE or _VERSIONS.get(major) != shift:
            raise ContainerError("CFB: header không hợp lệ")
        self.body = body
        self.size = 1 << shift
        #: sectors after the header sector (a short last sector still counts)
        self.count = max(0, -(-(len(body) - self.size) // self.size))
        (self.n_fat, self.first_dir, _txn, _cutoff, _mini, _n_mini, self.first_difat,
         self.n_difat) = struct.unpack_from("<IIIIIIII", body, 0x2C)

    def sector(self, sid: int) -> bytes:
        if sid > _MAXREGSECT or sid >= self.count:
            raise ContainerError("CFB: sector ngoài tệp")
        start = (sid + 1) * self.size
        return self.body[start:start + self.size]

    def fat(self) -> tuple[int, ...]:
        if self.n_fat > self.count or self.n_difat > self.count:
            raise ContainerError("CFB: số sector FAT/DIFAT vượt kích thước tệp")
        header = struct.unpack_from(f"<{_HEADER_DIFAT}I", self.body, 0x4C)
        sids = [s for s in header if s != _FREESECT][:self.n_fat]
        per_sector = self.size // 4 - 1
        sid, seen = self.first_difat, set()
        while len(sids) < self.n_fat and sid not in (_ENDOFCHAIN, _FREESECT):
            if sid in seen or len(seen) >= self.n_difat:
                raise ContainerError("CFB: chuỗi DIFAT lặp hoặc quá dài")
            seen.add(sid)
            raw = self.sector(sid)
            if len(raw) < self.size:
                raise ContainerError("CFB: sector DIFAT bị cắt")
            values = struct.unpack(f"<{per_sector + 1}I", raw)
            sids.extend(s for s in values[:per_sector] if s != _FREESECT)
            sid = values[per_sector]
        if len(sids) < self.n_fat:
            raise ContainerError("CFB: thiếu sector FAT")
        table: list[int] = []
        for fat_sid in sids[:self.n_fat]:
            raw = self.sector(fat_sid)
            table.extend(struct.unpack(f"<{len(raw) // 4}I", raw[:len(raw) // 4 * 4]))
        return tuple(table)


def _entry(raw: bytes) -> tuple[str, int] | None:
    name_len, obj_type = struct.unpack_from("<HB", raw, 0x40)
    if obj_type == 0:
        return None  # unallocated slot
    if name_len < 2 or name_len > 64 or name_len % 2:
        raise ContainerError("CFB: tên mục thư mục không hợp lệ")
    try:
        name = raw[:name_len - 2].decode("utf-16-le")
    except UnicodeDecodeError as exc:
        raise ContainerError("CFB: tên mục thư mục không hợp lệ") from exc
    return name, obj_type


def cfb_entries(body: bytes) -> list[tuple[str, int]]:
    """``[(name, object type)]`` of every allocated directory entry of a CFB body."""
    cfb = _Cfb(body)
    fat = cfb.fat()
    out: list[tuple[str, int]] = []
    sid, seen, slots = cfb.first_dir, set(), 0
    while sid != _ENDOFCHAIN:
        if sid in seen:
            raise ContainerError("CFB: chuỗi sector thư mục bị lặp")
        seen.add(sid)
        raw = cfb.sector(sid)
        for start in range(0, len(raw) - _DIR_ENTRY_SIZE + 1, _DIR_ENTRY_SIZE):
            slots += 1
            if slots > MAX_DIR_ENTRIES:
                raise ContainerError(f"CFB: hơn {MAX_DIR_ENTRIES} mục thư mục")
            entry = _entry(raw[start:start + _DIR_ENTRY_SIZE])
            if entry is not None:
                out.append(entry)
        if sid >= len(fat):
            raise ContainerError("CFB: sector thư mục không có trong FAT")
        sid = fat[sid]
    if not out or out[0][1] != CFB_ROOT:
        raise ContainerError("CFB: không có mục gốc")
    return out


def has_encrypted_package(entries: list[tuple[str, int]]) -> bool:
    """Both [MS-OFFCRYPTO] streams present (CFB names compare case-insensitively)."""
    streams = {name.casefold() for name, kind in entries if kind == CFB_STREAM}
    return {ENCRYPTED_PACKAGE.casefold(), ENCRYPTION_INFO.casefold()} <= streams


def is_encrypted_ooxml(body: bytes) -> bool:
    """A well-formed CFB carrying ``EncryptionInfo`` + ``EncryptedPackage``; anything else
    (not CFB, malformed, a legacy ``.xls``) is ``False``."""
    if sniff(body) != "cfb":
        return False
    try:
        return has_encrypted_package(cfb_entries(body))
    except ContainerError:
        return False


__all__ = ["CFB_MAGIC", "CFB_ROOT", "CFB_STORAGE", "CFB_STREAM", "ContainerError",
           "ENCRYPTED_PACKAGE", "ENCRYPTION_INFO", "MAX_DIR_ENTRIES", "MAX_ZIP_MEMBERS",
           "ZIP_MAGIC", "cfb_entries", "has_encrypted_package", "is_encrypted_ooxml", "sniff",
           "zip_member_names"]
