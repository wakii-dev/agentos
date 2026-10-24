"""Shared data for the Stage-A router tests (helper, not a test module).

:func:`kb_stress_questions` builds a LARGE synthetic KB corpus — internal-policy
topics × question frames — to reproduce the corpus imbalance measured on CI
(``kb`` 1980 examples vs ≤ 22 per workflow, spec capability-registry-orchestrator
RC-3). It is deliberately written from generic HR / finance / IT policy topics, many
of which share words with workflows ("phiếu thu", "BHXH", "mật khẩu", "phân quyền"):
that overlap is exactly what made max-similarity routing send work requests to KB.
Every sentence is a QUESTION about a rule, never a request to run something.
"""
from __future__ import annotations

TOPICS: tuple[str, ...] = (
    "nghỉ phép năm", "nghỉ ốm", "nghỉ thai sản", "bảo hiểm xã hội", "bảo hiểm y tế",
    "tạm ứng công tác", "hoàn ứng", "công tác phí", "thanh toán chi phí tiếp khách",
    "hoá đơn đầu vào", "phiếu thu", "phiếu chi", "đối chiếu công nợ", "lương tháng 13",
    "thưởng KPI", "chấm công", "làm thêm giờ", "đồng phục nhân viên", "thẻ nhân viên",
    "VPN truy cập từ xa", "cấp quyền email", "đổi mật khẩu tài khoản", "mua sắm thiết bị",
    "đơn đặt hàng PO", "hợp đồng thử việc", "nghỉ việc", "bàn giao công việc",
    "luân chuyển nhân sự", "khen thưởng", "kỷ luật lao động", "đào tạo nội bộ",
    "đánh giá năng lực", "phụ cấp ăn trưa", "phụ cấp xăng xe", "khám sức khoẻ định kỳ",
    "quỹ tiền mặt cửa hàng", "kiểm kê kho", "xuất hoá đơn VAT", "hoàn tiền cho khách",
    "đổi trả hàng", "bảo hành sản phẩm", "voucher khuyến mãi", "điểm tích luỹ khách hàng",
    "phân quyền hệ thống", "bảo mật dữ liệu khách hàng", "làm việc từ xa", "đi muộn về sớm",
    "nghỉ không lương", "chế độ hiếu hỉ", "thuế thu nhập cá nhân",
)

FRAMES: tuple[str, ...] = (
    "quy định về {t} thế nào", "{t} cần những giấy tờ gì", "ai duyệt {t}",
    "khi nào được {t}", "{t} áp dụng cho những ai", "thời hạn {t} là bao lâu",
    "mức {t} hiện nay là bao nhiêu", "chính sách {t} mới nhất ra sao",
    "cho em hỏi về {t}", "{t} có bắt buộc không", "quy trình {t} gồm những bước nào",
    "nếu sai {t} thì xử lý sao", "{t} nộp ở đâu", "{t} tính như thế nào",
    "{t} có thay đổi gì năm nay không", "hồ sơ {t} gửi cho ai", "em muốn biết về {t}",
    "{t} được quy định ở văn bản nào", "điều kiện để được {t} là gì",
    "{t} mất bao lâu thì xong", "trường hợp nào không được {t}", "{t} có giới hạn số lần không",
    "nhân viên mới có được {t} không", "{t} cho nhân viên cửa hàng khác văn phòng không",
    "cách tra cứu {t}", "{t} vào cuối tháng làm sao", "hạn chót {t} là ngày mấy",
    "{t} có cần quản lý ký không", "mẫu đơn {t} lấy ở đâu", "{t} bị từ chối thì làm gì",
    "ai chịu trách nhiệm {t}", "{t} áp dụng từ ngày nào", "{t} có được làm online không",
    "phòng nào phụ trách {t}", "tại sao {t} lại bị chậm", "{t} khác gì so với năm ngoái",
    "có quy định phạt khi vi phạm {t} không", "{t} tính theo ngày làm việc hay ngày lịch",
    "hướng dẫn {t} chi tiết", "{t} có văn bản hướng dẫn không",
)


def kb_stress_questions(count: int = 2000) -> list[str]:
    """``count`` distinct KB questions, deterministic order (topic-major)."""
    out = [frame.format(t=topic) for topic in TOPICS for frame in FRAMES]
    if count > len(out):
        raise ValueError(f"only {len(out)} stress questions available")
    return out[:count]
