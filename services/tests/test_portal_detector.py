"""T-06 / R-05: detect required login portals from a job's data sources + chat,
mapped against the portal_catalog."""
from __future__ import annotations

from services.runtime.ai.portal_detector import detect_required_portals, _slug


# Mirrors the seeded portal_catalog (alepay, report_frt).
CATALOG = [
    {"source_system": "alepay", "display_name": "ALEPAY Merchant",
     "login_url": "https://portal.alepay.vn/login", "success_pattern": "dashboard"},
    {"source_system": "report_frt", "display_name": "Report FRT",
     "login_url": "https://report.frt.vn", "success_pattern": "/home"},
]


def _analysis(data_sources):
    return {"data_sources": data_sources}


def test_matches_catalog_portal_from_data_source_name():
    analysis = _analysis([
        {"name": "Cổng thanh toán ALEPAY", "type": "api", "access_method": "portal",
         "description": "Web portal ALEPAY merchant — đăng nhập để tải giao dịch"},
    ])
    req = detect_required_portals(analysis, CATALOG)
    keys = {r["source_system"] for r in req}
    assert "alepay" in keys
    alepay = next(r for r in req if r["source_system"] == "alepay")
    assert alepay["matched"] is True
    assert alepay["login_url"] == "https://portal.alepay.vn/login"


def test_matches_portal_mentioned_only_in_chat():
    # Doc has ALEPAY; chat adds report.frt.vn → both required (R-05 doc + chat).
    analysis = _analysis([
        {"name": "Cổng thanh toán ALEPAY", "type": "api", "access_method": "portal",
         "description": "đăng nhập tải giao dịch"},
    ])
    req = detect_required_portals(analysis, CATALOG,
                                  extra_text="dữ liệu còn lấy từ report.frt.vn nữa")
    keys = {r["source_system"] for r in req}
    assert keys == {"alepay", "report_frt"}
    assert all(r["matched"] for r in req)


def test_matches_report_frt_by_display_name_phrase():
    analysis = _analysis([{"name": "x", "description": "y", "access_method": "upload"}])
    req = detect_required_portals(analysis, CATALOG, extra_text="lấy từ Report FRT")
    assert {r["source_system"] for r in req} == {"report_frt"}


def test_unmatched_portal_source_is_suggested_for_catalog():
    analysis = _analysis([
        {"name": "Cổng VNPAY", "type": "api", "access_method": "portal",
         "description": "đăng nhập VNPAY để tải sao kê"},
    ])
    req = detect_required_portals(analysis, CATALOG)
    assert len(req) == 1
    item = req[0]
    assert item["matched"] is False
    assert item["suggest_add"] is True
    assert item["source_system"] == _slug("Cổng VNPAY")
    assert item["display_name"] == "Cổng VNPAY"


def test_non_portal_sources_need_no_session():
    analysis = _analysis([
        {"name": "File dữ liệu (Excel/CSV)", "type": "file", "access_method": "upload",
         "description": "File upload thủ công"},
        {"name": "Sổ cái kế toán", "type": "database", "access_method": "sql_query",
         "description": "Truy vấn sổ cái"},
    ])
    assert detect_required_portals(analysis, CATALOG) == []


def test_no_duplicate_when_doc_and_chat_both_mention():
    analysis = _analysis([
        {"name": "ALEPAY portal", "access_method": "portal", "description": "đăng nhập"},
    ])
    req = detect_required_portals(analysis, CATALOG, extra_text="ALEPAY ALEPAY alepay")
    assert [r["source_system"] for r in req] == ["alepay"]


def test_empty_catalog_still_suggests_portal_sources():
    analysis = _analysis([
        {"name": "ALEPAY", "access_method": "portal", "description": "đăng nhập"},
    ])
    req = detect_required_portals(analysis, [])
    assert len(req) == 1
    assert req[0]["matched"] is False
    assert req[0]["suggest_add"] is True


def test_handles_missing_data_sources_key():
    assert detect_required_portals({}, CATALOG) == []


def test_short_source_system_token_does_not_match_inside_word():
    # A 3-char bare key (e.g. 'erp') must NOT false-positive inside an unrelated
    # word like "ent-erp-rise". Bare alphanumeric tokens match on word boundaries.
    cat = CATALOG + [
        {"source_system": "erp", "display_name": "ERP", "login_url": "https://erp.example.com"},
    ]
    analysis = _analysis([
        {"name": "Quy trình enterprise", "type": "database", "access_method": "sql_query",
         "description": "báo cáo enterprise resource planning"},
    ])
    assert detect_required_portals(analysis, cat) == []


def test_short_source_system_token_matches_as_whole_word():
    # ...but a genuine standalone mention of the short key still matches.
    cat = CATALOG + [
        {"source_system": "erp", "display_name": "ERP", "login_url": "https://erp.example.com"},
    ]
    analysis = _analysis([
        {"name": "Cổng ERP", "type": "api", "access_method": "portal",
         "description": "đăng nhập erp để tải dữ liệu"},
    ])
    keys = {r["source_system"] for r in detect_required_portals(analysis, cat)}
    assert "erp" in keys
