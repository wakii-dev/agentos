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

#: Accented spelling of every :data:`VN_SURNAMES` entry (lower case). A word typed WITH
#: diacritics is a family name only in one of these spellings: folded, "đó" collides with
#: Đỗ, "tặng" with Tăng, "Trình"/"Thiệu" with Trịnh/Thiều. The import-time check below
#: keeps the two sets in sync.
ACCENTED_SURNAMES: frozenset[str] = frozenset("""
nguyễn trần lê phạm hoàng huỳnh phan vũ võ đặng bùi đỗ hồ ngô dương lý lí trương đinh
đoàn lâm mai trịnh cao lưu hà tạ chu kiều quách lương tô thái tăng lại la mạc tiêu hứa
vương giang khúc âu ứng bạch bành bối châu chiêm chương đàm diệp giáp hầu khưu kim lạc
lâu mông nghiêm ngũ nông ông phùng quyền sầm thạch thiều triệu uông viên yên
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


def spelled_as(word: str, accented: frozenset[str]) -> bool:
    """``word`` is one of the ``accented`` (lower-case) spellings.

    Tone-exact when the word is typed WITH diacritics ("thì" is not "thị", "đó" is not
    "đỗ"); a word typed without any ("thi", "do") cannot be told apart, so it matches
    folded — the ambiguous case keeps masking."""
    import unicodedata as _ud

    w = _ud.normalize("NFC", word or "").lower()
    if w != _fold(w):
        return w in accented
    return any(w == _fold(a) for a in accented)


def is_surname_word(word: str) -> bool:
    """``word`` is a Vietnamese family name by :func:`spelled_as` (#2840)."""
    return _fold(word) in VN_SURNAMES and spelled_as(word, ACCENTED_SURNAMES)


def _check_surname_spellings() -> None:
    missing = VN_SURNAMES - {_fold(s) for s in ACCENTED_SURNAMES}
    if missing:   # fail loud: a lexicon surname with no spelling here would never match
        raise RuntimeError(f"ACCENTED_SURNAMES lacks {sorted(missing)}")


_check_surname_spellings()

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


__all__ = ["ACCENTED_SURNAMES", "VN_SURNAMES", "VN_ONLY_DIACRITICS", "is_surname_word",
           "is_vn_syllable", "looks_vietnamese", "spelled_as"]
