/** Chữ của `WorkerLifecycle.tsx` (chuyển người sở hữu / lưu trữ) — tách riêng để giữ ngân sách kích thước. */
import { defineMessages } from "@/lib/i18n";

export const LIFECYCLE_MSG = defineMessages({
  transferred: { id: "work.worker.lifecycle.transferred", defaultMessage: "Đã chuyển {name} cho {to}.", description: "Thông báo đã chuyển người sở hữu; {name} = tên nhân viên số, {to} = tên đăng nhập người nhận" },
  archived: { id: "work.worker.lifecycle.archived", defaultMessage: "Đã lưu trữ {name}. Dữ liệu vẫn còn, có thể tra lại.", description: "Thông báo đã lưu trữ nhân viên số; {name} = tên" },
  title: { id: "work.worker.lifecycle.title", defaultMessage: "Vòng đời", description: "Tiêu đề thẻ vòng đời nhân viên số" },
  intro: { id: "work.worker.lifecycle.intro", defaultMessage: "Chuyển nhân viên số cho người khác phụ trách, hoặc lưu trữ khi không dùng nữa.", description: "Giới thiệu thẻ vòng đời" },
  readOnly: { id: "work.worker.lifecycle.read-only", defaultMessage: "Bạn chỉ có quyền xem. Chỉ người sở hữu, người quản lý hoặc quản trị mới chuyển hay lưu trữ được nhân viên số này.", description: "Khi người dùng chỉ có quyền xem" },
  transferBtn: { id: "work.worker.lifecycle.transfer-button", defaultMessage: "Chuyển người sở hữu", description: "Nút mở hộp chuyển người sở hữu (cũng là tiêu đề hộp)" },
  alreadyArchived: { id: "work.worker.lifecycle.already-archived", defaultMessage: "Nhân viên số này đã được lưu trữ.", description: "Khi nhân viên số đã lưu trữ" },
  archiveBtn: { id: "work.worker.lifecycle.archive-button", defaultMessage: "Lưu trữ nhân viên số", description: "Nút mở hộp lưu trữ (cũng là tiêu đề hộp)" },
  transferText: { id: "work.worker.lifecycle.transfer-text", defaultMessage: "{name} sẽ do người bạn chọn sở hữu. Nếu phạm vi chia sẻ là “Riêng tôi”, nhân viên số này sẽ không còn trong danh sách của bạn.", description: "Giải thích việc chuyển người sở hữu; {name} = tên nhân viên số" },
  newOwner: { id: "work.worker.lifecycle.new-owner", defaultMessage: "Người sở hữu mới", description: "Nhãn ô người sở hữu mới" },
  newOwnerHint: { id: "work.worker.lifecycle.new-owner-hint", defaultMessage: "Tên đăng nhập trong hệ thống, ví dụ: finance.lead", description: "Gợi ý ô người sở hữu mới; finance.lead là tên đăng nhập ví dụ" },
  transferError: { id: "work.worker.lifecycle.transfer-error", defaultMessage: "Không chuyển được người sở hữu.", description: "Lỗi chuyển người sở hữu" },
  transferring: { id: "work.worker.lifecycle.transferring", defaultMessage: "Đang chuyển…", description: "Spinner khi đang chuyển" },
  cancel: { id: "work.worker.lifecycle.cancel", defaultMessage: "Huỷ", description: "Nút huỷ hộp thoại" },
  transferSubmit: { id: "work.worker.lifecycle.transfer-submit", defaultMessage: "Chuyển", description: "Nút xác nhận chuyển" },
  archiveText: { id: "work.worker.lifecycle.archive-text", defaultMessage: "Lưu trữ <b>{name}</b>: nhân viên số dừng nhận việc mới và biến mất khỏi danh sách đang làm. Dữ liệu KHÔNG bị xoá — hồ sơ và vết chạy vẫn tra lại được, và bạn có thể lọc theo trạng thái “Đã lưu trữ”.", description: "Giải thích việc lưu trữ; {name} = tên nhân viên số, in đậm qua thẻ <b>" },
  busyWorkflows: { id: "work.worker.lifecycle.busy-workflows", defaultMessage: "Đang phụ trách {n, plural, other {# quy trình}} — hãy giao lại trước khi lưu trữ.", description: "Cảnh báo nhân viên số còn phụ trách quy trình" },
  reasonLabel: { id: "work.worker.lifecycle.reason-label", defaultMessage: "Lý do (không bắt buộc)", description: "Nhãn ô lý do lưu trữ" },
  reasonHint: { id: "work.worker.lifecycle.reason-hint", defaultMessage: "Ghi vào vết kiểm toán để người sau biết vì sao.", description: "Gợi ý ô lý do lưu trữ" },
  reasonPlaceholder: { id: "work.worker.lifecycle.reason-placeholder", defaultMessage: "Quy trình đã chuyển sang nhân viên số khác.", description: "Placeholder ô lý do lưu trữ" },
  archiveError: { id: "work.worker.lifecycle.archive-error", defaultMessage: "Không lưu trữ được nhân viên số.", description: "Lỗi lưu trữ nhân viên số" },
  archiving: { id: "work.worker.lifecycle.archiving", defaultMessage: "Đang lưu trữ…", description: "Spinner khi đang lưu trữ" },
  archiveSubmit: { id: "work.worker.lifecycle.archive-submit", defaultMessage: "Lưu trữ", description: "Nút xác nhận lưu trữ" },
});
