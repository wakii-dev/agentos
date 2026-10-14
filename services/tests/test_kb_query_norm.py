from services.runtime.ai.kb_query_norm import normalize_query


def test_expands_common_chat_shorthand():
    assert normalize_query("nghỉ phép dc bn ngày") == "nghỉ phép được bao nhiêu ngày"
    assert normalize_query("tạo ticket ntn vậy") == "tạo ticket như thế nào vậy"
    assert normalize_query("Ko có mã PIN thì sao") == "không có mã PIN thì sao"


def test_whole_words_only_and_ambiguous_forms_untouched():
    assert normalize_query("chính sách bao hong") == "chính sách bao hong"  # Báo Hồng
    assert normalize_query("phụ cấp 500k") == "phụ cấp 500k"
    assert normalize_query("vssid") == "vssid"
    assert normalize_query("") == ""
