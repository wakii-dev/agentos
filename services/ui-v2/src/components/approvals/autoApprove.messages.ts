/** Chữ hiển thị của "Tự duyệt" (thẻ duyệt + trang quy trình) — spec auto-approve R-A1..R-A6. */
import { defineMessages } from "@/lib/i18n";

export const AUTO_MSG = defineMessages({
  enable: { id: "work.approvals.auto.enable", defaultMessage: "Tự duyệt bước này từ lần sau", description: "Nút trên phiếu duyệt: bật tự duyệt cho bước duyệt này của quy trình" },
  enableHint: { id: "work.approvals.auto.enable-hint", defaultMessage: "Các ca làm sau, bước này được duyệt tự động thay mặt anh/chị; lệnh ghi dùng đúng tài khoản ghi ở mục \"Nếu duyệt, hệ thống sẽ\". Tắt được bất cứ lúc nào ở trang quy trình (khối Tự duyệt).", description: "Giải thích dưới nút bật tự duyệt" },
  enabledBy: { id: "work.approvals.auto.enabled-by", defaultMessage: "Đang tự duyệt — bật bởi {who} lúc {when}", description: "Dòng trạng thái: bước đang tự duyệt; {who} = tài khoản người bật, {when} = thời điểm" },
  attention: { id: "work.approvals.auto.attention", defaultMessage: "Cần bật lại / cần đổi PAT — phiếu đang về duyệt tay", description: "Cảnh báo khi luật tự duyệt không dùng được (PAT hết hạn, mất quyền, người bật là người khởi chạy)" },
  reasonPat: { id: "work.approvals.auto.reason-pat", defaultMessage: "Người bật chưa có PAT còn hạn.", description: "Lý do cần chú ý: PAT của người bật thiếu hoặc hết hạn" },
  reasonPermission: { id: "work.approvals.auto.reason-permission", defaultMessage: "Người bật không còn quyền duyệt của nhân viên số này.", description: "Lý do cần chú ý: người bật mất quyền duyệt" },
  reasonInitiator: { id: "work.approvals.auto.reason-initiator", defaultMessage: "Người bật là người khởi chạy ca làm này.", description: "Lý do cần chú ý: người bật cũng là người khởi chạy" },
  reasonAccount: { id: "work.approvals.auto.reason-account", defaultMessage: "Tài khoản của người bật đã bị khoá.", description: "Lý do cần chú ý: tài khoản người bật bị khoá hoặc gỡ khỏi danh bạ" },
  reasonOther: { id: "work.approvals.auto.reason-other", defaultMessage: "Bước này hiện không tự duyệt được.", description: "Lý do cần chú ý khác" },
  disable: { id: "work.approvals.auto.disable", defaultMessage: "Tắt tự duyệt", description: "Nút tắt tự duyệt của một bước" },
  title: { id: "work.approvals.auto.title", defaultMessage: "Tự duyệt", description: "Tiêu đề khối tự duyệt ở trang quy trình" },
  empty: { id: "work.approvals.auto.empty", defaultMessage: "Chưa bước duyệt nào được bật tự duyệt.", description: "Khối tự duyệt khi chưa có bước nào bật" },
  saveError: { id: "work.approvals.auto.save-error", defaultMessage: "Không đổi được tự duyệt.", description: "Lỗi chung khi bật/tắt tự duyệt" },
  loadError: { id: "work.approvals.auto.load-error", defaultMessage: "Không tải được thông tin tự duyệt.", description: "Lỗi tải danh sách tự duyệt" },
});
