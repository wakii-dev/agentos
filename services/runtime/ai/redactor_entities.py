"""Non-PII entity gazetteer for the redactor (Security component, W3-fix2 OQ-1).

Company/tenant brands ("FPT Shop", "Long Châu"), company programs and service names
("Reset Password Email") and Vietnamese provinces/cities ("Hà Nội", "Nghệ An") are
Title-Case multi-word spans, so the redactor's regex (and the English NER) take them for
person names. Masking them is not privacy — it removes the routing / retrieval key.

ONE data-driven allowlist, three sources, no names in code:

* ``redactor_non_pii_entities.json`` (next to this module, versioned, reviewed) —
  ``places`` (province-level units ⊇ ``entity_seed_admin_area.BOOTSTRAP_CATALOG``, test
  asserted) and ``programs_brands``;
* the **tenant registry** (``tenants.display_name`` + the ``·``-separated parts of
  ``sub_label``: "FRT · Long Châu" → "Long Châu"), cached in the SECURITY ``redaction``
  namespace of ``sot_cache``.

The rule is tight on purpose (a too-wide allowlist leaks real people):

1. the WHOLE recognised span must equal an entry — "Nguyễn Hà Nội" still masks;
2. entries have ≥ 2 words (``MIN_ENTITY_WORDS``; one-word brands/toponyms collide with
   given names: "Long", "An", "Bình");
3. a span WITH diacritics is compared accent-sensitively ("Bảo Hồng" ≠ "Báo Hồng",
   "Thu Đức" ≠ "Thủ Đức"); a span typed without diacritics is compared folded;
4. ONE optional leading administrative word (``unit_prefixes``: "Tỉnh Nghệ An").

**Unit names** (#2840, :func:`is_unit_name`). "Two or more capitalised words = a full
name" counted a capitalised COMMON NOUN as a name word: "Khối Lyra", "Phòng Marketing",
"Trung Tâm Orion" were masked, and the foreign-syllable name signal kept the tenant
vocabulary from sparing them. A span that is a unit head (``unit_heads``, tone-exact)
plus exactly ONE more word is not a full name. Invariant: this un-masks nothing that is
not already in the clear when the head is typed lower-case ("khối Lyra", "phòng Lan" —
one capitalised word is not a NAME by design). A head followed by two or more words is
judged as before, so "Phòng Nguyễn Văn An" and "Nhóm Minh Tuấn" stay masked. A head may
never be a family-name spelling: the loader raises.

Failure direction: an unreadable tenant registry yields NO tenant names (more masking,
the safe direction, with a warning). A missing or corrupt data file RAISES — it is a
deploy bug, and the redactor must not run believing an allowlist is active.
"""
from __future__ import annotations

import json
import logging
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from ._vn_lexicon import ACCENTED_SURNAMES, _ANY_DIACRITIC, _fold

logger = logging.getLogger(__name__)

DATA_FILE = Path(__file__).with_name("redactor_non_pii_entities.json")
MIN_ENTITY_WORDS = 2
CACHE_NAMESPACE = "redaction"
_CACHE_KEY = "non_pii_tenant_names"


def _norm(text: str) -> str:
    """Accent-preserving key: NFC, lower case, single spaces."""
    return " ".join(unicodedata.normalize("NFC", text or "").lower().split())


def _keys(entries) -> tuple[frozenset[str], frozenset[str]]:
    """``(accented, folded)`` key sets of the ≥2-word entries."""
    kept = [e for e in entries if len(str(e).split()) >= MIN_ENTITY_WORDS]
    return frozenset(_norm(e) for e in kept), frozenset(_fold(e).strip() for e in kept)


@lru_cache(maxsize=1)
def _unit_heads() -> frozenset[str]:
    """Accent-preserving unit heads ("khối", "trung tâm"). RAISES on a head whose first
    word is a family-name spelling — it would un-mask "<family name> <given name>"."""
    heads = frozenset(_norm(h) for h in json.loads(
        DATA_FILE.read_text(encoding="utf-8"))["unit_heads"]["entries"])
    bad = sorted(h for h in heads if not h or h.split()[0] in ACCENTED_SURNAMES)
    if bad:
        raise RuntimeError(f"unit_heads entries that are family names: {bad}")
    return heads


def is_unit_name(span: str) -> bool:
    """True iff ``span`` is a unit head + exactly ONE more word (see module docstring)."""
    words = _norm(span).split()
    return len(words) >= 2 and " ".join(words[:-1]) in _unit_heads()


@lru_cache(maxsize=1)
def _static() -> tuple[frozenset[str], frozenset[str], tuple[str, ...], str]:
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    entries = [*data["places"]["entries"], *data["programs_brands"]["entries"]]
    accented, folded = _keys(entries)
    prefixes = tuple(sorted({_norm(p) for p in data["unit_prefixes"]}, key=len, reverse=True))
    return accented, folded, prefixes, str(data["version"])


def data_version() -> str:
    return _static()[3]


def _tenant_entries() -> list[str]:
    from services.runtime.tenant_registry import list_tenants

    out: list[str] = []
    for t in list_tenants(active_only=False):
        out.append(str(t.get("display_name") or ""))
        out.extend(part.strip() for part in str(t.get("sub_label") or "").split("·"))
    return [e for e in out if e]


def tenant_names() -> list[str]:
    """Tenant brand names from the registry (cached); ``[]`` when unreadable (= more
    masking, the safe direction)."""
    try:
        from services.runtime.sot_cache import cached_get

        return list(cached_get(CACHE_NAMESPACE, _CACHE_KEY, _tenant_entries))
    except Exception:  # noqa: BLE001 - fail-closed: no tenant names ⇒ they stay masked
        logger.warning("tenant registry unreadable; tenant brand names stay masked")
        return []


def _candidates(span: str, prefixes: tuple[str, ...]) -> list[str]:
    s = _norm(span)
    out = [s]
    for p in prefixes:
        if s.startswith(p + " ") and len(s) > len(p) + 1:
            out.append(s[len(p) + 1:])
            break
    return out


def is_non_pii_entity(span: str) -> bool:
    """True iff the WHOLE ``span`` is a listed brand / program / place / tenant name."""
    if not span or len(span.split()) < MIN_ENTITY_WORDS:
        return False
    accented, folded, prefixes, _ = _static()
    t_acc, t_fold = _keys(tenant_names())
    accented, folded = accented | t_acc, folded | t_fold
    folded_prefixes = tuple(_fold(p) for p in prefixes)
    if _ANY_DIACRITIC.search(span):
        return any(c in accented for c in _candidates(span, prefixes)
                   if len(c.split()) >= MIN_ENTITY_WORDS)
    return any(c in folded for c in _candidates(_fold(span), folded_prefixes)
               if len(c.split()) >= MIN_ENTITY_WORDS)


# ---------------------------------------------------------------------------
# In-code place/religion allowlist (moved from ``redactor``, which re-exports it)
# ---------------------------------------------------------------------------
def _fold_ascii(text: str) -> str:
    """Diacritic-free, lower-cased form of ``text`` (``Hoàng Sa`` → ``hoang sa``).

    ``đ``/``Đ`` fold to ``d`` first (NFD does not decompose them), then combining
    marks are stripped. Used to match the place/religion allowlist and the
    Vietnamese-surname set regardless of how the text was accented/cased."""
    import unicodedata as _ud

    s = (text or "").replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in _ud.normalize("NFD", s) if not _ud.combining(c))
    return s.lower().strip()


#: Common place / sovereignty / religion names that are Title-Case multi-word and
#: therefore look like a Vietnamese person name to the regex AND to the English
#: PERSON NER — but are NOT people (T-10 / R-13). Matched on the WHOLE recognised
#: span (folded), so a real name that merely CONTAINS one of these ("Nguyễn Hoàng
#: Sa") still masks. Keep this a tight, reviewable set, not a gazetteer.
_PLACE_RELIGION_ALLOW = frozenset({
    # Sovereignty / geography that recurs in HR & policy prose.
    "hoang sa", "truong sa", "bien dong", "viet nam", "truong son",
    # Religions / faiths.
    "dao phat", "phat giao", "thien chua", "thien chua giao", "cong giao",
    "tin lanh", "hoi giao", "dao hoi", "cao dai", "hoa hao", "an do giao",
    "do thai giao", "nho giao",
})


def _is_place_or_religion(value: str) -> bool:
    """True when ``value`` (a recognised NAME/PERSON span) is an allowlisted place,
    religion, brand, program, tenant or unit name rather than a person — so it must NOT be
    masked. The in-code set above stays tight; the data-driven non-PII gazetteer
    (``redactor_entities``: data file + tenant registry, whole-span only) is consulted
    here so the regex AND the NER layer share one rule."""
    if _fold_ascii(value) in _PLACE_RELIGION_ALLOW or is_unit_name(value):
        return True
    return is_non_pii_entity(value)


# ---------------------------------------------------------------------------
# Links (spec access-request-chat-self-service R-5 / T-16)
# ---------------------------------------------------------------------------
# A pasted ``http(s)`` link is ONE atomic span, the same span the intent layer reads a
# value out of (``intent/slot_values._URL``; ``«»`` are allowed here because a value
# mask of an EARLIER layer may already sit inside the link). Two rules, every surface:
#
# 1. a NAME / PERSON span never covers a link — the regex layer scans a view with the
#    links blanked, the NER layer keeps only the part of a hit outside every link, and
#    the language gate ignores a link's words ("https", "browse" are not English
#    evidence). A name next to a link still masks; the link itself is never cut.
# 2. a digit identifier (:data:`LINK_NUMERIC_CATEGORIES`) wholly inside a link whose
#    host the CALLER declares (``RedactionPolicy.link_hosts``) is that system's id
#    (a page / issue / filter id), not personal data, and stays. No declared host ⇒
#    digits in links mask exactly as before; outside links nothing changes.
_LINK = re.compile(r"https?://[^\s<>\"'“”]+", re.IGNORECASE)
_LINK_TAIL = ".,;:!?)]}'"
#: Stand-in for a link's characters in the blanked view: neither a word character nor
#: whitespace, so ``\b`` / ``\s+`` cannot join the words on either side into one name.
_BLANK = "\x1f"
#: Categories of rule 2 — the regex layer's CCCD / MST and the NER layer's phone.
LINK_NUMERIC_CATEGORIES = frozenset({"CCCD", "TAXID", "PHONE_NUMBER"})


def link_spans(text: str) -> list[tuple[int, int, str]]:
    """``(start, end, host)`` of each link in ``text`` (host lower-case, ``""`` when
    the link has none; ``host:port`` when a port is given)."""
    out: list[tuple[int, int, str]] = []
    for m in _LINK.finditer(text or ""):
        value = m.group(0).rstrip(_LINK_TAIL)
        if len(value) <= len("https://"):
            continue
        try:
            parts = urlsplit(value)
            host, port = (parts.hostname or "").lower(), parts.port
        except ValueError:  # malformed netloc: still one link, never a trusted one
            host, port = "", None
        if host and ("@" in parts.netloc or "\\" in value):
            # ``user@host`` / a ``\\``: parsers disagree on the host (a browser reads
            # ``https://a\\@b/`` as host ``a``) — one link, never a declared one
            host, port = "", None
        out.append((m.start(), m.start() + len(value), f"{host}:{port}" if port else host))
    return out


def blank_links(text: str, links: list[tuple[int, int, str]]) -> str:
    """``text`` with every link's characters replaced by :data:`_BLANK` (same offsets)."""
    for start, end, _host in links:
        text = text[:start] + _BLANK * (end - start) + text[end:]
    return text


def outside_links(start: int, end: int,
                  links: list[tuple[int, int, str]]) -> list[tuple[int, int]]:
    """The sub-spans of ``[start, end)`` that no link covers (rule 1)."""
    parts, cursor = [], start
    for l_start, l_end, _host in sorted(links):
        if l_end <= cursor or l_start >= end:
            continue
        if l_start > cursor:
            parts.append((cursor, l_start))
        cursor = max(cursor, l_end)
    if cursor < end:
        parts.append((cursor, end))
    return parts


def in_declared_link(category: str, start: int, end: int,
                     links: list[tuple[int, int, str]], hosts: frozenset[str]) -> bool:
    """True when a ``category`` hit at ``[start, end)`` is a digit id inside a link on a
    declared host (rule 2) — the caller then keeps it in the clear. Port-aware like
    ``intent/slot_derive.link_bindings``: ``host`` or ``host:port`` may be declared."""
    if not hosts or category not in LINK_NUMERIC_CATEGORIES:
        return False
    return any(l_start <= start and end <= l_end and host
               and (host in hosts or host.split(":", 1)[0] in hosts)
               for l_start, l_end, host in links)


__all__ = ["DATA_FILE", "LINK_NUMERIC_CATEGORIES", "MIN_ENTITY_WORDS", "_PLACE_RELIGION_ALLOW",
           "_fold_ascii", "_is_place_or_religion", "blank_links", "data_version",
           "in_declared_link", "is_non_pii_entity", "link_spans", "outside_links",
           "tenant_names"]
