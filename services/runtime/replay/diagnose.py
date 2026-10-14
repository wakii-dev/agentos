"""Failure diagnosis helpers for replay (TD-0035: extracted VERBATIM from replay_engine.py).

Best-effort, never-raising page reads that explain WHY a step failed (empty state /
OTP-gated export). Re-exported by ``services.runtime.replay_engine``.
"""
from __future__ import annotations


async def _diagnose_hidden_target(page) -> str:
    """Best-effort: explain WHY a present element never became visible, by reading the
    page for an empty/no-data state or an error toast. The common non-replayable case is
    a click target that only renders after a preceding action produced results (e.g. an
    export button after a search) — when the search returns nothing, the button never
    appears. Returns an actionable Vietnamese suffix (or ''). Never raises."""
    try:
        info = await page.evaluate("""() => {
            const t = (document.body && document.body.innerText || '').toLowerCase();
            const emptyRe = /không có dữ liệu|không tìm thấy|chưa có dữ liệu|no data|no results|0 kết quả/;
            const antEmpty = !!document.querySelector('.ant-empty, .ant-table-placeholder, [class*="empty"]');
            const toast = [...document.querySelectorAll('.ant-message, .ant-notification, [role="alert"]')]
                .map(e => e.innerText || '').join(' ').trim();
            return { empty: emptyRe.test(t) || antEmpty, toast: (toast || '').slice(0, 120) };
        }""")
    except Exception:
        return ""
    if not isinstance(info, dict):
        return ""
    bits: list[str] = []
    if info.get("empty"):
        bits.append("trang đang ở trạng thái rỗng/không có dữ liệu (bước trước — vd tìm kiếm — có thể chưa ra kết quả)")
    toast = (info.get("toast") or "").strip()
    if toast:
        bits.append(f"thông báo trên trang: '{toast}'")
    return (" — " + "; ".join(bits)) if bits else ""

async def _diagnose_download_failure(page) -> str:
    """Best-effort: explain WHY a download step produced no file, by reading the page
    for a live-2FA gate or an error toast. An export gated by OTP is the common,
    non-replayable case — the recorded OTP is always expired on replay, so the export
    API rejects it and no file is ever produced. Returns an actionable suffix (or '').
    Never raises."""
    try:
        info = await page.evaluate("""() => {
            const t = (document.body && document.body.innerText || '');
            const modal = document.querySelector('.ant-modal-content, .ant-modal');
            const modalTxt = modal ? (modal.innerText || '') : '';
            const toast = [...document.querySelectorAll('.ant-message, .ant-notification')]
                .map(e => e.innerText || '').join(' ');
            const hay = (modalTxt + ' ' + toast).toLowerCase();
            const otp = /otp|mã xác thực|xác thực|one[- ]?time|2fa|verification code/.test(hay);
            return { otp, toast: toast.slice(0, 120), modalTitle: (modalTxt.split('\\n')[0] || '').slice(0, 80) };
        }""")
    except Exception:
        return ""
    # page.evaluate normally returns the object literal above, but a torn-down /
    # navigating page can yield None (or a non-dict) — guard so the .get() calls
    # below never raise (this helper is called INSIDE a `raise` expression; an
    # exception here would mask the real "No download received" error).
    if not isinstance(info, dict):
        return ""
    if info.get("otp"):
        return (" — cổng yêu cầu OTP/2FA để xuất (modal: "
                f"'{info.get('modalTitle','')}'); OTP đã ghi trong recording đã HẾT HẠN nên "
                "export bị từ chối và KHÔNG có file. OTP không thể replay bằng giá trị cũ — "
                "cần nhập OTP trực tiếp (human-in-the-loop) hoặc bỏ bước xuất khỏi recording.")
    toast = (info.get("toast") or "").strip()
    if toast:
        return f" — cổng báo lỗi: '{toast}'. Export không tạo được file."
    return ""
