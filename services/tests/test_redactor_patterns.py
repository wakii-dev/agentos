"""R-9b — the deterministic recognisers of the regex layer (``ai/redactor_patterns``).

One class per family, each red when that family is removed from
``find_pattern_identities``; plus the negatives that keep the layer from buying recall
by masking ordinary text (amounts, dates, headings, ordinary words), the overlap rule,
the shared ``assert_no_leak`` path, and the fail-loud data file. All values synthetic.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import redactor_patterns as rp
from services.runtime.ai.redactor import RedactionPolicy, Redactor, _find_identities

POLICY = RedactionPolicy(domain="finance", feature="r1_nl_to_dsl", use_presidio_ner=False)


def _redact(text: str, policy: RedactionPolicy = POLICY) -> str:
    return Redactor().redact(text, policy)[0]


def _cats(text: str) -> list[tuple[str, str]]:
    return sorted((c, v) for c, v, _s, _e in _find_identities(text))


class TestPhones:
    @pytest.mark.parametrize("phone", [
        "0900 000 111", "0909.999.999", "0911-111-222", "0988888888", "+84 900 000 222",
        "+84900000333", "024.3999.0001", "(028) 3999 0000", "0390 000 333"])
    def test_every_grouping_masks(self, phone):
        out = _redact(f"Liên hệ {phone} giúp em")
        assert phone not in out and "«" in out, out

    def test_two_phones_in_one_sentence(self):
        out = _redact("Gọi 0900 000 555 hoặc 0900 000 666 nhé")
        assert "0900 000 555" not in out and "0900 000 666" not in out

    @pytest.mark.parametrize("text", [
        "Thưởng 15.000.000 đồng", "Nghỉ ngày 2/9 và 30/4", "Hotline 1900 1234",
        "Năm 2026 có 12 tháng", "Mức 1.500.000.000đ", "Quận 1 cách 5 km"])
    def test_amounts_dates_and_short_numbers_stay(self, text):
        assert _redact(text) == text

    def test_phone_inside_a_declared_link_stays(self):
        policy = RedactionPolicy(domain="finance", feature="r1_nl_to_dsl",
                                 use_presidio_ner=False, link_hosts=frozenset({"jira.test"}))
        text = "Xem https://jira.test/page?x=0900000888 nhé, gọi 0900000888"
        out = _redact(text, policy)
        assert "https://jira.test/page?x=0900000888" in out
        assert out.count("0900000888") == 1

    def test_is_vn_phone_shape(self):
        assert rp.is_vn_phone("0900000888", "0900000888")
        assert rp.is_vn_phone("02439990001", "02439990001")
        assert rp.is_vn_phone("+84900000999", "84900000999")
        assert rp.is_vn_phone("84900000999", "84900000999")  # as error messages carry it (#1879)
        assert not rp.is_vn_phone("8490000099", "8490000099")
        assert not rp.is_vn_phone("849000009999", "849000009999")
        assert not rp.is_vn_phone("0012345678", "0012345678")
        assert not rp.is_vn_phone("1900000111", "1900000111")


class TestEmails:
    @pytest.mark.parametrize("email", [
        "thu.nguyen@example.invalid", "MAU.TRAN@EXAMPLE.INVALID", "nhap+hr@example.invalid",
        "a_b-c@sub.example.co"])
    def test_any_email_masks(self, email):
        assert email not in _redact(f"Gửi về {email} nhé")


    def test_role_mailbox_stays_personal_one_masks(self):
        out = _redact("Gửi hr@example.invalid hoặc hr.mau@example.invalid")
        assert "hr@example.invalid" in out and "hr.mau@example.invalid" not in out


class TestEmployeeCodes:
    @pytest.mark.parametrize("code", ["NV0099999", "nv0012345", "MNV-123456"])
    def test_configured_prefix_masks(self, code):
        assert code not in _redact(f"Mã của em là {code} ạ")

    def test_other_letters_or_short_codes_stay(self):
        text = "Mẫu NV12 và XY0099999"
        assert _redact(text) == text


class TestContextualIds:
    @pytest.mark.parametrize("text,value", [
        ("Số tài khoản 1111-2222-3333 của em", "1111-2222-3333"),
        ("chuyển vào tài khoản 1900 0000 1111 tại ngân hàng", "1900 0000 1111"),
        ("Tài khoản nhận lương của em 0071000999999 bị khoá", "0071000999999"),
        ("STK: 12345678901", "12345678901"),
        ("CMND cũ của em là 012000999", "012000999"),
        ("Số hộ chiếu C0000001 sắp hết hạn", "C0000001"),
    ])
    def test_number_after_its_keyword_masks_and_keyword_stays(self, text, value):
        out = _redact(text)
        assert value not in out
        assert text.split(value)[0] in out

    @pytest.mark.parametrize("text", [
        "Ma 1111-2222-3333 la gi",            # no keyword: not an account
        "Tài khoản thưởng 5.000.000 đồng",   # an amount, not an account
        "Tài khoản. Sau đó 12345678 là mã",   # keyword in an earlier clause
        "Mã C0000001 của sản phẩm",           # letter+7 digits without passport context
        "Số CMND 2026",                        # too short
    ])
    def test_without_context_or_shape_it_stays(self, text):
        assert _redact(text) == text


class TestNames:
    @pytest.mark.parametrize("text,name", [
        ("Cho em hỏi trường hợp của ĐỖ THỊ KIỂM bị trừ lương", "ĐỖ THỊ KIỂM"),
        ("NGUYEN THI MAU o Can Tho hoi ve tro cap", "NGUYEN THI MAU"),
        ("em tên nguyễn văn thử, cho em hỏi", "nguyễn văn thử"),
        ("cho em hoi anh tran van mau da duoc duyet", "tran van mau"),
        ("Gửi CV của hà văn kiểm về phòng", "hà văn kiểm"),
    ])
    def test_caps_and_lower_case_names_mask(self, text, name):
        assert name not in _redact(text)

    @pytest.mark.parametrize("text", [
        "HỒ SƠ NHÂN VIÊN MỚI",                   # an all-caps heading line
        "Bộ phận HR và FPT xử lý CCCD",           # acronyms are not syllables
        "ngày mai thị trường mở cửa sớm",         # blocker pair (accented)
        "anh lê văn bản này gửi chưa",            # blocker pair "văn bản"
        "chị mẫu bảo em hỏi chính sách",          # no family name + marker
    ])
    def test_headings_acronyms_and_prose_stay(self, text):
        assert _redact(text) == text

    def test_caps_place_is_exempt_like_title_case(self):
        assert _redact("Em ở HÀ NỘI, còn anh thì không") == "Em ở HÀ NỘI, còn anh thì không"

    def test_lower_case_name_takes_one_more_given_name_but_no_function_word(self):
        out = _redact("chị nguyễn thị hồng mẫu cho em hỏi")
        assert "hồng" not in out and "mẫu" not in out and "cho em hỏi" in out


class TestOneRuleSet:
    def test_overlapping_claims_splice_once(self):
        # An MST-shaped mobile is claimed by TAXID and PHONE_NUMBER: one token, no debris.
        out = _redact("Gọi 0900000444 nhé")
        assert out.count("«") == 1 and "0900000444" not in out and out.endswith(" nhé")

    def test_resolve_overlaps_keeps_the_widest(self):
        kept = rp.resolve_overlaps([("A", "12", 0, 2), ("B", "1234", 0, 4), ("C", "9", 6, 7)])
        assert kept == [("C", "9", 6, 7), ("B", "1234", 0, 4)]

    def test_assert_no_leak_uses_the_same_recognisers(self):
        text = "SĐT 0900 000 111, email a.b@example.invalid, mã NV0011111"
        with pytest.raises(AssertionError, match="Identity leak"):
            Redactor().assert_no_leak(text, text, POLICY)
        redacted = _redact(text)
        Redactor().assert_no_leak(redacted, text, POLICY)

    def test_categories(self):
        assert _cats("0900 000 111 a.b@example.invalid NV0011111") == [
            ("EMAIL_ADDRESS", "a.b@example.invalid"), ("EMPLOYEE_ID", "NV0011111"),
            ("PHONE_NUMBER", "0900 000 111")]

    def test_tokens_round_trip(self):
        text = "Em là ĐỖ THỊ KIỂM, số 0909.999.999"
        out, token_map = Redactor().redact(text, POLICY)
        assert Redactor().unredact(out, token_map) == text


class TestDataFile:
    def test_missing_data_file_fails_loud(self, monkeypatch, tmp_path):
        rp._data.cache_clear()
        monkeypatch.setattr(rp, "DATA_FILE", tmp_path / "absent.json")
        try:
            with pytest.raises(FileNotFoundError):
                rp._data()
        finally:
            monkeypatch.undo()
            rp._data.cache_clear()
        assert rp.data_version()


class TestLinearCost:
    """Review Pass 1 (2026-10-29): the redactor runs on every chat question and every
    passage it sees, so a recogniser must stay linear on adversarial input. Before the
    fix a 50k-char run of space-separated digits cost ~10 s (every group-prefix was
    rebuilt from the start) and 8 000 findings ~1 s (all-pairs overlap check)."""

    @pytest.mark.parametrize("text", [
        "1 " * 25_000, "1." * 25_000, "số tài khoản " + "12 " * 16_000])
    def test_long_digit_runs_are_linear(self, text):
        import time

        started = time.perf_counter()
        _find_identities(text)
        assert time.perf_counter() - started < 1.5

    def test_many_findings_resolve_fast(self):
        import time

        started = time.perf_counter()
        found = _find_identities("a@b.vn " * 8_000)
        assert len(found) == 8_000
        assert time.perf_counter() - started < 0.5

    def test_overlap_resolution_matches_the_all_pairs_rule(self):
        import random

        rng = random.Random(7)
        for _ in range(200):
            findings = []
            for k in range(rng.randint(0, 30)):
                s = rng.randint(0, 80)
                findings.append(("X", f"v{k}", s, s + rng.randint(1, 12)))
            want: list = []
            for f in sorted(findings, key=lambda f: -(f[3] - f[2])):
                if all(f[3] <= k[2] or k[3] <= f[2] for k in want):
                    want.append(f)
            assert rp.resolve_overlaps(findings) == sorted(
                want, key=lambda f: f[2], reverse=True)

    def test_a_phone_after_a_long_run_still_masks(self):
        # the prefix cap must not drop a real number that follows its own context
        assert ("PHONE_NUMBER", "0909 999 999") in _cats("gọi 0909 999 999 nhé")
