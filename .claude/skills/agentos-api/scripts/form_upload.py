"""form_upload.py — a multipart/form-data body for the routes that take a file upload.

Spec: docs/specs/kb-faq-gen-skill.html (R-2). Standard library only. A route opts in with
``"multipart": true`` in ``routes.json``; ``agentos_api.py`` refuses ``--form``/``--file``
for any other route.
"""
from __future__ import annotations

import mimetypes
import secrets
from pathlib import Path

MAX_FILE_BYTES = 20 * 1024 * 1024


class MultipartError(ValueError):
    """A field or file cannot be encoded (bad name, unreadable or too large file)."""


def _check_name(name: str) -> str:
    if not name or not name.isascii() or any(c in name for c in '"\r\n'):
        raise MultipartError(f"form field name {name!r} must be plain ASCII without quotes")
    return name


def encode(fields: list[tuple[str, str]], files: list[tuple[str, Path]]) -> tuple[bytes, str]:
    """Return ``(body, content_type)``. Text fields first, then files (sent by base name)."""
    boundary = f"agentos-{secrets.token_hex(16)}"
    out: list[bytes] = []
    for name, value in fields:
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{_check_name(name)}"'
                   f"\r\n\r\n".encode() + value.encode("utf-8") + b"\r\n")
    for name, path in files:
        if not path.is_file():
            raise MultipartError(f"--file {name}: {path} is not a file")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise MultipartError(f"--file {name}: {path} is larger than {MAX_FILE_BYTES} bytes")
        base = path.name
        if not base.isascii() or any(c in base for c in '"\r\n'):
            raise MultipartError(f"--file {name}: file name {base!r} must be plain ASCII")
        ctype = mimetypes.guess_type(base)[0] or "application/octet-stream"
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{_check_name(name)}"; '
                   f'filename="{base}"\r\nContent-Type: {ctype}\r\n\r\n'.encode()
                   + path.read_bytes() + b"\r\n")
    out.append(f"--{boundary}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={boundary}"


def build(route: dict, form: list[str], files: list[str],
          json_body: bytes | None) -> tuple[bytes, str]:
    """The body of ``--form``/``--file``: only for a route marked ``multipart``, never with
    ``--data``. Raises :class:`MultipartError` (the caller exits 2, nothing sent)."""
    if not route.get("multipart") or json_body is not None:
        raise MultipartError("--form/--file need a route marked multipart and no --data")
    return encode(parse_pairs(form, "--form"),
                  [(k, Path(v)) for k, v in parse_pairs(files, "--file")])


def parse_pairs(pairs: list[str], flag: str) -> list[tuple[str, str]]:
    out = []
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise MultipartError(f"{flag} takes name=value, got {pair!r}")
        out.append((key, value))
    return out
