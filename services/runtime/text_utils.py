"""Shared Vietnamese-aware text normalisation — the SINGLE source of truth for
turning free-text (often Vietnamese) into ASCII slugs / comparison keys.

Why this module exists (BUG #1): every previous slug helper ran
``re.sub(r"[^a-z0-9]+", "_", text.lower())`` directly on RAW Vietnamese. Accented
characters (``ệ``, ``ố``, ``đ`` …) are not in ``[a-z0-9]`` so they became ``_`` —
the letter was DELETED, not transliterated. ``"Hệ thống bị FPTShop"`` collapsed to
``"h_th_ng_bi_fptshop"`` (gaps where the vowels were), surfacing in i18n keys
(``runNew.hint.h_th_ng_bi_fptshop``) and template names (``FS_L_DSTax_Bi_L2``).

The fix: transliterate FIRST (strip accents → unaccented ASCII), THEN slug. Note
that ``đ``/``Đ`` do NOT decompose under NFKD, so they are mapped explicitly before
normalisation — otherwise ``"Đối soát"`` would still drop the ``đ``.

The legacy v2 FE app carried a mirrored ``slug.ts`` that had to stay in lock-step;
that tree was deleted from this repo (TD-0407), so this module is currently the
single implementation. Any future FE slug helper must mirror THIS one.
"""

from __future__ import annotations

import re
import unicodedata

# ``đ``/``Đ`` are the only Vietnamese letters that NFKD does NOT decompose into a
# base letter + combining mark, so they must be mapped by hand. (The accented
# vowels — â ê ô ơ ư plus the five tone marks — all decompose and are handled by
# the combining-mark strip below.)
_DSTROKE = str.maketrans({"đ": "d", "Đ": "D"})


def strip_accents_vi(text: str) -> str:
    """Transliterate Vietnamese (and any NFKD-decomposable accents) to unaccented
    ASCII WITHOUT slugging. Letters are preserved, never dropped.

    ``"Hệ thống bị FPTShop"`` → ``"He thong bi FPTShop"``;
    ``"Đối soát Ví"`` → ``"Doi soat Vi"``. Pure-ASCII input is returned unchanged.
    """
    if not text:
        return ""
    mapped = text.translate(_DSTROKE)
    decomposed = unicodedata.normalize("NFKD", mapped)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def slugify_vi(text: str, fallback: str = "") -> str:
    """Vietnamese-aware slug: transliterate accents → ASCII, lowercase, then
    collapse every run of non-``[a-z0-9]`` to a single ``_`` and trim edges.

    ``"Hệ thống bị FPTShop"`` → ``"he_thong_bi_fptshop"``;
    ``"Đối soát Ví"`` → ``"doi_soat_vi"``. Idempotent (an already-slugged value is
    returned unchanged). Returns ``fallback`` when the result would be empty.
    """
    ascii_text = strip_accents_vi(text).lower()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_")
    return slug or fallback


def alnum_key_vi(text: str) -> str:
    """Accent-folded, lowercase, alphanumeric-only comparison key (no separators).

    Used for fuzzy column-name matching where ``"Mã số thuế"`` and ``"ma so thue"``
    must compare equal. ``"Ký hiệu"`` → ``"kyhieu"``.
    """
    return "".join(ch for ch in strip_accents_vi(text).lower() if ch.isalnum())


__all__ = ["strip_accents_vi", "slugify_vi", "alnum_key_vi"]
