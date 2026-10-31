/** Chữ hiển thị của `NotifyRecipientDomainsPanel.tsx` (spec ui-i18n-en). */
import { defineMessages } from "@/lib/i18n";

export const MSG = defineMessages({
  srcTenant: { id: "admin.notify-domains.source-tenant", defaultMessage: "Do quản trị viên đặt", description: "Nguồn danh sách miền: quản trị đặt" },
  srcUsers: { id: "admin.notify-domains.source-tenant-users", defaultMessage: "Mặc định: miền email của người dùng trong chuỗi", description: "Nguồn: mặc định theo miền email người dùng" },
  srcUnknown: { id: "admin.notify-domains.source-unknown", defaultMessage: "Chưa có miền nào — không gửi cho người nhận thêm", description: "Nguồn: chưa có miền" },
  effective: { id: "admin.notify-domains.effective", defaultMessage: "{source}: {domains}", description: "Nguồn + danh sách miền đang hiệu lực; {domains} = các miền cách bằng dấu phẩy" },
  saved: { id: "admin.notify-domains.saved", defaultMessage: "Đã lưu miền email được nhận thông báo cho chuỗi {entity}.", description: "Thông báo sau khi lưu; {entity} = mã pháp nhân" },
  saveError: { id: "admin.notify-domains.save-error", defaultMessage: "Không lưu được danh sách miền email.", description: "Lỗi lưu danh sách miền" },
  heading: { id: "admin.notify-domains.heading", defaultMessage: "Miền email được nhận thông báo", description: "Tiêu đề mục" },
  intro: { id: "admin.notify-domains.intro", defaultMessage: "Kết quả ca làm luôn gửi cho chính chủ. Người nhận <strong>thêm</strong> chỉ được đề xuất, lưu và gửi khi địa chỉ thuộc một miền dưới đây (kể cả miền con). Để trống để dùng mặc định.", description: "Giải thích quy tắc người nhận thêm (thẻ <strong>)" },
  tenant: { id: "admin.notify-domains.tenant", defaultMessage: "Chuỗi (tenant)", description: "Nhãn ô chọn pháp nhân" },
  loading: { id: "admin.notify-domains.loading", defaultMessage: "Đang tải danh sách miền…", description: "Spinner tải" },
  loadError: { id: "admin.notify-domains.load-error", defaultMessage: "Không tải được danh sách miền.", description: "Lỗi tải" },
  listLabel: { id: "admin.notify-domains.list-label", defaultMessage: "Miền email (mỗi dòng một miền)", description: "Nhãn ô danh sách miền" },
  listHint: { id: "admin.notify-domains.list-hint", defaultMessage: "Ví dụ: fpt.com", description: "Gợi ý ô danh sách miền" },
  saving: { id: "admin.notify-domains.saving", defaultMessage: "Đang lưu…", description: "Nút khi đang lưu" },
  save: { id: "admin.notify-domains.save", defaultMessage: "Lưu danh sách miền", description: "Nút lưu danh sách miền" },
});

export const SOURCE_LABEL = { tenant: MSG.srcTenant, tenant_users: MSG.srcUsers, unknown: MSG.srcUnknown } as const;
