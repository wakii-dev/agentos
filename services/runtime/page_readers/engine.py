"""Generic, data-driven page reader (spec ``cowork-sheet-row-enrich`` H3).

Harness mapping (rules §0): **Validation** — values read off a captured page are
bound to the page's own target id and parsed by a strict grammar (numbers) or a
bounded normaliser (text); anything that
cannot be verified comes back as ``value=None`` with a bounded ``reason`` instead of
a guess.

The engine carries NO site knowledge (rules §3.2). A *profile* (JSON data in
``page_readers/profiles/``) tells it:

* ``deny_final_paths`` — final URL paths that mean "the site showed its sign-in
  wall" ⇒ :class:`PageReadError` ``login_wall``;
* ``target_id`` — how to read the target object id, in this order: ``url_patterns``
  (first capture group) on the requested URL, then on the final URL; a
  ``<meta property=…>`` tag (last all-digit path segment of its ``content`` URL);
  then ``page_values`` (ids derived from the page's own JSON — see below);
* ``anchors`` — how to find that object inside ``<script type="application/json">``
  blocks (``id_path`` equals the target id and ``require`` exists) and read each
  field by a dotted ``path`` or an ordered ``paths`` list (first non-null wins).

Final URL: a captured page may START with exactly one line
``<!--cowork:captured-url <http(s) URL> -->`` + ``\\n`` (the browser's ``location.href``
at capture, after every redirect). Only that line at byte 0 counts — a marker anywhere
else is page content and is ignored. Without it the requested URL is the final URL.

``page_values`` (ordered): ``{path, decode?: "base64", pattern?: regex with one group}``
— every value at ``path`` in every JSON block is decoded and regex-extracted; the first
entry yielding anything decides: exactly one DISTINCT id ⇒ the target, more than one ⇒
:class:`PageReadError` ``id_ambiguous`` (fail-closed, never a guess between objects).

Path language: ``a.b.c`` follows dict keys; ``**`` = "the first descendant object,
in document order (list elements included), where the rest of the path resolves to a
non-null value". ``**`` may appear more than once (``a.**.list.**.b``).

Field kinds (``fields[*].kind``, default ``number``): ``number`` or ``text``.

Number language (``values[*].number``, number fields only):

* ``exact`` — only a non-negative integer (``2346``); a string is ``unparsed``.
* ``abbreviated`` — a display count: an integer or a bare digit string is exact
  (``"19"``); a unit-suffixed one is rounded + ``approx`` (``"1,3K"``, ``"1.3K"``,
  ``"2,4 triệu"``); a unit-less decimal (``"1.234"``) is ambiguous ⇒ ``unparsed``.
* ``rounded_from`` (optional int ≥ 1) — the site itself rounds counts at or above this
  size before putting them in its data: a read value ``v ≥ rounded_from`` is kept as is
  but marked ``approx`` (a value below it stays exact).

Text language (text fields; ``values[*].max_chars`` optional, 1…2000, default 500): only
a JSON string is accepted (number/bool/object/list ⇒ ``unparsed``); it is Unicode NFC,
every control character (Unicode ``Cc``, e.g. ``\x00``/``\b`` — a spreadsheet cannot hold
them) counts as whitespace, every whitespace run (newlines included) becomes one space,
then stripped; empty ⇒
``missing``; longer than ``max_chars`` ⇒ the first ``max_chars - 1`` characters + ``…``.
Text is never ``approx``.

A single unreadable field is a :class:`FieldRead` with a reason, never an
exception; only a page-level problem raises :class:`PageReadError`.
"""
from __future__ import annotations

import base64
import binascii
import html as html_lib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterator
from urllib.parse import urlsplit

#: Page-level reason codes (H3). Field-level codes are ``missing`` / ``unparsed`` plus
#: whatever ``unverifiable.reason`` a profile declares.
PAGE_REASONS = ("login_wall", "post_id_not_found", "id_mismatch", "id_ambiguous",
                "post_not_in_page", "page_no_data")

#: First line of a captured page naming its final URL (contract with the capturing host).
CAPTURED_URL_PREFIX = "<!--cowork:captured-url "
CAPTURED_URL_SUFFIX = " -->"
#: Longest final URL accepted from that line (a longer one is ignored, not truncated).
MAX_CAPTURED_URL_CHARS = 8192
_CAPTURED_URL_RE = re.compile(r"https?://\S+", re.I)
#: The host writes every ``-`` that is followed by another ``-`` as ``%2D`` (so the
#: comment never holds ``--``); ``%2D`` ≡ ``-`` (RFC 3986 unreserved), so normalise back.
_ENCODED_HYPHEN_RE = re.compile(r"%2D", re.I)
#: ``page_values[].decode`` modes.
DECODE_MODES = ("base64",)
#: ``fields[].kind`` values; a field without ``kind`` is a number.
FIELD_KINDS = ("number", "text")
DEFAULT_FIELD_KIND = "number"
#: ``values[].max_chars`` of a text field: default and allowed range.
DEFAULT_MAX_CHARS = 500
MAX_MAX_CHARS = 2000
#: Appended to a text value cut at ``max_chars``.
ELLIPSIS = "…"
#: A run of whitespace or control characters (C0 + DEL + C1 = Unicode ``Cc``).
_WS_RUN_RE = re.compile(r"[\s\x00-\x1f\x7f-\x9f]+")

_ABBREV_RE = re.compile(r"^\s*([0-9]+(?:[.,][0-9]+)?)\s*(k|n|nghìn|tr|triệu|m|tỷ|b)?\s*$", re.I)
_MULTIPLIER = {
    "k": 1e3, "n": 1e3, "nghìn": 1e3,
    "tr": 1e6, "triệu": 1e6, "m": 1e6,
    "tỷ": 1e9, "b": 1e9,
}
# Linear-time scanning of a hostile page (review pass 1): an unclosed ``<script``/``<meta``
# repeated N times made the former ``[^>]*`` / ``(.*?)</script>`` patterns rescan to the
# end of the page per match (quadratic — minutes on a 12 MiB capture). Opening tags are
# bounded, and the body of a JSON block is found with one ``search`` for its close tag.
_SCRIPT_OPEN_RE = re.compile(r"<script\b([^>]{0,4096})>", re.I)
_SCRIPT_CLOSE_RE = re.compile(r"</script\s*>", re.I)
_JSON_TYPE_RE = re.compile(r"\btype\s*=\s*[\"']application/json[\"']", re.I)
_META_TAG_RE = re.compile(r"<meta\b[^>]{0,8192}>", re.I)
_ATTR_RE = re.compile(r"([A-Za-z_:][-A-Za-z0-9_:.]*)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")


class PageReadError(Exception):
    """A page-level read failure; ``code`` is one of :data:`PAGE_REASONS`."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class FieldRead:
    """One field. ``value is None`` ⇒ not verified; ``reason`` says why (empty when a
    value was read). ``value`` is an ``int`` for a number field, a normalised ``str``
    for a text field. ``approx`` ⇒ the page only shows a rounded count (never for
    text). ``raw`` is the value as found on the page (``""`` when absent)."""

    value: int | str | None = None
    approx: bool = False
    raw: str = ""
    reason: str = ""


@dataclass(frozen=True)
class PageRead:
    target_id: str | None
    anchor: str | None
    fields: dict[str, FieldRead] = field(default_factory=dict)


# ── JSON walking ──────────────────────────────────────────────────────────────
def _json_blocks(html: str) -> Iterator[Any]:
    pos = 0
    while (opening := _SCRIPT_OPEN_RE.search(html, pos)) is not None:
        closing = _SCRIPT_CLOSE_RE.search(html, opening.end())
        if closing is None:  # no later block can close either — stop, do not rescan
            return
        pos = closing.end()
        if not _JSON_TYPE_RE.search(opening.group(1)):
            continue
        try:
            yield json.loads(html[opening.end():closing.start()])
        except (ValueError, RecursionError):  # malformed / hostile nesting ⇒ skip the block
            continue


def _iter_dicts(root: Any) -> Iterator[dict]:
    """Every dict reachable from ``root``, pre-order in document order."""
    stack = [root]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            yield node
            stack.extend(reversed([v for v in node.values() if isinstance(v, (dict, list))]))
        elif isinstance(node, list):
            stack.extend(reversed([x for x in node if isinstance(x, (dict, list))]))


def _walk(obj: Any, segments: list[str]) -> tuple[bool, Any]:
    cur = obj
    for seg in segments:
        if isinstance(cur, dict) and seg in cur:
            cur = cur[seg]
        else:
            return (False, None)
    return (True, cur)


def _segments(path: str) -> list[str]:
    return [s for s in path.split(".") if s]


def _matches(obj: Any, segments: list[str], *, keep_null: bool) -> Iterator[Any]:
    """Every value ``segments`` reaches from ``obj``, in document order. Each ``**``
    tries every descendant object; ``keep_null`` also yields a present-but-null end."""
    if "**" not in segments:
        found, value = _walk(obj, segments)
        if found and (keep_null or value is not None):
            yield value
        return
    idx = segments.index("**")
    found, base = _walk(obj, segments[:idx])
    if not found:
        return
    rest = segments[idx + 1:]
    for node in _iter_dicts(base):
        yield from _matches(node, rest, keep_null=keep_null)


def resolve(obj: Any, path: str) -> Any:
    """The value at ``path`` (``None`` when absent or null)."""
    return next(_matches(obj, _segments(path), keep_null=False), None)


def resolve_all(obj: Any, path: str) -> Iterator[Any]:
    """Every non-null value at ``path``, in document order."""
    return _matches(obj, _segments(path), keep_null=False)


def has_path(obj: Any, path: str) -> bool:
    """True when ``path`` exists as a key chain (a null final value still counts)."""
    return next(_matches(obj, _segments(path), keep_null=True), _ABSENT) is not _ABSENT


_ABSENT = object()


# ── number grammar ────────────────────────────────────────────────────────────
def _raw(value: Any) -> str:
    return "" if value is None else str(value)


def parse_exact(value: Any) -> FieldRead:
    if value is None:
        return FieldRead(reason="missing")
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return FieldRead(value, raw=str(value))
    return FieldRead(raw=_raw(value), reason="unparsed")


def parse_abbreviated(value: Any) -> FieldRead:
    if value is None or (isinstance(value, str) and not value.strip()):
        return FieldRead(reason="missing")
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return FieldRead(value, raw=str(value))
    if not isinstance(value, str):
        return FieldRead(raw=_raw(value), reason="unparsed")
    match = _ABBREV_RE.match(unicodedata.normalize("NFC", value))
    if not match:
        return FieldRead(raw=value, reason="unparsed")
    number, unit = match.group(1), (match.group(2) or "").lower()
    if not unit:
        if not number.isdigit():  # "1.234" / "1,234" with no unit: do not guess
            return FieldRead(raw=value, reason="unparsed")
        return FieldRead(int(number), raw=value)
    scaled = int(round(float(number.replace(",", ".")) * _MULTIPLIER[unit]))
    return FieldRead(scaled, approx=True, raw=value)


def _parse(value: Any, mode: str) -> FieldRead:
    return parse_abbreviated(value) if mode == "abbreviated" else parse_exact(value)


def apply_rounded_from(read: FieldRead, rounded_from: int | None) -> FieldRead:
    """Mark a read number ``approx`` when the site rounds counts ≥ ``rounded_from``."""
    if rounded_from is None or not isinstance(read.value, int) or read.value < rounded_from:
        return read
    return FieldRead(read.value, approx=True, raw=read.raw, reason=read.reason)


def parse_text(value: Any, max_chars: int = DEFAULT_MAX_CHARS) -> FieldRead:
    """A text field: NFC, whitespace/control runs → one space, stripped, cut at ``max_chars``."""
    if value is None:
        return FieldRead(reason="missing")
    if not isinstance(value, str):
        return FieldRead(raw=_raw(value), reason="unparsed")
    text = _WS_RUN_RE.sub(" ", unicodedata.normalize("NFC", value)).strip()
    if not text:
        return FieldRead(raw=value, reason="missing")
    if len(text) > max_chars:
        text = text[:max_chars - 1] + ELLIPSIS
    return FieldRead(text, raw=value)


def _read_value(value: Any, spec: dict, kind: str) -> FieldRead:
    if kind == "text":
        return parse_text(value, spec.get("max_chars", DEFAULT_MAX_CHARS))
    return apply_rounded_from(_parse(value, spec.get("number", "exact")),
                              spec.get("rounded_from"))


# ── target id ─────────────────────────────────────────────────────────────────
def _meta_content(html: str, prop: str) -> str | None:
    for tag in _META_TAG_RE.finditer(html):
        attrs = {m.group(1).lower(): (m.group(2) if m.group(2) is not None else m.group(3))
                 for m in _ATTR_RE.finditer(tag.group(0))}
        if attrs.get("property") == prop and attrs.get("content"):
            return html_lib.unescape(attrs["content"])
    return None


def captured_url(html: str) -> str | None:
    """The final URL the capturing browser recorded on the page's FIRST line
    (:data:`CAPTURED_URL_PREFIX` at byte 0, one http(s) URL, :data:`CAPTURED_URL_SUFFIX`,
    ``\\n``), or ``None``. Anything malformed — or the marker anywhere but byte 0 — is
    ignored: page content can never name its own URL."""
    if not html.startswith(CAPTURED_URL_PREFIX):
        return None
    end = html.find("\n", 0, len(CAPTURED_URL_PREFIX) + MAX_CAPTURED_URL_CHARS
                    + len(CAPTURED_URL_SUFFIX) + 1)
    if end < 0:
        return None
    line = html[:end]
    if not line.endswith(CAPTURED_URL_SUFFIX):
        return None
    url = line[len(CAPTURED_URL_PREFIX):-len(CAPTURED_URL_SUFFIX)]
    if "--" in url or not _CAPTURED_URL_RE.fullmatch(url):
        return None  # a raw "--" cannot come from the host (it encodes them)
    url = _ENCODED_HYPHEN_RE.sub("-", url)
    try:
        if not urlsplit(url).hostname:
            return None
    except ValueError:
        return None
    return url


def _strip_captured_url(html: str) -> str:
    return html[html.index("\n") + 1:] if captured_url(html) else html


def _url_id(url: str, patterns: list[str]) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, url or "")
        if match:
            return match.group(1)
    return None


def _decode(value: Any, mode: str | None) -> str | None:
    if mode is None:
        return value if isinstance(value, str) else (
            str(value) if isinstance(value, int) and not isinstance(value, bool) else None)
    if not isinstance(value, str):
        return None
    raw = value.strip()
    raw += "=" * (-len(raw) % 4)
    for altchars in (None, b"-_"):  # standard, then URL-safe alphabet; strict either way
        try:
            return base64.b64decode(raw.encode("ascii"), altchars=altchars,
                                    validate=True).decode("utf-8")
        except (binascii.Error, ValueError):  # UnicodeError ⊂ ValueError
            continue
    return None


def _page_value_id(specs: list[dict], blocks: list[Any]) -> str | None:
    """The single distinct id the first productive ``page_values`` entry yields."""
    for spec in specs:
        pattern = re.compile(spec["pattern"]) if spec.get("pattern") else None
        found: set[str] = set()
        for block in blocks:
            for value in resolve_all(block, spec["path"]):
                text = _decode(value, spec.get("decode"))
                if text is None:
                    continue
                if pattern is not None:
                    match = pattern.search(text)
                    text = match.group(1) if match else None
                if text:
                    found.add(text)
        if len(found) > 1:
            raise PageReadError("id_ambiguous")
        if found:
            return found.pop()
    return None


def _target_id(requested_url: str, final_url: str, html: str, spec: dict,
               blocks: "_Blocks") -> str:
    patterns = spec.get("url_patterns") or []
    requested_id = _url_id(requested_url, patterns)
    final_id = _url_id(final_url, patterns) if final_url != requested_url else None
    if requested_id and final_id and requested_id != final_id:
        raise PageReadError("id_mismatch")  # the link redirected to another object
    url_id = requested_id or final_id
    meta_id = None
    prop = spec.get("meta_property")
    content = _meta_content(html, prop) if prop else None
    if content:
        segments = [s for s in urlsplit(content).path.split("/") if s]
        if segments and segments[-1].isdigit():
            meta_id = segments[-1]
    if url_id and meta_id and url_id != meta_id:
        raise PageReadError("id_mismatch")
    target = url_id or meta_id
    if not target and spec.get("page_values"):
        target = _page_value_id(spec["page_values"], blocks.all())
    if not target:
        raise PageReadError("post_id_not_found")
    return target


class _Blocks:
    """The page's JSON blocks, parsed at most once and only when first needed."""

    def __init__(self, html: str) -> None:
        self._html = html
        self._parsed: list[Any] | None = None

    def all(self) -> list[Any]:
        if self._parsed is None:
            self._parsed = list(_json_blocks(self._html))
        return self._parsed


# ── binding ───────────────────────────────────────────────────────────────────
def _value_paths(spec: dict) -> list[str]:
    return list(spec["paths"]) if "paths" in spec else [spec["path"]]


def field_kind(field_def: dict) -> str:
    """A profile field's kind (``fields[].kind``, default :data:`DEFAULT_FIELD_KIND`)."""
    return field_def.get("kind", DEFAULT_FIELD_KIND)


def _read_anchor(node: dict, anchor: dict, kinds: dict[str, str]) -> dict[str, FieldRead]:
    out: dict[str, FieldRead] = {name: FieldRead(reason="missing") for name in kinds}
    for name, spec in (anchor.get("values") or {}).items():
        value = None
        for path in _value_paths(spec):
            value = resolve(node, path)
            if value is not None:
                break
        out[name] = _read_value(value, spec, kinds.get(name, DEFAULT_FIELD_KIND))
    for name, marker in (anchor.get("unverifiable") or {}).items():
        if resolve(node, marker["present"]) is not None:
            out[name] = FieldRead(reason=marker["reason"])
    return out


def _denied(final_url: str, deny_paths: list[str]) -> bool:
    path = urlsplit(final_url or "").path or ""
    return any(path.startswith(p) for p in deny_paths)


def read_page(final_url: str, html: str, profile: dict) -> PageRead:
    """Read the profile's fields for the page's own target object.

    ``final_url`` is the link the caller knows (the one asked for); when the page's
    first line carries the capture marker (:func:`captured_url`) that URL is the final
    URL for ``deny_final_paths`` and id resolution, the given one stays the fallback.

    Raises :class:`PageReadError` for a page-level failure (sign-in wall, no target
    id, URL/meta id disagreement, ambiguous page id, no data blocks, target absent)."""
    requested = final_url or ""
    final = captured_url(html) or requested
    html = _strip_captured_url(html)
    if _denied(final, profile.get("deny_final_paths") or []):
        raise PageReadError("login_wall")
    blocks = _Blocks(html)
    target = _target_id(requested, final, html, profile.get("target_id") or {}, blocks)
    kinds = {f["name"]: field_kind(f) for f in profile.get("fields") or []}
    anchors = profile.get("anchors") or []
    seen_block = False
    for block in blocks.all():
        seen_block = True
        for node in _iter_dicts(block):
            for anchor in anchors:
                id_value = resolve(node, anchor["id_path"])
                if id_value is None or str(id_value) != target:
                    continue
                if not has_path(node, anchor["require"]):
                    continue
                return PageRead(target, anchor["name"], _read_anchor(node, anchor, kinds))
    raise PageReadError("post_not_in_page" if seen_block else "page_no_data")


__all__ = [
    "CAPTURED_URL_PREFIX", "CAPTURED_URL_SUFFIX", "DECODE_MODES", "DEFAULT_FIELD_KIND",
    "DEFAULT_MAX_CHARS", "ELLIPSIS", "FIELD_KINDS", "MAX_MAX_CHARS", "PAGE_REASONS",
    "FieldRead", "PageRead", "PageReadError", "apply_rounded_from", "captured_url",
    "field_kind", "has_path", "parse_abbreviated", "parse_exact", "parse_text",
    "read_page", "resolve", "resolve_all",
]
