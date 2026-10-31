/**
 * Chữ của trang `/devices` (`pages/Devices.tsx`) — tách file để trang giữ trong budget
 * 300 LOC (spec ui-i18n-en T-9). Descriptor; dịch lúc render bằng `t()` / `tNode()`.
 */
import { defineMessages } from "@/lib/i18n";

export const DEVICES_MSG = defineMessages({
  allStatuses: { id: "work.devices.page.all-statuses", defaultMessage: "Mọi trạng thái", description: "Lựa chọn lọc: mọi trạng thái máy" },
  online: { id: "work.devices.page.online", defaultMessage: "Đang kết nối", description: "Huy hiệu: máy đang kết nối (server tính)" },
  offline: { id: "work.devices.page.offline", defaultMessage: "Không kết nối", description: "Huy hiệu: máy không kết nối" },
  osOwner: { id: "work.devices.page.os-owner", defaultMessage: "{os} · chủ máy: {owner}", description: "Dòng hệ điều hành + chủ máy; {os} = nhãn HĐH, {owner} = định danh người dùng" },
  dates: { id: "work.devices.page.dates", defaultMessage: "Liên kết {linked} · thấy lần cuối {lastSeen}", description: "Ngày liên kết và lần cuối thấy máy; giá trị đã định dạng" },
  revokedAt: { id: "work.devices.page.revoked-at", defaultMessage: "Thu hồi {time}", description: "Thời điểm thu hồi máy; {time} đã định dạng (lý do nối sau bằng ' · ')" },
  grantAria: { id: "work.devices.page.grant-aria", defaultMessage: "Cấp quyền thư mục cho máy {name}", description: "aria-label nút cấp quyền thư mục; {name} = tên máy" },
  grant: { id: "work.devices.page.grant", defaultMessage: "Cấp quyền thư mục", description: "Nút mở hộp thoại cấp quyền thư mục" },
  revokeAria: { id: "work.devices.page.revoke-aria", defaultMessage: "Thu hồi máy {name}", description: "aria-label nút thu hồi máy; {name} = tên máy" },
  revoke: { id: "work.devices.page.revoke", defaultMessage: "Thu hồi", description: "Nút thu hồi máy" },
  title: { id: "work.devices.page.title", defaultMessage: "Thiết bị", description: "Tiêu đề trang Thiết bị (cùng nhãn mục nav)" },
  desc: { id: "work.devices.page.desc", defaultMessage: "Những máy bạn đã liên kết để nhân viên số làm việc hộ ngay trên máy của bạn: máy nào đang kết nối, được phép làm gì, và được chạm vào thư mục nào.", description: "Mô tả dưới tiêu đề trang Thiết bị" },
  pair: { id: "work.devices.page.pair", defaultMessage: "Liên kết máy mới", description: "Nút mở hộp thoại liên kết máy mới" },
  statusLabel: { id: "work.devices.page.status-label", defaultMessage: "Trạng thái", description: "Nhãn ô lọc trạng thái máy" },
  includeRevoked: { id: "work.devices.page.include-revoked", defaultMessage: "Hiện cả máy đã thu hồi", description: "Ô chọn hiện cả máy đã thu hồi" },
  tenantScope: { id: "work.devices.page.tenant-scope", defaultMessage: "Xem máy của cả pháp nhân (IT)", description: "Ô chọn xem máy của cả pháp nhân (quyền devices.manage)" },
  loading: { id: "work.devices.page.loading", defaultMessage: "Đang tải danh sách máy…", description: "Spinner khi tải danh sách máy" },
  loadError: { id: "work.devices.page.load-error", defaultMessage: "Không tải được danh sách máy.", description: "Lỗi tải danh sách máy" },
  emptyTitle: { id: "work.devices.page.empty-title", defaultMessage: "Chưa có máy nào được liên kết", description: "Trạng thái trống danh sách máy" },
  emptyFiltered: { id: "work.devices.page.empty-filtered", defaultMessage: "Không có máy nào khớp bộ lọc. Thử xoá bớt điều kiện.", description: "Gợi ý trống khi đang lọc" },
  emptyHint: { id: "work.devices.page.empty-hint", defaultMessage: "Bấm “Liên kết máy mới” để lấy link liên kết, rồi mở link đó trên máy cần dùng.", description: "Gợi ý trống khi chưa lọc; “Liên kết máy mới” là tên nút" },
  loadingMore: { id: "work.devices.page.loading-more", defaultMessage: "Đang tải…", description: "Nút xem thêm khi đang tải" },
  more: { id: "work.devices.page.more", defaultMessage: "Xem thêm", description: "Nút tải trang máy kế tiếp" },
  shown: { id: "work.devices.page.shown", defaultMessage: "{n, plural, other {Đang hiện # máy}}", description: "Số máy đang hiện trong danh sách" },
});
