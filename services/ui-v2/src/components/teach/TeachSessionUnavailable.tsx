/**
 * Phiên dạy việc không mở được (403/404/lỗi tải) — MỘT bề mặt thay cho cả trang (#1704): một thông điệp duy nhất,
 * có hướng dẫn theo nguyên nhân và lối ra (về danh sách bản nháp; thử lại khi lỗi có thể tạm thời).
 * Không dựng khung chat/panel trống bên dưới (người dùng dễ tưởng đó là phiên mới) và không lặp cùng một lỗi ở hai nơi.
 */
import { Button, ErrorNote } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.session-unavailable.title", defaultMessage: "Không mở được phiên dạy việc này", description: "Tiêu đề khi phiên dạy việc không mở được" },
  forbidden: { id: "teach.session-unavailable.forbidden", defaultMessage: "Bạn chưa được cấp quyền mở phiên này. Phiên có thể do người khác tạo: hãy hỏi chủ phiên, hoặc quay lại danh sách để chọn bản nháp của bạn.", description: "Hướng dẫn khi mở phiên dạy việc bị 403" },
  notFound: { id: "teach.session-unavailable.not-found", defaultMessage: "Không tìm thấy phiên này — có thể đã bị xoá. Quay lại danh sách để chọn bản nháp khác hoặc bắt đầu dạy việc mới.", description: "Hướng dẫn khi mở phiên dạy việc bị 404" },
  back: { id: "teach.session-unavailable.back", defaultMessage: "Về danh sách bản nháp", description: "Nút quay lại danh sách bản nháp" },
  retry: { id: "teach.session-unavailable.retry", defaultMessage: "Thử lại", description: "Nút thử mở lại phiên khi lỗi có thể tạm thời" },
});

export function TeachSessionUnavailable({ status, message, onBack, onRetry }: {
  /** Mã HTTP của lần tải bản nháp (null = không phải lỗi HTTP, vd mạng). */
  status: number | null;
  /** Thông điệp chung khi không có hướng dẫn riêng cho `status`. */
  message: string;
  onBack: () => void;
  onRetry: () => void;
}) {
  const hint = status === 403 ? t(MSG.forbidden) : status === 404 ? t(MSG.notFound) : message;
  // 403/404 là kết quả quyết định (thử lại không đổi được) ⇒ chỉ có lối về danh sách.
  const retryable = status !== 403 && status !== 404;
  return (
    <section className="mx-auto flex max-w-xl flex-col gap-4 py-10" aria-labelledby="teach-unavailable-title">
      <h2 id="teach-unavailable-title" className="text-lg font-semibold text-ink">{t(MSG.title)}</h2>
      <ErrorNote message={hint} />
      <div className="flex gap-3">
        <Button onClick={onBack}>{t(MSG.back)}</Button>
        {retryable && <Button variant="ghost" onClick={onRetry}>{t(MSG.retry)}</Button>}
      </div>
    </section>
  );
}
