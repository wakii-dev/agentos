"""R-12 (spec ``kb-quality-wave-2``, N12 / E-19): a syllable the PDF text layer
split is put back together, and an extraction too broken to trust is refused.

Red-when-removed map (each group fails if its fix is reverted):

* ``TestSplitSyllables``   — **the R-12 anchor**: the forward (onset) and backward
                             (coda) rules rebuild the syllables observed in the
                             live corpus, including the three-fragment form
                             (``k h á m``) and the capital-initial form
                             (``B ướ c``). Drop ``text_repair`` and
                             ``test_split_syllables_are_rejoined`` goes red.
* ``TestNeverCorrupts``    — the other direction, which is what makes the repair
                             safe to run on every PDF: clean text is byte-for-byte
                             unchanged, an acronym / unit / list marker / line
                             break is never joined across, and the pass is
                             idempotent (``--apply`` twice must be a no-op, V-19)
* ``TestSyllableShape``    — the validator and the rule ORDER that together stop
                             the bad joins the first version made (``truy`` +
                             ``c`` → ``truyc``, ``ng`` + ``account``), and the
                             vowel-less abbreviations (``fpt``, ``km``) that must
                             neither be joined nor counted
* ``TestBrokenRatio``      — the measurement the publish gate and the re-ingest
                             selection both read, with the live-corpus numbers the
                             threshold was calibrated against
* ``TestParseRefusal``     — ``source_parse`` applies the repair on the PDF branch
                             and refuses past the threshold with a stable code,
                             while leaving the other formats alone
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge import text_repair as tr
from services.runtime.knowledge.source_parse import SourceParseError, _repaired_pdf_text

#: Lines copied from the live corpus (local kind cluster, 2026-10-16) with the
#: reading a human gives them. Left = extraction, right = the document.
CORPUS_SPLITS = [
    # spec E-19's own example (FPTCare_4 / "Chinh sach KSK")
    ("chính th ức tính đ ến th ời ch ốt", "chính thức tính đến thời chốt"),
    # forward rule, 2 tokens
    ("Đăng nh ậ p b ằ ng account", "Đăng nhập bằng account"),
    # forward rule where the next token is a whole rhyme
    ("th ức ăn", "thức ăn"),
    # three fragments: onset + onset + nucleus, then a coda
    ("3. Ngày k h á m  bệ nh", "3. Ngày khám  bệnh"),
    # capital-initial fragment (a heading)
    ("B ướ c 1: Quét mã QR", "Bước 1: Quét mã QR"),
    # the pair that proves forward must be tried BEFORE backward
    ("truy c ậ p vào link", "truy cập vào link"),
    ("họ và tên c ủa n gười", "họ và tên của người"),
    # backward (coda) rule: the fragment closes the syllable before it
    ("ứ ng dụng", "ứng dụng"),
    ("Ch ọ n app EHO và ch ọ n phiên b ả n", "Chọn app EHO và chọn phiên bản"),
]

#: Text that must come back byte-for-byte. Every one is a shape a naive rule got
#: wrong at some point during calibration.
MUST_NOT_CHANGE = [
    "Nhân viên được hưởng phụ cấp 200.000 đồng mỗi ca trực đêm.",
    "Cán bộ nhân viên ký HĐLĐ chính thức tại FRT.",
    "Liên hệ FRT.QLCB hoặc BHXH để được hướng dẫn.",        # acronyms
    "Chi phí tối đa 5 tr đồng, khoảng cách 20 km.",          # units
    "c) Nội dung chi tiết xem phụ lục.",                     # list marker
    "Áp dụng cho mục b của Điều 3.",                          # bare enumerator
    "Gửi mail tới hr@fpt.com hoặc inside.fptshop.com.vn.",   # dotted identifiers
    "Điểm c\nở trên đã nêu rõ.",                              # across a line break
    "Mở cửa ở đây và đi ểm danh.",                            # the ambiguous class
]


class TestSplitSyllables:
    @pytest.mark.parametrize("broken,expected", CORPUS_SPLITS)
    def test_split_syllables_are_rejoined(self, broken: str, expected: str) -> None:
        """**R-12 anchor.** Remove ``text_repair`` (or its call in
        ``source_parse``) and this goes red for every line the live corpus showed."""
        assert tr.repair_spacing(broken).text == expected

    def test_the_whole_worst_paragraph_reads_correctly(self) -> None:
        """The document with the highest broken ratio in the corpus (46 %)."""
        broken = ("B ướ c 2: Đăng nh ậ p b ằ ng account inside\n"
                  "B ướ c 3: Ch ọ n app EHO và ch ọ n phiên b ả n IOS")
        assert tr.repair_spacing(broken).text == (
            "Bước 2: Đăng nhập bằng account inside\n"
            "Bước 3: Chọn app EHO và chọn phiên bản IOS")

    def test_it_reports_what_it_rebuilt(self) -> None:
        result = tr.repair_spacing("chính th ức tính đ ến")
        assert (result.joins, result.residual) == (2, 0)
        assert result.word_tokens == 4        # chính · thức · tính · đến


class TestNeverCorrupts:
    @pytest.mark.parametrize("text", MUST_NOT_CHANGE)
    def test_clean_text_is_byte_for_byte_unchanged(self, text: str) -> None:
        """The repair runs on EVERY text-layer PDF, so a false join would corrupt a
        policy silently. ``mục b ở trên`` is the shape that makes this a real risk:
        the single space and the syllable validator are the only things stopping it,
        and the corpus sweep found 0 such joins in 156 documents."""
        assert tr.repair_spacing(text).text == text

    def test_a_fragment_is_never_joined_across_punctuation_or_a_newline(self) -> None:
        for text in ("th. ức", "th\nức", "th,ức", "th  ức", "(th) ức"):
            assert tr.repair_spacing(text).text == text

    def test_the_pass_is_idempotent(self) -> None:
        """V-19: ``--apply`` must be re-runnable. A second pass finding new joins
        would also mean the two rules disagree with each other."""
        for broken, _ in CORPUS_SPLITS:
            once = tr.repair_spacing(broken)
            twice = tr.repair_spacing(once.text)
            assert twice.text == once.text
            assert twice.joins == 0

    def test_empty_and_whitespace_are_safe(self) -> None:
        for text in ("", "   ", "\n\n", "123 456", "— ---"):
            assert tr.repair_spacing(text).text == text

    def test_decomposed_input_is_normalised_before_measuring(self) -> None:
        """NFD text puts the tone mark in its own token, which would make every
        syllable look broken."""
        import unicodedata

        nfd = unicodedata.normalize("NFD", "Nhân viên được hưởng phụ cấp.")
        assert tr.repair_spacing(nfd).text == "Nhân viên được hưởng phụ cấp."
        assert tr.broken_ratio(nfd) == 0.0


class TestSyllableShape:
    @pytest.mark.parametrize("word", [
        "thức", "khám", "bệnh", "người", "cập", "ứng", "bước", "quyền", "nghiệp",
        "giờ", "chọn", "ngành", "tải", "điểm",
    ])
    def test_real_syllables_are_accepted(self, word: str) -> None:
        assert tr.is_syllable(word)

    @pytest.mark.parametrize("word", [
        "ngaccount",   # fragment + an English word
        "napp", "pvào", "bcủa", "nhchỉ", "fptở",
        "kh", "ngh", "th",       # a bare onset is not a syllable
        "", "123", "a1",
    ])
    def test_impossible_shapes_are_rejected(self, word: str) -> None:
        """What stops the bad joins the first version made. ``ng`` + ``account``
        fails on the coda, ``nh`` + ``chỉ`` on the nucleus, a bare onset on having
        no nucleus at all."""
        assert not tr.is_syllable(word)

    def test_shape_validity_alone_does_not_decide_a_join(self) -> None:
        """``truyc`` IS a valid shape (onset ``tr`` + nucleus ``uy`` + coda ``c``),
        so the validator cannot be what keeps ``truy c ậ p`` apart — the FORWARD
        rule running before the backward one is. Pinned here because swapping that
        order silently produces ``truyc ập`` and ``củan gười``."""
        assert tr.is_syllable("truyc") and tr.is_syllable("củan")
        assert tr.repair_spacing("truy c ậ p").text == "truy cập"
        assert tr.repair_spacing("c ủa n gười").text == "của người"

    @pytest.mark.parametrize("token,expected", [
        ("th", True), ("ng", True), ("B", True), ("đ", True),
        ("fpt", True), ("ssc", True),      # vowel-less: a fragment by definition…
        ("HR", False), ("BHXH", False), ("XML", False),      # acronyms
        ("khán", False), ("ăn", False),                       # has a vowel
        ("abcd", False),                                      # too long to be a piece
    ])
    def test_a_fragment_is_a_vowel_less_short_run(self, token: str, expected: bool) -> None:
        assert tr.is_fragment(token) is expected

    @pytest.mark.parametrize("text", [
        "fpt ở đây", "ssc ứng dụng", "km ở xa", "tp ở Hà Nội",
    ])
    def test_a_vowel_less_abbreviation_is_never_actually_joined(self, text: str) -> None:
        """…and is protected by the join validator instead of by a word list:
        no Vietnamese syllable starts ``fpt``/``ssc``/``km``/``tp``, so neither rule
        can fire. ``broken_ratio`` likewise ignores them (they are not an onset or a
        coda), which is why the corpus's 385 ``fpt`` tokens do not inflate it."""
        assert tr.repair_spacing(text).text == text
        assert tr.broken_ratio(text) == 0.0


class TestBrokenRatio:
    def test_the_ratio_is_a_fraction_of_word_tokens(self) -> None:
        ratio = tr.broken_ratio("chính th ức tính đ ến")
        assert ratio == pytest.approx(2 / 4)
        assert 0.0 <= ratio <= 1.0          # the kb_document CHECK

    def test_repaired_text_measures_zero(self) -> None:
        """Which is what makes the stored value meaningful: a non-zero
        ``broken_space_ratio`` on a stored document means its text never went
        through the repair, and that is exactly what ``kb_reingest --broken-only``
        selects on."""
        repaired = tr.repair_spacing("chính th ức tính đ ến").text
        assert tr.broken_ratio(repaired) == 0.0

    def test_clean_text_measures_zero(self) -> None:
        for text in MUST_NOT_CHANGE:
            assert tr.broken_ratio(text) == 0.0, text

    def test_the_threshold_sits_between_the_two_live_corpus_clusters(self) -> None:
        """Calibration, pinned: the documents that read correctly after the repair
        measured ≤ 0,043 and the unreadable ones ≥ 0,135 (156 documents,
        2026-10-16). A threshold outside that gap either blocks good documents or
        publishes unreadable ones."""
        assert 0.043 < tr.BROKEN_RATIO_MAX < 0.135

    def test_measure_reports_the_quality_flags_shape(self) -> None:
        flags = tr.measure("chính th ức tính đ ến")
        assert set(flags) == {"word_tokens", "broken_tokens", "unrepairable",
                              "broken_ratio"}
        assert flags["broken_tokens"] == 2
        assert flags["broken_ratio"] == pytest.approx(0.5)


class TestParseRefusal:
    def test_a_pdf_over_the_threshold_is_refused_with_a_stable_code(self) -> None:
        """Half-mending a hopeless extraction would make the document look
        searchable while retrieval misses its terms — the silent-wrong §0 forbids.
        Same channel as the scanned-PDF refusal: Vietnamese message + machine code,
        and ``SourceParseError`` is non-retryable, so the job row is terminal."""
        hopeless = " ".join(["Ngày hi ệ u l ự c c ủ a v ă n b ả n"] * 10)
        with pytest.raises(SourceParseError) as raised:
            _repaired_pdf_text(hopeless, "mangled.pdf")
        assert raised.value.code == "broken_text"
        assert "mangled.pdf" in str(raised.value)

    def test_a_pdf_under_the_threshold_is_repaired_not_refused(self) -> None:
        mendable = ("Nhân viên ký hợp đồng lao động chính th ức được hưởng chế độ "
                    "bảo hiểm theo quy định hiện hành của công ty và của pháp luật "
                    "Việt Nam, áp dụng từ ngày đầu tiên làm việc tại cửa hàng.")
        assert "chính thức" in _repaired_pdf_text(mendable, "ok.pdf")

    def test_a_clean_pdf_comes_back_untouched(self) -> None:
        clean = "Nhân viên được hưởng phụ cấp 200.000 đồng mỗi ca trực đêm."
        assert _repaired_pdf_text(clean, "clean.pdf") == clean
