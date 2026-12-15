"""File type policy — extension, declared type AND bytes must agree (spec work-intake R-8,
generalised from ``feedback/attachments.classify`` + ``_magic_ok``, platform-feedback AD-10).

:class:`TypePolicy` is DATA a caller declares: canonical content type → allowed
extensions, plus how a type maps to the caller's ``kind``. :meth:`TypePolicy.classify`
is the ONE decision, in this order:

1. the extension picks the canonical type (unknown ⇒ refused) — never the client's string;
2. the declared type is the canonical one, a browser's generic ``application/octet-stream``
   / empty, ``text/*`` for a ``text/*`` type, or one of the policy's declared aliases;
3. empty content ⇒ refused;
4. the BYTES agree, by the type's checker in :data:`CONTENT_CHECKS` — magic bytes for
   images / video / PDF, the Office container for xlsx / docx / xls
   (``office_container``: a zip without ``vbaProject.bin`` within ``MAX_ZIP_MEMBERS``; a
   password-encrypted OOXML package is refused), strict UTF-8 without NUL for text.

Not ``content_formats.classify_content``: it trusts the extension first, sniffs only
PDF/HTML and knows no image format. A policy naming a type without a checker fails at
import (fail loud), so a new type cannot pass on its extension alone.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping

from services.runtime import office_container

from . import AttachmentInvalid, ErrorFactory

PNG, JPEG, GIF, WEBP = "image/png", "image/jpeg", "image/gif", "image/webp"
WEBM, MP4 = "video/webm", "video/mp4"
TEXT, JSON, CSV = "text/plain", "application/json", "text/csv"
PDF = "application/pdf"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLS = "application/vnd.ms-excel"

GENERIC_DECLARED = frozenset({"", "application/octet-stream"})
_MACRO_PART = "vbaproject.bin"

#: A content checker: ``True`` = the bytes are this type, ``False`` = they are not (the
#: standard "does not match" refusal), a string = a specific refusal reason.
ContentCheck = Callable[[bytes], "bool | str"]


def _utf8_text(data: bytes) -> bool:
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return b"\x00" not in data


def _encrypted(data: bytes) -> bool:
    return office_container.is_encrypted_ooxml(data)


def _ooxml(data: bytes) -> bool | str:
    if _encrypted(data):
        return "tệp Office được đặt mật khẩu"
    if office_container.sniff(data) != "zip":
        return False
    try:
        names = office_container.zip_member_names(data)
    except office_container.ContainerError:
        return "tệp Office bị hỏng hoặc có quá nhiều mục"
    if any(name.rsplit("/", 1)[-1].casefold() == _MACRO_PART for name in names):
        return "tệp Office chứa macro"
    return True


def _ole(data: bytes) -> bool | str:
    if office_container.sniff(data) != "cfb":
        return False
    if _encrypted(data):
        return "tệp Office được đặt mật khẩu"
    return True


#: Canonical type → checker. The ONE table of "do these bytes look like that type".
CONTENT_CHECKS: Mapping[str, ContentCheck] = {
    PNG: lambda d: d.startswith(b"\x89PNG\r\n\x1a\n"),
    JPEG: lambda d: d.startswith(b"\xff\xd8\xff"),
    GIF: lambda d: d.startswith((b"GIF87a", b"GIF89a")),
    WEBP: lambda d: d[:4] == b"RIFF" and d[8:12] == b"WEBP",
    WEBM: lambda d: d.startswith(b"\x1a\x45\xdf\xa3"),
    MP4: lambda d: d[4:8] == b"ftyp",
    PDF: lambda d: d.startswith(b"%PDF-"),
    XLSX: _ooxml,
    DOCX: _ooxml,
    XLS: _ole,
    TEXT: _utf8_text,
    CSV: _utf8_text,
    JSON: _utf8_text,
}


def bytes_match(ctype: str, data: bytes) -> bool | str:
    """The checker verdict for ``ctype`` (unknown type ⇒ ``False``: fail closed)."""
    check = CONTENT_CHECKS.get(ctype)
    return check(data) if check is not None else False


def _declared(declared_type: str | None) -> str:
    return (declared_type or "").split(";", 1)[0].strip().lower()


@dataclass(frozen=True)
class TypePolicy:
    """What one area accepts. ``types`` = canonical type → extensions (lower case, with
    the dot); ``kind_of`` = canonical type → the area's ``kind``; ``declared_aliases`` =
    canonical type → extra declared types a browser is known to send for it."""

    types: Mapping[str, tuple[str, ...]]
    kind_of: Callable[[str], str]
    declared_aliases: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        missing = sorted(set(self.types) - set(CONTENT_CHECKS))
        if missing:
            raise ValueError(f"TypePolicy: no content checker for {missing}")
        seen: dict[str, str] = {}
        for ctype, exts in self.types.items():
            for ext in exts:
                if not ext.startswith(".") or ext != ext.lower():
                    raise ValueError(f"TypePolicy: extension {ext!r} must be '.lower'")
                if ext in seen:
                    raise ValueError(f"TypePolicy: {ext!r} maps to {seen[ext]} and {ctype}")
                seen[ext] = ctype

    def type_for(self, name: str) -> str | None:
        """The canonical type the extension of ``name`` picks, else ``None``."""
        suffix = Path(name).suffix.lower()
        for ctype, exts in self.types.items():
            if suffix in exts:
                return ctype
        return None

    def classify(self, name: str, declared_type: str | None, content: bytes, *,
                 invalid: ErrorFactory = AttachmentInvalid,
                 code: str = "FILE_TYPE") -> tuple[str, str]:
        """``(canonical content type, kind)``, or ``invalid(message[, code=code])``."""
        ctype = self.type_for(name)
        if ctype is None:
            raise invalid(f"loại tệp không được nhận: {name}", code=code)
        declared = _declared(declared_type)
        textual = ctype.startswith("text/") and declared.startswith("text/")
        if (declared not in GENERIC_DECLARED and declared != ctype and not textual
                and declared not in self.declared_aliases.get(ctype, frozenset())):
            raise invalid(f"loại tệp {declared!r} không khớp đuôi tệp {name}", code=code)
        if not content:
            raise invalid(f"tệp rỗng: {name}")
        verdict = bytes_match(ctype, content)
        if verdict is not True:
            reason = verdict if isinstance(verdict, str) and verdict else \
                f"nội dung tệp không khớp loại {ctype}"
            raise invalid(f"{reason}: {name}", code=code)
        return ctype, self.kind_of(ctype)


__all__ = [
    "CONTENT_CHECKS", "CSV", "DOCX", "GENERIC_DECLARED", "GIF", "JPEG", "JSON", "MP4", "PDF",
    "PNG", "TEXT", "WEBM", "WEBP", "XLS", "XLSX", "ContentCheck", "TypePolicy", "bytes_match",
]
