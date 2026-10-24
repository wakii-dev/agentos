"""W3-fix2 OQ-1 — non-PII entity gazetteer of the redactor (brands, programs, places,
tenant names). Measured before on the intent factory + KB golden corpora: 169 turns had
a brand/place masked as «NAME_n» by the regex layer.

Both directions are pinned: a WHOLE listed span stays in the clear; a person name that
merely contains a listed word still masks; a failing tenant registry means MORE masking.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai import redactor_entities as ent
from services.runtime.ai import redactor_ner as ner
from services.runtime.ai.redactor import RedactionPolicy, Redactor, TokenMap

_POLICY = RedactionPolicy(domain="platform", feature="intent.gateway", mask_identity=True,
                          use_presidio_ner=False)


def _bust():
    from services.runtime.sot_cache import invalidate
    invalidate(ent.CACHE_NAMESPACE)


@pytest.fixture(autouse=True)
def _fresh():
    _bust()
    ent._static.cache_clear()
    yield
    _bust()
    ent._static.cache_clear()


def _redact(text: str) -> str:
    return Redactor().redact(text, _POLICY)[0]


@pytest.mark.parametrize("text,span", [
    ("Báo cáo doanh thu khu vực Hà Nội tuần 42", "Hà Nội"),
    ("Chính sách công tác Tỉnh Nghệ An", "Tỉnh Nghệ An"),
    ("Hôm nay Sài Gòn có mưa không?", "Sài Gòn"),
    ("Cần hỗ trợ Reset Password Email đang sử dụng", "Reset Password Email"),
    ("Tạo mã giảm giá cho chương trình Black Friday", "Black Friday"),
    ("du lieu ban hang khu vuc Ha Noi", "Ha Noi"),
])
def test_listed_entities_stay_in_the_clear(text, span):
    """RED on revert: the regex layer masks these as «NAME_n»."""
    out = _redact(text)
    assert span in out and "«NAME_" not in out


def test_tenant_brand_names_come_from_the_registry():
    """«Long Châu» / «FPT Shop» are not in the data file: they are tenant sub-labels."""
    names = ent.tenant_names()
    assert "Long Châu" in names and "FPT Shop" in names
    assert "Long Châu" in _redact("Xuất data doanh thu nhà thuốc Long Châu tháng 9")
    assert "FPT Shop" in _redact("Doanh thu chuỗi FPT Shop hôm nay")


@pytest.mark.parametrize("text,name", [
    ("Hồ sơ của Nguyễn Hà Nội bị thiếu", "Nguyễn Hà Nội"),
    ("Gửi báo cáo cho Trần Long Châu", "Trần Long Châu"),
    ("Chị Hà Nội Minh nghỉ phép", "Hà Nội Minh"),
    ("Nhờ Nguyễn Văn An chạy đối soát", "Nguyễn Văn An"),
])
def test_person_names_containing_a_listed_word_still_mask(text, name):
    out = _redact(text)
    assert name not in out and "«NAME_" in out


def test_accented_span_is_compared_accent_sensitively():
    """"Thu Đức" (a person) is not "Thủ Đức" (a place) — no fold collision."""
    assert "Thủ Đức" in _redact("Báo cáo quỹ shop Thủ Đức không khớp")
    assert "Thu Đức" not in _redact("Gửi file cho Thu Đức nhé")


def test_one_word_entries_never_allowlist():
    assert not ent.is_non_pii_entity("Long")
    assert ent._keys(["Long", "An", "Hà Nội"])[0] == frozenset({"hà nội"})


def test_unreadable_tenant_registry_means_more_masking(monkeypatch):
    def boom(**_):
        raise RuntimeError("registry down")
    from services.runtime import tenant_registry
    monkeypatch.setattr(tenant_registry, "list_tenants", boom)
    _bust()
    assert ent.tenant_names() == []
    out = _redact("Doanh thu nhà thuốc Long Châu tháng 9")
    assert "Long Châu" not in out and "«NAME_" in out


def test_broken_data_file_raises(tmp_path, monkeypatch):
    bad = tmp_path / "entities.json"
    bad.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(ent, "DATA_FILE", bad)
    with pytest.raises(json.JSONDecodeError):
        ent.is_non_pii_entity("Hà Nội")


def test_places_cover_the_admin_area_catalogue():
    """One place list: the data file must contain every province-level unit."""
    from services.runtime.knowledge.entity_seed_admin_area import BOOTSTRAP_CATALOG

    data = json.loads(ent.DATA_FILE.read_text(encoding="utf-8"))
    assert set(BOOTSTRAP_CATALOG) <= set(data["places"]["entries"])
    assert data["version"]


class _StubPerson:
    def __init__(self, spans):
        self._spans = spans

    def analyze(self, *, text, language, entities):
        class _R:
            def __init__(self, s, e):
                self.start, self.end, self.entity_type = s, e, "PERSON"
        return [_R(text.index(s), text.index(s) + len(s)) for s in self._spans if s in text]


def test_ner_layer_shares_the_rule(monkeypatch):
    monkeypatch.setattr(ner, "_disabled", False)
    monkeypatch.setattr(ner, "_analyzer", _StubPerson(["Black Friday", "John Smith"]))
    out = ner.run_ner("Plan the Black Friday sale with John Smith", TokenMap())
    assert "Black Friday" in out and "John Smith" not in out


def test_ner_fail_closed_is_unchanged(monkeypatch):
    monkeypatch.setattr(ner, "_disabled", True)
    monkeypatch.setattr(ner, "_disabled_reason", "test")
    with pytest.raises(ner.NerUnavailableError):
        ner.run_ner("Hà Nội", TokenMap(), required=True)
