"""BUG #1: Vietnamese diacritics must be TRANSLITERATED to ASCII when slugging,
never deleted. Covers the shared helper + the call-sites that previously dropped
accented letters (producing keys like ``h_th_ng_bi_fptshop``)."""

from services.runtime.text_utils import alnum_key_vi, slugify_vi, strip_accents_vi


class TestSlugifyVi:
    def test_user_reported_symptom(self):
        # The exact string from the bug report — must NOT become h_th_ng_bi_fptshop.
        assert slugify_vi("Hệ thống bị FPTShop") == "he_thong_bi_fptshop"

    def test_d_stroke_lowercase_and_upper(self):
        # đ/Đ do not NFKD-decompose; must be mapped explicitly.
        assert slugify_vi("Đối soát Ví") == "doi_soat_vi"
        assert slugify_vi("Đơn vị") == "don_vi"
        assert slugify_vi("ĐỐI SOÁT") == "doi_soat"

    def test_full_vietnamese_alphabet_vowels(self):
        assert slugify_vi("ăâêôơư áàảãạ") == "aaeoou_aaaaa"

    def test_pure_ascii_unchanged(self):
        assert slugify_vi("FS_L_DSTax_L2") == "fs_l_dstax_l2"
        assert slugify_vi("alepay") == "alepay"

    def test_idempotent(self):
        once = slugify_vi("Đối soát Ví")
        assert slugify_vi(once) == once
        assert slugify_vi("he_thong_bi_fptshop") == "he_thong_bi_fptshop"

    def test_punctuation_and_spacing_collapse(self):
        assert slugify_vi("  Cổng  thanh-toán!! ") == "cong_thanh_toan"

    def test_empty_and_fallback(self):
        assert slugify_vi("") == ""
        assert slugify_vi("", fallback="portal") == "portal"
        assert slugify_vi("---", fallback="worker") == "worker"
        assert slugify_vi("!!!") == ""


class TestStripAccentsVi:
    def test_preserves_letters_not_dropped(self):
        assert strip_accents_vi("Hệ thống bị FPTShop") == "He thong bi FPTShop"

    def test_d_stroke(self):
        assert strip_accents_vi("Đối soát Ví") == "Doi soat Vi"

    def test_pure_ascii_unchanged(self):
        assert strip_accents_vi("Report FRT 2026") == "Report FRT 2026"

    def test_empty(self):
        assert strip_accents_vi("") == ""


class TestAlnumKeyVi:
    def test_folds_accents_and_drops_separators(self):
        # The preview._norm contract: column-name comparison key.
        assert alnum_key_vi("Mã số thuế") == alnum_key_vi("ma so thue")
        assert alnum_key_vi("Ký hiệu") == "kyhieu"

    def test_d_stroke_folds(self):
        assert alnum_key_vi("Đơn vị") == alnum_key_vi("don vi") == "donvi"


class TestCallSitesUseHelper:
    """Regression: the refactored call-sites must produce transliterated slugs."""

    def test_portal_detector_slug(self):
        from services.runtime.ai.portal_detector import _slug
        assert _slug("Cổng thanh toán ALEPAY") == "cong_thanh_toan_alepay"
        assert _slug("") == "portal"

    def test_operation_synthesizer_slug(self):
        from services.runtime.ai.operation_synthesizer import _slug
        assert _slug("An Tài Xuất") == "an_tai_xuat"
        assert _slug("") == "skill"

    def test_preview_norm(self):
        from services.runtime.preview import _norm
        assert _norm("Mã số thuế") == _norm("ma so thue")

    def test_slug_worker_id_transliterates(self):
        from services.runtime.specs.ids import slug_skill_id
        assert slug_skill_id("An Tài Xuất") == "an_tai_xuat"
        # Existing contract preserved: digit-leading id gets the fallback prefix.
        assert slug_skill_id("01-fetch") == "skill_01_fetch"
        assert slug_skill_id("skill_01") == "skill_01"

    def test_heuristic_mapping_normalize(self):
        from services.runtime.workers.heuristic_mapping import _normalize
        assert _normalize("Đơn vị") == _normalize("don vi") == "don vi"
