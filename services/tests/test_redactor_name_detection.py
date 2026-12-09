"""#2840 — the redactor masks a person's name and nothing that is not one.

Two detection roots, one fixture (``fixtures/redactor_names``, synthetic):

* **lower-case rule** — family name and middle-name marker were compared folded, so the
  clause "đó thì sao" read as Đỗ + Thị + a given name ("mức «NAME_1»?");
* **Title-Case rule** — a capitalised common noun that heads a unit name counted as a
  name word ("Khối Lyra" → «NAME_1»), and the English NER re-masked a part of the unit
  name the regex layer spared ("Cửa «NAME_1»").

Gates: every ``full_name_*`` row masks (recall 100%, both layers), every ``detection``
non-name row stays byte-identical, every ``vocabulary`` row stays once the tenant
vocabulary holds it. ``single_name``, ``lower_name_no_marker`` and ``residual`` rows are
measured by the fixture's scoring script, not gated here. Runs without a database (``--noconftest``).
"""
from __future__ import annotations

import json
import pathlib

import pytest

from services.runtime.ai import _vn_lexicon as lex
from services.runtime.ai import redactor as redactor_mod
from services.runtime.ai import redactor_entities as ent
from services.runtime.ai import redactor_ner
from services.runtime.ai.chat_turn_redaction import TurnRedaction
from services.runtime.ai.gateway import capture_spec_policy
from services.runtime.ai.redactor import RedactionPolicy, Redactor
from services.runtime.knowledge.tenant_vocabulary import RedactionAllowlist, TenantVocabulary

CASES = pathlib.Path(__file__).parent / "fixtures" / "redactor_names" / "cases.jsonl"
ROWS = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line]
REGEX_ONLY = RedactionPolicy(domain="finance", feature="r1_nl_to_dsl", use_presidio_ner=False)


def _rows(*, kind: str = "", needs: str = "") -> list:
    picked = [r for r in ROWS if r["kind"].startswith(kind) and r.get("needs", "") == needs]
    return [pytest.param(r, id=r["id"]) for r in picked]


@pytest.fixture(params=["regex", "ner"])
def redact(request):
    """Redact one text: the regex layer alone, then the end-user turn (regex + NER)."""
    if request.param == "regex":
        return lambda text: Redactor().redact(text, REGEX_ONLY, tenant_id="t")[0]
    if redactor_ner._engine() is None:  # noqa: SLF001
        pytest.skip(f"NER engine unavailable here: {redactor_ner.unavailable_reason()}")
    return lambda text: TurnRedaction(capture_spec_policy(), "t").redact_text(text)


@pytest.fixture
def no_vocabulary(monkeypatch):
    monkeypatch.setattr(redactor_mod, "_gazetteer_for", lambda tenant: None)


@pytest.fixture
def vocabulary(monkeypatch):
    vocab = TenantVocabulary("t", [r["span"] for r in ROWS if r.get("needs") == "vocabulary"])
    monkeypatch.setattr(redactor_mod, "_gazetteer_for",
                        lambda tenant: RedactionAllowlist(None, vocab))


def test_fixture_shape():
    assert len(ROWS) >= 80
    assert len({r["id"] for r in ROWS}) == len(ROWS)
    for r in ROWS:
        assert r["span"] in r["text"], r["id"]
        person = r["kind"].startswith(("full_name", "single_name", "lower_name_no_marker"))
        assert person == ("needs" not in r), r["id"]
        assert r.get("needs", "detection") in {"detection", "vocabulary", "residual"}, r["id"]


@pytest.mark.parametrize("row", _rows(kind="full_name"))
def test_every_full_name_masks(row, redact, no_vocabulary):
    out = redact(row["text"])
    assert row["span"] not in out and "«NAME_" in out, out


@pytest.mark.parametrize("row", _rows(kind="full_name"))
def test_full_name_masks_with_the_tenant_vocabulary_too(row, redact, vocabulary):
    assert row["span"] not in redact(row["text"])


@pytest.mark.parametrize("row", _rows(needs="detection"))
def test_non_names_stay_untouched(row, redact, no_vocabulary):
    """Red on revert: unit names and clause fragments came out as «NAME_1»."""
    assert redact(row["text"]) == row["text"]


@pytest.mark.parametrize("row", _rows(needs="vocabulary"))
def test_tenant_wording_stays_once_in_the_vocabulary(row, redact, vocabulary):
    assert redact(row["text"]) == row["text"]


class TestToneExactSpelling:
    @pytest.mark.parametrize("word", ["đỗ", "Đỗ", "do", "Do", "viên", "nguyễn", "nguyen"])
    def test_family_name_spellings(self, word):
        assert lex.is_surname_word(word)

    @pytest.mark.parametrize("word", ["đó", "đo", "độ", "tặng", "trình", "viện", "lường"])
    def test_another_tone_is_not_a_family_name(self, word):
        assert not lex.is_surname_word(word)

    def test_marker_typed_with_another_tone_is_not_the_marker(self):
        markers = frozenset({"văn", "thị"})
        assert lex.spelled_as("thị", markers) and lex.spelled_as("thi", markers)
        assert lex.spelled_as("Văn", markers) and lex.spelled_as("van", markers)
        assert not lex.spelled_as("thì", markers) and not lex.spelled_as("vân", markers)

    def test_van_is_a_name_word_of_its_own(self):
        """Review Pass 14: tone-exact markers dropped "trần vân anh", which the folded
        comparison caught. "vân" is DATA (a marker), the prose pairs are blockers; the
        other tones of the same letters ("vẫn", "vận", "vấn", "thì") stay prose."""
        from services.runtime.ai import redactor_patterns as pat

        data = pat._data()  # noqa: SLF001
        assert "vân" in data["markers"] and {"vân tay", "vân vân"} <= data["blockers"]
        for word in ("vẫn", "vận", "vấn", "vạn", "thì", "thí"):
            assert not lex.spelled_as(word, data["markers"]), word

    def test_every_lexicon_surname_has_a_spelling(self):
        assert set(lex.VN_SURNAMES) <= {lex._fold(s) for s in lex.ACCENTED_SURNAMES}  # noqa: SLF001


class TestUnitName:
    @pytest.mark.parametrize("span", [
        "Khối Lyra", "Phòng Marketing", "Trung Tâm Orion", "Kho Draco", "Chi Nhánh Rigel"])
    def test_head_plus_one_word(self, span):
        assert ent.is_unit_name(span)

    @pytest.mark.parametrize("span", [
        "Khối", "Trung Tâm",               # a head alone
        "Phòng Nguyễn Văn Mẫu",            # head + a full name
        "Nhóm Minh Mẫu",                   # head + two given names
        "Khối John Sample",                # head + a foreign full name
        "Trưởng Phòng Lyra",               # the head is not the first word
        "Khoi Lyra", "Phong Lan",          # typed without tones: ambiguous, masks
        "Tô Lyra",                         # "tô" is a family name, "tổ" the unit
        "Minh Mẫu", "John Sample"])
    def test_everything_else_is_judged_as_before(self, span):
        assert not ent.is_unit_name(span)

    def test_a_family_name_can_never_be_a_unit_head(self, tmp_path, monkeypatch):
        data = json.loads(ent.DATA_FILE.read_text(encoding="utf-8"))
        data["unit_heads"]["entries"].append("hoàng")
        bad = tmp_path / "entities.json"
        bad.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        monkeypatch.setattr(ent, "DATA_FILE", bad)
        ent._unit_heads.cache_clear()  # noqa: SLF001
        try:
            with pytest.raises(RuntimeError, match="family names"):
                ent.is_unit_name("Hoàng Mẫu")
        finally:
            ent._unit_heads.cache_clear()  # noqa: SLF001

    def test_shipped_heads_are_not_family_names(self):
        ent._unit_heads.cache_clear()  # noqa: SLF001
        heads = ent._unit_heads()  # noqa: SLF001
        assert heads and not {h.split()[0] for h in heads} & lex.ACCENTED_SURNAMES


class TestNerKeepsWhatTheRegexLayerSpared:
    def test_capitalised_run_around_a_partial_hit(self):
        text = "em hỏi\nCửa Hàng Polaris mở cửa mấy giờ?"
        start = text.index("Hàng")
        run = redactor_ner._capitalised_run(  # noqa: SLF001
            redactor_mod._RE_VN_NAME, text, start, start + len("Hàng Polaris"))  # noqa: SLF001
        assert run == "Cửa Hàng Polaris"

    def test_a_hit_outside_any_run_is_itself(self):
        text = "hỏi giúp lyra nhé"
        assert redactor_ner._capitalised_run(  # noqa: SLF001
            redactor_mod._RE_VN_NAME, text, 9, 13) == "lyra"  # noqa: SLF001
