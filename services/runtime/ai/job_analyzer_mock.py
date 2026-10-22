"""Mock keyword-heuristic for the job analyzer (split out for the <500 LOC guardrail).

``LLM_MOCK=1`` bypasses the real LLM with this deterministic Vietnamese heuristic so
tests/CI run without a model. Domain detection (finance/hr/ops) + a representative
analysis (data sources, BR-*, decision points, human gates, detailed_operations) are
derived from keyword matches on the ORIGINAL requirement text.
"""
from __future__ import annotations

import re
from typing import Any

_FINANCE_KEYWORDS = re.compile(
    r"(?i)(đối soát|reconcil|ledger|kế toán|invoice|hóa đơn|doanh thu|"
    r"ví điện tử|e-wallet|bravo|TK\s*\d|thuế|tax|COD|quỹ|fund|giá vốn|"
    r"chênh lệch|balance|payment|thanh toán|ngân hàng|bank)",
)
_HR_KEYWORDS = re.compile(
    r"(?i)(nhân sự|payroll|lương|salary|tuyển dụng|recruit|employee|"
    r"nghỉ phép|leave|attendance|chấm công|KPI|performance review)",
)
_OPS_KEYWORDS = re.compile(
    r"(?i)(vận hành|operation|logistics|kho|warehouse|inventory|"
    r"supply chain|chuỗi cung ứng|delivery|giao hàng)",
)


def mock_analyze(text: str) -> dict[str, Any]:
    """Keyword-based heuristic analysis for mock mode — Vietnamese output."""
    finance_hits = len(_FINANCE_KEYWORDS.findall(text))
    hr_hits = len(_HR_KEYWORDS.findall(text))
    ops_hits = len(_OPS_KEYWORDS.findall(text))

    total = finance_hits + hr_hits + ops_hits
    if total == 0:
        return {
            "domain_detected": "unknown",
            "confidence": 0.3,
            "data_sources": [],
            "business_rules": [],
            "decision_points": [],
            "human_gates": [],
            "suggested_skills": [],
            "summary": "Không xác định được quy trình nghiệp vụ từ tài liệu.",
            "clarification_needed": [
                "Vui lòng mô tả rõ hơn quy trình nghiệp vụ cần tự động hóa.",
                "Dữ liệu đầu vào lấy từ hệ thống nào?",
                "Ai là người phê duyệt kết quả cuối cùng?",
            ],
        }

    # Pick dominant domain
    scores = {"finance": finance_hits, "hr": hr_hits, "ops": ops_hits}
    domain = max(scores, key=scores.get)  # type: ignore[arg-type]
    confidence = min(0.95, 0.5 + (scores[domain] / total) * 0.45)

    lower = text.lower()

    # ── Data sources (Vietnamese) ──
    data_sources = []
    if re.search(r"(?i)(alepay|cổng thanh toán|payment gateway)", text):
        data_sources.append({
            "name": "Cổng thanh toán ALEPAY", "type": "api",
            "access_method": "portal",
            "description": "Web portal ALEPAY merchant — đăng nhập để tải danh sách giao dịch, rút tiền, hoàn tiền",
        })
    if re.search(r"(?i)(bravo|sổ cái|kế toán|TK\s*\d|accounting)", text):
        data_sources.append({
            "name": "Hệ thống kế toán (Bravo/SAP)", "type": "database",
            "access_method": "sql_query",
            "description": "Truy vấn sổ cái, báo cáo tiền đang chuyển TK 113, dữ liệu hạch toán",
        })
    if "report" in lower or "báo cáo" in lower:
        data_sources.append({
            "name": "Hệ thống báo cáo nội bộ", "type": "file",
            "access_method": "file_export",
            "description": "Xuất báo cáo chi tiết theo kỳ (Excel/CSV) từ hệ thống quản lý",
        })
    if re.search(r"(?i)(excel|xls|file|upload)", text):
        data_sources.append({
            "name": "File dữ liệu (Excel/CSV)", "type": "file",
            "access_method": "upload",
            "description": "File dữ liệu được upload thủ công hoặc tự động từ hệ thống nguồn",
        })
    if not data_sources:
        data_sources.append({
            "name": "Nguồn dữ liệu chính", "type": "file",
            "access_method": "upload",
            "description": "Dữ liệu từ tài liệu đã upload",
        })

    # Mock parity with the real analyzer: every mock source is an INPUT (the heuristic
    # has no genuine OUTPUT deliverable). Stamp role explicitly so mock-mode (CI) shares
    # the prod role contract and the output-exclusion path stays testable.
    for _ds in data_sources:
        _ds.setdefault("role", "input")

    # ── Business rules (Vietnamese, domain-specific) ──
    business_rules = []
    if domain == "finance":
        business_rules = [
            {"id": "BR-01", "condition": "Ngày hiện tại là Thứ 2", "action": "Lấy dữ liệu D-3 đến D-1 (bù cuối tuần)", "priority": 1},
            {"id": "BR-02", "condition": "Ngày thường (Thứ 3-CN)", "action": "Lấy dữ liệu D-1", "priority": 1},
            {"id": "BR-03", "condition": "Mã giao dịch + số tiền + ngày khớp", "action": "Đánh dấu giao dịch đã khớp (Matched)", "priority": 2},
            {"id": "BR-04", "condition": "Giao dịch có ở nguồn A nhưng không có ở nguồn B", "action": "Báo cáo giao dịch thiếu (Missing)", "priority": 2},
            {"id": "BR-05", "condition": "Số tiền chênh lệch > ngưỡng cho phép", "action": "Flag giao dịch chênh lệch, chuyển review", "priority": 3},
            {"id": "BR-06", "condition": "Cùng mã giao dịch xuất hiện > 1 lần", "action": "Flag giao dịch trùng lặp (Duplicate)", "priority": 3},
        ]
        if re.search(r"(?i)(escalat|cfo|giám đốc|1.*triệu|1,000,000)", text):
            business_rules.append(
                {"id": "BR-07", "condition": "Tổng chênh lệch > 1 triệu VND", "action": "Escalate lên CFO/Giám đốc tài chính", "priority": 4}
            )
    elif domain == "hr":
        business_rules = [
            {"id": "BR-01", "condition": "Giờ tăng ca vượt quy định", "action": "Flag và báo cáo HR Manager", "priority": 2},
            {"id": "BR-02", "condition": "Ngày phép trùng lịch dự án", "action": "Yêu cầu xác nhận lại", "priority": 2},
            {"id": "BR-03", "condition": "Chênh lệch lương > 5%", "action": "Chuyển kế toán trưởng duyệt", "priority": 3},
        ]
    else:
        business_rules = [
            {"id": "BR-01", "condition": "Dữ liệu đầu vào hợp lệ", "action": "Tiến hành xử lý", "priority": 1},
            {"id": "BR-02", "condition": "Phát hiện bất thường", "action": "Flag và chuyển review", "priority": 2},
        ]

    # ── Decision points ──
    decision_points = [
        {"id": "DP-01", "condition": "Dữ liệu 2 nguồn có khớp không?",
         "branches": ["Khớp hoàn toàn → tạo báo cáo xanh", "Có chênh lệch → chuyển phát hiện bất thường"]},
        {"id": "DP-02", "condition": "Mức độ chênh lệch?",
         "branches": ["Nhỏ (< ngưỡng) → ghi nhận, tiếp tục", "Lớn (> ngưỡng) → escalate + yêu cầu duyệt"]},
    ]
    if re.search(r"(?i)(duyệt|approve|phê duyệt)", text):
        decision_points.append(
            {"id": "DP-03", "condition": "Người duyệt đã xác nhận?",
             "branches": ["Đã duyệt → tạo báo cáo + gửi thông báo", "Từ chối → lưu chờ, gửi nhắc nhở"]}
        )

    # ── Human gates ──
    human_gates = []
    if re.search(r"(?i)(kế toán trưởng|chief account|người duyệt|approver)", text):
        human_gates.append({
            "role": "Kế toán trưởng",
            "trigger": "Hoàn thành đối soát tự động",
            "required_action": "Xem xét kết quả, duyệt hoặc yêu cầu kiểm tra lại",
        })
    if re.search(r"(?i)(cfo|giám đốc tài chính|director)", text):
        human_gates.append({
            "role": "Giám đốc tài chính (CFO)",
            "trigger": "Chênh lệch vượt ngưỡng escalation",
            "required_action": "Duyệt báo cáo escalation, yêu cầu điều tra nếu cần",
        })
    if not human_gates:
        human_gates.append({
            "role": "Quản lý phụ trách",
            "trigger": "Quy trình hoàn tất",
            "required_action": "Phê duyệt kết quả trước khi lưu/gửi",
        })

    # ── Suggested skills (preview for Phase 1) ──
    suggested_skills = []
    for ds in data_sources:
        suggested_skills.append(f"Kỹ năng lấy dữ liệu từ {ds['name']}")
    suggested_skills.append("Kỹ năng chuẩn hóa dữ liệu")
    if domain == "finance":
        suggested_skills.extend(["Kỹ năng đối soát giao dịch", "Kỹ năng phát hiện bất thường"])
    for gate in human_gates:
        suggested_skills.append(f"Kỹ năng phê duyệt ({gate['role']})")
    suggested_skills.extend(["Kỹ năng tạo báo cáo", "Kỹ năng gửi thông báo"])

    # ── Clarification questions ──
    clarification_needed = []
    if re.search(r"(?i)(alepay|merchant.*portal|cổng thanh toán)", text):
        if not re.search(r"(?i)(api|rest|graphql|endpoint)", text):
            clarification_needed.append("ALEPAY có cung cấp API để lấy dữ liệu không, hay phải vào web portal tải file thủ công? (Nếu không có API → hệ thống sẽ dùng browser automation Playwright để tự đăng nhập và tải)")
        if not re.search(r"(?i)(login|đăng nhập|session|token|cookie|xác thực)", text):
            clarification_needed.append("Đăng nhập ALEPAY portal bằng gì? (username/password, OTP, SSO?) — cần biết để cấu hình kỹ năng tự động xác thực")
    if not re.search(r"(?i)(ngưỡng|threshold|tolerance|\d+%|\d+.*triệu)", text):
        clarification_needed.append("Ngưỡng chênh lệch bao nhiêu thì cần escalate? (VD: > 1 triệu VND)")
    if not re.search(r"(?i)(hàng ngày|daily|weekly|hàng tuần|schedule|lịch)", text):
        clarification_needed.append("Quy trình chạy theo lịch nào? (hàng ngày, hàng tuần, theo kỳ?)")
    if not re.search(r"(?i)(email|slack|thông báo|notify|alert)", text):
        clarification_needed.append("Kết quả gửi thông báo qua kênh nào? (email, Slack, cả hai?)")
    if not re.search(r"(?i)(retry|thử lại|lỗi kết nối|timeout)", text):
        clarification_needed.append("Khi lỗi kết nối nguồn dữ liệu, retry bao nhiêu lần trước khi báo lỗi?")
    if len(data_sources) < 2:
        clarification_needed.append("Đối soát giữa những nguồn dữ liệu nào? Cần ít nhất 2 nguồn.")

    # ── Summary ──
    summary_text = text[:120].strip().replace("\n", " ")
    domain_vn = {"finance": "Tài chính", "hr": "Nhân sự", "ops": "Vận hành"}.get(domain, domain)
    summary = (
        f"Quy trình tự động: {summary_text}\n"
        f"Lĩnh vực: {domain_vn} | Độ tin cậy phân tích: {confidence*100:.0f}%\n"
        f"Gồm {len(data_sources)} nguồn dữ liệu, {len(business_rules)} quy tắc nghiệp vụ, "
        f"{len(human_gates)} bước cần người duyệt."
    )

    # ── Detailed operations (vocabulary-constrained, feeds spec_generator) ──
    detailed_operations: list[dict[str, Any]] = []
    if domain == "finance":
        detailed_operations = [
            {"kind": "merge", "description": "Gộp các file/nguồn giao dịch, khử trùng lặp theo mã giao dịch",
             "params_sketch": {"mode": "concat", "dedupe_key": ["txn_id"], "dedupe_strategy": "keep_first"},
             "source_br": ["BR-06"]},
            {"kind": "transform", "description": "Làm sạch dòng rác (thiếu mã/số tiền), chuẩn hoá cột",
             "params_sketch": {"rules": [{"type": "drop_rows", "predicate": "expr: txn_id == null or amount == null"}]},
             # The structured rule the composer compiles (``_rule_params``, review PA P1):
             # the whole-row de-duplication this double's cleaning step has always run.
             "rule": {"type": "dedupe"},
             "source_br": ["BR-03"]},
            {"kind": "detect", "description": "Phát hiện chênh lệch vượt ngưỡng",
             "params_sketch": {"checks": [{"id": "gap", "predicate": "expr: amount < 0", "severity": "warn"}]},
             "source_br": ["BR-05"]},
        ]

    return {
        "domain_detected": domain,
        "confidence": round(confidence, 2),
        "data_sources": data_sources,
        "business_rules": business_rules,
        "decision_points": decision_points,
        "human_gates": human_gates,
        "suggested_skills": suggested_skills,
        "clarification_needed": clarification_needed,
        "detailed_operations": detailed_operations,
        "summary": summary,
    }
