"""W3-fix2 / IR-R2b-2 — the English NER must not mask unaccented Vietnamese prose.

Failure: ``Redactor`` (intent-gateway policy) turned whole diacritic-less turns into
``«NAME_n»`` ("keo du lieu ve xem nao" → «NAME_1»): 54 turns of the intent corpora
and 89 lowercase KB golden turns before the fix, all from the ENGLISH NER layer.
Root: the language gate ``looks_vietnamese`` recognised unaccented Vietnamese only
through a fixed word list (``VN_PLAIN_WORDS``), so any turn whose words were not on
it took the English path, where a PERSON hit needed no name signal at all.
Fix: the gate tests Vietnamese syllable SHAPE (phonotactics, not a list), and on
Vietnamese text a PERSON hit needs a real name signal — a Title-Case Vietnamese full
name led by a family name, or a Title-Case non-Vietnamese full name.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import redactor_ner as mod
from services.runtime.ai._vn_lexicon import is_vn_syllable, looks_vietnamese
from services.runtime.ai.redactor import TokenMap


class _StubPersonAnalyzer:
    """English NER double: tags the given spans as PERSON (what en_core_web_sm did)."""

    def __init__(self, spans):
        self._spans = spans

    def analyze(self, *, text, language, entities):
        class _R:
            def __init__(self, start, end):
                self.start, self.end, self.entity_type = start, end, "PERSON"
        return [_R(text.index(s), text.index(s) + len(s)) for s in self._spans if s in text]


#: Real false positives from the intent golden/seed corpora (span the NER tagged).
_UNACCENTED_FP = [
    ("keo du lieu ve xem nao", "keo du lieu ve xem nao"),
    ("keo du lieu ve di nao", "keo du lieu ve di nao"),
    ("load du lieu tu ben kia ve", "lieu tu ben kia"),
    ("tim cho tui file quyet dinh thanh lap chi nhanh moi", "tim cho"),
    ("check vnpay giùm tui nha", "tui nha"),
    ("lay cho toi tai lieu huong dan su dung may quet", "huong dan su"),
    ("double phieu chi shop 8112 ngay 20/10, bravo dang ghi 2 lan", "bravo dang"),
    ("reset pass mail cho user moi bi khoa tai khoan", "moi bi khoa tai khoan"),
]


@pytest.fixture
def stub(monkeypatch):
    def _install(spans):
        monkeypatch.setattr(mod, "_disabled", False)
        monkeypatch.setattr(mod, "_analyzer", _StubPersonAnalyzer(spans))
    return _install


@pytest.mark.parametrize("text,span", _UNACCENTED_FP)
def test_unaccented_prose_is_not_masked(stub, text, span):
    """RED on revert: with the word-list gate these texts take the English path."""
    stub([span])
    assert mod.run_ner(text, TokenMap()) == text


@pytest.mark.parametrize("text,name", [
    ("nho Nguyen Van An chay doi soat giup", "Nguyen Van An"),
    ("keo du lieu cua Tran Thi Bich ve nha", "Tran Thi Bich"),
    ("Gửi hợp đồng cho John Smith giúp em", "John Smith"),
    ("gui file cho Mary Johnson nhe", "Mary Johnson"),
    ("Contact John Smith for details", "John Smith"),
])
def test_real_names_still_masked(stub, text, name):
    """Recall: Title-Case Vietnamese full names AND foreign full names in Vietnamese
    text are masked (the latter was dropped before the fix)."""
    stub([name])
    out = mod.run_ner(text, TokenMap())
    assert name not in out and "«NAME_" in out


@pytest.mark.parametrize("text,span", [
    ("Bravo thiếu 3 phiếu thu, xử lý giúp em", "Bravo"),
    ("Quỹ FRT chi trả thế nào", "Quỹ FRT"),
    ("Zalo ZNS gửi chậm, kiểm tra giúp em", "Zalo ZNS"),
])
def test_brands_and_acronyms_are_not_foreign_names(stub, text, span):
    stub([span])
    assert mod.run_ner(text, TokenMap()) == text


def test_syllable_shape():
    for w in ("keo", "du", "lieu", "nguyen", "quyet", "khuyen", "truong", "ngoai",
              "Đức", "giùm"):
        assert is_vn_syllable(w), w
    for w in ("john", "smith", "vnpay", "bravo", "email", "friday", "check", "load"):
        assert not is_vn_syllable(w), w


def test_language_gate():
    assert looks_vietnamese("keo du lieu ve xem nao")
    assert looks_vietnamese("check vnpay giùm tui nha")
    assert not looks_vietnamese("please call the vendor tomorrow")
    assert not looks_vietnamese("ask Tom about the vendor")
    assert not looks_vietnamese("Please call John Smith")
