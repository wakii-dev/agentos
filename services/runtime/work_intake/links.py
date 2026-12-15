"""THE link function of a work-intake ticket (spec work-intake R-10, R-12; D11, D20, D21,
D24, D27, D28) — a step's ``access_link`` and an attachment's ``source_link``.

ONE structural model, used by every consumer: the store (validation + redaction at write
time), Phiếu 6 RÕ and the teach brief (:func:`display`: host + path), the LLM context
(:func:`host`: host only, D11) and the export (:func:`export`: the stored link, rebuilt).
There is no raw-text path: a link is never handed to the redactor as one string.

:func:`parse` splits with ``urlsplit`` into

* the AUTHORITY (scheme as typed, host, port) — VALIDATED and SHIELDED: an LDH/IDNA host
  name or an IP literal, never free text (an IPv6 zone id, user-info, a bad port ⇒ 422).
  It is never redacted (``shop-0912345678.frt.vn`` stays, so a stored story round-trips
  through ``PUT /story``) and never reaches the redactor;
* the path segments, every query / fragment parameter (name and value) — each
  percent-DECODED until stable (≤8 rounds; path ``unquote``: ``+`` is a literal there;
  query / fragment ``unquote_plus`` in every round; ``%2540`` → ``@``) and handed to the
  redactor as its own piece (:func:`pieces`). A piece still escaped after the cap is
  masked. A value whose decoded name is secret-looking (D28: one case-insensitive
  SUBSTRING rule over :data:`SECRET_PARTS`) is masked to :data:`SECRET_MASK` and never
  redacted. A piece that is a system id (feedback's ``SAFE_ID``) is kept and not sent. A
  decoded value that is itself a query or URL (``?returnUrl=/r?phone=…&access_token=…``)
  is split again by the same walk, depth ≤3 (D35a). Control / format characters (Cc, Cf:
  ZWSP, bidi overrides) anywhere ⇒ 422 (D35c).

:func:`join` puts the redacted pieces back: an unchanged piece keeps its original bytes
(the link still opens exactly as typed), a changed one is re-encoded (``«TOKEN_1»`` and
``***`` kept literal; a changed nested value is re-encoded as a whole). Names, ``&`` / ``;`` / ``=`` / ``/`` separators are kept. So
``join(parse(x), redact(pieces(x)))`` is idempotent: a stored link stores the same.
The server never fetches a link — there is no SSRF surface, only what is stored/shown.
"""
from __future__ import annotations

import ipaddress
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import quote, quote_plus, unquote, unquote_plus, urlsplit

from services.runtime.feedback.redaction import SAFE_ID

from . import WorkIntakeValidationError
from .story_schema import MAX_LINK

#: A parameter whose decoded name CONTAINS one of these (case-insensitive) carries a
#: credential: its value is masked at store time (D28 — one rule, one set).
SECRET_PARTS = frozenset({"token", "key", "sig", "secret", "pass", "pwd", "credential",
                          "auth", "session", "sid", "jwt", "otp", "code"})
SECRET_MASK = "***"
#: A redactor token (``«EMAIL_ADDRESS_1»``) or the mask — kept literal when re-encoded.
_KEEP = re.compile(r"(«[A-Z]+(?:_[A-Z]+)*_\d+»|\*\*\*)")
#: Decode rounds before a piece counts as still escaped (D35b) / nested-value depth (D35a).
MAX_ROUNDS, MAX_DEPTH = 8, 3
#: One DNS label (LDH, RFC 1123): letters / digits / hyphen, ≤63, no edge hyphen.
_LDH_LABEL = re.compile(r"(?!-)[a-z0-9-]{1,63}(?<!-)")
#: The authority as it may be written: ``[v6]`` (hex / ``:`` / ``.`` only — no zone id)
#: or a name / v4 without ``[ ] : @ %``, then an optional numeric port.
_AUTHORITY = re.compile(r"(?:\[[0-9A-Fa-f:.]+\]|[^\[\]:@%/?#\\]+)(?::[0-9]{1,5})?")
_SEP = re.compile(r"([&;])")


@dataclass(frozen=True)
class Link:
    """A validated link. ``prefix`` = ``scheme://`` as typed (``""`` when typed without
    one — read as https); ``query`` / ``fragment`` = ``None`` when the separator is absent."""

    prefix: str
    authority: str
    host: str
    port: int | None
    path: str
    query: str | None
    fragment: str | None


def _host_ok(host: str) -> bool:
    """An IP literal without a scope id, or an LDH name after IDNA encoding, ≤253
    characters (one trailing dot allowed) — data, never free text (D21, D27)."""
    if "%" in host:
        return False
    try:
        ip = ipaddress.ip_address(host)
        return not getattr(ip, "scope_id", None)
    except ValueError:
        pass
    try:
        name = host.encode("idna").decode("ascii")
    except UnicodeError:
        return False
    name = name[:-1] if name.endswith(".") else name
    return 0 < len(name) <= 253 and all(_LDH_LABEL.fullmatch(x) for x in name.split("."))


def parse(value: Any) -> Link:
    """The one link rule (R-10): ≤2000 characters, no whitespace / control character,
    ``http``/``https`` only, no user-info, a valid authority (see module doc)."""
    link = str(value or "").strip()
    if not link:
        raise WorkIntakeValidationError("link trống")
    if len(link) > MAX_LINK:
        raise WorkIntakeValidationError(f"link dài quá {MAX_LINK} ký tự")
    if any(ch.isspace() or unicodedata.category(ch) in ("Cc", "Cf") for ch in link):
        # D35c: control AND format characters (ZWSP, bidi overrides) — never "data"
        raise WorkIntakeValidationError("link chứa khoảng trắng hoặc ký tự điều khiển")
    typed = "://" in link
    try:
        parts = urlsplit(link if typed else "https://" + link)
        port = parts.port  # raises on a bad port
    except ValueError as exc:
        raise WorkIntakeValidationError("link không hợp lệ") from exc
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname or port == 0:
        raise WorkIntakeValidationError("link phải là http(s) và có tên máy chủ")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise WorkIntakeValidationError("link không được chứa tên đăng nhập/mật khẩu")
    if not _AUTHORITY.fullmatch(parts.netloc) or not _host_ok(parts.hostname):
        raise WorkIntakeValidationError("link có tên máy chủ không hợp lệ")
    rest = link.split("://", 1)[1] if typed else link
    tail = rest[len(parts.netloc):]
    head, hash_, fragment = tail.partition("#")
    path, qmark, query = head.partition("?")
    return Link(prefix=link[:len(link) - len(rest)], authority=parts.netloc,
                host=parts.hostname, port=port, path=path,
                query=query if qmark else None, fragment=fragment if hash_ else None)


def validate(value: Any) -> str:
    """``value`` stripped, or :class:`WorkIntakeValidationError` (:func:`parse`)."""
    link = parse(value)
    return to_text(link)


def to_text(link: Link) -> str:
    return (link.prefix + link.authority + link.path
            + ("" if link.query is None else "?" + link.query)
            + ("" if link.fragment is None else "#" + link.fragment))


def secret_name(name: str) -> bool:
    """D28: the decoded name contains one of :data:`SECRET_PARTS` (case-insensitive)."""
    low = _decode(name, plus=True)[0].lower()
    return any(part in low for part in SECRET_PARTS)


def _decode(text: str, *, plus: bool) -> tuple[str, bool]:
    """Percent-decode until stable (D35b: ≤ :data:`MAX_ROUNDS`; ``%2540`` → ``%40`` → ``@``;
    in a query / fragment ``+`` is a space in EVERY round). A changing round never grows
    the text (an escape becomes one character, ``+`` one space), so the loop is bounded.
    Returns ``(text, stable)`` — not stable = still escaped after the cap."""
    def once(t: str) -> str:
        return unquote_plus(t) if plus else unquote(t)

    for _ in range(MAX_ROUNDS):
        out = once(text)
        if out == text:
            return text, True
        text = out
    return text, once(text) == text  # 8 rounds used: stable only if a 9th changes nothing


def _enc(text: str, plus: bool) -> str:
    """Re-encode a changed piece, every redactor token and ``***`` kept literal."""
    enc = quote_plus if plus else quote
    return "".join(part if i % 2 else enc(part, safe="")
                   for i, part in enumerate(_KEEP.split(text)))


def _nested(text: str) -> tuple[str, str, str | None, str | None]:
    """A decoded value read as a URL or a bare query string: ``(path, "?" or "", query,
    fragment)`` — the same shape the walker splits at the top level."""
    head, hash_, frag = text.partition("#")
    path, qmark, query = head.partition("?")
    if not qmark:
        path, query = "", head
    return path, qmark, query, frag if hash_ else None


#: ``leaf(key, raw, text, plus) -> raw'`` — what the walker does with one redactable piece.
Leaf = Callable[[str, str, str, bool], str]


def _piece(key: str, raw: str, plus: bool, depth: int, leaf: Leaf, *, value: bool) -> str:
    """One piece: empty / system id (feedback's ``SAFE_ID``, D35d) kept; still escaped
    after the cap masked (D35b); a query / fragment value that is itself a query or URL
    split again by the same walker (D35a, depth ≤ :data:`MAX_DEPTH`); else the leaf."""
    text, stable = _decode(raw, plus=plus)
    if not stable:
        return SECRET_MASK
    if not text or SAFE_ID.fullmatch(text):
        return raw
    if value and depth < MAX_DEPTH and "=" in text:
        path, qmark, query, frag = _nested(text)
        new_path, new_query, new_frag = _walk(path, query, frag, f"{key}.", depth + 1, leaf)
        rebuilt = (new_path + qmark + (new_query or "")
                   + ("" if new_frag is None else "#" + new_frag))
        return raw if rebuilt == text else _enc(rebuilt, plus)
    return leaf(key, raw, text, plus)


def _walk(path: str, query: str | None, fragment: str | None, tag: str, depth: int,
          leaf: Leaf) -> tuple[str, str | None, str | None]:
    """THE walk over path segments and query / fragment names and values; secret-named
    values masked (D28). :func:`pieces` and :func:`join` are this walk with two leaves."""
    new_path = "/".join(_piece(f"{tag}p{i}", seg, False, depth, leaf, value=False)
                        for i, seg in enumerate(path.split("/")))

    def params(t: str, part: str | None) -> str | None:
        if part is None:
            return None
        out = []
        for i, seg in enumerate(_SEP.split(part)):
            if i % 2:  # a separator
                out.append(seg)
                continue
            name, eq, value = seg.partition("=")
            new = _piece(f"{tag}{t}n{i}", name, True, depth, leaf, value=False)
            if eq and value:
                value = SECRET_MASK if secret_name(name) else _piece(
                    f"{tag}{t}v{i}", value, True, depth, leaf, value=True)
            out.append(new + eq + value)
        return "".join(out)

    return new_path, params("q", query), params("f", fragment)


def pieces(link: Link) -> dict[str, str]:
    """The decoded pieces the redactor must see, keyed by position (``p3`` path segment,
    ``qn5`` / ``qv5`` query name / value, ``fn1`` / ``fv1`` fragment, ``qv1.qv2`` inside a
    nested value). The authority, system ids, separators, empty pieces, secret values and
    still-escaped pieces are not pieces."""
    out: dict[str, str] = {}

    def collect(key: str, raw: str, text: str, plus: bool) -> str:
        out[key] = text
        return raw

    _walk(link.path, link.query, link.fragment, "", 0, collect)
    return out


def join(link: Link, redacted: dict[str, str]) -> str:
    """``link`` with each redacted piece in place (see module doc): an unchanged piece
    keeps its bytes, a changed one is re-encoded; secret values masked."""
    def put(key: str, raw: str, text: str, plus: bool) -> str:
        new = redacted.get(key, text)
        return raw if new == text else _enc(new, plus)

    path, query, fragment = _walk(link.path, link.query, link.fragment, "", 0, put)
    return to_text(Link(prefix=link.prefix, authority=link.authority, host=link.host,
                        port=link.port, path=path, query=query, fragment=fragment))


def _safe_parse(value: Any) -> Link | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return parse(value)
    except WorkIntakeValidationError:
        return None


def display(value: Any) -> str:
    """How a link is shown in the ticket's text (6 RÕ, teach brief): the validated
    authority (host[:port]) + path —
    no scheme, query or fragment. ``""`` for an empty or invalid value (never echoed)."""
    link = _safe_parse(value)
    if link is None:
        return ""
    return (link.authority + link.path).rstrip("/")


def host(value: Any) -> str:
    """What the LLM may see of a link (D11, R-10): the host only; ``""`` when invalid."""
    link = _safe_parse(value)
    return link.host if link else ""


def export(value: Any) -> str:
    """The export's cell: the STORED (already redacted) link, rebuilt through
    :func:`parse` — an invalid value is ``""``, never echoed as free text."""
    link = _safe_parse(value)
    return to_text(link) if link else ""


__all__ = ["SECRET_MASK", "SECRET_PARTS", "Link", "display", "export", "host", "join",
           "parse", "pieces", "secret_name", "to_text", "validate"]
