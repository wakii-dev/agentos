/** Chữ hiển thị của `AuditTimeline.tsx` (tách riêng để file component giữ trong ngân sách 300 dòng). */
import { defineMessages } from "@/lib/i18n";

export const MSG = defineMessages({
  system: { id: "admin.audit.timeline.system", defaultMessage: "Hệ thống", description: "Người làm khi sự kiện không có actor" },
  runSuffix: { id: "admin.audit.timeline.run-suffix", defaultMessage: " · Ca làm {runId}", description: "Hậu tố mã ca làm sau tên người làm (giữ dấu cách + chấm giữa ở đầu)" },
  technicalDetails: { id: "admin.audit.timeline.technical-details", defaultMessage: "Chi tiết kỹ thuật", description: "Nút mở rộng chứa id, vân tay, mã lỗi và dữ liệu gốc của sự kiện nhật ký" },
  heading: { id: "admin.audit.timeline.heading", defaultMessage: "Dòng thời gian nhật ký", description: "Tiêu đề ẩn của khối dòng thời gian" },
  from: { id: "admin.audit.timeline.from", defaultMessage: "Từ ngày", description: "Bộ lọc ngày bắt đầu" },
  to: { id: "admin.audit.timeline.to", defaultMessage: "Đến ngày", description: "Bộ lọc ngày kết thúc" },
  search: { id: "admin.audit.timeline.search", defaultMessage: "Tìm trong trang", description: "Ô tìm chữ trên trang hiện tại" },
  searchPlaceholder: { id: "admin.audit.timeline.search-placeholder", defaultMessage: "người làm, mã ca làm, nội dung…", description: "Placeholder ô tìm" },
  eventType: { id: "admin.audit.timeline.event-type", defaultMessage: "Loại sự kiện", description: "Bộ lọc loại sự kiện" },
  all: { id: "admin.audit.timeline.all", defaultMessage: "Tất cả", description: "Lựa chọn không lọc" },
  actor: { id: "admin.audit.timeline.actor", defaultMessage: "Người làm", description: "Bộ lọc người làm" },
  exportCsv: { id: "admin.audit.timeline.export-csv", defaultMessage: "Xuất CSV", description: "Nút xuất CSV các dòng đang hiện" },
  loading: { id: "admin.audit.timeline.loading", defaultMessage: "Đang tải nhật ký…", description: "Spinner tải nhật ký" },
  emptyTitle: { id: "admin.audit.timeline.empty-title", defaultMessage: "Không có sự kiện nào khớp", description: "Trạng thái trống" },
  emptyFiltered: { id: "admin.audit.timeline.empty-filtered", defaultMessage: "Bộ lọc chỉ áp cho trang đang xem. Thử nới bộ lọc hoặc sang trang khác.", description: "Gợi ý trống khi đang lọc" },
  emptyAll: { id: "admin.audit.timeline.empty-all", defaultMessage: "Nhật ký ghi lại mọi thao tác quan trọng: đăng nhập, chạy quy trình, duyệt phiếu, tải dữ liệu.", description: "Gợi ý trống khi chưa lọc" },
  prev: { id: "admin.audit.timeline.prev", defaultMessage: "← Trang trước", description: "Nút trang trước" },
  next: { id: "admin.audit.timeline.next", defaultMessage: "Trang sau →", description: "Nút trang sau" },
  pager: { id: "admin.audit.timeline.pager", defaultMessage: "Trang {page}/{lastPage} · {total} sự kiện", description: "Vị trí trang + tổng số sự kiện" },
  pagerFiltered: { id: "admin.audit.timeline.pager-filtered", defaultMessage: " · bộ lọc chỉ áp cho trang đang xem", description: "Hậu tố pager khi có bộ lọc (giữ dấu cách + chấm giữa ở đầu)" },
});
