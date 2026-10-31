/** Chữ hiển thị của `TenantDomainsPanel.tsx` (spec ui-i18n-en). */
import { defineMessages } from "@/lib/i18n";

export const MSG = defineMessages({
  colDomain: { id: "admin.domains.tenant.col-domain", defaultMessage: "Lĩnh vực", description: "Cột lĩnh vực" },
  colStatus: { id: "admin.domains.tenant.col-status", defaultMessage: "Trạng thái cho chuỗi này", description: "Cột trạng thái ràng buộc" },
  saved: { id: "admin.domains.tenant.saved", defaultMessage: "Đã {state, select, on {bật} other {tắt}} lĩnh vực {domain} cho chuỗi {entity}.", description: "Thông báo sau khi bật/tắt; {state} = on|off, {domain} = mã lĩnh vực, {entity} = mã pháp nhân" },
  saveError: { id: "admin.domains.tenant.save-error", defaultMessage: "Không cập nhật được ràng buộc lĩnh vực.", description: "Lỗi cập nhật ràng buộc" },
  heading: { id: "admin.domains.tenant.heading", defaultMessage: "Lĩnh vực theo chuỗi", description: "Tiêu đề mục ràng buộc lĩnh vực" },
  tenant: { id: "admin.domains.tenant.tenant", defaultMessage: "Chuỗi (tenant)", description: "Nhãn ô chọn pháp nhân" },
  emptyNote: { id: "admin.domains.tenant.empty-note", defaultMessage: "Chuỗi này chưa có ràng buộc nào ⇒ theo quy ước của hệ thống, nó được dùng <strong>mọi lĩnh vực</strong>. Bật/tắt một dòng dưới đây sẽ bắt đầu giới hạn theo danh sách.", description: "Giải thích quy ước không có ràng buộc = dùng mọi lĩnh vực (thẻ <strong>)" },
  loading: { id: "admin.domains.tenant.loading", defaultMessage: "Đang tải ràng buộc lĩnh vực…", description: "Spinner tải ràng buộc" },
  loadError: { id: "admin.domains.tenant.load-error", defaultMessage: "Không tải được ràng buộc lĩnh vực.", description: "Lỗi tải ràng buộc" },
  caption: { id: "admin.domains.tenant.caption", defaultMessage: "Ràng buộc lĩnh vực của chuỗi đang chọn", description: "Caption a11y bảng ràng buộc" },
  on: { id: "admin.domains.tenant.on", defaultMessage: "Đang bật", description: "Trạng thái ràng buộc: bật" },
  off: { id: "admin.domains.tenant.off", defaultMessage: "Đã tắt", description: "Trạng thái ràng buộc: tắt" },
  unbound: { id: "admin.domains.tenant.unbound", defaultMessage: "Chưa ràng buộc (mặc định được dùng)", description: "Trạng thái: chưa có ràng buộc" },
  disable: { id: "admin.domains.tenant.disable", defaultMessage: "Tắt cho chuỗi này", description: "Nút tắt lĩnh vực cho pháp nhân" },
  enable: { id: "admin.domains.tenant.enable", defaultMessage: "Bật cho chuỗi này", description: "Nút bật lĩnh vực cho pháp nhân" },
});

export const COLUMNS = [MSG.colDomain, MSG.colStatus, null] as const;
