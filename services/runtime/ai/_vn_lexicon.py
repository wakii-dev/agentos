"""Vietnamese lexicon data for the redactor's English-NER gate (Security component).

Pure data + one pure predicate, split out of ``redactor.py`` (500-LOC guardrail):

* ``VN_SURNAMES`` (TD-0284) — Vietnamese family names, folded (no diacritics, lower).
  Used ONLY to keep an English-NER PERSON hit on Vietnamese text. Surnames whose folded
  form is also a common Title-Case policy word (``Bảo`` hiểm, ``Hóa`` đơn, ``Quản`` lý,
  ``Tổng``, ``Ban``, ``Phí``, ``Không``, ``Đào`` tạo…) are deliberately left out: a
  PERSON hit on such a phrase must not be masked, and real names in that class are still caught by the regex layer.
* ``looks_vietnamese`` (TD-0439) — decides which NER rule applies to a text.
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

#: Unaccented Vietnamese words that are not English: chat typed without diacritics
#: ("doi soat thue xong chua") must follow the Vietnamese NER rule too, or English NER
#: masks "xong chua" as «NAME_n» (intent golden over the ingress, 2026-10-20).
VN_PLAIN_WORDS = frozenset(
    "khong ko duoc chua roi giup nhe nha voi cua nhung nhieu cach viec xong chay quy "
    "trinh doi soat thue phep nghi ngay thang toi minh bao gio sau truoc dau nao hop "
    "tong hang thi phai nhan vien".split())

#: Share of accented words above which a text is Vietnamese whatever its length.
_DIACRITIC_WORD_RATIO = 0.25


def looks_vietnamese(text: str) -> bool:
    """True when ``text`` should take the Vietnamese NER rule.

    TD-0439: an absolute ``>= 2 Vietnamese-only diacritics`` test sent short greetings
    ("Xin chào", "xin chào em" — one shared-accent letter) down the English path, where
    the NER masked "Xin" as a PERSON. The decision is now relative: a text is Vietnamese
    when it has ≥2 Vietnamese-only letters, OR ≥2 unaccented Vietnamese words, OR at
    least a quarter of its words carry a diacritic (so a 2–4-word greeting qualifies, an
    English sentence with one "café" does not)."""
    s = text or ""
    if len(VN_ONLY_DIACRITICS.findall(s)) >= 2:
        return True
    lowered = s.lower()
    if len(set(re.findall(r"[a-z]+", lowered)) & VN_PLAIN_WORDS) >= 2:
        return True
    words = re.findall(r"\w+", lowered)
    accented = sum(1 for w in words if _ANY_DIACRITIC.search(w))
    return bool(words) and accented / len(words) >= _DIACRITIC_WORD_RATIO


__all__ = ["VN_SURNAMES", "VN_ONLY_DIACRITICS", "VN_PLAIN_WORDS", "looks_vietnamese"]
