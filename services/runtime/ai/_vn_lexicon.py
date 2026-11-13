"""Vietnamese lexicon data for the redactor's English-NER gate (Security component).

Pure data + one pure predicate, split out of ``redactor.py`` (500-LOC guardrail):

* ``VN_SURNAMES`` (TD-0284) — Vietnamese family names, folded (no diacritics, lower).
  Used ONLY to keep an English-NER PERSON hit on Vietnamese text. Surnames whose folded
  form is also a common Title-Case policy word (``Bảo`` hiểm, ``Hóa`` đơn, ``Quản`` lý,
  ``Tổng``, ``Ban``, ``Phí``, ``Không``, ``Đào`` tạo…) are deliberately left out: a
  PERSON hit on such a phrase must not be masked, and real names in that class are still caught by the regex layer.
* ``looks_vietnamese`` (TD-0439) — decides which NER rule applies to a text; since
  W3-fix2 it recognises unaccented Vietnamese by syllable shape (``is_vn_syllable``).
"""
from __future__ import annotations

import re

VN_SURNAMES: frozenset[str] = frozenset("""
nguyen tran le pham hoang huynh phan vu vo dang bui do ho ngo duong ly truong dinh doan
lam mai trinh cao luu ha ta chu kieu quach luong to thai tang lai la mac tieu hua vuong
giang khuc au ung bach banh boi chau chiem chuong dam diep giap hau khuu kim lac lau mong
nghiem ngu nong ong phung quyen sam thach thieu trieu uong vien yen
""".split())

#: Letters that only Vietnamese uses (not shared with French/Spanish accents).
VN_ONLY_DIACRITICS = re.compile(
    "[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệịỉĩọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.IGNORECASE)

#: Any accented Latin vowel/letter a Vietnamese word may carry (incl. the shared àáèé…).
_ANY_DIACRITIC = re.compile(
    "[àáâãèéêìíòóôõùúýăđĩũơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]",
    re.IGNORECASE)

#: Vietnamese syllable shape (folded: no diacritics, lower case): optional onset,
#: 1–3 vowel nucleus, optional coda. Every Vietnamese word, typed with or without
#: diacritics, fits it ("keo", "du", "lieu", "nguyen", "quyet"); most English and
#: brand words do not ("john", "smith", "vnpay", "bravo", "email", "friday"). It is
#: PHONOTACTICS, not a word list: an unaccented turn is recognised whatever words it
#: uses, so the class "unaccented Vietnamese prose" stops leaking through one missing
#: word at a time (the former ``VN_PLAIN_WORDS`` list — W3-fix2, IR-R2b-2).
_VN_SYLLABLE = re.compile(
    r"^(?:ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdghklmnprstvx])?"
    r"[aeiouy]{1,3}(?:ch|ng|nh|[cmnpt])?$")

#: Share of a text's words that must be Vietnamese-shaped syllables for an
#: UNACCENTED text to take the Vietnamese rule. 0.5 keeps an English sentence with a
#: few short syllable-shaped function words ("the", "in", "a") on the English path.
_VN_SYLLABLE_WORD_RATIO = 0.5


def _fold(word: str) -> str:
    import unicodedata as _ud

    s = (word or "").replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in _ud.normalize("NFD", s) if not _ud.combining(c)).lower()


def is_vn_syllable(word: str) -> bool:
    """True when ``word`` (letters only; accents and case ignored) is shaped like a
    Vietnamese syllable."""
    w = re.sub(r"[^a-z]", "", _fold(word))
    return bool(w) and bool(_VN_SYLLABLE.match(w))


#: Share of accented words above which a text is Vietnamese whatever its length.
_DIACRITIC_WORD_RATIO = 0.25


def looks_vietnamese(text: str) -> bool:
    """True when ``text`` should take the Vietnamese NER rule.

    TD-0439: an absolute ``>= 2 Vietnamese-only diacritics`` test sent short greetings
    ("Xin chào", "xin chào em" — one shared-accent letter) down the English path, where
    the NER masked "Xin" as a PERSON. The decision is now relative: a text is Vietnamese
    when it has ≥2 Vietnamese-only letters, OR at least a quarter of its words carry a
    diacritic (so a 2–4-word greeting qualifies, an English sentence with one "café"
    does not), OR — typed without diacritics — at least half of its (≥2) words are
    Vietnamese-shaped syllables (:func:`is_vn_syllable`)."""
    s = text or ""
    if len(VN_ONLY_DIACRITICS.findall(s)) >= 2:
        return True
    words = re.findall(r"[^\W\d_]+", s.lower())
    if not words:
        return False
    accented = sum(1 for w in words if _ANY_DIACRITIC.search(w))
    if accented / len(words) >= _DIACRITIC_WORD_RATIO:
        return True
    shaped = sum(1 for w in words if is_vn_syllable(w))
    return len(words) >= 2 and shaped / len(words) >= _VN_SYLLABLE_WORD_RATIO


__all__ = ["VN_SURNAMES", "VN_ONLY_DIACRITICS", "is_vn_syllable", "looks_vietnamese"]
